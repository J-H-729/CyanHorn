import unittest

from osinsight.agents.description_agent import _normalize_description_payload


class DescriptionPayloadTests(unittest.TestCase):
    def test_normalizes_structured_model_fields(self):
        payload = _normalize_description_payload({
            "architecture": {"target": "unknown", "languages": ["C"]},
            "development_history": {"commit_count": 2},
            "modules": {"memory": {"function_count": 4}},
            "key_functions": ["kalloc", {"name": "scheduler"}],
            "technical_features": {"call_graph": "available"},
        })
        self.assertIsInstance(payload["architecture"], str)
        self.assertEqual(payload["development_history"], [{"commit_count": 2}])
        self.assertEqual(payload["modules"][0]["name"], "memory")
        self.assertEqual(payload["key_functions"][0]["name"], "kalloc")
        self.assertEqual(payload["technical_features"], ["call_graph=available"])


if __name__ == "__main__":
    unittest.main()

