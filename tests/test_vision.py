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
