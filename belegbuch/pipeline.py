"""From image files to ledger rows: extract, check, classify, store."""
from __future__ import annotations

import glob
import os
from dataclasses import dataclass

from . import classify, ledger
from .synthetic import CATALOGUE

PERIOD_YEAR = int(os.environ.get("BELEGBUCH_PERIOD_YEAR", "2026"))


def fixture_extraction(slug: str) -> dict:
    """Deterministic extraction from the synthetic catalogue.

    Used only when no Nebius key is configured, so the app can be run and tested
    offline. It is labelled as fixtures in the UI, never presented as a model read.
    """
    for r in CATALOGUE:
        if r.slug == slug:
            return {
                "merchant": r.merchant,
                "date": r.date,
                "currency": "CHF",
                "items": [{"label": l.label, "amount_cents": l.cents * l.qty} for l in r.lines],
                "subtotal_cents": r.subtotal,
                "vat_cents": r.vat,
                "total_cents": r.total,
                "payment_method": r.payment,
                "confidence": {"merchant": 1.0, "date": 1.0, "total_cents": 1.0,
                               "vat_cents": 1.0, "items": 1.0},
            }
    raise KeyError(slug)


@dataclass
class ProcessResult:
    added: int
    skipped: int
    used_model: bool
    message: str


def process_files(conn, client, paths: list[str]) -> ProcessResult:
    added = skipped = 0
    used_model = bool(getattr(client, "available", False))
    for path in sorted(paths):
        slug = os.path.splitext(os.path.basename(path))[0]
        digest = ledger.content_hash(path)
        if used_model:
            parsed = client.extract_receipt(path)
        else:
            try:
                parsed = fixture_extraction(slug)
            except KeyError:
                skipped += 1
                continue
        existing = [{"id": e.id, "merchant": e.merchant, "doc_date": e.doc_date,
                     "total_cents": e.total_cents} for e in ledger.rows(conn)]
        flags = (classify.arithmetic_flags(parsed, PERIOD_YEAR)
                 + classify.duplicate_flags(parsed, existing))
        if used_model:
            try:
                account, reason = classify.classify_with_model(client, parsed)
            except Exception as exc:  # model trouble must not lose the receipt
                account, reason = classify.keyword_account(parsed)
                reason += f" (model fallback: {type(exc).__name__})"
        else:
            account, reason = classify.keyword_account(parsed)
        row_id = ledger.add_entry(conn, doc_hash=digest, source=os.path.basename(path),
                                  parsed=parsed, account=account, reason=reason, flags=flags)
        if row_id is None:
            skipped += 1
        else:
            added += 1
        if used_model and getattr(client, "tokens_used", 0):
            ledger.add_spend(conn, client.tokens_used)
            client.tokens_used = 0
    mode = "Nemotron 3.5 Super VL via Nebius Token Factory" if used_model else "offline fixtures"
    return ProcessResult(added, skipped, used_model, f"{added} added, {skipped} skipped, source: {mode}")


def process_one(conn, client, paths: list[str]) -> tuple[bool, int]:
    """Process the first bundled receipt that is not in the ledger yet.

    One receipt per request keeps every HTTP call short, which matters on a free host and while a
    vision model is reading an image. Returns (added, remaining).
    """
    stored = {r[0] for r in conn.execute("SELECT doc_hash FROM entries")}
    pending = [p for p in sorted(paths) if ledger.content_hash(p) not in stored]
    if not pending:
        return False, 0
    result = process_files(conn, client, [pending[0]])
    return result.added > 0, len(pending) - 1


def bundled_paths() -> list[str]:
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return glob.glob(os.path.join(here, "data", "synthetic", "*.png"))
