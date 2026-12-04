from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from ..data import ProjectBundle
from ..schemas import ComparisonReport, EvidenceRef, FunctionInfo
from .project_analysis import compare_bundles, module_name


def _normalized_values(value: str | list[str] | None) -> set[str]:
    values = [value] if isinstance(value, str) else value or []
    return {word.strip().casefold() for word in values} - {"", "unknown"}


def _metadata_comparison(
    new: str | list[str] | None, historical: str | list[str] | None,
) -> dict[str, Any]:
    left, right = _normalized_values(new), _normalized_values(historical)
    status = "insufficient_evidence"
    if left and right:
        status = "same" if left == right else "different"
    return {"new": new, "historical": historical, "status": status}


def _architecture_targets(value: str) -> dict[str, set[str]]:
    targets: dict[str, set[str]] = defaultdict(set)
    for name in re.split(r"[/,;+]", value.casefold()):
        label = re.sub(r"[\s_-]+", "", name)
        match = re.fullmatch(r"(riscv|loongarch)(32|64)?", label)
        if match:
            family, width = match.groups()
            if width:
                targets[family].add(width)
            else:
                targets.setdefault(family, set())
        elif label:
            targets.setdefault(label, set())
    return targets


def _compare_architecture(new: str | None, historical: str | None) -> dict[str, Any]:
    result = _metadata_comparison(new, historical)
    if result["status"] == "different" and new and historical:
        left, right = _architecture_targets(new), _architecture_targets(historical)
        if left == right:
            result["status"] = "same"
        elif left.keys() == right.keys() and all(
            not left[family] or not right[family] or left[family] == right[family] for family in left
        ):
            result["status"] = "same_families_width_unspecified"
    return result


def _function_module(function: FunctionInfo) -> str:
    return module_name(function.module_path or function.file_path)


def _function_order(function: FunctionInfo) -> tuple[int, str, int, str]:
    return (function.start_line - function.end_line, function.file_path, function.start_line, function.function_id)


def _hash_index(functions: list[FunctionInfo]) -> dict[str, FunctionInfo]:
    representatives: dict[str, FunctionInfo] = {}
    for function in functions:
        if function.code_hash:
            existing = representatives.get(function.code_hash)
            if existing is None or _function_order(function) < _function_order(existing):
                representatives[function.code_hash] = function
    return representatives


def _name_index(functions: list[FunctionInfo]) -> dict[tuple[str, str], list[FunctionInfo]]:
    by_name: dict[tuple[str, str], list[FunctionInfo]] = defaultdict(list)
    for function in functions:
        by_name[(_function_module(function), function.function_name)].append(function)
    return by_name


def _resolved_calls(bundle: ProjectBundle, callers: set[str]) -> dict[str, set[str]]:
    names = {function.function_id: function.function_name for function in bundle.functions}
    calls: dict[str, set[str]] = defaultdict(set)
    for edge in bundle.call_edges:
        if edge.resolution == "resolved" and edge.caller_id in callers and edge.callee_id in names:
            calls[edge.caller_id].add(names[edge.callee_id])
    return calls


def _source_reference(function: FunctionInfo) -> EvidenceRef:
    return EvidenceRef(
        project_id=function.project_id,
        file_path=function.file_path,
        symbol=function.function_name,
        start_line=function.start_line,
        end_line=function.end_line,
        claim=f"The source index records {function.function_name} at this location.",
        evidence_status="verified" if function.parse_status == "ok" else "needs_review",
    )


def _indexed_functions(bundle: ProjectBundle) -> list[FunctionInfo]:
    return [
        function for function in bundle.functions
        if function.parse_status in {None, "ok"} and function.start_line <= function.end_line
    ]


def build_comparison_report(
    new: ProjectBundle, historical: ProjectBundle, *, pair_limit: int = 8,
) -> ComparisonReport:
    """Report observable differences and retain the indexed locations of sampled matches."""
    if pair_limit < 1:
        raise ValueError("pair_limit must be positive")
    baseline = compare_bundles(new, historical)
    architecture = {
        "base_kernel": _metadata_comparison(new.project.base_kernel, historical.project.base_kernel),
        "architecture": _compare_architecture(new.project.architecture, historical.project.architecture),
        "language": _metadata_comparison(new.project.language, historical.project.language),
    }
    modules = [
        {
            "module": row["module"],
            "new": row["left_counts"],
            "historical": row["right_counts"],
            "status": {
                "shared": "shared", "left_only": "new_only", "right_only": "historical_only",
            }[row["status"]],
        }
        for row in baseline["module_comparison"]
    ]

    new_functions = _indexed_functions(new)
    historical_functions = _indexed_functions(historical)
    new_hashes = _hash_index(new_functions)
    historical_hashes = _hash_index(historical_functions)
    shared_hashes = new_hashes.keys() & historical_hashes.keys()
    hash_examples = sorted(shared_hashes, key=lambda key: (_function_order(new_hashes[key]), key))

    new_names = _name_index(new_functions)
    historical_names = _name_index(historical_functions)
    name_pairs = [
        (new_names[key][0], historical_names[key][0])
        for key in sorted(new_names.keys() & historical_names.keys())
        if len(new_names[key]) == len(historical_names[key]) == 1
        and (not new_names[key][0].code_hash or new_names[key][0].code_hash != historical_names[key][0].code_hash)
    ]
    new_calls = _resolved_calls(new, {left.function_id for left, _ in name_pairs})
    historical_calls = _resolved_calls(historical, {right.function_id for _, right in name_pairs})
    same_name = [
        (left, right, sorted(new_calls.get(left.function_id, set()) & historical_calls.get(right.function_id, set())))
        for left, right in name_pairs
    ]
    same_name.sort(key=lambda pair: (-len(pair[2]), _function_order(pair[0])))

    evidence: list[EvidenceRef] = []
    functions: list[dict[str, Any]] = []

    def add_pair(left: FunctionInfo, right: FunctionInfo, finding: dict[str, Any]) -> None:
        indices = [len(evidence), len(evidence) + 1]
        evidence.extend((_source_reference(left), _source_reference(right)))
        functions.append({
            "new_symbol": left.function_name,
            "historical_symbol": right.function_name,
            "evidence_indices": indices,
            **finding,
        })

    hash_limit = max((pair_limit + 1) // 2, pair_limit - len(same_name))
    for key in hash_examples[:hash_limit]:
        add_pair(new_hashes[key], historical_hashes[key], {
            "match": "same_code_hash", "status": "hash_match", "code_hash": key,
        })
    for left, right, common_calls in same_name[:pair_limit - len(functions)]:
        add_pair(left, right, {
            "match": "same_name_and_module", "status": "needs_review",
            "module": _function_module(left), "shared_resolved_callee_names": common_calls,
        })

    return ComparisonReport(
        new_project_id=new.project.project_id,
        historical_project_id=historical.project.project_id,
        architecture_comparison=architecture,
        module_comparison=modules,
        function_comparison=functions,
        code_similarity={
            "shared_function_hash_count": len(shared_hashes),
            "new_function_hash_count": len(new_hashes),
            "historical_function_hash_count": len(historical_hashes),
            "unique_same_name_and_module_candidates": len(same_name),
        },
        history_comparison={
            "new": baseline["history_comparison"]["left"],
            "historical": baseline["history_comparison"]["right"],
        },
        differences=[{"dimension": "architecture", "field": field, **row}
                     for field, row in architecture.items() if row["status"] == "different"]
        + [{"dimension": "module", **row} for row in modules if row["status"] != "shared"],
        evidence=evidence,
    )
