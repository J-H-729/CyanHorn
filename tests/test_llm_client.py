import json
import unittest
from unittest.mock import patch

from osinsight.agents.llm_client import LLMClient, LLMConfig


class _Response:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps({"message": {"content": "{\"overview\": \"ok\"}"}}).encode("utf-8")


class LLMClientTests(unittest.TestCase):
    def test_local_ollama_uses_native_no_think_json_request(self):
        config = LLMConfig(
            api_key="ollama", model="demo", base_url="http://127.0.0.1:11434/v1", max_retries=0,
        )
        client = LLMClient(config)
        with patch("osinsight.agents.llm_client.urlopen", return_value=_Response()) as open_url:
            result = client.ask("Return JSON", json_mode=True)

        self.assertEqual(result, '{"overview": "ok"}')
        request = open_url.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
        self.assertFalse(payload["think"])
        self.assertEqual(payload["format"], "json")
        self.assertEqual(payload["options"]["num_predict"], config.max_tokens)

    def test_remote_openai_endpoint_does_not_use_ollama_path(self):
        config = LLMConfig(api_key="key", model="demo", base_url="https://example.invalid/v1")
        self.assertIsNone(LLMClient(config)._ollama_endpoint())


if __name__ == "__main__":
    unittest.main()
