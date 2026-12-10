import unittest
from types import SimpleNamespace

from osinsight.agents.description_agent import (
    DescriptionAgent,
    _json_payload,
    _normalize_description_payload,
)


class DescriptionPayloadTests(unittest.TestCase):
    def test_invalid_model_choices_fall_back_to_index(self):
        from osinsight.description_workflow import describe_project
        from osinsight.data import ProjectBundle
        from osinsight.schemas import ProjectInfo
        from unittest.mock import Mock
        project = ProjectInfo(project_id="demo", project_name="demo", commit_sha="a" * 40)
        model = Mock()
        model.ask.return_value = '{"sentences":[true, 100]}'
        bundle = ProjectBundle(project, [], [], [], [])
        report = describe_project(bundle, model, indexed_details=True)
        self.assertIn("索引自动摘要", report.overview_source)
        self.assertIn("0 个函数", report.overview)
        self.assertEqual(report.development_history[0]["milestones"], [])

    def test_retries_truncated_response_with_more_tokens(self):
        class RetryLLM:
            config = SimpleNamespace(max_tokens=1024)

            def __init__(self):
                self.calls = []

            def ask(self, prompt, *, system=None, temperature=0.0, json_mode=False, max_tokens=None):
                self.calls.append(max_tokens)
                if len(self.calls) == 1:
                    return '{"project_id": "demo", "overview": "truncated'
                return '{"project_id": "demo", "overview": "ok", "architecture": "unknown"}'

        llm = RetryLLM()
        report = DescriptionAgent(llm).run({}, [])
        self.assertEqual(report.project_id, "demo")
        self.assertEqual(llm.calls, [None, 4096])

    def test_indexed_overview_uses_plain_text_without_reasoning(self):
        class PlainTextLLM:
            def ask(self, prompt, *, system=None, json_mode=False, max_tokens=None):
                if json_mode:
                    return '{"Overview of demo": "-1"}'
                return "<think>\nReasoning\n</think>\nThe demo project has 2 files."

        overview = DescriptionAgent(PlainTextLLM()).summarize_project({"source_inventory": {"file_count": 2}})
        self.assertEqual(overview, "The demo project has 2 files.")

    def test_parses_common_model_json_variants(self):
        self.assertEqual(
            _json_payload("```json\n{'project_id': 'demo', 'modules': [],}\n```")['project_id'],
            "demo",
        )
        self.assertEqual(
            _json_payload('Here is the result:\n{"project_id": "demo", overview: "ok"}')['overview'],
            "ok",
        )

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
        self.assertEqual(
            _normalize_description_payload({"technical_features": "call graph available"})[
                "technical_features"
            ],
            ["call graph available"],
        )


if __name__ == "__main__":
    unittest.main()

