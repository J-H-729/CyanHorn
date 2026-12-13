from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from .agents import ComparisonAgent, LLMClient, LLMConfig
from .analysis import build_comparison_report, summarize_bundle
from .analysis.project_comparison import retrieval_symbols
from .data import KernPrismLoader, ProjectBundle
from .data.recovery_evidence import dependency_evidence
from .retrieval import BM25Index, SearchResult
from .source_paths import auxiliary_source
from .verification import ReportEvidenceValidator, verify_comparison


def _comparison_query(bundle: ProjectBundle, index: BM25Index | None = None) -> str:
    summary = summarize_bundle(bundle)
    metadata = [bundle.project.base_kernel, bundle.project.architecture, *bundle.project.language]
    modules = sorted((row for row in summary["modules"] if row["name"] not in {"dependencies", "tests", "build"}),
                     key=lambda row: -row["function_count"])
    return " ".join(
        [value for value in metadata if value and value.strip().casefold() != "unknown"]
        + [row["name"] for row in modules[:6]]
        + (index.distinctive_function_names(retrieval_symbols(bundle)) if index is not None else [])
    )


def rank_candidates(index: BM25Index, bundle: ProjectBundle, query: str, *, automatic: bool = True):
    """Rank distinct snapshots by non-auxiliary exact evidence, breaking ties with BM25."""
    hashes = {fn.code_hash for fn in bundle.functions if fn.code_hash and fn.parse_status in (None, "ok")
              and fn.start_line <= fn.end_line and not auxiliary_source(fn.file_path)}
    ranked: list[tuple[SearchResult, int]] = []
    for hit in index.search(query, limit=len(index.documents), include_zero=automatic):
        shared = len(hashes.intersection(hit.document.get("function_hashes", ())))
        if hit.score or shared:
            ranked.append((hit, shared))
    # A lone common helper in a larger submission is weak evidence. Keep user queries lexical.
    ranked.sort(key=lambda item: (item[1] if automatic and (item[1] >= 2 or len(hashes) == 1) else 0,
                                  item[0].score), reverse=True)
    best = {}
    for hit, shared in ranked:
        best.setdefault(hit.document_id, (hit, shared))
    return list(best.values()), len(hashes)


def compare_projects(
    history: KernPrismLoader,
    incoming: KernPrismLoader,
    project_id: str,
    *,
    commit_sha: str | None = None,
    query: str | None = None,
    historical_project_id: str | None = None,
    historical_commit_sha: str | None = None,
    candidate_limit: int = 5,
    pair_limit: int = 8,
    new_source_repo: Path | None = None,
    historical_source_repo: Path | None = None,
    historical_source_root: Path | None = None,
    with_llm: bool = False,
    recovery_manifest: Path | None = None,
) -> dict[str, Any]:
    if candidate_limit < 1:
        raise ValueError("candidate_limit must be positive")
    entries = [
        entry for entry in incoming.catalog()
        if entry["project_id"] == project_id and (not commit_sha or entry["commit_sha"] == commit_sha)
    ]
    if len(entries) != 1:
        raise ValueError("select exactly one input snapshot using --project-id and, if needed, --commit-sha")
    new = incoming.load_bundle(project_id, entries[0]["commit_sha"])
    documents = [doc for doc in history.comparison_documents if doc["project_id"] != new.project.project_id]
    index = BM25Index(documents)
    automatic = query is None
    query = query if query is not None else _comparison_query(new, index)
    ranked, hash_count = rank_candidates(index, new, query, automatic=automatic)
    candidates = ranked[:candidate_limit]
    if historical_project_id:
        matches = [document for document in documents if document["project_id"] == historical_project_id
                   and (not historical_commit_sha or document["commit_sha"] == historical_commit_sha)]
        if len(matches) != 1:
            raise ValueError("choose a distinct historical project and its exact snapshot")
        selected = matches[0]
    elif candidates:
        selected = candidates[0][0].document
    else:
        raise ValueError("no historical candidate matched; provide technical search terms with --query")

    old = history.load_bundle(selected["project_id"], selected["commit_sha"])
    historical_source_root = historical_source_root or history.default_source_root()
    known_input = any(row["project_id"] == project_id and row["commit_sha"] == new.project.commit_sha
                      for row in history.catalog())
    new_validator = ReportEvidenceValidator(new, new_source_repo, source_root=historical_source_root if known_input else None)
    old_validator = ReportEvidenceValidator(old, historical_source_repo, source_root=historical_source_root)
    comparison = build_comparison_report(
        new, old, pair_limit=pair_limit,
        read_new_definition=new_validator.verified_fragment if new_validator.source_repos else None,
        read_historical_definition=old_validator.verified_fragment if old_validator.source_repos else None,
        new_module_helper=new_validator.module_helpers.resolve,
        historical_module_helper=old_validator.module_helpers.resolve,
    )
    comparison, checks = verify_comparison(comparison, new_validator, old_validator)
    output = {
        "new_project": new.project.model_dump(),
        "historical_project": old.project.model_dump(),
        "query": query,
        "ranking": "project_hashes_then_bm25" if automatic else "bm25",
        "manual_selection": bool(historical_project_id),
        "query_hash_count": hash_count,
        "candidates": [
            {
                "project_id": result.document_id,
                "project_name": result.document["project_name"],
                "commit_sha": result.document["commit_sha"],
                "score": result.score,
                "shared_hashes": shared,
            }
            for result, shared in candidates
        ],
        "comparison": comparison.model_dump(),
        "evidence_checks": [asdict(check) for check in checks],
        "evidence_notes": [
            "Each pair contains zero-based evidence indices in new-project, historical-project order. "
            "Use the project's repository URL and fixed commit with the indexed file and line range.",
            "The evidence_checks array follows evidence order and gives separate index, source and claim results.",
            "Module labels are inferred from paths and cover parsed functions. "
            "Shared project hashes exclude auxiliary paths. Full-snapshot overlap is reported separately. "
            "Same-name and module pairs require source review before drawing functional conclusions.",
        ],
    }
    recoveries = {}
    for side, project in (("new", new.project), ("historical", old.project)):
        facts = dependency_evidence(project.project_id, project.commit_sha, recovery_manifest)
        if facts:
            recoveries[side] = facts
    if recoveries:
        output["dependency_recovery"] = recoveries
    if with_llm:
        try:
            config = LLMConfig.from_env()
            summary = ComparisonAgent(LLMClient(config)).summarize_comparison(comparison)
            output["llm_summary"] = {"model": config.model, "status": "model_selected", "text": summary}
        except (OSError, RuntimeError, ValueError):
            output["llm_summary"] = {"status": "unavailable", "text": "模型导读暂不可用。下列结果来自索引和固定源码核验。"}

    return output
