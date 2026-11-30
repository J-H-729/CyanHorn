from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from osinsight.agents import DescriptionAgent, LLMClient, LLMConfig
from osinsight.analysis import summarize_bundle
from osinsight.data import KernPrismLoader


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate one A7.1 project description report.")
    parser.add_argument("--project-id", default="2021_oskernel404")
    parser.add_argument("--output", type=Path, default=Path("data/reports"))
    parser.add_argument("--evidence-limit", type=int, default=20)
    parser.add_argument("--max-tokens", type=int, default=None)
    args = parser.parse_args()

    loader = KernPrismLoader("kernprism_a7_1_data")
    entry = next(item for item in loader.catalog() if item["project_id"] == args.project_id)
    bundle = loader.load_bundle(entry["project_id"], entry["commit_sha"])
    summary = summarize_bundle(bundle)
    project = dict(summary["project"])
    project.update({key: value for key, value in summary.items() if key != "project"})
    evidence = loader.evidence_for(entry["project_id"], entry["commit_sha"])[: args.evidence_limit]
    config = LLMConfig.from_env()
    if args.max_tokens is not None:
        config = replace(config, max_tokens=args.max_tokens)
    report = DescriptionAgent(LLMClient(config)).run(project, evidence)

    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / f"{entry['project_id']}_description.json"
    target.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(f"project={entry['project_id']}")
    print(f"evidence={len(evidence)}")
    print(f"report={target}")
    print(f"overview={report.overview[:160]}")


if __name__ == "__main__":
    main()

