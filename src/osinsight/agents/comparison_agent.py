from __future__ import annotations

import json
from typing import Any

from .description_agent import _json_payload
from .llm_client import LLMClient
from ..schemas import ComparisonReport


class ComparisonAgent:
    """Compares two structured projects while retaining source evidence."""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def run(
        self,
        new_project: dict[str, Any],
        historical_project: dict[str, Any],
        evidence: list[dict[str, Any]],
    ) -> ComparisonReport:
        prompt = (
            "/no_think\nCreate a JSON-only comparison of two operating-system projects. "
            "Compare architecture, modules, functions, code similarity, and history. "
            "Do not claim originality or copying. Put uncertain findings in "
            "potential_novelty with a needs_review status and cite evidence.\n\n"
            f"New project:\n{json.dumps(new_project, ensure_ascii=False, indent=2)}\n\n"
            f"Historical project:\n{json.dumps(historical_project, ensure_ascii=False, indent=2)}\n\n"
            f"Evidence:\n{json.dumps(evidence, ensure_ascii=False, indent=2)}\n\n"
            "Return fields new_project_id, historical_project_id, architecture_comparison, "
            "module_comparison, function_comparison, code_similarity, history_comparison, "
            "differences, potential_novelty, evidence."
        )
        response = self.llm.ask(
            prompt,
            system="You are a conservative code comparison analyst.",
            json_mode=True,
        )
        return ComparisonReport.model_validate(_json_payload(response))

    def summarize_comparison(self, report: ComparisonReport) -> str:
        findings = {
            "new_project_id": report.new_project_id,
            "historical_project_id": report.historical_project_id,
            "architecture": report.architecture_comparison,
            "module_status_counts": {
                status: sum(row["status"] == status for row in report.module_comparison)
                for status in ("shared", "new_only", "historical_only")
            },
            "distinct_function_hashes_shared_by_both_projects": report.code_similarity["shared_function_hash_count"],
            "same_name_and_module_candidate_pairs_requiring_review": (
                report.code_similarity["unique_same_name_and_module_candidates"]
            ),
        }
        response = self.llm.ask(
            "/no_think\nWrite a brief Chinese summary of these indexed findings. "
            "Return only JSON with a non-empty summary string. A hash match is an indexed "
            "observation, not evidence of copying or originality. Describe the shared count "
            "as distinct hashes, not as a count of functions. Same-name matches require review. "
            "Module classifications come from paths. Leave unknown metadata unresolved. "
            "If architecture status is same_families_width_unspecified, say the families match "
            "and the width is unspecified on one side. "
            "Do not add source locations or facts absent from these findings.\n\n"
            + json.dumps(findings, ensure_ascii=False),
            system="You summarize evidence from operating-system project comparisons.",
            json_mode=True,
        )
        summary = _json_payload(response).get("summary")
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError("The comparison model did not return a summary string")
        return summary.strip()
