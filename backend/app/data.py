from __future__ import annotations

from itertools import combinations_with_replacement

import numpy as np
import pandas as pd

ID, YEAR = "ID объекта", "Год"

DIRECTORY, OBJ_TYPE = "Дирекция", "Тип объекта"

BASE = ["K", "lam", "Tr", "N", "H", "TE", "age", "analog", "K_norm", "lam_norm", "Tr_norm"]

BASE_NUMERIC = [f"{c}_lag1" for c in BASE]
SECTION_FEATURES = ["coverage_hours", "concentration_top_hours", "concentration_hhi_hours"]
SECTION_LAGS = [f"{name}_lag1" for name in SECTION_FEATURES]

def build_panel(rcs: pd.DataFrame, division: pd.DataFrame, reliability: list[dict],
                te: pd.DataFrame, equipment: pd.DataFrame):

    rows = []
    section_hours = {}
    for r in reliability:

        if r["rcsId"] == -1 or r["isPrefails"] is not True or r["period"] != 12:
            continue
        if r["areaId"] != -1:
            key = (r["rcsId"], r["year"])
            areas = section_hours.setdefault(key, {})
            if r["areaId"] in areas:
                raise ValueError(f"Повторяется участок {r['areaId']} для РЦС и года {key}")
            areas[r["areaId"]] = r["actual"].get("7", {}).get("totalIdleTime")
            continue

        a, n = r["actual"].get("7", {}), r["normative"].get("7", {})
        rows.append({
            "esmaId": r["rcsId"], YEAR: r["year"],
            "N": a.get("incidentsCount"), "lam": a.get("intensity"),
            "Tr": a.get("avgTimeToRepair"), "H": a.get("totalIdleTime"),
            "K": a.get("readyCoef"), "K_norm": n.get("readyCoef"),
            "lam_norm": n.get("intensity"), "Tr_norm": n.get("avgTimeToRepair"),
        })

    for row in rows:
        hours = pd.Series(section_hours.get((row["esmaId"], row[YEAR]), {}), dtype=float)
        reported = hours.sum() if len(hours) and hours.notna().all() else np.nan
        total = row["H"]
        row["coverage_hours"] = reported / total if total is not None and total > 0 else np.nan
        row["concentration_top_hours"] = hours.max() / reported if reported > 0 else np.nan
        row["concentration_hhi_hours"] = (hours ** 2).sum() / reported ** 2 if reported > 0 else np.nan
    df = pd.DataFrame(rows)

    df = df.merge(rcs[["esmaId", "cnsiId", "shortName", "divisionId"]],
                  on="esmaId", how="left", validate="many_to_one")
    if df["cnsiId"].isna().any():
        raise ValueError("В справочнике нет cnsiId для части объектов")

    df = df.merge(division[["_id", "alternativeName"]].rename(columns={"_id": "divisionId", "alternativeName": DIRECTORY}),
                  on="divisionId", how="left", validate="many_to_one")

    df = df.merge(te[["cnsiId", "year", "count_te"]].rename(columns={"year": YEAR, "count_te": "TE"}),
                  on=["cnsiId", YEAR], how="left", validate="many_to_one")

    df = df.merge(equipment[["cnsiId", "year", "avgServiceLife", "partAnalogEquipment"]]
                  .rename(columns={"year": YEAR, "avgServiceLife": "age", "partAnalogEquipment": "analog"}),
                  on=["cnsiId", YEAR], how="left", validate="many_to_one")

    df[OBJ_TYPE] = np.where(df["shortName"].str.startswith("НС", na=False), "НС", "РЦС")

    df = df.rename(columns={"cnsiId": ID})
    df = df[[ID, YEAR, DIRECTORY, OBJ_TYPE, *BASE, *SECTION_FEATURES]].sort_values([ID, YEAR]).reset_index(drop=True)

    if df.duplicated([ID, YEAR]).any():
        raise ValueError("Повторяются пары «объект + год»")

    df.loc[df["N"] == 0, "Tr"] = np.nan
    return rcs, division, df

def safe_ratio(a: pd.Series, b: pd.Series) -> pd.Series:
    return a.div(b.where(b > 0)).replace([np.inf, -np.inf], np.nan)

def make_features(panel: pd.DataFrame) -> pd.DataFrame:
    data = panel[[ID, YEAR, "K", "lam", "Tr", "K_norm", OBJ_TYPE]].copy()
    lag_cols = [*BASE, *SECTION_FEATURES, DIRECTORY, OBJ_TYPE, "source_year"]
    source = panel[[ID, YEAR, *BASE, *SECTION_FEATURES, DIRECTORY, OBJ_TYPE]].copy()
    source["source_year"] = source[YEAR]

    lag = source[[ID, YEAR, *lag_cols]].copy()
    lag[YEAR] += 1
    lag = lag.rename(columns={c: f"{c}_lag1" for c in lag_cols})
    data = data.merge(lag, on=[ID, YEAR], how="left", validate="one_to_one")

    data = data.loc[data["source_year_lag1"].notna()].copy().reset_index(drop=True)

    assert (data["source_year_lag1"] == data[YEAR] - 1).all()

    data["unavailability_norm_ratio"] = safe_ratio(1 - data["K_lag1"], 1 - data["K_norm_lag1"])
    return data

def feature_frame(frame: pd.DataFrame) -> pd.DataFrame:

    if frame.duplicated(["source_year_lag1", ID]).any():
        raise ValueError("Объект встретился дважды в одном исходном году")
    cols: dict[str, pd.Series] = {}

    def add(name: str, values: pd.Series):
        cols.setdefault(name, values.replace([np.inf, -np.inf], np.nan))

    for c in BASE_NUMERIC:
        add(c, frame[c])

    for group_col, suffix in ((f"{DIRECTORY}_lag1", "dir"), (f"{OBJ_TYPE}_lag1", "type")):
        by = [frame["source_year_lag1"], frame[group_col]]
        for c in ("K_lag1", "unavailability_norm_ratio"):
            add(f"mean_{suffix}_{c}", frame[c].groupby(by).transform("mean"))

    by_dir = [frame["source_year_lag1"], frame[f"{DIRECTORY}_lag1"]]
    for c in ("K_lag1", "age_lag1", "analog_lag1"):
        mean = frame[c].groupby(by_dir).transform("mean")
        add(f"mean_dir_{c}", mean)
        add(f"dev_dir_{c}", frame[c] - mean)

    for left, right in combinations_with_replacement(BASE_NUMERIC, 2):
        add(f"poly_{left}_{right}", frame[left] * frame[right])
    return pd.DataFrame(cols, index=frame.index).astype(float)
