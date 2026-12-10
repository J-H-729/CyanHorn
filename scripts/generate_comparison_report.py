from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from osinsight.comparison_workflow import compare_projects
from osinsight.data import KernPrismLoader


def _positive_int(value: str) -> int:
    result = int(value)
    if result < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare a KernPrism project with a retrieved historical candidate.")
    parser.add_argument("--data-root", type=Path, default=Path("kernprism_a7_2_data"), help="Historical dataset directory.")
    parser.add_argument("--new-data-root", type=Path, help="Dataset directory containing the new project's parsed records.")
    parser.add_argument("--project-id", required=True, help="Project ID to compare, excluded from historical candidates.")
    parser.add_argument("--commit-sha", help="Select a specific snapshot if the new dataset contains multiple versions.")
    parser.add_argument("--query", help="Technical search terms. Defaults to the project's metadata and module labels.")
    parser.add_argument("--candidate-limit", type=_positive_int, default=5)
    parser.add_argument("--pair-limit", type=_positive_int, default=8, help="Maximum number of pairs with cited locations.")
    parser.add_argument("--output", type=Path, default=Path("data/reports/comparison.json"))
    parser.add_argument("--new-source-repo", type=Path, help="Local Git repository with the input project's fixed commit.")
    historical_source = parser.add_mutually_exclusive_group()
    historical_source.add_argument("--historical-source-repo", type=Path,
                                   help="Local Git repository with the selected project's fixed commit.")
    historical_source.add_argument("--historical-source-root", type=Path,
                                   help="Directory containing <project_id>.git source snapshots.")
    parser.add_argument("--with-llm", action="store_true", help="Add a model-selected summary of indexed findings.")
    parser.add_argument("--recovery-manifest", type=Path)
    args = parser.parse_args()

    try:
        history = KernPrismLoader(args.data_root)
        incoming = KernPrismLoader(args.new_data_root) if args.new_data_root else history
        output = compare_projects(
            history, incoming, args.project_id, commit_sha=args.commit_sha, query=args.query,
            candidate_limit=args.candidate_limit, pair_limit=args.pair_limit,
            new_source_repo=args.new_source_repo, historical_source_repo=args.historical_source_repo,
            historical_source_root=args.historical_source_root,
            with_llm=args.with_llm,
            recovery_manifest=args.recovery_manifest,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as directory:
        temporary = Path(directory) / "comparison.json"
        temporary.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(args.output)
    comparison = output["comparison"]
    print(f"comparison={comparison['new_project_id']}/{comparison['historical_project_id']}")
    print(f"candidates={len(output['candidates'])}; function_pairs={len(comparison['function_comparison'])}")
    print(f"report={args.output}")


if __name__ == "__main__":
    main()
