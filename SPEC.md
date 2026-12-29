# Belegbuch — entry spec for the Nebius AI Builder Hackathon

Deadline: 11 March 2027, 12:00 PT (13:00 CET). Judging criteria are equally weighted:
technological implementation, presentation and documentation, potential impact, quality of the idea.

## The problem, stated concretely

A Swiss club (Verein) treasurer or a one-person business ends the year with a shoebox of receipts:
paper slips, PDF invoices, photos from a phone. To produce the annual statement they retype each
one into a spreadsheet: date, payee, amount, what it was for, which account it belongs to. It is
hours of dull work, it is error-prone, and the mistakes surface months later at the members'
meeting or in front of the tax office. Accounting software that does this (Bexio, Abacus, Bananas)
is built for SMEs with an accountant and costs a monthly fee; the Verein treasurer uses Excel.

## What Belegbuch does

1. Drop in receipt photos, phone snapshots and PDF invoices. No typing.
2. A vision pass (Nemotron 3.5 Super VL on Nebius Token Factory) reads each document: merchant,
   date, currency, line items, VAT lines, total, payment method, and a confidence per field.
3. A reasoning pass assigns each receipt to a Swiss chart-of-accounts position (Kontenrahmen KMU /
   typical Verein categories), writes a one-line justification, and flags what a careful treasurer
   would want flagged: totals that do not add up, duplicate receipts, missing VAT lines, receipts
   outside the period, cash payments over a threshold.
4. The treasurer reviews a single table: every row shows the parsed values, the suggested account
   with its reason, and the flags. Corrections take one click and are remembered for that merchant.
5. Export: a CSV for the existing spreadsheet, and a year-end statement (Einnahmen/Ausgaben) as a
   printable PDF with the totals by account.

Then a question box over the finished ledger ("how much did we spend on catering in 2026?") answered
from the stored entries, not from the model's imagination.

## Why the AI is load-bearing, not decoration

- The receipts are images of arbitrary layout. Rule-based OCR needs a template per merchant; the
  vision model does not.
- The classification step is judgement over messy real-world text ("Migros 214.50, of which 8.10
  MWST" is groceries for the fête, but the same merchant sells office supplies).
- The flags require cross-referencing documents against each other, which is reasoning over the
  whole set, not one document.

## Nebius usage (what judges check)

- Runtime calls, direct, to Nebius Token Factory's OpenAI-compatible endpoint
  `https://api.tokenfactory.nebius.com/v1/` with `nvidia/...Nemotron 3.5 Super VL` for the vision
  pass and a text model for classification and the ledger Q&A. No third-party router.
- That makes the project eligible for the Best Use of NVIDIA bonus prize as well as the overall
  prizes, because Nemotron 3.5 Super VL is used meaningfully at runtime.
- Model IDs are resolved from `GET /v1/models` at startup, so a rename cannot break the demo.

## Architecture

- Python 3.11, FastAPI + SQLite (single file DB), server-rendered HTML with a small amount of
  vanilla JS. No build step, no node, nothing to install for a judge.
- `app/vision.py` — receipt to structured JSON (JSON-schema constrained response).
- `app/classify.py` — structured receipt to account + reason + flags, batched.
- `app/ledger.py` — storage, dedupe by content hash, totals, CSV and PDF export.
- `app/ask.py` — natural-language questions answered over the stored rows.
- `app/mock.py` — a deterministic offline mode so the test suite and the demo run without credits.
- Tests: pytest, with fixtures of real receipts and asserted extraction.

## Demo (under 3 minutes)

Cold open on a folder of 14 synthetic receipts, drop them in, 40 seconds of real processing with the
model names and token counts on screen, the table appearing with accounts and three flags (a
duplicate, a total that does not add up, a receipt dated outside the year), one correction, the
statement, and one question answered from the ledger. Voice-over explains where Nebius is called and
why the vision model matters.

## Honest risks

- Judging is subjective and there are 3000+ entrants; the odds of a cash prize are low. The build is
  cheap (credits cover it) and the artifact is reusable whatever the result.
- Every receipt in the demo, the tests and the video is synthetic, generated for this project and
  labelled synthetic in the README and on screen. No personal records of the user, and no third
  party's real documents, are used anywhere.
- No Swiss legal advice: the statement is a bookkeeping aid, not a tax filing.

## Public demo safety (decided 29 Dec)

The public demo is a fixed set of bundled synthetic receipts. It does not accept uploads from
strangers and cannot be pointed at arbitrary documents. Cost control is explicit: a hard daily
token ceiling checked before every model call, a per-session cap, and the ceiling written in the
README. Anything a visitor types reaches only the ledger question box, which answers from the stored
rows and is capped the same way. Running it on real receipts is a local-install path, documented in
the README.

## Status

- 29 Dec: registered on Devpost, joined the hackathon, Builder Program applied (credits within two
  business days). Spec written. Next: scaffold the app with the offline mock, then switch on the
  live Token Factory call when the credits land.
