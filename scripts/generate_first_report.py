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
    parser.add_argument("--recovery-manifest", type=Path)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--source-repo", type=Path, help="Local Git repository with the project's fixed commit.")
    sources.add_argument("--historical-source-root", type=Path, help="Directory containing <project_id>.git snapshots.")
    args = parser.parse_args()

    loader = KernPrismLoader(args.data_root)
    entry = next(item for item in loader.catalog() if item["project_id"] == args.project_id)
    bundle = loader.load_bundle(entry["project_id"], entry["commit_sha"])
    llm = None
    if args.max_tokens is not None:
        llm = LLMClient(replace(LLMConfig.from_env(), max_tokens=args.max_tokens))
    report = describe_project(bundle, llm, args.evidence_limit, args.source_repo, indexed_details=True,
                              source_root=args.historical_source_root or loader.default_source_root(),
                              recovery_manifest=args.recovery_manifest)

    args.output.mkdir(parents=True, exist_ok=True)
    target = args.output / f"{entry['project_id']}_description.json"
    target.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(f"project={entry['project_id']}")
    print(f"evidence={len(report.evidence)}")
    print(f"report={target}")
    print(f"overview={report.overview[:160]}")


if __name__ == "__main__":
    main()

