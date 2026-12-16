"""CLI сбора данных из интернета.

Запуск:  python collect.py
Пишет data/<domain>.json и data/provenance.jsonl рядом с каталогом данных.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from ingest.collector import collect

if __name__ == "__main__":
    collect()
