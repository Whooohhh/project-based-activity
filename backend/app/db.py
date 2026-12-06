from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import psycopg

from .data import build_panel

CATEGORY = 7

def _load_env_file() -> None:
    path = Path(__file__).resolve().parent.parent / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))

def connect() -> psycopg.Connection:
    _load_env_file()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Не задана переменная DATABASE_URL (адрес базы PostgreSQL). "
                           "Локально укажите её в backend/.env, на Render она подставляется из render.yaml.")
    return psycopg.connect(url)

def _frame(cur, sql: str) -> pd.DataFrame:
    cur.execute(sql)
    return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])

def load_dataset():
    with connect() as conn, conn.cursor() as cur:
        rcs = _frame(cur, 'SELECT esma_id AS "esmaId", cnsi_id AS "cnsiId", short_name AS "shortName", '
                          'name, division_id AS "divisionId" FROM rcs ORDER BY cnsi_id')
        division = _frame(cur, 'SELECT division_id AS "_id", short_name AS "shortName", name, '
                               'alt_name AS "alternativeName" FROM division ORDER BY division_id')

        cur.execute(
            "SELECT r.rcs_id, r.area_id, r.is_prefails, r.year, r.period, "
            "v.total_idle_time, v.intensity, v.avg_time_to_repair, v.ready_coef, v.incidents_count, "
            "v.norm_intensity, v.norm_avg_time_to_repair, v.norm_ready_coef "
            "FROM reliability r LEFT JOIN reliability_value v ON v.reliability_id = r.id AND v.category = %s "
            "WHERE r.rcs_id <> -1 AND r.is_prefails AND r.period = 12 ORDER BY r.id", (CATEGORY,))

        reliability = [{
            "rcsId": rcs_id, "areaId": area_id, "isPrefails": is_prefails, "year": year, "period": period,
            "actual": {str(CATEGORY): {"totalIdleTime": idle, "intensity": lam, "avgTimeToRepair": tr,
                                       "readyCoef": k, "incidentsCount": n}},
            "normative": {str(CATEGORY): {"intensity": lam_n, "avgTimeToRepair": tr_n, "readyCoef": k_n}},
        } for (rcs_id, area_id, is_prefails, year, period, idle, lam, tr, k, n, lam_n, tr_n, k_n) in cur.fetchall()]
        te = _frame(cur, 'SELECT cnsi_id AS "cnsiId", year, count_te FROM te_count')
        equipment = _frame(cur, 'SELECT cnsi_id AS "cnsiId", year, avg_service_life AS "avgServiceLife", '
                                'part_analog AS "partAnalogEquipment" FROM equipment')
    if rcs.empty or not reliability:
        raise RuntimeError("База пуста. Загрузите данные: python load_data.py <DATABASE_URL> "
                           "(проект с базой данных).")
    return build_panel(rcs, division, reliability, te, equipment)

def load_dashboard() -> dict:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT key, data FROM dashboard_json")
        data = {key: value for key, value in cur.fetchall()}
    if not data:
        raise RuntimeError("В таблице dashboard_json нет данных. Загрузите данные: python load_data.py <DATABASE_URL>.")
    return data
