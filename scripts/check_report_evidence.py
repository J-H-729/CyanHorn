"""Check generated report claims against KernPrism metadata and file inventory."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


ARCHITECTURE_TERMS = ("riscv", "risc-v", "aarch", "arm", "x86", "mips", "loongarch")


def _source_url(repository_url: str | None, commit_sha: str, file_path: str) -> str | None:
    if not repository_url:
        return None
    if "gitlab" in repository_url:
        return f"{repository_url.rstrip('/')}/-/blob/{commit_sha}/{file_path}"
    return f"{repository_url.rstrip('/')}/blob/{commit_sha}/{file_path}"


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _inventory_paths(path: Path) -> list[str]:
    paths = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            file_path = record.get("file_path")
            if isinstance(file_path, str) and any(term in file_path.lower() for term in ARCHITECTURE_TERMS):
                paths.append(file_path)
    return paths


def _check_project(
    project_id: str,
    report_path: Path,
    data_root: Path,
    manifest: dict[str, Any],
) -> None:
    entry = next(
        (item for item in manifest["frozen_projects"] if item["project_id"] == project_id),
        None,
    )
    if entry is None:
        raise ValueError(f"Unknown project id: {project_id}")

    version_dir = data_root / entry["directory"]
    project = _read_json(version_dir / "project_info.json")
    report = _read_json(report_path)
    architecture_paths = _inventory_paths(version_dir / "a2" / "files.jsonl")

    metadata_architecture = project.get("architecture") or "unknown"
    report_architecture = report.get("architecture") or "missing"
    print(f"项目              {project.get('project_name', project_id)}")
    print(f"固定提交          {entry['commit_sha']}")
    print(f"报告中的架构      {report_architecture}")
    print(f"元数据中的架构    {metadata_architecture}")
    print(f"元数据中的基线    {project.get('base_kernel') or 'unknown'}")
    print(f"匹配架构路径      {len(architecture_paths)} 个")

    evidence = report.get("evidence") or []
    print(f"报告证据          {len(evidence)} 条")
    evidence_paths = []
    for item in evidence[:5]:
        file_path = item.get("file_path", "")
        if file_path:
            evidence_paths.append(file_path)
        location = f"{file_path}:{item.get('start_line', '?')}-{item.get('end_line', '?')}"
        print(f"  - {location}  {item.get('evidence_status', 'unknown')}")
        url = _source_url(project.get("repository_url"), entry["commit_sha"], file_path)
        if url:
            print(f"    {url}")

    if str(metadata_architecture).lower() in ARCHITECTURE_TERMS:
        print("判断              已由项目元数据确认")
    elif architecture_paths:
        print("判断              需要打开固定提交源码确认")
        first_path = evidence_paths[0] if evidence_paths else architecture_paths[0]
        print(f"建议先查看        {first_path}")
    else:
        print("判断              当前数据缺少架构证据")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Check generated reports against KernPrism metadata and architecture-related files. "
            "Without --project-id, check every report found in data/reports."
        )
    )
    parser.add_argument(
        "--project-id",
        help="Project id to check. Omit this option to check all generated reports.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        help="Generated report JSON. Defaults to data/reports/<project-id>_description.json.",
    )
    parser.add_argument("--data-root", type=Path, default=Path("kernprism_a7_2_data"))
    args = parser.parse_args()

    if args.report and not args.project_id:
        parser.error("--report requires --project-id")

    manifest = _read_json(args.data_root / "version_manifest.json")
    report_dir = Path("data/reports")
    if args.project_id:
        project_ids = [args.project_id]
    else:
        project_ids = [
            item["project_id"]
            for item in manifest["frozen_projects"]
            if (report_dir / f"{item['project_id']}_description.json").exists()
        ]
        if not project_ids:
            parser.error(f"No generated reports found in {report_dir}")

    for index, project_id in enumerate(project_ids):
        report_path = args.report or report_dir / f"{project_id}_description.json"
        if not report_path.exists():
            parser.error(f"Report not found: {report_path}")
        if index:
            print()
        print(f"===== {project_id} =====")
        try:
            _check_project(project_id, report_path, args.data_root, manifest)
        except ValueError as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
