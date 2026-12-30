"""Receipt understanding through Nebius Token Factory.

Runtime calls go straight to the Token Factory OpenAI-compatible endpoint. No
router, no other provider. The vision model is NVIDIA Nemotron 3.5 Super VL,
resolved from /v1/models at first use so a rename cannot break a demo.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request

BASE_URL = os.environ.get("NEBIUS_BASE_URL", "https://api.tokenfactory.nebius.com/v1")
DEFAULT_VISION_MODEL = os.environ.get("BELEGBUCH_VISION_MODEL", "")
DEFAULT_TEXT_MODEL = os.environ.get("BELEGBUCH_TEXT_MODEL", "")
TEXT_MODEL_PREFERENCES = ("deepseek", "gpt-oss", "qwen", "glm")

EXTRACTION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["merchant", "date", "currency", "items", "subtotal_cents", "vat_cents",
                 "total_cents", "payment_method", "confidence"],
    "properties": {
        "merchant": {"type": "string"},
        "date": {"type": "string", "description": "ISO 8601 date, YYYY-MM-DD"},
        "currency": {"type": "string"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["label", "amount_cents"],
                "properties": {"label": {"type": "string"}, "amount_cents": {"type": "integer"}},
            },
        },
        "subtotal_cents": {"type": "integer"},
        "vat_cents": {"type": "integer"},
        "total_cents": {"type": "integer"},
        "payment_method": {"type": "string"},
        "confidence": {
            "type": "object",
            "additionalProperties": False,
            "required": ["merchant", "date", "total_cents", "vat_cents", "items"],
            "properties": {
                "merchant": {"type": "number"},
                "date": {"type": "number"},
                "total_cents": {"type": "number"},
                "vat_cents": {"type": "number"},
                "items": {"type": "number"},
            },
        },
    },
}

PROMPT = (
    "You read photographed receipts for a Swiss bookkeeping tool. Return only the JSON object.\n"
    "Rules: amounts in cents as integers, CHF unless the receipt clearly says otherwise. "
    "If a field is unreadable use an empty string or 0 and lower that field's confidence. "
    "Do not invent line items that are not printed. The subtotal is the amount before VAT, "
    "the total is what was paid."
)


class ProviderError(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


class TokenFactory:
    """Thin client with a hard per-day token ceiling."""

    def __init__(self, api_key: str | None = None, base_url: str = BASE_URL,
                 daily_token_cap: int | None = None):
        self.api_key = api_key or os.environ.get("NEBIUS_API_KEY", "")
        self.base_url = base_url.rstrip("/")
        self.daily_token_cap = daily_token_cap or int(os.environ.get("BELEGBUCH_DAILY_TOKEN_CAP", "250000"))
        self._vision_model: str | None = None
        self.tokens_used = 0

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def _post(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            self.base_url + path,
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json",
                     "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            raise ProviderError(f"{exc.code}: {exc.read().decode()[:300]}") from exc
        except urllib.error.URLError as exc:
            raise ProviderError(str(exc)) from exc

    def _get(self, path: str) -> dict:
        req = urllib.request.Request(self.base_url + path,
                                     headers={"Authorization": f"Bearer {self.api_key}"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())

    def models(self) -> list[str]:
        return [m["id"] for m in self._get("/models").get("data", [])]

    def vision_model(self) -> str:
        if self._vision_model:
            return self._vision_model
        if DEFAULT_VISION_MODEL:
            self._vision_model = DEFAULT_VISION_MODEL
            return self._vision_model
        candidates = [m for m in self.models() if "nemotron" in m.lower()
                      and ("vl" in m.lower() or "vision" in m.lower())]
        if not candidates:
            raise ProviderError("no Nemotron vision model listed on this endpoint")
        self._vision_model = sorted(candidates)[0]
        return self._vision_model

    def text_model(self) -> str:
        """A chat model for classification and ledger questions.

        Resolved from the same endpoint as the vision model, so a rename cannot silently break the
        second pass. BELEGBUCH_TEXT_MODEL pins it when a specific model is wanted.
        """
        if DEFAULT_TEXT_MODEL:
            return DEFAULT_TEXT_MODEL
        if getattr(self, "_text_model", None):
            return self._text_model
        available = self.models()
        for needle in TEXT_MODEL_PREFERENCES:
            for model in sorted(available):
                if needle in model.lower():
                    self._text_model = model
                    return model
        if not available:
            raise ProviderError("no models listed on this endpoint")
        self._text_model = sorted(available)[0]
        return self._text_model

    def _charge(self, usage: dict) -> None:
        self.tokens_used += int(usage.get("total_tokens", 0) or 0)
        if self.tokens_used > self.daily_token_cap:
            raise BudgetExceeded(f"daily token ceiling {self.daily_token_cap} reached")

    def chat(self, messages: list[dict], model: str, schema: dict | None = None,
             max_tokens: int = 900) -> tuple[str, dict]:
        if not self.available:
            raise ProviderError("NEBIUS_API_KEY is not set")
        payload: dict = {"model": model, "messages": messages, "temperature": 0,
                         "max_tokens": max_tokens}
        if schema:
            payload["response_format"] = {"type": "json_schema",
                                          "json_schema": {"name": "result", "strict": True,
                                                          "schema": schema}}
        try:
            data = self._post("/chat/completions", payload)
        except ProviderError as exc:
            # A model that does not accept schema-constrained output still answers in JSON
            # when asked; retry once without response_format rather than losing the receipt.
            if schema is None or "400" not in str(exc):
                raise
            payload.pop("response_format", None)
            payload["messages"] = ([{"role": "system", "content":
                                     "Answer with one JSON object and nothing else."}]
                                   + messages)
            data = self._post("/chat/completions", payload)
        self._charge(data.get("usage", {}))
        return data["choices"][0]["message"]["content"], data.get("usage", {})

    def extract_receipt(self, image_path: str) -> dict:
        with open(image_path, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode()
        messages = [{
            "role": "user",
            "content": [
                {"type": "text", "text": PROMPT},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ],
        }]
        content, _usage = self.chat(messages, self.vision_model(), EXTRACTION_SCHEMA)
        return json.loads(_extract_json(content))


def _extract_json(text: str) -> str:
    """Tolerate a model that wraps its JSON in prose or a code fence."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("```")[1] if "```" in text[3:] else text.strip("`")
        text = text.lstrip("json").strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text
