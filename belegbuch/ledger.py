"""SQLite storage for the receipt ledger, plus totals and exports."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_hash TEXT NOT NULL,
    source TEXT NOT NULL,
    merchant TEXT,
    doc_date TEXT,
    currency TEXT DEFAULT 'CHF',
    total_cents INTEGER,
    vat_cents INTEGER,
    items_json TEXT,
    account TEXT,
    reason TEXT,
    flags_json TEXT,
    confidence_json TEXT,
    status TEXT DEFAULT 'suggested',
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS entries_doc ON entries(doc_hash);
CREATE TABLE IF NOT EXISTS spend (
    day TEXT PRIMARY KEY,
    tokens INTEGER NOT NULL DEFAULT 0
);
"""


@dataclass
class Entry:
    id: int
    merchant: str
    doc_date: str
    total_cents: int
    account: str
    reason: str
    flags: list[str]
    status: str
    source: str
    confidence: dict

    @property
    def total(self) -> str:
        return f"{self.total_cents / 100:,.2f}"


def connect(path: str = "ledger.sqlite3") -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def content_hash(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def add_entry(conn: sqlite3.Connection, *, doc_hash: str, source: str, parsed: dict,
              account: str, reason: str, flags: list[str]) -> int | None:
    """Insert one parsed receipt. Returns the row id, or None if the same file is already stored."""
    try:
        cur = conn.execute(
            "INSERT INTO entries (doc_hash, source, merchant, doc_date, currency, total_cents,"
            " vat_cents, items_json, account, reason, flags_json, confidence_json)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                doc_hash, source, parsed.get("merchant"), parsed.get("date"),
                parsed.get("currency", "CHF"), parsed.get("total_cents"),
                parsed.get("vat_cents"), json.dumps(parsed.get("items", [])),
                account, reason, json.dumps(flags),
                json.dumps(parsed.get("confidence", {})),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    except sqlite3.IntegrityError:
        return None


def rows(conn: sqlite3.Connection) -> list[Entry]:
    out = []
    for r in conn.execute("SELECT * FROM entries ORDER BY doc_date, id"):
        out.append(Entry(
            id=r["id"], merchant=r["merchant"] or "", doc_date=r["doc_date"] or "",
            total_cents=r["total_cents"] or 0, account=r["account"] or "",
            reason=r["reason"] or "", flags=json.loads(r["flags_json"] or "[]"),
            status=r["status"], source=r["source"],
            confidence=json.loads(r["confidence_json"] or "{}"),
        ))
    return out


def correct(conn: sqlite3.Connection, entry_id: int, account: str | None = None,
            total_cents: int | None = None, doc_date: str | None = None) -> None:
    sets, args = [], []
    if account:
        sets.append("account = ?"); args.append(account)
    if total_cents is not None:
        sets.append("total_cents = ?"); args.append(total_cents)
    if doc_date:
        sets.append("doc_date = ?"); args.append(doc_date)
    if not sets:
        return
    sets.append("status = 'confirmed'")
    args.append(entry_id)
    conn.execute(f"UPDATE entries SET {', '.join(sets)} WHERE id = ?", args)
    conn.commit()


def totals_by_account(conn: sqlite3.Connection) -> list[tuple[str, int, int]]:
    return [(r["account"], r["n"], r["total"]) for r in conn.execute(
        "SELECT account, COUNT(*) AS n, SUM(total_cents) AS total FROM entries"
        " GROUP BY account ORDER BY total DESC")]


def export_csv(conn: sqlite3.Connection) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["date", "merchant", "account", "amount_chf", "status", "flags", "source"])
    for e in rows(conn):
        w.writerow([e.doc_date, e.merchant, e.account, f"{e.total_cents/100:.2f}",
                    e.status, "; ".join(e.flags), e.source])
    return buf.getvalue()


def spend_today(conn: sqlite3.Connection, day: str | None = None) -> int:
    day = day or date.today().isoformat()
    r = conn.execute("SELECT tokens FROM spend WHERE day = ?", (day,)).fetchone()
    return int(r["tokens"]) if r else 0


def add_spend(conn: sqlite3.Connection, tokens: int, day: str | None = None) -> None:
    day = day or date.today().isoformat()
    conn.execute(
        "INSERT INTO spend (day, tokens) VALUES (?, ?)"
        " ON CONFLICT(day) DO UPDATE SET tokens = tokens + excluded.tokens", (day, tokens))
    conn.commit()


def statement_pdf(conn: sqlite3.Connection, year: int) -> bytes:
    """Year-end statement: totals by account plus the receipt list, as a PDF."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as pdfcanvas

    buf = io.BytesIO()
    c = pdfcanvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 25 * mm

    def line(text: str, size: int = 10, gap: int = 6, bold: bool = False):
        nonlocal y
        if y < 30 * mm:
            c.showPage()
            y = height - 25 * mm
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.drawString(20 * mm, y, text)
        y -= gap * mm

    entries = [e for e in rows(conn) if (e.doc_date or "").startswith(str(year))]
    line(f"Belegbuch - statement {year}", 16, 9, True)
    line("Prepared from photographed receipts. A bookkeeping aid, not a tax filing.", 8, 8)
    line(f"{len(entries)} receipts, total CHF {sum(e.total_cents for e in entries)/100:,.2f}", 11, 10, True)

    totals: dict[str, int] = {}
    for e in entries:
        totals[e.account] = totals.get(e.account, 0) + e.total_cents
    line("Totals by account", 12, 7, True)
    for account, cents in sorted(totals.items(), key=lambda kv: -kv[1]):
        line(f"{account}: CHF {cents/100:,.2f}", 10, 5)

    y -= 4 * mm
    line("Receipts", 12, 7, True)
    for e in entries:
        flag = "  [" + "; ".join(e.flags) + "]" if e.flags else ""
        line(f"{e.doc_date}  {e.merchant[:26]:26}  {e.account[:26]:26} {e.total_cents/100:>9,.2f}{flag}", 7, 4)
    y -= 4 * mm
    line("Every receipt in this statement is synthetic sample data generated for the project demo.", 7, 4)
    c.showPage()
    c.save()
    return buf.getvalue()
