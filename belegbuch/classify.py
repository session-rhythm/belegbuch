"""Account assignment, justifications and the checks a treasurer cares about."""
from __future__ import annotations

import json
import re

ACCOUNTS = [
    "Materialaufwand (Food & Drink)",
    "Raumkosten (Hall & Venue)",
    "Werbeaufwand (Print & Advertising)",
    "Dekoration & Kleinmaterial",
    "Unterhaltung & Musik",
    "Reinigung",
    "Bargeld & Kassenwechsel",
    "Ubriger Betriebsaufwand",
]

KEYWORDS = [
    (("wechselgeld", "barbezug", "kassenwechsel"), "Bargeld & Kassenwechsel"),
    (("metzgerei", "getrank", "backerei", "kiosk", "food", "wurst", "brot", "kase", "sandwich"),
     "Materialaufwand (Food & Drink)"),
    (("saal", "miete", "raum", "gemeindesaal"), "Raumkosten (Hall & Venue)"),
    (("plakat", "flyer", "druck", "banner", "werbe"), "Werbeaufwand (Print & Advertising)"),
    (("deko", "serviette", "blumen", "kerze", "tischdecke"), "Dekoration & Kleinmaterial"),
    (("musik", "tonanlage", "band", "dj"), "Unterhaltung & Musik"),
    (("reinigung", "putz"), "Reinigung"),
    (("kasse",), "Bargeld & Kassenwechsel"),
]

CLASSIFY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["account", "reason"],
    "properties": {
        "account": {"type": "string", "enum": ACCOUNTS},
        "reason": {"type": "string"},
    },
}


def keyword_account(parsed: dict) -> tuple[str, str]:
    """Offline rule used when no model is available and as a cross-check on the model."""
    text = " ".join([parsed.get("merchant", "")] +
                    [i.get("label", "") for i in parsed.get("items", [])]).lower()
    for words, account in KEYWORDS:
        for w in words:
            if w in text:
                return account, f"matched '{w}' in the merchant or line items"
    return "Ubriger Betriebsaufwand", "no keyword matched"


def arithmetic_flags(parsed: dict, period_year: int) -> list[str]:
    flags = []
    items_total = sum(int(i.get("amount_cents", 0)) for i in parsed.get("items", []))
    total = int(parsed.get("total_cents") or 0)
    if parsed.get("items") and items_total and abs(items_total - total) > 5:
        flags.append(f"total does not add up: lines {items_total/100:.2f} vs slip {total/100:.2f}")
    doc_date = parsed.get("date") or ""
    m = re.match(r"(\d{4})-", doc_date)
    if m and int(m.group(1)) != period_year:
        flags.append(f"dated {doc_date}, outside the {period_year} period")
    if not parsed.get("vat_cents"):
        flags.append("no VAT line printed")
    pay = (parsed.get("payment_method") or "").lower()
    if ("cash" in pay or "bar" in pay) and total >= 10000:
        flags.append(f"cash payment of {total/100:.2f}, keep the signed slip")
    return flags


def _norm_merchant(name: str | None) -> str:
    """Merchant names come off photographs, so compare them loosely: case, punctuation and spacing
    differ between two photos of the same slip while the slip is the same slip."""
    text = (name or "").lower()
    keep = [c for c in text if c.isalnum() or c.isspace()]
    return " ".join("".join(keep).split())


def duplicate_flags(parsed: dict, existing: list[dict]) -> list[str]:
    key = (_norm_merchant(parsed.get("merchant")), parsed.get("date"), parsed.get("total_cents"))
    hits = [e for e in existing
            if (_norm_merchant(e.get("merchant")), e.get("doc_date"), e.get("total_cents")) == key]
    if hits:
        return [f"possible duplicate of entry #{hits[0].get('id')}"]
    return []


def classify_with_model(client, parsed: dict) -> tuple[str, str]:
    messages = [
        {"role": "system", "content":
         "You assign Swiss club receipts to a bookkeeping account. Answer with the single best "
         "account from the list and a reason of at most 14 words that names the evidence in the "
         "receipt. Use the list exactly as given."},
        {"role": "user", "content":
         "Accounts: " + "; ".join(ACCOUNTS) + "\nReceipt: " + json.dumps(parsed, ensure_ascii=False)},
    ]
    model = getattr(client, "text_model", lambda: "deepseek-ai/DeepSeek-V4.1-Flash")()
    content, _ = client.chat(messages, model, CLASSIFY_SCHEMA, max_tokens=200)
    data = json.loads(content)
    return data["account"], data["reason"]
