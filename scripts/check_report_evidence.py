"""Re-check a description against its exact snapshot, without trusting stored status labels."""

from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import quote

from osinsight.data import KernPrismLoader
from osinsight.schemas import DescriptionReport
from osinsight.verification import ReportEvidenceValidator


def _source_url(repository_url: str | None, commit_sha: str, file_path: str) -> str | None:
    if not repository_url:
        return None
    prefix = "/-/blob/" if "gitlab" in repository_url else "/blob/"
    return f"{repository_url.rstrip('/')}{prefix}{commit_sha}/{quote(file_path)}"


def _check_project(project_id: str, report_path: Path, loader: KernPrismLoader, *,
                   source_root: Path | None = None, require_verified: bool = False) -> None:
    report = DescriptionReport.model_validate_json(report_path.read_bytes())
    if report.project_id != project_id:
        raise ValueError(f"项目不匹配，报告属于 {report.project_id}，指定项目为 {project_id}")
    if not report.commit_sha:
        raise ValueError("报告缺少固定提交号，请重新生成描述 JSON。")
    if not any((item["project_id"], item["commit_sha"]) == (project_id, report.commit_sha)
               for item in loader.catalog()):
        raise ValueError("项目与固定提交不在当前目录中")
    bundle = loader.load_bundle(project_id, report.commit_sha)
    project = bundle.project
    if (project.project_id, project.commit_sha) != (project_id, report.commit_sha):
        raise ValueError("实际项目元数据与目录不符")
    architecture = project.architecture or "unknown"
    if report.architecture.strip().casefold() != architecture.strip().casefold():
        raise ValueError(f"架构不符，报告为 {report.architecture}，快照记录为 {architecture}")
    if not report.evidence:
        raise ValueError("报告没有可核验的函数引用")
    validator = ReportEvidenceValidator(bundle, source_root=source_root or loader.default_source_root())
    print(f"{project.project_name} · {project.commit_sha} · 目标架构 {architecture}")
    verified = 0
    for ref in report.evidence:
        check = validator.check(ref)
        location = f"{ref.file_path}:{ref.start_line}-{ref.end_line}"
        if check.index_status != "matched" or check.claim_status == "unsupported":
            raise ValueError(f"引用不匹配 {location} · {check.reason}")
        verified += check.claim_status == "verified"
        print(f"  {location} · {ref.symbol} · {check.claim_status}")
        url = _source_url(project.repository_url, project.commit_sha, ref.file_path)
        if url:
            print(f"    {url}#L{ref.start_line}")
    total = len(report.evidence)
    print(f"项目与提交一致，固定源码定义核验通过 {verified}/{total}。")
    if verified < total:
        message = "部分定义待核实，请检查固定源码目录和引用范围。"
        if require_verified:
            raise ValueError(message)
        print(message)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Check projects, commits, architecture and function references. "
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
    parser.add_argument("--historical-source-root", type=Path)
    parser.add_argument("--require-verified", action="store_true", help="Fail if any definition is not source-verified.")
    parser.add_argument("--report-dir", type=Path, default=Path("data/reports"))
    args = parser.parse_args()

    if args.report and not args.project_id:
        parser.error("--report requires --project-id")

    loader = KernPrismLoader(args.data_root)
    report_dir = args.report_dir
    if args.project_id:
        project_ids = [args.project_id]
    else:
        project_ids = [p.name.removesuffix("_description.json") for p in sorted(report_dir.glob("*_description.json"))]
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
            _check_project(project_id, report_path, loader, source_root=args.historical_source_root,
                           require_verified=args.require_verified)
        except (ValueError, OSError) as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()
