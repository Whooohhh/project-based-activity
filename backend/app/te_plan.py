from __future__ import annotations

import csv
import io
import json
import math
import re
from pathlib import Path

from .engine import LAST_OBSERVED, MAX_HORIZON

MAX_ROWS = 50_000
MAX_MESSAGES = 8

ID_COLS = ("cnsiid", "idобъекта", "идентификаторобъекта", "идентификатор", "кодобъекта")
NAME_COLS = ("shortname", "объект", "название", "наименование", "имя", "name")
YEAR_COLS = ("year", "год")
VALUE_COLS = ("countte", "te", "те", "колте", "количествоте", "количествотехединиц",
              "техединицы", "значение", "value")
YEAR_HEADER = re.compile(r"^(20\d{2})(г|г\.|год)?$")

def _norm(name) -> str:
    return re.sub(r"[\s_\-\.]+", "", str(name).lstrip("\ufeff").strip().lower())

def _decode(raw: bytes) -> str:

    for enc in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("Не удалось прочитать файл: поддерживаются кодировки UTF-8 и Windows-1251")

def _to_number(value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("ожидалось число")
    if isinstance(value, (int, float)):
        x = float(value)
    else:
        s = str(value).strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
        if s == "" or s.lower() in ("nan", "null", "none", "-", "—"):
            return None
        try:
            x = float(s)
        except ValueError:
            raise ValueError(f"«{str(value).strip()[:20]}» не является числом")
    if not math.isfinite(x):
        raise ValueError("ожидалось конечное число")
    return x

def _read_records(text: str, filename: str) -> list[dict]:
    stripped = text.lstrip()
    if filename.lower().endswith(".json") or stripped[:1] in "[{":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:

            try:
                data = [json.loads(line) for line in text.splitlines() if line.strip()]
            except json.JSONDecodeError as err:
                raise ValueError(f"Файл не является корректным JSON: {err.msg} (строка {err.lineno})")
        if isinstance(data, dict):
            for key in ("data", "rows", "items", "records"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise ValueError("JSON должен быть списком записей, например "
                             "[{\"cnsiId\": 7290, \"year\": 2026, \"count_te\": 172.3}]")
        return data
    lines = text.splitlines()
    header = next((ln for ln in lines if ln.strip()), "")
    delimiter = max(";,\t", key=header.count)
    if header.count(delimiter) == 0:
        raise ValueError("Не найден разделитель столбцов (ожидается «;», «,» или табуляция)")
    return list(csv.DictReader(io.StringIO(text), delimiter=delimiter))

def parse_te_plan(raw: bytes, filename: str, f) -> dict:
    name = Path(filename or "файл").name[:120]
    records = _read_records(_decode(raw), name)
    if not records:
        raise ValueError("Файл пуст")
    if len(records) > MAX_ROWS:
        raise ValueError(f"Слишком много строк (максимум {MAX_ROWS})")

    known = set(f.ids)
    short = {int(r.cnsiId): str(r.shortName).strip() for r in f.rcs.drop_duplicates("cnsiId").itertuples()
             if int(r.cnsiId) in known}
    by_name: dict[str, int | None] = {}
    for oid, nm in short.items():
        key = _norm(nm)
        by_name[key] = None if key in by_name else oid
    for c in f.catalog:
        by_name.setdefault(_norm(c["name"]), c["id"])

    columns: dict[str, str] = {}
    for rec in records[:50]:
        for key in rec:
            columns.setdefault(_norm(key), key)
    id_col = next((columns[c] for c in ID_COLS if c in columns), None)
    name_col = next((columns[c] for c in NAME_COLS if c in columns), None)
    year_col = next((columns[c] for c in YEAR_COLS if c in columns), None)
    value_col = next((columns[c] for c in VALUE_COLS if c in columns), None)
    wide = {int(m.group(1)): orig for norm, orig in columns.items() if (m := YEAR_HEADER.match(norm))}
    if id_col is None and name_col is None:
        raise ValueError("В файле нет столбца с объектом: нужен cnsiId или shortName (название объекта)")
    if not (year_col and value_col) and not wide:
        raise ValueError("Не найдены значения ТЕ: нужны столбцы year и count_te "
                         "либо столбцы с годами (2026, 2027, 2028)")

    errors: list[str] = []
    warnings: list[str] = []
    data: dict[int, dict[int, float]] = {}
    unmatched: dict[str, int] = {}
    ignored_years: set[int] = set()
    n_values = 0

    def add(oid, label, year, value, line):
        nonlocal n_values
        if year <= LAST_OBSERVED or year > LAST_OBSERVED + MAX_HORIZON:
            ignored_years.add(year)
            return
        if value < 0:
            errors.append(f"строка {line}: отрицательное значение ТЕ ({label}, {year})")
            return
        if oid is None:
            unmatched[label] = unmatched.get(label, 0) + 1
            return
        if year in data.setdefault(oid, {}):
            errors.append(f"строка {line}: повтор для объекта {label} и года {year}")
            return
        data[oid][year] = value
        n_values += 1

    for i, rec in enumerate(records):
        line = i + 2
        rec = {k: v for k, v in rec.items() if k is not None}

        oid, label = None, ""
        raw_id = rec.get(id_col) if id_col else None
        raw_name = rec.get(name_col) if name_col else None
        if raw_id not in (None, ""):
            label = str(raw_id).strip()
            try:
                cand = int(_to_number(raw_id))
                oid = cand if cand in short else None
            except (TypeError, ValueError):
                oid = None
        if oid is None and raw_name not in (None, ""):
            label = label or str(raw_name).strip()
            oid = by_name.get(_norm(raw_name))
        if not label:
            continue

        pairs = []
        try:
            if year_col and value_col:
                v = _to_number(rec.get(value_col))
                y = _to_number(rec.get(year_col))
                if v is not None and y is not None:
                    pairs.append((int(y), v))
            for y, col in wide.items():
                v = _to_number(rec.get(col))
                if v is not None:
                    pairs.append((y, v))
        except ValueError as err:
            errors.append(f"строка {line}: {err} ({label})")
            continue
        for y, v in pairs:
            add(oid, label, y, v, line)

    if errors:
        more = f" (и ещё {len(errors) - MAX_MESSAGES})" if len(errors) > MAX_MESSAGES else ""
        raise ValueError("Ошибки в файле: " + "; ".join(errors[:MAX_MESSAGES]) + more)
    if not data:
        hint = f" Годы не позже {LAST_OBSERVED} игнорируются." if ignored_years else ""
        if unmatched:
            raise ValueError("Ни один объект из файла не найден в справочнике. Проверьте cnsiId или названия." + hint)
        raise ValueError(f"В файле нет значений ТЕ на годы {LAST_OBSERVED + 1}–{LAST_OBSERVED + MAX_HORIZON}." + hint)

    last_year = max(y for d in data.values() for y in d)
    years = list(range(LAST_OBSERVED + 1, last_year + 1))
    values: dict[str, list] = {}
    for oid, by_year in data.items():
        prev, row = None, []
        for y in years:
            prev = by_year.get(y, prev)
            row.append(None if prev is None else round(prev, 4))
        values[str(oid)] = row

    te0 = dict(zip(f.ids, f.te0))
    totals_base = float(sum(v for v in te0.values() if math.isfinite(v)))
    totals = []
    for k, y in enumerate(years):
        s = 0.0
        for oid in f.ids:
            row = values.get(str(oid))
            v = row[k] if row else None
            v = te0[oid] if v is None else v
            s += v if math.isfinite(v) else 0.0
        totals.append(round(s, 2))

    missing = [oid for oid in f.ids if str(oid) not in values]
    if missing:
        warnings.append(f"Для {len(missing)} из {len(f.ids)} объектов в файле нет данных: "
                        f"для них сохранено значение ТЕ {LAST_OBSERVED} г.")
    if unmatched:
        sample = ", ".join(list(unmatched)[:5]) + ("…" if len(unmatched) > 5 else "")
        warnings.append(f"Не найдено в справочнике и пропущено объектов: {len(unmatched)} ({sample})")
    if ignored_years:
        warnings.append("Пропущены годы вне диапазона "
                        f"{LAST_OBSERVED + 1}–{LAST_OBSERVED + MAX_HORIZON}: {', '.join(map(str, sorted(ignored_years)))}")
    jumps = []
    for oid_s, row in values.items():
        base = te0.get(int(oid_s))
        if base and math.isfinite(base) and base > 0:
            for y, v in zip(years, row):
                if v is not None and (v > 2 * base or v < 0.5 * base):
                    jumps.append(f"{short[int(oid_s)]} {y}")
                    break
    if jumps:
        warnings.append(f"У {len(jumps)} объектов значение отличается от {LAST_OBSERVED} г. более чем вдвое "
                        f"(проверьте единицы измерения): {', '.join(jumps[:4])}{'…' if len(jumps) > 4 else ''}")
    if last_year < LAST_OBSERVED + MAX_HORIZON:
        warnings.append(f"В файле данные до {last_year} г.; для более поздних лет прогноза "
                        f"используется значение {last_year} г.")

    return {"file_name": name, "years": years, "values": values, "objects": len(values),
            "objects_total": len(f.ids), "values_count": n_values,
            "total_last_observed": round(totals_base, 2), "totals": totals, "warnings": warnings}

def template_csv(f, years=None) -> str:
    years = years or list(range(LAST_OBSERVED + 1, LAST_OBSERVED + 4))
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(["cnsiId", "shortName", "Дирекция", f"ТЕ {LAST_OBSERVED} (факт, справочно)", *years])
    te0 = dict(zip(f.ids, f.te0))
    short = {int(r.cnsiId): str(r.shortName) for r in f.rcs.drop_duplicates("cnsiId").itertuples()}
    for c in f.catalog:
        v = te0.get(c["id"])
        cell = "" if v is None or not math.isfinite(v) else f"{v:.2f}".replace(".", ",")
        w.writerow([c["id"], short.get(c["id"], c["name"]), c["directorate_name"], cell, *([cell] * len(years))])
    return out.getvalue()
