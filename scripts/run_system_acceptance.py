from __future__ import annotations

import argparse
from collections import Counter
from html import unescape
from io import BytesIO
import json
import logging
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from flask import template_rendered

from osinsight.agents import LLMClient, LLMConfig
from osinsight.comparison_workflow import compare_projects
from osinsight.data import KernPrismLoader
from osinsight.description_workflow import MODEL_OVERVIEW_SOURCE, describe_project
from osinsight.schemas import ComparisonReport
from osinsight.verification import ReportEvidenceValidator, verify_comparison
from index_c_project import git_read
from run_app import create_app, render_comparison_exports, render_description_exports


XV6 = "mit_xv6"
XV6_COMMIT = "fa2ddcb7ca87a77af579380a6eafd5aff163b44f"
OSKERNEL = "2021_oskernel404"
OSKERNEL_COMMIT = "8ffb4015950058f318d91c327789c05fb51fe02f"
QUERY = "C RISC-V memory kalloc scheduler filesystem"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check_upload(app, xv6_repo: Path, references: int) -> dict:
    archive = git_read(xv6_repo, "archive", "--format=zip", XV6_COMMIT, "kernel")
    rendered = []

    def collect(sender, template, context, **extra):
        if template.name == "home.html" and "report" in context:
            rendered.append(context)

    with app.test_client() as client, template_rendered.connected_to(collect, app):
        for _ in range(2):
            response = client.post("/?view=comparison", data={
                "source_zip": (BytesIO(archive), "MIT xv6 RISC-V.zip"), "query": QUERY,
            })
            require(response.status_code == 200, f"The ZIP upload returned HTTP {response.status_code}.")
        require(len(rendered) == 2 and rendered[0]["report"] == rendered[1]["report"],
                "Re-uploading the same C source changed the report.")
        report = rendered[0]["report"]
        require(sum("behavior_example" in pair for pair in report["comparison"]["function_comparison"]) == 2,
                "Both host measurements should survive ZIP line-ending conversion.")
        require(report["new_project"]["commit_sha"] != XV6_COMMIT
                and report["comparison"]["history_comparison"]["new"]["commit_count"] == 0,
                "The uploaded snapshot must have its own identifier and no inferred Git history.")
        require(report["historical_project"]["project_id"] == OSKERNEL
                and len(report["candidates"]) == 5
                and set(rendered[0]["exports"]) == {"html", "md"}
                and len(report["evidence_checks"]) == references
                and all(check["source_status"] == "verified" for check in report["evidence_checks"]),
                "The uploaded case must reach the same candidate, verify its fixed sources and render both exports.")
        wrapped = git_read(xv6_repo, "archive", "--format=zip", "--prefix=xv6-riscv-main/", XV6_COMMIT, "kernel")
        response = client.post("/?view=comparison", data={
            "source_zip": (BytesIO(wrapped), "wrapped.zip"), "query": QUERY,
        })
        require(response.status_code == 200 and len(rendered) == 3, "The wrapped upload failed.")
        other = rendered[2]["report"]

        def matches(result):
            return [(p["new_symbol"], p["historical_symbol"], p["match"], p["verification_status"])
                    for p in result["comparison"]["function_comparison"]]

        require(other["historical_project"] == report["historical_project"]
                and other["comparison"]["module_comparison"] == report["comparison"]["module_comparison"]
                and matches(other) == matches(report)
                and len(other["evidence_checks"]) == references
                and all(check["source_status"] == "verified" for check in other["evidence_checks"]),
                "An archive wrapper changed the selected project, module counts, function pairs or source checks.")
        invalid = BytesIO()
        with ZipFile(invalid, "w") as invalid_zip:
            invalid_zip.writestr("../outside.c", "int example(void) { return 0; }")
        invalid.seek(0)
        rejected = client.post("/?view=comparison", data={"source_zip": (invalid, "invalid.zip")})
        require(rejected.status_code == 422, "The ZIP importer did not reject an invalid source path.")
    return {"source_verified": references, "repeatable_report": True, "wrapper_invariant": True,
            "invalid_path_rejected": True}


def run_case(history: KernPrismLoader, xv6_repo: Path, oskernel_repo: Path, staging: Path, *, require_model=False) -> None:
    catalog = {(row["project_id"], row["commit_sha"]) for row in history.catalog()}
    require(history.format_version == "a7.2" and (OSKERNEL, OSKERNEL_COMMIT) in catalog,
            "The restored A7.2 dataset must contain the fixed OSKernel2021-404 snapshot.")
    require(all(project != XV6 for project, _ in catalog), "xv6 must be external to the historical dataset.")

    index = staging / "xv6-index"
    subprocess.run([
        sys.executable, str(Path(__file__).with_name("index_c_project.py")),
        "--repo", str(xv6_repo), "--commit", XV6_COMMIT, "--project-id", XV6,
        "--project-name", "MIT xv6 RISC-V", "--architecture", "RISC-V", "--source-prefix", "kernel",
        "--repository-url", "https://github.com/mit-pdos/xv6-riscv", "--output", str(index),
    ], check=True)
    incoming = KernPrismLoader(index)
    new = incoming.load_bundle(XV6, XV6_COMMIT)
    old = history.load_bundle(OSKERNEL, OSKERNEL_COMMIT)
    require(bool(new.files and new.functions and new.call_edges), "The external import is missing parsed records.")

    comparison = compare_projects(
        history, incoming, XV6, commit_sha=XV6_COMMIT, query=QUERY,
        new_source_repo=xv6_repo, historical_source_repo=oskernel_repo,
    )
    report = ComparisonReport.model_validate(comparison["comparison"])
    candidates = [row["project_id"] for row in comparison["candidates"]]
    require(len(candidates) == len(set(candidates)) == 5 and candidates[0] == OSKERNEL and XV6 not in candidates,
            "Expected five distinct candidates with OSKernel2021-404 first and xv6 excluded.")
    require(comparison["historical_project"]["commit_sha"] == OSKERNEL_COMMIT,
            "The selected historical snapshot differs from the fixed acceptance input.")
    require(bool(report.architecture_comparison and report.module_comparison and report.function_comparison),
            "The report must contain architecture, module and function comparisons.")
    source_counts = Counter(check["source_status"] for check in comparison["evidence_checks"])
    for pair in report.function_comparison:
        indices = pair.get("evidence_indices", [])
        require(isinstance(indices, list) and len(indices) == 2
                and all(type(i) is int and 0 <= i < len(report.evidence) for i in indices)
                and [(report.evidence[i].project_id, report.evidence[i].symbol) for i in indices] ==
                    [(XV6, pair["new_symbol"]), (OSKERNEL, pair["historical_symbol"])],
                "A function pair is missing its two source coordinates.")
    require(source_counts == {"verified": len(report.evidence)}, "Every source reference must be verified.")
    measured = {p["new_symbol"]: p["behavior_example"] for p in report.function_comparison if p.get("behavior_example")}
    require({k: (len(v["cases"]), v["different"]) for k, v in measured.items()}
            == {"memcmp": (12, 2), "memmove": (8, 6)}, "Expected both pinned host test records.")

    index_only, index_checks = verify_comparison(report, ReportEvidenceValidator(new), ReportEvidenceValidator(old))
    require(not any("behavior_example" in p for p in index_only.function_comparison),
            "Unverified source cannot inherit host test results.")
    require(all(check.index_status == "matched" and check.source_status == "unavailable" for check in index_checks)
            and all(item.evidence_status == "needs_review" for item in index_only.evidence),
            "Index-only evidence must remain pending when fixed source blobs are unavailable.")
    original = report.evidence[0]
    invalid = original.model_copy(update={"symbol": f"{original.symbol}__acceptance_invalid"})
    altered = report.model_copy(update={"evidence": [invalid, *report.evidence[1:]]})
    altered_report, altered_checks = verify_comparison(
        altered, ReportEvidenceValidator(new, xv6_repo), ReportEvidenceValidator(old, oskernel_repo),
    )
    require(altered_checks[0].claim_status == "unsupported"
            and altered_report.function_comparison[0]["verification_status"] == "unsupported",
            "The source verification failed to reject an altered symbol.")
    print(f"Comparison sources verified: {len(report.evidence)}; index-only and altered-symbol controls passed", flush=True)

    config = LLMConfig.from_env()
    description = describe_project(old, LLMClient(config), evidence_limit=8, source_repo=oskernel_repo, indexed_details=True)
    description_verified = sum(ref.evidence_status == "verified" for ref in description.evidence)
    require(bool(description.overview.strip() and description.modules and description.key_functions
                 and description.development_history and description_verified == len(description.evidence) == 8),
            "The generated description must include an overview, indexed details and verified source references.")
    if require_model:
        require(description.overview_source == MODEL_OVERVIEW_SOURCE,
                "Model-backed acceptance requested, but the description used the index fallback.")

    app = create_app(history, incoming, xv6_repo, oskernel_repo)
    upload = check_upload(app, xv6_repo, len(report.evidence))
    with app.app_context():
        exports = render_comparison_exports(comparison)
        description_exports = render_description_exports(description.model_dump(), old.project.model_dump())
    for extension, body in description_exports.items():
        content = unescape(body)
        if extension == "md":
            content = content.replace("\\", "")
        require(OSKERNEL_COMMIT in content and all(
            f"{ref.file_path}:{ref.start_line}–{ref.end_line}" in content for ref in description.evidence
        ), f"The {extension} description is missing a fixed-source coordinate.")
    for extension, body in exports.items():
        content = unescape(body)
        if extension == "md":
            content = content.replace("\\", "")  # Markdown escapes punctuation in source paths.
        if any(pair["verification_status"] == "needs_review" for pair in report.function_comparison):
            require("职责配对待复核" in content, f"The {extension} export dropped the pairing review status.")
        require(XV6_COMMIT in content and OSKERNEL_COMMIT in content,
                f"The {extension} export dropped a fixed commit.")
        require("AABCDF" in content and "固定样本实测" in content,
                f"The {extension} export dropped a host test result.")
        for ref in report.evidence:
            coordinates = f"{ref.project_id} · {ref.file_path}:{ref.start_line}–{ref.end_line}"
            require(coordinates in content, f"The {extension} export dropped {coordinates}.")

    reports = staging / "reports"
    reports.mkdir()
    write_json(reports / "description.json", description.model_dump())
    write_json(reports / "comparison.json", comparison)
    for extension, body in exports.items():
        (reports / f"comparison.{extension}").write_text(body, encoding="utf-8")
    for extension, body in description_exports.items():
        (reports / f"description.{extension}").write_text(body, encoding="utf-8")
    result = {
        "status": "passed",
        "inputs": {
            "dataset": history.format_version,
            "historical_snapshots": len(catalog),
            "external_snapshot": {"project_id": XV6, "commit_sha": XV6_COMMIT},
            "selected_snapshot": {"project_id": OSKERNEL, "commit_sha": OSKERNEL_COMMIT},
        },
        "import": {"files": len(new.files), "functions": len(new.functions), "calls": len(new.call_edges)},
        "description": {"model": config.model, "overview_source": description.overview_source,
                        "references": len(description.evidence), "source_verified": description_verified,
                        "exports": ["description.html", "description.md"]},
        "comparison": {
            "query": QUERY, "ranked_candidates": candidates, "module_categories": len(report.module_comparison),
            "function_pairs": len(report.function_comparison), "source_verified": source_counts["verified"],
            "pair_statuses": dict(Counter(item["verification_status"] for item in report.function_comparison)),
            "fixed_host_cases": {k: {"cases": len(v["cases"]), "different": v["different"]} for k, v in measured.items()},
        },
        "verification_controls": {
            "index_only_pending_references": sum(ref.evidence_status == "needs_review" for ref in index_only.evidence),
            "altered_symbol": altered_checks[0].claim_status,
        },
        "exports": ["comparison.html", "comparison.md"],
        "web_upload": upload,
    }
    write_json(reports / "acceptance.json", result)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the fixed xv6 and A7.2 system acceptance case.")
    parser.add_argument("--data-root", type=Path, default=Path("kernprism_a7_2_data"))
    parser.add_argument("--xv6-repo", type=Path, required=True)
    parser.add_argument("--oskernel-repo", type=Path, required=True)
    parser.add_argument("--require-model", action="store_true", help="Require the local model to select the description overview.")
    parser.add_argument("--output", type=Path, default=Path("data/reports/system-acceptance"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(message)s")
    logging.getLogger("osinsight.agents.llm_client").setLevel(logging.INFO)
    try:
        if args.output.exists():
            raise FileExistsError(f"Select a new report directory: {args.output}")
        history = KernPrismLoader(args.data_root)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="cyan-horn-acceptance-", dir=args.output.parent) as directory:
            staging = Path(directory)
            run_case(history, args.xv6_repo, args.oskernel_repo, staging, require_model=args.require_model)
            (staging / "reports").rename(args.output)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Acceptance failed: {error}\n")
    print(f"Acceptance passed. Reports: {args.output.resolve()}")


if __name__ == "__main__":
    main()
