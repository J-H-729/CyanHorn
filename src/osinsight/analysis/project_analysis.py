from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from ..data import ProjectBundle


MODULE_RULES = (
    ("architecture", ("arch", "riscv", "aarch", "x86", "platform")),
    ("memory", ("memory", "mm", "vm", "page", "alloc")),
    ("process", ("proc", "process", "sched", "task", "thread")),
    ("filesystem", ("fs", "file", "inode", "vfs", "dir")),
    ("drivers", ("driver", "device", "uart", "virtio", "plic")),
    ("interrupts", ("trap", "interrupt", "irq", "syscall")),
    ("network", ("net", "tcp", "udp", "socket")),
    ("tests", ("test", "tests")),
    ("user", ("user", "shell", "app")),
)


def module_name(path: str | None) -> str:
    normalized = (path or ".").replace("\\", "/").strip("/").lower()
    if normalized in {"", "."}:
        return "root"
    parts = normalized.split("/")
    for category, keywords in MODULE_RULES:
        if any(keyword == part or keyword in part for part in parts for keyword in keywords):
            return category
    return parts[0]


def summarize_bundle(bundle: ProjectBundle) -> dict[str, Any]:
    module_functions: Counter[str] = Counter()
    module_files: dict[str, set[str]] = defaultdict(set)
    for function in bundle.functions:
        module = module_name(function.module_path or function.file_path)
        module_functions[module] += 1
        module_files[module].add(function.file_path)

    statistics = bundle.graph_statistics or {}
    call_site_count = statistics.get("call_site_count")
    if call_site_count is None:
        call_site_count = len(bundle.call_edges)
    internal_edge_count = statistics.get("edge_count")
    if internal_edge_count is None:
        internal_edge_count = len({
            (edge.caller_id, edge.callee_id)
            for edge in bundle.call_edges
            if edge.resolution == "resolved" and edge.callee_id
        })

    resolution_counts = Counter(edge.resolution for edge in bundle.call_edges)
    caller_counts = Counter(edge.caller_id for edge in bundle.call_edges)
    callee_counts = Counter(edge.callee_id for edge in bundle.call_edges if edge.callee_id)
    key_functions = [
        {"function_id": function_id, "call_sites": count}
        for function_id, count in (caller_counts + callee_counts).most_common(20)
    ]
    commit_dates = sorted(
        str(commit.get("commit_date"))
        for commit in bundle.commits
        if commit.get("commit_date")
    )
    inserted = sum(commit.get("insertions") or 0 for commit in bundle.commits)
    deleted = sum(commit.get("deletions") or 0 for commit in bundle.commits)
    context_resolution = Counter(
        record.get("resolution") or "unknown" for record in bundle.context_calls
    )
    context_activation = Counter(
        record.get("activation") or "unknown" for record in bundle.context_calls
    )
    return {
        "project": bundle.project.model_dump(),
        "architecture": {
            "base_kernel": bundle.project.base_kernel,
            "target_architecture": bundle.project.architecture,
            "languages": bundle.project.language,
        },
        "modules": [
            {
                "name": name,
                "function_count": module_functions[name],
                "file_count": len(module_files[name]),
            }
            for name in sorted(module_functions)
        ],
        "key_functions": key_functions,
        "call_graph": {
            "call_site_count": call_site_count,
            "internal_edge_count": internal_edge_count,
            "resolution_counts": dict(resolution_counts),
        },
        "technical_evolution": {
            "commit_count": len(bundle.commits),
            "first_commit_date": commit_dates[0] if commit_dates else None,
            "last_commit_date": commit_dates[-1] if commit_dates else None,
            "insertions": inserted,
            "deletions": deleted,
        },
        "source_inventory": {
            "file_count": len(bundle.files),
            "struct_count": len(bundle.structs),
            "function_count": len(bundle.functions),
        },
        "build_context": {
            "status": (bundle.build_coverage or {}).get("status"),
            "evidence_rows": len(bundle.build_evidence),
            "context_call_records": len(bundle.context_calls),
            "resolution_counts": dict(context_resolution),
            "activation_counts": dict(context_activation),
        },
    }


def group_build_contexts(bundle: ProjectBundle) -> list[dict[str, Any]]:
    """Group call-site evidence within each frozen build configuration."""
    calls_by_context: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in bundle.context_calls:
        evidence = record.get("evidence") or {}
        context_id = evidence.get("context_id")
        if context_id:
            calls_by_context[context_id].append(record)

    contexts = []
    for context_id, calls in sorted(calls_by_context.items()):
        evidence = calls[0]["evidence"]
        contexts.append({
            "id": context_id,
            "target": evidence.get("target"),
            "configuration": evidence.get("configuration"),
            "artifact_kind": evidence.get("artifact_kind"),
            "artifact_sha256": evidence.get("artifact_sha256"),
            "activation_counts": Counter(call.get("activation") or "unknown" for call in calls),
            "verified_bindings": sum(
                call.get("activation") == "active"
                and call.get("resolution") in {"resolved", "resolved_external"}
                and bool((call["evidence"].get("binding") or {}).get("target"))
                for call in calls
            ),
            "calls": calls,
        })
    return contexts


def compare_bundles(left: ProjectBundle, right: ProjectBundle) -> dict[str, Any]:
    left_summary = summarize_bundle(left)
    right_summary = summarize_bundle(right)
    left_modules = {item["name"]: item for item in left_summary["modules"]}
    right_modules = {item["name"]: item for item in right_summary["modules"]}
    left_functions = {function.function_name for function in left.functions}
    right_functions = {function.function_name for function in right.functions}
    left_hashes = {function.code_hash for function in left.functions if function.code_hash}
    right_hashes = {function.code_hash for function in right.functions if function.code_hash}
    function_union = left_functions | right_functions
    hash_union = left_hashes | right_hashes
    module_rows = []
    for module in sorted(left_modules.keys() | right_modules.keys()):
        in_left = module in left_modules
        in_right = module in right_modules
        module_rows.append({
            "module": module,
            "left_present": in_left,
            "right_present": in_right,
            "left_counts": left_modules.get(module),
            "right_counts": right_modules.get(module),
            "status": "shared" if in_left and in_right else "left_only" if in_left else "right_only",
        })
    differences = [row for row in module_rows if row["status"] != "shared"]
    return {
        "left_project_id": left.project.project_id,
        "right_project_id": right.project.project_id,
        "architecture_comparison": {
            "base_kernel": [left.project.base_kernel, right.project.base_kernel],
            "architecture": [left.project.architecture, right.project.architecture],
            "language": [left.project.language, right.project.language],
        },
        "module_comparison": module_rows,
        "function_similarity": {
            "shared_count": len(left_functions & right_functions),
            "union_count": len(function_union),
            "jaccard": len(left_functions & right_functions) / len(function_union) if function_union else 0.0,
        },
        "code_similarity": {
            "shared_hash_count": len(left_hashes & right_hashes),
            "union_hash_count": len(hash_union),
            "jaccard": len(left_hashes & right_hashes) / len(hash_union) if hash_union else 0.0,
        },
        "history_comparison": {
            "left": left_summary["technical_evolution"],
            "right": right_summary["technical_evolution"],
        },
        "differences": differences,
        "potential_novelty": [
            {"module": row["module"], "status": "needs_review"}
            for row in differences
            if row["status"] == "right_only"
        ],
    }

