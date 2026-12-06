from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from flask import Flask, Response, jsonify, request, send_from_directory

from .db import load_dashboard
from .engine import LAST_OBSERVED, MAX_HORIZON, get_forecaster
from .te_plan import parse_te_plan, template_csv

ROOT = Path(__file__).resolve().parent.parent

FRONTEND = ROOT.parent / "frontend" / "dist"

def clean(x):
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, np.ndarray):
        return clean(x.tolist())
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    return x

def num(value, default=None, lo=None, hi=None):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(v):
        return default
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v

def parse_scope(body: dict, f):
    scope = body.get("scope") or {"type": "network"}
    if not isinstance(scope, dict):
        raise ValueError("scope: ожидается объект {type, key}")
    kind = scope.get("type", "network")
    if kind not in ("network", "directorate", "object"):
        raise ValueError("scope.type: network | directorate | object")
    if kind == "object":
        try:
            scope = {**scope, "key": int(scope.get("key", -1))}
        except (TypeError, ValueError):
            raise ValueError("Неизвестный объект")
        if scope["key"] not in f.catalog_by_id:
            raise ValueError("Неизвестный объект")
    if kind == "directorate" and scope.get("key") not in set(f.dirs):
        raise ValueError("Неизвестная дирекция")
    return {"type": kind, "key": scope.get("key")}

def parse_te_base(body: dict, f):
    tb = body.get("te_base")
    if tb in (None, {}):
        return {}
    values = tb.get("values") if isinstance(tb, dict) else None
    if not isinstance(values, dict) or len(values) > len(f.ids):
        raise ValueError("te_base: ожидается {values: {id: [ТЕ по годам]}}")
    out = {}
    for key, series in values.items():
        try:
            oid = int(key)
        except (TypeError, ValueError):
            raise ValueError("te_base: неизвестный объект")
        if oid not in f.catalog_by_id or not isinstance(series, list) or len(series) > MAX_HORIZON:
            raise ValueError("te_base: неизвестный объект или слишком длинный ряд")
        out[oid] = [None if v is None else num(v, None, 0.0, 1e7) for v in series]
    return out

def create_app() -> Flask:
    app = Flask(__name__, static_folder=None)
    app.json.ensure_ascii = False

    app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024

    f = get_forecaster()

    dashboard_json = json.dumps(load_dashboard(), ensure_ascii=False, separators=(",", ":"))

    @app.after_request
    def no_cache(resp):

        resp.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                   "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/assets/"):
            resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            resp.headers["Cache-Control"] = "no-cache, must-revalidate"
        return resp

    @app.errorhandler(413)
    def too_large(err):
        return jsonify({"error": "Файл слишком большой (максимум 2 МБ)"}), 413

    @app.errorhandler(ValueError)
    def bad_request(err):
        return jsonify({"error": str(err)}), 400

    @app.get("/api/meta")
    def meta():

        groups = [{"key": "net", "name": "Вся сеть ЦСС", "type": "network", "objects": len(f.ids)}]
        seen = {}
        for c in f.catalog:
            seen.setdefault(c["directorate"], {"key": "dir:" + c["directorate"], "scope_key": c["directorate"],
                                               "name": c["directorate_name"], "division_id": c["division_id"],
                                               "type": "directorate", "objects": 0})["objects"] += 1
        groups += sorted(seen.values(), key=lambda g: g["name"])
        return jsonify(clean({"last_observed_year": LAST_OBSERVED, "objects": f.catalog, "groups": groups}))

    @app.get("/api/history")
    def history():
        return jsonify(clean(f.history_table()))

    @app.get("/api/validation/detail")
    def validation_detail():
        return jsonify(clean(f.validation_detail()))

    @app.post("/api/forecast")
    def forecast():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            body = {}

        horizon = int(num(body.get("horizon"), 3, 1, MAX_HORIZON))
        scope = parse_scope(body, f)

        base_plan = f.baseline_plan(parse_te_base(body, f), horizon)

        pct_raw = body.get("te_pct")
        pct_raw = pct_raw if isinstance(pct_raw, list) else []
        te_pct = [None if v is None else num(v, None, -90.0, 500.0) for v in pct_raw][:horizon]

        plan = f.te_plan_from_scope(scope, te_pct, base_plan, horizon) if any(v is not None for v in te_pct) else {}

        res = f.forecast(horizon, plan, base_plan)
        years = [r["year"] for r in res["base"]]

        def pack(positions):
            return {"base": f.summarize(res["base"], positions), "scenario": f.summarize(res["scenario"], positions)}

        objects = {str(oid): pack([i]) for i, oid in enumerate(f.ids)}

        groups = {"net": pack(list(range(len(f.ids))))}
        for name in sorted(set(f.dirs)):
            groups["dir:" + name] = pack([i for i, n in enumerate(f.dirs) if n == name])
        return jsonify(clean({"years": years, "objects": objects, "groups": groups}))

    @app.post("/api/te-plan/parse")
    def te_plan_parse():
        file = request.files.get("file")
        if file is None:
            raise ValueError("Файл не передан")
        return jsonify(clean(parse_te_plan(file.read(), file.filename or "", f)))

    @app.get("/api/te-plan/template")
    def te_plan_template():
        body = "\ufeff" + template_csv(f)
        return Response(body, mimetype="text/csv", headers={
            "Content-Disposition": "attachment; filename=te_plan_template.csv"})

    @app.get("/data/db.json")
    def db_json():
        return Response(dashboard_json, mimetype="application/json")

    @app.get("/")
    def index():
        if not (FRONTEND / "index.html").is_file():
            return ("Фронтенд не собран. Выполните: cd frontend && npm install && npm run build "
                    "(для разработки: npm run dev)."), 503
        return send_from_directory(FRONTEND, "index.html", max_age=0)

    @app.get("/<path:path>")
    def static_files(path):
        if path.startswith("api/"):
            return jsonify({"error": "not found"}), 404
        return send_from_directory(FRONTEND, path, max_age=None)

    return app
