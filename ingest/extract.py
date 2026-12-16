"""Извлечение данных из HTML и JSON без внешних зависимостей."""
from __future__ import annotations
import re, json
from html.parser import HTMLParser


class _Tables(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._table = []
        elif tag == "tr" and self._table is not None:
            self._row = []
        elif tag in ("td", "th"):
            self._cell = []

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._row is not None:
            self._row.append(re.sub(r"\s+", " ", " ".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._table is not None:
            if self._row:
                self._table.append(self._row)
            self._row = None
        elif tag == "table" and self._table is not None:
            self.tables.append(self._table)
            self._table = None


def html_tables(html: str) -> list[list[list[str]]]:
    p = _Tables()
    p.feed(html)
    return p.tables


def parse_number(s: str) -> float | None:
    if s is None:
        return None
    m = re.search(r"-?\d[\d\s.,]*", s)
    if not m:
        return None
    raw = m.group(0).replace(" ", "").replace(",", ".")
    try:
        return float(raw.rstrip("."))
    except ValueError:
        return None


def rows_to_dicts(rows: list[list[str]], header_contains: str | None = None) -> list[dict]:
    """Таблицу с заголовком превращает в список словарей."""
    if not rows:
        return []
    head = rows[0]
    if header_contains:
        for r in rows:
            if any(header_contains.lower() in c.lower() for c in r):
                head = r
                rows = rows[rows.index(r) + 1:]
                break
    out = []
    for r in rows:
        if len(r) == len(head):
            out.append(dict(zip(head, r)))
    return out
