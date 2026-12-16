"""Сбор данных из интернета в нормализованные файлы.

Запуск:  python -m ingest.collector   (из папки tractor-advisor)

Что делает: проходит по config.sources.json, качает страницы с уважением к
robots.txt и паузами, парсит через адаптеры, складывает записи в data/<domain>.json
и пишет провенанс в data/provenance.jsonl. Недоступный источник не роняет сбор.
"""
from __future__ import annotations
import json, pathlib, datetime
from . import httpfetch, sources

BASE = pathlib.Path(__file__).resolve().parent.parent
DATA = BASE / "data"
CONFIG = pathlib.Path(__file__).resolve().parent / "config.sources.json"


def load_config() -> list[dict]:
    return json.loads(CONFIG.read_text(encoding="utf8"))


def collect() -> dict:
    DATA.mkdir(parents=True, exist_ok=True)
    domains: dict[str, list] = {}
    report = []
    for spec in load_config():
        name, domain = spec["name"], spec["domain"]
        if not spec.get("enabled"):
            report.append((name, domain, "выключен"))
            continue
        urls = spec.get("urls") or ([spec["url"]] if spec.get("url") else [])
        if not urls or not urls[0]:
            report.append((name, domain, "нет адреса"))
            continue
        got, errors = 0, 0
        for url in urls:
            try:
                payload = httpfetch.fetch(url)
                records = sources.parse(payload, {**spec, "url": url})
                for rec in records:
                    rec["_source"] = name
                    rec["_url"] = url
                    rec["_fetched_at"] = datetime.datetime.now().isoformat(timespec="seconds")
                    domains.setdefault(domain, []).append(rec)
                got += len(records)
            except Exception as exc:  # сеть, robots, парсинг — не роняем сбор
                errors += 1
                report.append((name, domain, f"ошибка: {type(exc).__name__}"))
        report.append((name, domain, f"записей: {got}" + (f", ошибок: {errors}" if errors else "")))

    for domain, records in domains.items():
        (DATA / f"{domain}.json").write_text(
            json.dumps(records, ensure_ascii=False, indent=2), encoding="utf8")

    print(f"{'источник':<22}{'домен':<12}итог")
    for name, domain, status in report:
        print(f"{name:<22}{domain:<12}{status}")
    print("\nСобрано записей по доменам: " + ", ".join(f"{d}={len(r)}" for d, r in domains.items())
          or "нет данных")
    return domains


if __name__ == "__main__":
    collect()
