"""Minimal stdlib web app: process the bundled synthetic receipts, review, export, ask."""
from __future__ import annotations

import html
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import ask as ask_mod
from .classify import ACCOUNTS
from . import ledger, pipeline
from .vision import TokenFactory

DB = os.environ.get("BELEGBUCH_DB", "ledger.sqlite3")
CLIENT = TokenFactory()

PAGE = """<!doctype html><meta charset="utf-8">{head}<title>Belegbuch</title>
<style>
body{{font:15px/1.45 system-ui,sans-serif;margin:0;color:#1b1b1b;background:#f6f5f2}}
header{{padding:18px 24px;background:#111;color:#fff}}
header h1{{margin:0;font-size:19px}} header p{{margin:4px 0 0;color:#bbb;font-size:13px}}
main{{padding:20px 24px;max-width:1100px}}
table{{border-collapse:collapse;width:100%;background:#fff;font-size:13px}}
th,td{{text-align:left;padding:7px 9px;border-bottom:1px solid #e6e4df;vertical-align:top}}
th{{background:#eceae5;font-size:12px;text-transform:uppercase;letter-spacing:.04em}}
.flag{{color:#a3231b}} .ok{{color:#2b6b3a}} .muted{{color:#777}}
form{{margin:12px 0}} input[type=text]{{padding:7px;width:340px;border:1px solid #ccc;border-radius:4px}}
button{{padding:8px 14px;border:0;border-radius:4px;background:#111;color:#fff;cursor:pointer}}
.total{{font-variant-numeric:tabular-nums}}
form.inline{{margin:0}} select{{padding:4px 6px;border:1px solid #ccc;border-radius:4px;max-width:260px}}
.banner{{background:#fff3cd;border:1px solid #e5cf8a;padding:10px 12px;border-radius:4px;margin:10px 0}}
</style>
<header><h1>Belegbuch</h1><p>Receipts to books for Swiss clubs and sole traders &middot; {mode}</p></header>
<main>{body}</main>"""


def _mode_note() -> str:
    if CLIENT.available:
        return f"Nebius Token Factory live ({CLIENT.vision_model() if CLIENT._vision_model else 'vision model resolved on first call'})"
    return "offline fixtures, no Nebius key set"


def render_home(conn, message: str = "", answer: str = "", remaining: int = 0) -> str:
    entries = ledger.rows(conn)
    banner = ""
    if not CLIENT.available:
        banner = ('<div class="banner">Running on offline fixtures: no NEBIUS_API_KEY is set, so the '
                  'extraction comes from the synthetic catalogue, not from a model call.</div>')
    if message:
        banner += f'<div class="banner">{html.escape(message)}</div>'
    def picker(e) -> str:
        options = "".join(
            f"<option value='{html.escape(a)}'"
            f"{' selected' if a == e.account else ''}>{html.escape(a)}</option>"
            for a in ACCOUNTS)
        return (f"<form method='post' action='/correct' class='inline'>"
                f"<input type='hidden' name='entry_id' value='{e.id}'>"
                f"<select name='account' onchange='this.form.submit()'>{options}</select></form>")

    def confidence(e) -> str:
        vals = [v for v in (e.confidence or {}).values() if isinstance(v, (int, float))]
        if not vals:
            return "n/a"
        low = min(vals)
        text = f"{low*100:.0f}%"
        return f"<span class='{'flag' if low < 0.8 else 'ok'}'>{text}</span>"

    rows_html = "".join(
        f"<tr><td>{e.id}</td><td>{html.escape(e.merchant)}</td><td>{e.doc_date}</td>"
        f"<td class='total'>{e.total}</td><td>{picker(e)}"
        f"<div class='muted'>{html.escape(e.reason)}</div></td>"
        f"<td>{confidence(e)}</td>"
        f"<td class='{'flag' if e.flags else 'ok'}'>{html.escape('; '.join(e.flags)) or 'clean'}</td>"
        f"<td>{e.status}</td></tr>" for e in entries)
    totals = "".join(f"<tr><td>{html.escape(a)}</td><td>{n}</td>"
                     f"<td class='total'>{t/100:,.2f}</td></tr>"
                     for a, n, t in ledger.totals_by_account(conn))
    grand = sum(e.total_cents for e in entries) / 100
    ans = f"<div class='banner'>{html.escape(answer)}</div>" if answer else ""
    refresh = ('<script>setTimeout(function(){var f=document.getElementById("process-form");'
               'if(f)f.submit();},700);</script>' if remaining else "")
    total = len(ledger.rows(conn))
    button_label = ("Read the next receipt" if 0 < total < 12 else "Process the bundled synthetic receipts")
    return PAGE.format(head=refresh, button_label=button_label, mode=_mode_note(), body=f"""
{banner}
<form method="post" action="/process" id="process-form"><button>{button_label}</button></form>
{ans}
<table><tr><th>#</th><th>Merchant</th><th>Date</th><th>CHF</th><th>Account and reason</th><th>Confidence</th><th>Checks</th><th>Status</th></tr>
{rows_html or '<tr><td colspan=8 class=muted>No receipts yet.</td></tr>'}</table>
<h3>Totals by account</h3>
<table><tr><th>Account</th><th>Receipts</th><th>CHF</th></tr>{totals}
<tr><th>Total</th><th>{len(entries)}</th><th class="total">{grand:,.2f}</th></tr></table>
<form method="get" action="/export.csv"><button>Export CSV</button></form>
<form method="get" action="/statement.pdf"><button>Statement PDF</button></form>
<form method="post" action="/ask">
  <input type="text" name="q" placeholder="how much did we spend on drinks?">
  <button>Ask the ledger</button>
</form>""")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body, ctype: str = "text/html; charset=utf-8",
              extra: dict | None = None):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        conn = ledger.connect(DB)
        if self.path.startswith("/healthz"):
            return self._send(200, "ok", "text/plain")
        if self.path.startswith("/statement.pdf"):
            year = int(os.environ.get("BELEGBUCH_PERIOD_YEAR", "2026"))
            try:
                data = ledger.statement_pdf(conn, year)
            except Exception as exc:  # reportlab missing: say so instead of a blank download
                return self._send(503, f"PDF export unavailable: {type(exc).__name__}", "text/plain")
            return self._send(200, data, "application/pdf",
                              {"Content-Disposition": f"attachment; filename=belegbuch-{year}.pdf"})
        if self.path.startswith("/export.csv"):
            return self._send(200, ledger.export_csv(conn), "text/csv",
                              {"Content-Disposition": "attachment; filename=belegbuch.csv"})
        return self._send(200, render_home(conn))

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        form = urllib.parse.parse_qs(self.rfile.read(length).decode())
        conn = ledger.connect(DB)
        if self.path.startswith("/process"):
            added, remaining = pipeline.process_one(conn, CLIENT, pipeline.bundled_paths())
            if remaining:
                note = f"{'read' if added else 'skipped'} one receipt, {remaining} left"
            elif added:
                note = "read the last receipt"
            else:
                note = "all bundled receipts are in the ledger"
            return self._send(200, render_home(conn, note, remaining=remaining))
        if self.path.startswith("/correct"):
            entry_id = int(form.get("entry_id", ["0"])[0] or 0)
            account = form.get("account", [""])[0].strip()
            ledger.correct(conn, entry_id, account=account or None)
            return self._send(200, render_home(conn, f"Entry #{entry_id} corrected."))
        if self.path.startswith("/ask"):
            q = form.get("q", [""])[0].strip()
            answer = ask_mod.ask(CLIENT, q, ledger.rows(conn)) if q else ""
            return self._send(200, render_home(conn, "", answer))
        return self._send(404, "not found", "text/plain")


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Belegbuch on http://0.0.0.0:{port} ({_mode_note()})")
    server.serve_forever()


if __name__ == "__main__":
    main()
