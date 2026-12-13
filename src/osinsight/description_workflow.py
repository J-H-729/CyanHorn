from collections import Counter
from pathlib import Path

from .agents import DescriptionAgent, LLMClient, LLMConfig
from .agents.description_agent import select_indexed_facts
from .analysis import summarize_bundle
from .analysis.project_analysis import auxiliary_source, module_name
from .data import KernPrismLoader, ProjectBundle
from .data.recovery_evidence import dependency_evidence
from .schemas import DescriptionReport, EvidenceRef
from .verification import ReportEvidenceValidator


MODEL_OVERVIEW_SOURCE = "模型从已核实的中文事实中选取"


def _source_examples(bundle, limit):
    calls = Counter(edge.caller_id for edge in bundle.call_edges)
    calls.update(edge.callee_id for edge in bundle.call_edges if edge.callee_id)
    candidates = sorted(
        (fn for fn in bundle.functions if fn.parse_status in {None, "ok"} and fn.start_line <= fn.end_line),
        key=lambda fn: (auxiliary_source(fn.file_path), not bool(fn.code_hash),
                        not bool({"kernel", "os"} & set(Path(fn.file_path).parts)), fn.file_path.endswith(".h"),
                        -calls[fn.function_id], fn.file_path, fn.start_line),
    )
    selected = []
    files, modules, ids = set(), set(), set()
    for auxiliary in (False, True):
        group = [fn for fn in candidates if auxiliary_source(fn.file_path) == auxiliary]
        for diversity in ("module", "file", "any"):
            for fn in group:
                if len(selected) >= limit:
                    return selected
                module = module_name(fn.module_path or fn.file_path)
                if (fn.function_id in ids or (diversity == "module" and module in modules)
                        or (diversity != "any" and fn.file_path in files)):
                    continue
                selected.append((fn, calls[fn.function_id]))
                ids.add(fn.function_id)
                files.add(fn.file_path)
                modules.add(module)
    return selected


def describe_project(
    bundle: ProjectBundle, llm: LLMClient | None = None, evidence_limit: int = 20, source_repo: Path | None = None,
    *, indexed_details: bool = False, source_root: Path | None = None, recovery_manifest: Path | None = None,
) -> DescriptionReport:
    if evidence_limit < 0:
        raise ValueError("evidence_limit must be nonnegative")
    summary = summarize_bundle(bundle)
    validator = ReportEvidenceValidator(bundle, source_repo, source_root=source_root)
    if not indexed_details:
        evidence = KernPrismLoader.bundle_evidence(bundle)[:evidence_limit]
        project_info = summary.pop("project")
        project_info.update(summary)
        report = DescriptionAgent(llm or LLMClient(LLMConfig.from_env())).run(project_info, evidence)
        if report.project_id != bundle.project.project_id:
            raise ValueError("Description belongs to a different project")
        return report.model_copy(update={"commit_sha": bundle.project.commit_sha, "evidence": [
            ref.model_copy(update={"evidence_status": validator.check(ref).claim_status}) for ref in report.evidence
        ]})

    project = bundle.project
    refs, key_functions = [], []
    selected_ids = {}
    for fn, count in _source_examples(bundle, evidence_limit):
        ref = EvidenceRef(project_id=project.project_id, file_path=fn.file_path, symbol=fn.function_name,
                          start_line=fn.start_line, end_line=fn.end_line, claim=f"Function {fn.function_name} is defined here")
        refs.append(ref.model_copy(update={"evidence_status": validator.check(ref).claim_status}))
        key_functions.append({"symbol": fn.function_name, "file_path": fn.file_path, "call_sites": count})
        selected_ids[fn.function_id] = len(refs) - 1
    details = validator.describe_verified({i: ref for i, ref in enumerate(refs) if ref.evidence_status == "verified"})
    targets = {fn.function_id: fn for fn in bundle.functions}
    for edge in bundle.call_edges:
        i = selected_ids.get(edge.caller_id)
        target = targets.get(edge.callee_id)
        if (i not in details or edge.resolution != "resolved" or target is None or not edge.start_line
                or (edge.project_id, edge.commit_sha) != (project.project_id, project.commit_sha)
                or (target.project_id, target.commit_sha) != (project.project_id, project.commit_sha)
                or not refs[i].start_line <= edge.start_line <= refs[i].end_line):
            continue
        paths = details[i].setdefault("resolved_calls", [])
        if len(paths) < 2 and not any(row["target_id"] == target.function_id for row in paths):
            paths.append({"line": edge.start_line, "target_id": target.function_id, "symbol": target.function_name,
                          "file_path": target.file_path, "target_line": target.start_line})
    facts = []
    if project.architecture and project.architecture.lower() != "unknown":
        facts.append(f"项目记录的目标架构为 {project.architecture}。")
    if project.language:
        facts.append(f"项目元数据记录的语言有{'、'.join(project.language)}。")
    facts.extend([f"该快照的索引记录了 {len(bundle.functions)} 个函数定义和 {len(bundle.structs)} 个结构体。",
                  f"静态分析记录了 {len(bundle.call_edges)} 处调用，其中 "
                  f"{summary['call_graph']['resolution_counts'].get('resolved', 0)} 处解析到具体目标。"])
    source_fact = None
    if details:
        i = next((i for i, detail in details.items() if detail.get("resolved_calls")), next(iter(details)))
        detail = details[i]
        if calls := detail.get("resolved_calls"):
            locations = "、".join(f"第 {call['line']} 行的 {call['symbol']}" for call in calls)
            source_fact = f"静态索引显示，{refs[i].file_path} 中的 {refs[i].symbol} 调用了{locations}。"
        else:
            source_fact = f"在 {refs[i].file_path} 中，已核验 {refs[i].symbol} 的定义。{detail['summary']}"
    elif refs:
        source_fact = f"索引在 {refs[0].file_path} 第 {refs[0].start_line} 行记录了 {refs[0].symbol}，定义仍待核验。"
    if source_fact:
        facts.append(source_fact)
    try:
        overview = select_indexed_facts(llm or LLMClient(LLMConfig.from_env()), facts)
        if source_fact and source_fact not in overview:
            overview += source_fact
        overview_source = MODEL_OVERVIEW_SOURCE
    except (ValueError, RuntimeError, OSError):
        overview = facts[0] + facts[-1]
        overview_source = "索引自动摘要（模型不可用或未返回有效选择）"
    return DescriptionReport(
        project_id=project.project_id, commit_sha=project.commit_sha, overview=overview, overview_source=overview_source,
        architecture=project.architecture or "unknown", modules=summary["modules"],
        key_functions=key_functions, development_history=[summary["technical_evolution"]],
        source_details=[{"evidence_index": i, **detail} for i, detail in details.items()], evidence=refs,
        dependency_recovery=dependency_evidence(project.project_id, project.commit_sha, recovery_manifest),
    )
