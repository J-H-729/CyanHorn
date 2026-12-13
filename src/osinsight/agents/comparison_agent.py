from __future__ import annotations

import json
from typing import Any

from .description_agent import _json_payload, select_indexed_facts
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
        stats = report.code_similarity
        verified = sum(ref.evidence_status == "verified" for ref in report.evidence)
        facts = [
            f"排除依赖和测试等辅助目录后，双方有 {stats['shared_function_hash_count']} 个相同函数哈希。",
            f"本报告列出了 {len(report.function_comparison)} 组函数对照，"
            f"其中 {verified} 处函数定义通过固定源码核验。",
        ]
        if stats.get("renamed_call_candidates"):
            facts.append(f"静态调用名称检索发现 {stats['renamed_call_candidates']} 组异名候选。")
        difference = next((p for p in report.function_comparison
                           if p.get("observed_difference") and p.get("implementation_comparison")), None)
        if difference:
            symbol = difference["new_symbol"]
            if symbol != difference["historical_symbol"]:
                symbol += " 和 " + difference["historical_symbol"]
            facts.append(f"{symbol} 的实现有差异。" + difference["observed_difference"])
        overview = select_indexed_facts(self.llm, facts)
        return overview + facts[-1] if difference and facts[-1] not in overview else overview
