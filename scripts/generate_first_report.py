from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from osinsight.agents import LLMClient, LLMConfig
from osinsight.description_workflow import describe_project
from osinsight.data import KernPrismLoader


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate one KernPrism project description report.")
    parser.add_argument(
        "--data-root",
        type=Path,
        default=Path("kernprism_a7_2_data"),
        help="Restored A7.2 or A7.1 dataset directory.",
    )
    parser.add_argument("--project-id", default="2021_oskernel404")
    parser.add_argument("--output", type=Path, default=Path("data/reports"))
    parser.add_argument("--evidence-limit", type=int, default=20)
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--source-repo", type=Path, help="Local Git repository with the project's fixed commit.")
    args = parser.parse_args()

    loader = KernPrismLoader(args.data_root)
    entry = next(item for item in loader.catalog() if item["project_id"] == args.project_id)
    bundle = loader.load_bundle(entry["project_id"], entry["commit_sha"])
    config = LLMConfig.from_env()
    if args.max_tokens is not None:
        config = replace(config, max_tokens=args.max_tokens)
    report = describe_project(bundle, LLMClient(config), args.evidence_limit, args.source_repo)

    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / f"{entry['project_id']}_description.json"
    target.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(f"project={entry['project_id']}")
    print(f"evidence={len(report.evidence)}")
    print(f"report={target}")
    print(f"overview={report.overview[:160]}")


if __name__ == "__main__":
    main()

