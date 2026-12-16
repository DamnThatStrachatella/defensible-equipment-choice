"""Адаптеры источников: превращают HTML/JSON в нормализованные записи.

Каждый источник описывается в config.sources.json. Поддерживаются два вида:
- html_table: таблица на странице, столбцы сопоставляются по заголовкам;
- json: ответ API, поля берутся по пути в map.
Плюс встроенный разбор страниц-справочников (Wikipedia) для спецификаций.
"""
from __future__ import annotations
import json, re
from urllib.parse import urlsplit
from . import extract


def _title_from_url(url: str) -> str:
    slug = urlsplit(url).path.rsplit("/", 1)[-1]
    return slug.replace("_", " ")


def parse_wikipedia(payload: bytes, url: str) -> list[dict]:
    """Достаёт модель и мощность из страницы-справочника, если они есть."""
    html = payload.decode("utf-8", "replace")
    model = _title_from_url(url)
    power = None
    for table in extract.html_tables(html):
        for row in table:
            if len(row) >= 2 and re.search(r"(?i)power|мощн", row[0]):
                power = extract.parse_number(row[1])
                if power:
                    break
        if power:
            break
    rec = {"model": model, "source_url": url}
    if power:
        # эвристика: значения ниже 30 чаще кВт, выше — л.с.
        rec["power_hp"] = int(power * 1.36) if power < 30 else int(power)
    else:
        rec["note"] = "мощность на странице не найдена"
    return [rec]


def parse_html_table(payload: bytes, spec: dict) -> list[dict]:
    html = payload.decode("utf-8", "replace")
    tables = extract.html_tables(html)
    mapping = spec.get("map", {})
    want = set(mapping.values())
    for table in tables:
        rows = extract.rows_to_dicts(table, header_contains=spec.get("header_contains"))
        if not rows:
            continue
        keys = set(rows[0].keys())
        if want and want <= keys:
            out = []
            for r in rows:
                rec = {dst: r.get(src) for dst, src in mapping.items()}
                out.append(rec)
            return out
    return []


def parse_json(payload: bytes, spec: dict) -> list[dict]:
    data = json.loads(payload.decode("utf-8", "replace"))
    node = data
    for part in spec.get("json_path", []):
        node = node.get(part, []) if isinstance(node, dict) else []
    if isinstance(node, dict):
        node = [node]
    mapping = spec.get("map", {})
    return [{dst: item.get(src) for dst, src in mapping.items()}
            for item in node if isinstance(item, dict)]


def parse(payload: bytes, spec: dict) -> list[dict]:
    kind = spec.get("kind")
    url = spec.get("url", "")
    if kind == "wikipedia":
        return parse_wikipedia(payload, url)
    if kind == "html_table":
        return parse_html_table(payload, spec)
    if kind == "json":
        return parse_json(payload, spec)
    return []
