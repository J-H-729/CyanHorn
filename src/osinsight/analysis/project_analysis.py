from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import PurePosixPath
import re
from typing import Any

from ..data import ProjectBundle
from ..source_paths import auxiliary_source, source_scope


MODULE_RULES = (
    ("architecture", ("arch", "riscv", "aarch", "x86", "platform")),
    ("memory", ("memory", "mm", "vm", "page", "alloc")),
    ("process", ("proc", "process", "sched", "task", "thread")),
    ("filesystem", ("fs", "file", "inode", "vfs", "dir", "fat32", "ext4")),
    ("drivers", ("driver", "device", "uart", "virtio", "plic")),
    ("interrupts", ("trap", "interrupt", "irq", "syscall")),
    ("network", ("net", "tcp", "udp", "socket")),
    ("tests", ("test", "tests")),
    ("user", ("user", "shell", "app")),
)


@lru_cache(maxsize=32768)
def module_name(path: str | None) -> str:
    normalized = (path or ".").replace("\\", "/").strip("/").lower()
    if normalized in {"", "."}:
        return "root"
    scope = source_scope(normalized)
    if scope != "project":
        return scope
    parts = normalized.split("/")
    # Archive names (e.g. xv6-riscv-main) say nothing about the module below them.
    for i, part in enumerate(parts[:-1]):
        if part in {"kernel", "os", "src", "arch", "drivers", "lib", "libs", "include"}:
            parts = parts[i:]
            break
    tokens = set(re.findall(r"[a-z0-9]+", "/".join(parts)))
    for category, keywords in MODULE_RULES:
        if any(word in tokens if len(word) <= 2 else any(word in part for part in parts) for word in keywords):
            return category
    return parts[0]


def _commit_time(date: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(date.replace("Z", "+00:00"))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _history_examples(commits: list[dict]) -> list[dict]:
    changes = []
    for commit in commits:
        if not commit.get("commit_sha") or not commit.get("commit_date") or commit.get("diff_status") != "available":
            continue
        sources = []
        for item in commit.get("changed_files") or []:
            path = item.get("file_path", "")
            if (item.get("is_binary") or PurePosixPath(path).suffix.lower() not in {".rs", ".c", ".h", ".s", ".cpp"}
                    or auxiliary_source(path) or not (item.get("insertions") or item.get("deletions"))):
                continue
            sources.append(item)
        if sources:
            example = max(sources, key=lambda row: ((row.get("insertions") or 0) + (row.get("deletions") or 0),
                                                    row["file_path"]))
            changes.append({"commit_sha": commit["commit_sha"], "date": commit["commit_date"],
                            "file_path": example["file_path"], "insertions": example["insertions"],
                            "deletions": example["deletions"], "diff_parent": commit.get("diff_parent")})
    changes.sort(key=lambda row: (_commit_time(row["date"]), row["commit_sha"]))
    if len(changes) <= 3:
        return changes
    return [changes[0], changes[len(changes) // 2], changes[-1]]


def summarize_bundle(bundle: ProjectBundle) -> dict[str, Any]:
    module_functions: Counter[str] = Counter()
    module_files: dict[str, set[str]] = defaultdict(set)
    for function in bundle.functions:
        module = module_name(function.file_path if auxiliary_source(function.file_path)
                             else function.module_path or function.file_path)
        module_functions[module] += 1
        module_files[module].add(function.file_path)

    resolution_counts = Counter(edge.resolution for edge in bundle.call_edges)
    caller_counts = Counter(edge.caller_id for edge in bundle.call_edges)
    callee_counts = Counter(edge.callee_id for edge in bundle.call_edges if edge.callee_id)
    key_functions = [
        {"function_id": function_id, "call_sites": count}
        for function_id, count in (caller_counts + callee_counts).most_common(20)
    ]
    commit_dates = sorted((
        str(commit.get("commit_date"))
        for commit in bundle.commits
        if commit.get("commit_date")
    ), key=_commit_time)
    inserted = [commit["insertions"] for commit in bundle.commits if commit.get("insertions") is not None]
    deleted = [commit["deletions"] for commit in bundle.commits if commit.get("deletions") is not None]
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
            "edge_count": len(bundle.call_edges),
            "resolution_counts": dict(resolution_counts),
        },
        "technical_evolution": {
            "commit_count": len(bundle.commits),
            "first_commit_date": commit_dates[0] if commit_dates else None,
            "last_commit_date": commit_dates[-1] if commit_dates else None,
            "insertions": sum(inserted) if inserted else None,
            "deletions": sum(deleted) if deleted else None,
            "diff_commit_count": sum(commit.get("diff_status") == "available" for commit in bundle.commits),
            "milestones": _history_examples(bundle.commits),
            "scope": bundle.commits[0].get("scope") if bundle.commits else None,
        },
        "source_inventory": {
            "file_count": len(bundle.files),
            "auxiliary_functions": sum(auxiliary_source(fn.file_path) for fn in bundle.functions),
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


def compare_bundles(left: ProjectBundle, right: ProjectBundle) -> dict[str, Any]:
    left_summary = summarize_bundle(left)
    right_summary = summarize_bundle(right)
    left_modules = {item["name"]: item for item in left_summary["modules"]}
    right_modules = {item["name"]: item for item in right_summary["modules"]}
    def project_sets(bundle):
        functions = [f for f in bundle.functions if not auxiliary_source(f.file_path)
                     and f.parse_status in (None, "ok") and f.start_line <= f.end_line]
        return {f.function_name for f in functions}, {f.code_hash for f in functions if f.code_hash}

    left_functions, left_hashes = project_sets(left)
    right_functions, right_hashes = project_sets(right)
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
            if row["status"] == "right_only" and row["module"] not in {"dependencies", "tests", "build"}
        ],
    }

