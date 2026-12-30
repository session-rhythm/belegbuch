import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from belegbuch.vision import (BudgetExceeded, ProviderError, TokenFactory,  # noqa: E402
                              _extract_json)


class FakeTransport(TokenFactory):
    """Same client, no network: records payloads and replays canned responses."""

    def __init__(self, responses):
        super().__init__(api_key="test-key", daily_token_cap=1000)
        self.responses = list(responses)
        self.payloads = []

    def _get(self, path):
        return {"data": [{"id": "nvidia/Nemotron-3.5-Super-VL"}, {"id": "deepseek-ai/DeepSeek-V4.1"}]}

    def _post(self, path, payload):
        self.payloads.append(payload)
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def reply(content, tokens=100):
    return {"choices": [{"message": {"content": content}}], "usage": {"total_tokens": tokens}}


class ExtractionTests(unittest.TestCase):
    def test_extract_receipt_sends_the_image_and_parses_the_reply(self):
        payload = {
            "merchant": "Metzgerei Brunner", "date": "2026-03-14", "currency": "CHF",
            "items": [{"label": "Brot", "amount_cents": 890}],
            "subtotal_cents": 11940, "vat_cents": 895, "total_cents": 11940,
            "payment_method": "card",
            "confidence": {"merchant": 0.97, "date": 0.9, "total_cents": 0.99,
                           "vat_cents": 0.8, "items": 0.85},
        }
        import json as _json
        client = FakeTransport([reply(_json.dumps(payload))])
        image = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                             "data", "synthetic", "synthetic-01-metzgerei.png")
        parsed = client.extract_receipt(image)
        self.assertEqual(parsed["merchant"], "Metzgerei Brunner")
        sent = client.payloads[0]["messages"][0]["content"]
        self.assertTrue(any(part.get("type") == "image_url" for part in sent))
        self.assertTrue(sent[1]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertEqual(client.payloads[0]["model"], "nvidia/Nemotron-3.5-Super-VL")

    def test_text_model_is_resolved_and_can_be_pinned(self):
        client = FakeTransport([])
        self.assertEqual(client.text_model(), "deepseek-ai/DeepSeek-V4.1")

    def test_extraction_schema_demands_a_confidence_for_every_field(self):
        from belegbuch.vision import EXTRACTION_SCHEMA
        confidence = EXTRACTION_SCHEMA["properties"]["confidence"]
        self.assertEqual(set(confidence["required"]),
                         {"merchant", "date", "total_cents", "vat_cents", "items"})


class ClientTests(unittest.TestCase):
    def test_vision_model_is_resolved_from_the_models_endpoint(self):
        client = FakeTransport([])
        self.assertEqual(client.vision_model(), "nvidia/Nemotron-3.5-Super-VL")

    def test_schema_is_sent_when_the_model_accepts_it(self):
        client = FakeTransport([reply('{"account": "Reinigung", "reason": "x"}')])
        client.chat([{"role": "user", "content": "hi"}], "m", {"type": "object"})
        self.assertIn("response_format", client.payloads[0])

    def test_schema_is_dropped_and_retried_on_a_400(self):
        client = FakeTransport([ProviderError("400: bad response_format"),
                                reply('{"account": "Reinigung", "reason": "x"}')])
        content, _ = client.chat([{"role": "user", "content": "hi"}], "m", {"type": "object"})
        self.assertNotIn("response_format", client.payloads[1])
        self.assertIn("Reinigung", content)

    def test_token_ceiling_stops_the_client(self):
        client = FakeTransport([reply("{}", tokens=600), reply("{}", tokens=600)])
        client.chat([{"role": "user", "content": "a"}], "m")
        with self.assertRaises(BudgetExceeded):
            client.chat([{"role": "user", "content": "b"}], "m")

    def test_json_is_recovered_from_a_code_fence(self):
        self.assertEqual(_extract_json('```json\n{"a": 1}\n```'), '{"a": 1}')

    def test_json_is_recovered_from_prose(self):
        self.assertEqual(_extract_json('sure: {"a": 2} hope that helps'), '{"a": 2}')


if __name__ == "__main__":
    unittest.main()
