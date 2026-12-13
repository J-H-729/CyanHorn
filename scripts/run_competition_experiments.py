from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path
from time import perf_counter

from osinsight.agents import LLMClient, LLMConfig
from osinsight.analysis import summarize_bundle
from osinsight.data import KernPrismLoader
from osinsight.description_workflow import MODEL_OVERVIEW_SOURCE, describe_project
from osinsight.schemas import ComparisonReport
from osinsight.verification import ReportEvidenceValidator, verify_comparison

MODELS = (
    "modelscope.cn/Qwen/Qwen3-4B-GGUF:latest",
    "modelscope.cn/Qwen/Qwen3-8B-GGUF:latest",
)
PROJECTS = ("2021_oskernel404", "2022_ftlos", "2025_nighthawkos")


def model_runs(history: KernPrismLoader) -> list[dict]:
    catalog = {entry["project_id"]: entry["commit_sha"] for entry in history.catalog()}
    cases = []
    for project in PROJECTS:
        bundle = history.load_bundle(project, catalog[project])
        facts = summarize_bundle(bundle)
        cases.append((bundle, facts["architecture"], {
            **facts["source_inventory"], "module_categories": len(facts["modules"]),
        }))
    config = LLMConfig.from_env()
    results = []
    for model in MODELS:
        client = LLMClient(replace(config, model=model, max_retries=0))
        for bundle, architecture, counts in cases:
            started = perf_counter()
            result = {
                "model": model, "project_id": bundle.project.project_id,
                "commit_sha": bundle.project.commit_sha, "expected_architecture": architecture,
                "expected_counts": counts,
            }
            try:
                report = describe_project(bundle, client, evidence_limit=8, indexed_details=True,
                                          source_root=history.default_source_root())
                result.update(status="ok" if report.overview_source == MODEL_OVERVIEW_SOURCE else "fallback",
                              overview=report.overview, overview_source=report.overview_source)
            except (OSError, RuntimeError, ValueError) as error:
                result.update(status="failed", error=type(error).__name__)
            result["elapsed_seconds"] = round(perf_counter() - started, 2)
            results.append(result)
            print(f"{model} {result['project_id']} {result['status']} {result['elapsed_seconds']} s", flush=True)
    return results


def source_ablation(args, history: KernPrismLoader) -> dict:
    baseline = json.loads(args.comparison.read_text(encoding="utf-8"))
    report = ComparisonReport.model_validate(baseline["comparison"])
    incoming = KernPrismLoader(args.xv6_index)
    new = incoming.load_bundle(report.new_project_id, baseline["new_project"]["commit_sha"])
    old = history.load_bundle(report.historical_project_id, baseline["historical_project"]["commit_sha"])
    results = {"function_pairs": len(report.function_comparison), "references": len(report.evidence)}
    for name, new_repo, old_repo in (
        ("fixed_source", args.xv6_repo, args.oskernel_repo),
        ("index_only", None, None),
    ):
        verified, checks = verify_comparison(
            report, ReportEvidenceValidator(new, new_repo), ReportEvidenceValidator(old, old_repo),
        )
        results[name] = {
            "index_statuses": dict(Counter(check.index_status for check in checks)),
            "source_statuses": dict(Counter(check.source_status for check in checks)),
            "claim_statuses": dict(Counter(ref.evidence_status for ref in verified.evidence)),
            "pair_statuses": dict(Counter(pair["verification_status"] for pair in verified.function_comparison)),
        }
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare two local overview models and ablate fixed-source evidence checks.")
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--xv6-index", type=Path, required=True)
    parser.add_argument("--xv6-repo", type=Path, required=True)
    parser.add_argument("--oskernel-repo", type=Path, required=True)
    parser.add_argument("--comparison", type=Path, default=Path("data/reports/system-acceptance/comparison.json"))
    parser.add_argument("--output", type=Path, default=Path("data/reports/competition/experiments.json"))
    args = parser.parse_args()
    if args.output.exists():
        parser.error("select a new experiment output file")
    history = KernPrismLoader(args.data_root)
    ablation = source_ablation(args, history)
    runs = model_runs(history)
    result = {"source_ablation": ablation, "overview_runs": runs,
              "overview_status_counts": dict(Counter(row["status"] for row in runs))}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(args.output.resolve())


if __name__ == "__main__":
    main()
