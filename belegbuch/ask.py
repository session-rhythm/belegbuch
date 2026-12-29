"""Questions answered from the stored ledger, never from the model's memory."""
from __future__ import annotations

import json

ASK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["answer", "entry_ids"],
    "properties": {
        "answer": {"type": "string"},
        "entry_ids": {"type": "array", "items": {"type": "integer"}},
    },
}


def ledger_digest(entries) -> str:
    return "\n".join(
        f"#{e.id} {e.doc_date} {e.merchant} {e.account} CHF {e.total_cents/100:.2f} {e.status}"
        for e in entries)


def answer_offline(question: str, entries) -> str:
    q = question.lower()
    hits = [e for e in entries
            if any(w in (e.merchant + " " + e.account).lower()
                   for w in q.split() if len(w) > 3)]
    if not hits:
        return (f"No entry mentions those words. The ledger holds {len(entries)} receipts "
                f"totalling CHF {sum(e.total_cents for e in entries)/100:,.2f}.")
    total = sum(e.total_cents for e in hits) / 100
    return (f"{len(hits)} matching receipts total CHF {total:,.2f}: "
            + ", ".join(f"#{e.id} {e.merchant} {e.total_cents/100:.2f}" for e in hits))


def ask(client, question: str, entries) -> str:
    if not getattr(client, "available", False):
        return answer_offline(question, entries)
    messages = [
        {"role": "system", "content":
         "Answer using only the ledger rows given. Cite the row ids you used. If the rows do not "
         "answer the question, say what is missing instead of guessing."},
        {"role": "user", "content": f"Ledger rows:\n{ledger_digest(entries)}\n\nQuestion: {question}"},
    ]
    model = getattr(client, "text_model", lambda: "deepseek-ai/DeepSeek-V4.1-Flash")()
    content, _ = client.chat(messages, model, ASK_SCHEMA, max_tokens=400)
    return json.loads(content)["answer"]
