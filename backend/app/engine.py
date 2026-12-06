from __future__ import annotations

import os
import threading

for _name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.cluster import KMeans
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import RobustScaler
from threadpoolctl import threadpool_limits

from .data import BASE, DIRECTORY, ID, OBJ_TYPE, SECTION_FEATURES, SECTION_LAGS, YEAR, feature_frame, make_features
from .db import load_dataset

CORR_THRESHOLD = 0.95

FIRST_YEAR_USED = 2023

LAST_OBSERVED = 2025

TRAIN_TARGET_YEARS = (2024, 2025)

MAX_HORIZON = 5

HGB_PARAMS = dict(learning_rate=0.1, max_leaf_nodes=3, min_samples_leaf=5,
                  l2_regularization=1.0, max_depth=3, loss="absolute_error",
                  early_stopping=False, random_state=42)
PREVIOUS_YEAR_WEIGHT = 0.25

def _corr_filter(matrix: np.ndarray, threshold: float) -> list[int]:
    centered = matrix - matrix.mean(axis=0)
    length = np.linalg.norm(centered, axis=0)
    const = np.ptp(matrix, axis=0) == 0
    norm = centered / np.where(length > 0, length, 1)
    corr = norm.T @ norm
    kept: list[int] = []
    for j in range(matrix.shape[1]):
        if const[j]:
            continue
        if kept:
            peer = kept[int(np.argmax(np.abs(corr[j, kept])))]
            if abs(corr[j, peer]) >= threshold:
                continue
        kept.append(j)
    return kept

class _TargetModel:

    def __init__(self, target: str, factor: float, max_iter: int, *, predict_change: bool = False):
        self.target = target
        self.factor = factor
        self.max_iter = max_iter
        self.predict_change = predict_change

    def _previous_values(self, source: pd.DataFrame) -> np.ndarray:
        return source[f"{self.target}_lag1"].fillna(self.previous_median).to_numpy(float)

    def fit(self, features: pd.DataFrame, source: pd.DataFrame):

        ok = source[self.target].notna() & (source[self.target] >= 0)
        self.previous_median = source[f"{self.target}_lag1"].median()
        if pd.isna(self.previous_median):
            self.previous_median = source.loc[ok, self.target].median()
        x = features.loc[ok].to_numpy(float)
        n = x.shape[1]

        self.imputer = SimpleImputer(strategy="median", keep_empty_features=True, add_indicator=True)
        u = self.imputer.fit_transform(x)
        pos = {j: n + i for i, j in enumerate(self.imputer.indicator_.features_)}
        self.order = list(range(n)) + [pos[j] for j in range(n) if j in pos]

        self.scaler = RobustScaler().fit(u)
        us = self.scaler.transform(u)

        kept = _corr_filter(us[:, self.order], CORR_THRESHOLD)
        self.keep = [self.order[j] for j in kept]

        y = np.log1p(source.loc[ok, self.target].to_numpy(float) * self.factor)
        if self.predict_change:
            y -= np.log1p(self._previous_values(source.loc[ok]) * self.factor)
        self.model = HistGradientBoostingRegressor(max_iter=self.max_iter, **HGB_PARAMS)
        with threadpool_limits(limits=1):
            self.model.fit(us[:, self.keep], y)
        return self

    def predict(self, features: pd.DataFrame, source: pd.DataFrame) -> np.ndarray:
        z = self.scaler.transform(self.imputer.transform(features.to_numpy(float)))
        with threadpool_limits(limits=1):
            raw = self.model.predict(z[:, self.keep])
        previous = self._previous_values(source)
        if self.predict_change:
            raw += np.log1p(previous * self.factor)
        level = np.maximum(np.expm1(raw) / self.factor, 0.0)
        return (1 - PREVIOUS_YEAR_WEIGHT) * level + PREVIOUS_YEAR_WEIGHT * previous

class KgModel:

    def __init__(self):
        self.lam = _TargetModel("lam", 10000.0, 135, predict_change=True)
        self.tr = _TargetModel("Tr", 1.0, 115)
        self.cluster_imputer = SimpleImputer(strategy="median", keep_empty_features=True)
        self.cluster_scaler = RobustScaler()
        self.clusters = KMeans(n_clusters=4, init="k-means++", n_init=20, random_state=42)

    def _features(self, rows: pd.DataFrame, *, fit: bool = False) -> pd.DataFrame:
        profile = rows[["lam_lag1", "Tr_lag1", *SECTION_LAGS]]
        with threadpool_limits(limits=1):
            if fit:
                complete = self.cluster_imputer.fit_transform(profile)
                scaled = self.cluster_scaler.fit_transform(complete)
                self.clusters.fit(scaled)
            else:
                complete = self.cluster_imputer.transform(profile)
                scaled = self.cluster_scaler.transform(complete)
            labels = self.clusters.predict(scaled)
        groups = pd.DataFrame(np.eye(self.clusters.n_clusters)[labels], index=rows.index,
                              columns=[f"cluster_{i}" for i in range(self.clusters.n_clusters)])
        return pd.concat([feature_frame(rows), rows[SECTION_LAGS], groups], axis=1)

    def fit(self, train: pd.DataFrame):
        feats = self._features(train, fit=True)
        self.lam.fit(feats, train)
        self.tr.fit(feats, train)
        return self

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        feats = self._features(rows)
        lam, tr = self.lam.predict(feats, rows), self.tr.predict(feats, rows)
        return pd.DataFrame({"lam": lam, "Tr": tr, "K": 1.0 / (1.0 + lam * tr)}, index=rows.index)

def metrics_pp(y: np.ndarray, p: np.ndarray) -> dict:
    e = (np.asarray(p) - np.asarray(y)) * 100
    ss = (((y - y.mean()) * 100) ** 2).sum()
    return {"mae": float(np.abs(e).mean()), "mse": float((e * e).mean()), "rmse": float(np.sqrt((e * e).mean())),
            "r2": float(1 - (e * e).sum() / ss)}

class Forecaster:

    def __init__(self):

        self._lock = threading.Lock()

        self.rcs, self.division, self.panel_all = load_dataset()

        self.panel = self.panel_all[self.panel_all[YEAR] >= FIRST_YEAR_USED].copy()
        self.data = make_features(self.panel)

        train = self.data[self.data[YEAR].isin(TRAIN_TARGET_YEARS)].sort_values([YEAR, ID]).reset_index(drop=True)
        self.model = KgModel().fit(train)

        self._base = None
        self._base_cache = {}
        self._val_detail = None
        self._build_catalog()
        self._build_state0()

    def _build_catalog(self):
        last = self.panel_all[self.panel_all[YEAR] == LAST_OBSERVED].set_index(ID)
        info = self.rcs.drop_duplicates("cnsiId").set_index("cnsiId")
        dv = self.division.drop_duplicates("alternativeName").set_index("alternativeName")
        rows = []
        for oid, r in last.iterrows():
            short = str(info.loc[oid, "shortName"]) if oid in info.index else str(oid)
            name = str(info.loc[oid, "name"]) if oid in info.index else ""
            title = short if (not name or name == "nan" or name == short) else f"{short} {name}"
            dname = str(r[DIRECTORY])
            rows.append({
                "id": int(oid), "name": title, "directorate": dname,
                "directorate_name": str(dv.loc[dname, "name"]) if dname in dv.index else dname,
                "division_id": int(dv.loc[dname, "_id"]) if dname in dv.index else None,
                "K": None if pd.isna(r.K) else float(r.K),
                "K_norm": None if pd.isna(r.K_norm) else float(r.K_norm),
            })
        self.catalog = sorted(rows, key=lambda x: (x["directorate_name"], x["name"]))
        self.catalog_by_id = {c["id"]: c for c in self.catalog}

    def _build_state0(self):
        last = self.panel[self.panel[YEAR] == LAST_OBSERVED].sort_values(ID).reset_index(drop=True)

        self.state0 = last[[ID, DIRECTORY, OBJ_TYPE, *BASE, *SECTION_FEATURES]].copy()
        self.ids = self.state0[ID].astype(int).tolist()
        self.te0 = self.state0.TE.to_numpy(float)
        self.dirs = self.state0[DIRECTORY].astype(str).to_numpy()

        hist = self.panel[(self.panel.N > 0) & (self.panel.lam > 0)].copy()
        hist["expo"] = hist.N / hist.lam
        by_obj = hist.sort_values(YEAR).groupby(ID).expo.last()
        self.expo = self.state0[ID].map(by_obj).fillna(float(hist.expo.median())).to_numpy(float)

    def _rows_for_next_year(self, state: pd.DataFrame, year: int) -> pd.DataFrame:
        src = state.copy()
        src[YEAR] = year
        stub = state[[ID, DIRECTORY, OBJ_TYPE]].copy()
        stub[YEAR] = year + 1
        data = make_features(pd.concat([src, stub], ignore_index=True))
        rows = data[data[YEAR] == year + 1].sort_values(ID).reset_index(drop=True)
        assert rows[ID].tolist() == state.sort_values(ID)[ID].tolist()
        return rows

    def _project(self, horizon: int, te_plan: dict[int, list]) -> list[dict]:
        state = self.state0.sort_values(ID).reset_index(drop=True).copy()
        results = []
        for step in range(horizon):
            year = LAST_OBSERVED + step

            pred = self.model.predict(self._rows_for_next_year(state, year))
            lam, tr, k = (pred[c].to_numpy(float) for c in ("lam", "Tr", "K"))

            n = lam * self.expo
            h = n * tr

            te_next = state.TE.to_numpy(float).copy()
            for pos, oid in enumerate(state[ID].astype(int)):
                plan = te_plan.get(oid)
                if plan is not None and step < len(plan) and plan[step] is not None:
                    te_next[pos] = float(plan[step])
            results.append({"year": year + 1, "lam": lam, "Tr": tr, "K": k, "N": n, "H": h, "TE": te_next.copy()})
            state = state.copy()
            state["K"], state["lam"], state["Tr"], state["N"], state["H"] = k, lam, tr, n, h
            state["TE"] = te_next

            state["age"] = state["age"] + 1.0
        return results

    def scope_positions(self, scope: dict) -> list[int]:
        kind = scope.get("type", "network")
        if kind == "object":
            return [self.ids.index(int(scope["key"]))]
        if kind == "directorate":
            return [i for i, name in enumerate(self.dirs) if name == scope["key"]]
        return list(range(len(self.ids)))

    def baseline_plan(self, values: dict[int, list], horizon: int) -> dict[int, list]:
        plan = {}
        for pos, oid in enumerate(self.ids):
            series = values.get(oid)
            if series is None:
                continue
            prev, row = float(self.te0[pos]), []
            for step in range(horizon):
                v = series[step] if step < len(series) else None
                if v is not None:
                    prev = float(v)
                row.append(prev if np.isfinite(prev) else None)
            plan[oid] = row
        return plan

    def te_plan_from_scope(self, scope: dict, te_pct: list, base_plan: dict | None = None, horizon: int | None = None) -> dict[int, list]:
        plan = {}
        steps = horizon if horizon is not None else len(te_pct)
        for pos in self.scope_positions(scope):
            oid = self.ids[pos]
            base_row = (base_plan or {}).get(oid)
            row = []
            for step in range(steps):
                pct = te_pct[step] if step < len(te_pct) else None
                base = base_row[step] if base_row is not None and step < len(base_row) else float(self.te0[pos])
                if pct is None:
                    row.append(base_row[step] if base_row is not None and step < len(base_row) else None)
                else:
                    row.append(None if base is None or not np.isfinite(base) else float(base) * (1 + float(pct) / 100.0))
            plan[oid] = row
        return plan

    def forecast(self, horizon: int, te_plan: dict | None = None, base_plan: dict | None = None) -> dict:
        horizon = int(max(1, min(MAX_HORIZON, horizon)))
        with self._lock:
            if not base_plan:
                if self._base is None:
                    self._base = self._project(MAX_HORIZON, {})
                base = self._base[:horizon]
            else:
                key = (horizon, tuple(sorted((k, tuple(v)) for k, v in base_plan.items())))
                if key not in self._base_cache:
                    if len(self._base_cache) >= 16:
                        self._base_cache.pop(next(iter(self._base_cache)))
                    self._base_cache[key] = self._project(horizon, base_plan)
                base = self._base_cache[key]
            scen = self._project(horizon, {**(base_plan or {}), **te_plan}) if te_plan else base
        return {"horizon": horizon, "base": base, "scenario": scen}

    def summarize(self, res: list[dict], positions: list[int]) -> dict:
        pos = np.asarray(positions, int)
        expo = self.expo[pos].sum()
        out = {k: [] for k in ("K", "lam", "Tr", "N", "TE")}
        for r in res:
            n, h = float(r["N"][pos].sum()), float(r["H"][pos].sum())
            if len(pos) == 1:
                lam, tr, k = float(r["lam"][pos[0]]), float(r["Tr"][pos[0]]), float(r["K"][pos[0]])
            else:
                lam, tr, k = n / expo, (h / n if n > 0 else None), 1.0 / (1.0 + h / expo)
            te = r["TE"][pos]
            out["K"].append(k); out["lam"].append(lam); out["Tr"].append(tr); out["N"].append(n)
            out["TE"].append(float(np.nansum(te)) if np.isfinite(te).any() else None)
        return out

    def history_table(self) -> dict:
        p = self.panel_all[self.panel_all[ID].isin(self.ids)].copy()
        p["expo"] = p[ID].map(pd.Series(self.expo, index=self.ids))
        years = sorted(int(y) for y in p[YEAR].unique())

        def pack(part):
            kk, te = [], []
            for y in years:
                g = part[part[YEAR] == y]
                if g.empty:
                    kk.append(None); te.append(None); continue
                v = g.K.iloc[0] if len(g) == 1 else 1.0 / (1.0 + g.H.sum() / g.expo.sum())
                kk.append(None if pd.isna(v) else float(v))
                t = g.TE.sum(min_count=1)
                te.append(None if pd.isna(t) else float(t))
            return {"K": kk, "TE": te}

        out = {"years": years, "objects": {}, "groups": {"net": pack(p)}}
        for oid, g in p.groupby(ID):
            out["objects"][str(int(oid))] = pack(g)
        for name, g in p.groupby(DIRECTORY):
            out["groups"]["dir:" + str(name)] = pack(g)
        return out

    def validation_detail(self) -> dict:
        with self._lock:
            return self._validation_detail_locked()

    def _validation_detail_locked(self) -> dict:
        if self._val_detail is not None:
            return self._val_detail
        a = self.data[self.data[YEAR] == 2024].sort_values(ID).reset_index(drop=True)
        b = self.data[self.data[YEAR] == 2025].sort_values(ID).reset_index(drop=True)

        pred = KgModel().fit(a).predict(b)
        y = b.K.to_numpy(float)

        naive = b.K_lag1.to_numpy(float)
        metrics = {}
        for name, p in (("model", pred.K.to_numpy(float)), ("naive", naive)):
            m = metrics_pp(y, p)
            m["bias"] = float((p - y).mean() * 100)
            m["better_than_naive"] = int((np.abs(p - y) < np.abs(naive - y) - 1e-15).sum()) if name == "model" else None
            metrics[name] = m
        rows = []
        for i in range(len(b)):
            oid = int(b[ID].iloc[i])
            c = self.catalog_by_id.get(oid, {})
            rows.append({"id": oid, "name": c.get("name", str(oid)), "directorate": c.get("directorate_name", ""),
                         "K": float(y[i]), "K_model": float(pred.K.iloc[i]), "K_norm": float(b.K_norm.iloc[i])})

        low_fact = np.array([r["K"] < r["K_norm"] for r in rows])
        low_model = np.array([r["K_model"] < r["K_norm"] for r in rows])
        decisions = {"actual_below_norm": int(low_fact.sum()), "true_alarm": int((low_fact & low_model).sum()),
                     "missed": int((low_fact & ~low_model).sum()), "false_alarm": int((~low_fact & low_model).sum()),
                     "correct": int((low_fact == low_model).sum())}
        self._val_detail = {"n": len(rows), "rows": rows, "metrics": metrics, "decisions": decisions}
        return self._val_detail

_instance: Forecaster | None = None

def get_forecaster() -> Forecaster:
    global _instance
    if _instance is None:
        _instance = Forecaster()
    return _instance
