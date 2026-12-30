#!/usr/bin/env python3
"""A stand-in for the Token Factory endpoint, for testing the live path without credits.

Serves /v1/models and /v1/chat/completions. It answers vision requests with a receipt parsed from
the synthetic catalogue it is told about, and text requests with a classification or an answer. It is
a test double: the app under test is the real app, the model is not a model.
"""
from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, "/workspace/belegbuch")
from belegbuch.synthetic import CATALOGUE  # noqa: E402

MODELS = ["nvidia/Nemotron-3.5-Super-VL", "deepseek-ai/DeepSeek-V4.1"]


def receipt_from_catalogue() -> dict:
    r = CATALOGUE[0]
    return {
        "merchant": r.merchant, "date": r.date, "currency": "CHF",
        "items": [{"label": l.label, "amount_cents": l.cents * l.qty} for l in r.lines],
        "subtotal_cents": r.subtotal, "vat_cents": r.vat, "total_cents": r.total,
        "payment_method": r.payment,
        "confidence": {"merchant": 0.96, "date": 0.93, "total_cents": 0.99,
                       "vat_cents": 0.81, "items": 0.88},
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, payload, code=200):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.endswith("/models"):
            return self._json({"data": [{"id": m} for m in MODELS]})
        self._json({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length) or b"{}")
        messages = payload.get("messages", [])
        content = messages[0]["content"] if messages else ""
        if isinstance(content, list) and any(p.get("type") == "image_url" for p in content):
            answer = receipt_from_catalogue()
            text = json.dumps(answer)
        else:
            text = json.dumps({"account": "Materialaufwand (Food & Drink)",
                               "reason": "test double: matched the receipt text"})
        self._json({"choices": [{"message": {"content": text}}],
                    "usage": {"total_tokens": 1234}})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8199
    print(f"fake endpoint on {port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
