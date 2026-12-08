from pathlib import Path

from .agents import DescriptionAgent, LLMClient
from .analysis import summarize_bundle
from .data import KernPrismLoader, ProjectBundle
from .schemas import DescriptionReport, EvidenceRef
from .verification import ReportEvidenceValidator


def describe_project(
    bundle: ProjectBundle, llm: LLMClient, evidence_limit: int = 20, source_repo: Path | None = None,
    *, indexed_details: bool = False, source_root: Path | None = None,
) -> DescriptionReport:
    summary = summarize_bundle(bundle)
    evidence = KernPrismLoader.bundle_evidence(bundle)[:evidence_limit]
    agent = DescriptionAgent(llm)
    if indexed_details:
        project = bundle.project
        overview = agent.summarize_project({
            "project_name": project.project_name,
            "architecture": summary["architecture"],
            "source_inventory": summary["source_inventory"],
            "parsed_module_categories": len(summary["modules"]),
        })
        functions = {function.function_id: function for function in bundle.functions}
        report = DescriptionReport(
            project_id=project.project_id,
            overview=overview,
            architecture=project.architecture or "unknown",
            modules=summary["modules"],
            key_functions=[
                {"symbol": function.function_name, "file_path": function.file_path, "call_sites": item["call_sites"]}
                for item in summary["key_functions"] if (function := functions.get(item["function_id"]))
            ],
            development_history=[summary["technical_evolution"]],
            evidence=[EvidenceRef.model_validate(item) for item in evidence],
        )
    else:
        project_info = summary.pop("project")
        project_info.update(summary)
        report = agent.run(project_info, evidence)
    validator = ReportEvidenceValidator(bundle, source_repo, source_root=source_root)
    return report.model_copy(update={"evidence": [
        ref.model_copy(update={"evidence_status": validator.check(ref).claim_status}) for ref in report.evidence
    ]})
