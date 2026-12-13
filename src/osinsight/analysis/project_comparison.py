from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable
from hashlib import sha256
from pathlib import PurePosixPath
from typing import Any

from ..data import ProjectBundle
from ..schemas import ComparisonReport, EvidenceRef, FunctionInfo
from .function_context import (
    context_evidence, definition, generic_name, generic_name_evidence, opposite_actions, source_context_pairs,
)
from .function_parts import local_helper_calls, part_evidence
from .integer_operations import integer_pairs
from .project_analysis import auxiliary_source, compare_bundles, module_name
from .rounding import RustHelperCall, rounding_files, rounding_groups, rounding_index
from .serial_io import serial_direction


_ModuleHelper = Callable[[FunctionInfo, str], FunctionInfo | RustHelperCall[FunctionInfo] | None]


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
        evidence_status="needs_review",
    )


_GENERIC_CALLS = frozenset("""
    new default clone into from unwrap expect ok err some none push len is_empty iter next
    map get set add sub read write lock unlock acquire release print printf println debug
    info warn trace panic assert memset memcpy malloc free drop as_ref as_mut to_string
""".split())


def _declaration_renames(left, right, read_definition):
    if read_definition is None:
        return []

    def shape(fn):
        if fn.start_byte is None or fn.end_byte is None or not fn.code_hash:
            return None
        size = fn.end_byte - fn.start_byte
        if not 0 < size <= 32768:
            return None
        return PurePosixPath(fn.file_path).suffix, fn.end_line - fn.start_line, size - len(fn.function_name.encode())

    buckets = defaultdict(list)
    for fn in right.values():
        if (key := shape(fn)) is not None:
            buckets[key].append(fn)
    candidates = [(fn, others) for fn in left.values() if (others := buckets.get(shape(fn))) and len(others) <= 12]
    candidates.sort(key=lambda pair: (auxiliary_source(pair[0].file_path), len(pair[1]), _function_order(pair[0])))
    matches = []
    for fn, others in candidates[:256]:
        ref = _source_reference(fn)
        source = read_definition(ref)
        if source is None:
            continue
        signature, brace, body = source.partition(b"{")
        if not brace or re.fullmatch(rb"\s*(?:return\s+)?(?:[\w]+\s*;?)?\s*}\s*", body):
            continue  # Empty bodies and trivial getters are too common to pair on this signal.
        names = list(re.finditer(rb"(?<!\w)" + re.escape(fn.function_name.encode()) + rb"(?=\s*[(<])", signature))
        if len(names) != 1:
            continue
        start, end = names[0].span()
        for other in others:
            if other.function_name == fn.function_name:
                continue
            digest = sha256(source[:start] + other.function_name.encode() + source[end:]).hexdigest()
            if digest == other.code_hash:
                matches.append((fn, other))
    left_count, right_count = defaultdict(int), defaultdict(int)
    for l_fn, r_fn in matches:
        left_count[l_fn.function_id] += 1
        right_count[r_fn.function_id] += 1
    return [(l_fn, r_fn) for l_fn, r_fn in matches if left_count[l_fn.function_id] == right_count[r_fn.function_id] == 1]


def _call_signatures(bundle, functions):
    names = {fn.function_id: fn.function_name for fn in bundle.functions}
    calls = defaultdict(set)
    for edge in bundle.call_edges:
        if edge.caller_id not in functions or edge.reason == "local_binding":
            continue
        spelling = names.get(edge.callee_id) or edge.callee or ""
        # Compare plain identifiers and the terminal name of simple qualified calls.
        match = re.fullmatch(r"(?:[A-Za-z_]\w*(?:::|\.|->))*([A-Za-z_]\w*)", spelling)
        if match and match[1] not in _GENERIC_CALLS:
            calls[edge.caller_id].add(match[1])
    return calls


def retrieval_symbols(bundle: ProjectBundle) -> set[str]:
    functions = {fn.function_id: fn for fn in _indexed_functions(bundle) if not auxiliary_source(fn.file_path)}
    terms = {fn.function_name for fn in functions.values()}
    for calls in _call_signatures(bundle, functions).values():
        terms.update(calls)
    return {name.lower() for name in terms if len(name) >= 4 and name.lower() not in _GENERIC_CALLS}


def _rename_candidates(new, old, left, right, read_left=None, read_right=None):
    left_calls = _call_signatures(new, left)
    right_calls = _call_signatures(old, right)
    postings = defaultdict(list)
    for key, calls in right_calls.items():
        for name in calls:
            postings[name].append(key)
    frequency = defaultdict(int)
    for calls in left_calls.values():
        for name in calls:
            frequency[name] += 1
    scored = []
    for key, calls in left_calls.items():
        counts = defaultdict(int)
        for name in calls:
            if frequency[name] <= 8 and len(postings[name]) <= 8:
                for other in postings[name]:
                    counts[other] += 1
        for other, rare_count in counts.items():
            if rare_count < 2:
                continue
            if serial_direction(left[key].function_name) and serial_direction(right[other].function_name):
                continue  # Character I/O aliases need direction and data-transfer evidence.
            common = calls & right_calls[other]
            overlap = len(common) / len(calls | right_calls[other])
            # A matching enter/exit pair around work is a single protocol, even when both
            # endpoints have rare names. It cannot by itself identify what happened between them.
            if overlap >= 0.6 and not _only_boundary_calls(common):
                scored.append(((overlap, rare_count), key, other, sorted(common)))

    # A tie in either direction is ambiguous, even if it occurs in another file.
    by_left, by_right = defaultdict(list), defaultdict(list)
    for score, key, other, _ in scored:
        by_left[key].append(score)
        by_right[other].append(score)
    def unique_best(scores):
        best = max(scores)
        return best if scores.count(best) == 1 else None
    left_best = {key: unique_best(scores) for key, scores in by_left.items()}
    right_best = {key: unique_best(scores) for key, scores in by_right.items()}
    matches = []
    checks_remaining = 256
    for score, key, other, common in sorted(scored, reverse=True):
        if score != left_best[key] or score != right_best[other]:
            continue
        # Same-name competitors participate in the tie check, but are never renames.
        a, b = left[key], right[other]
        if a.function_name == b.function_name or opposite_actions(a.function_name, b.function_name):
            continue
        if read_left and read_right:
            if not checks_remaining:
                break
            checks_remaining -= 1
            first = definition(read_left(_source_reference(a)), a.function_name, PurePosixPath(a.file_path).suffix)
            second = definition(read_right(_source_reference(b)), b.function_name, PurePosixPath(b.file_path).suffix)
            if first and second:
                if len(first.parameters) != len(second.parameters):
                    continue
                if first.language == second.language == ".c":
                    def is_void(fn):
                        return any(x == "void" and y == fn.name for x, y in zip(fn.signature, fn.signature[1:]))
                    if is_void(first) != is_void(second):
                        continue
        matches.append((a, b, common))
    return matches


def _only_boundary_calls(common):
    if len(common) != 2:
        return False
    first, second = sorted(common)
    a, b = first.split("_"), second.split("_")
    if len(a) != len(b) or len(a) < 2:
        return False
    differences = [(x, y) for x, y in zip(a, b) if x != y]
    return len(differences) == 1 and differences[0] in {("begin", "end"), ("enter", "exit"), ("start", "stop")}


def _indexed_functions(bundle: ProjectBundle) -> list[FunctionInfo]:
    return [
        function for function in bundle.functions
        if function.parse_status in {None, "ok"} and function.start_line <= function.end_line
    ]


def _relocated_file_pairs(new_functions, historical_functions):
    def files_by_name(functions):
        paths = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
        for fn in functions:
            path = PurePosixPath(fn.file_path)
            if (path.suffix in {".c", ".rs"} and path.stem not in {"mod", "lib", "main"}
                    and not auxiliary_source(fn.file_path)):
                paths[path.name][fn.file_path][fn.function_name].append(fn)
        return paths

    new_files = files_by_name(new_functions)
    old_files = files_by_name(historical_functions)
    matches = []
    for filename in sorted(new_files.keys() & old_files.keys()):
        if len(new_files[filename]) != 1 or len(old_files[filename]) != 1:
            continue
        left, = new_files[filename].values()
        right, = old_files[filename].values()
        names = sorted(name for name in left.keys() & right.keys() if len(left[name]) == len(right[name]) == 1)
        if len(names) >= 2:
            matches.extend((left[name][0], right[name][0]) for name in names
                           if _function_module(left[name][0]) != _function_module(right[name][0]))
    return matches


def _function_parts(anchors, bundle, other_bundle, available, read, read_peer, *, extracted):
    if not available:
        return {}
    calls = local_helper_calls(bundle.functions, bundle.call_edges)
    peer_symbols = {(fn.file_path, fn.function_name) for fn in other_bundle.functions}
    matches = defaultdict(list)
    examined = 0
    for left, right, *_ in anchors[:32]:
        caller, peer = (left, right) if extracted else (right, left)
        if caller.file_path != peer.file_path or auxiliary_source(caller.file_path):
            continue
        helpers = calls.get(caller.function_id, {})
        helpers = [fn for key, fn in helpers.items() if key in available
                   and (peer.file_path, fn.function_name) not in peer_symbols]
        if not helpers or len(helpers) > 8:
            continue
        suffix = PurePosixPath(caller.file_path).suffix
        if suffix not in {".c", ".rs"}:
            continue
        outer = definition(read(_source_reference(caller)), caller.function_name, suffix)
        inline = definition(read_peer(_source_reference(peer)), peer.function_name, suffix)
        if not outer or not inline:
            continue
        for fn in sorted(helpers, key=_function_order):
            if examined >= 64:
                return matches
            examined += 1
            helper = definition(read(_source_reference(fn)), fn.function_name, suffix)
            if part_evidence(outer, inline, helper, extracted=extracted):
                matches[caller.function_id].append(fn)
    return matches


def build_comparison_report(
    new: ProjectBundle, historical: ProjectBundle, *, pair_limit: int = 8,
    read_new_definition: Callable[[EvidenceRef], bytes | None] | None = None,
    read_historical_definition: Callable[[EvidenceRef], bytes | None] | None = None,
    new_module_helper: _ModuleHelper | None = None,
    historical_module_helper: _ModuleHelper | None = None,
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

    all_new, all_old = _indexed_functions(new), _indexed_functions(historical)
    primary_new = [fn for fn in all_new if not auxiliary_source(fn.file_path)]
    primary_old = [fn for fn in all_old if not auxiliary_source(fn.file_path)]
    # A standalone library excerpt is still comparable, but must not count as project overlap.
    new_functions, historical_functions = primary_new or all_new, primary_old or all_old
    auxiliary_only = bool((all_new and not primary_new) or (all_old and not primary_old))
    all_shared = {f.code_hash for f in all_new if f.code_hash} & {f.code_hash for f in all_old if f.code_hash}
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
    left_rounding, right_rounding = {}, {}
    if read_new_definition and read_historical_definition:
        left_files, right_files = rounding_files(new_functions), rounding_files(historical_functions)
        if left_files and right_files:
            left_rounding = rounding_index(new_functions, left_files, lambda fn: read_new_definition(_source_reference(fn)),
                                           new.call_edges, new_module_helper)
            right_rounding = rounding_index(historical_functions, right_files,
                                            lambda fn: read_historical_definition(_source_reference(fn)), historical.call_edges,
                                            historical_module_helper)
    rounding_options = list(rounding_groups(left_rounding, right_rounding))
    rounding_matches = [(a[0], b[0]) for a, b in rounding_options if len(a) == len(b) == 1]

    def different_rounding(left, right):
        a, b = left_rounding.get(left.function_id), right_rounding.get(right.function_id)
        return a is not None and b is not None and a.kind != b.kind

    same_name = []
    generic_examined = 0
    rounding_conflicts = []
    for left, right in name_pairs:
        common = new_calls.get(left.function_id, set()) & historical_calls.get(right.function_id, set())
        match = "same_name_and_module"
        if different_rounding(left, right):
            rounding_conflicts.append((left, right))
            continue
        if (left, right) in rounding_matches:
            match = "rounding_operation"
        if generic_name(left.function_name):
            distinctive = common - _GENERIC_CALLS
            if len(distinctive) < 2 or _only_boundary_calls(distinctive):
                if (not read_new_definition or not read_historical_definition or generic_examined >= 64
                        or left.file_path != right.file_path):
                    continue
                generic_examined += 1
                suffix = PurePosixPath(left.file_path).suffix
                first = definition(read_new_definition(_source_reference(left)), left.function_name, suffix)
                second = definition(read_historical_definition(_source_reference(right)), right.function_name, suffix)
                if not generic_name_evidence(first, second):
                    continue
                match = "same_name_return_shape"
        same_name.append((left, right, sorted(common), match))
    same_name.sort(key=lambda pair: (-len(pair[2]), _function_order(pair[0])))
    paired_left = {pair[0].function_id for pair in same_name}
    paired_right = {pair[1].function_id for pair in same_name}
    unmatched_new = {fn.function_id: fn for fn in new_functions if fn.code_hash not in shared_hashes and fn.function_id not in paired_left}
    unmatched_old = {fn.function_id: fn for fn in historical_functions if fn.code_hash not in shared_hashes and fn.function_id not in paired_right}
    # Reserve unambiguous same-name anchors before considering any cross-name match.
    relocated, confirmed_context = [], []
    for a, b in _relocated_file_pairs(new_functions, historical_functions):
        if a.function_id in unmatched_new and b.function_id in unmatched_old and not different_rounding(a, b):
            clue = None
            if read_new_definition and read_historical_definition and len(relocated) + len(confirmed_context) < 64:
                suffix = PurePosixPath(a.file_path).suffix
                clue = context_evidence(definition(read_new_definition(_source_reference(a)), a.function_name, suffix),
                                        definition(read_historical_definition(_source_reference(b)), b.function_name, suffix))
            (confirmed_context if clue else relocated).append((a, b))
            unmatched_new.pop(a.function_id)
            unmatched_old.pop(b.function_id)
    exact_renames = _declaration_renames(unmatched_new, unmatched_old, read_new_definition)
    for l_fn, r_fn in exact_renames:
        unmatched_new.pop(l_fn.function_id)
        unmatched_old.pop(r_fn.function_id)
    call_renames = _rename_candidates(new, historical, unmatched_new, unmatched_old,
                                      read_new_definition, read_historical_definition)
    renamed = [(a, b, {"match": "name_and_source_context"}) for a, b in confirmed_context]
    renamed.extend((l_fn, r_fn, {"match": "renamed_definition"}) for l_fn, r_fn in exact_renames)
    renamed.extend((l_fn, r_fn, {"match": "similar_calls", "shared_call_spellings": common})
                   for l_fn, r_fn, common in call_renames)

    evidence: list[EvidenceRef] = []
    functions: list[dict[str, Any]] = []

    def cite_rounding(left, right):
        entries = [left_rounding[fn.function_id] for fn in left] + [right_rounding[fn.function_id] for fn in right]
        if not any(entry.helper for entry in entries):
            return {}
        helpers = []
        for entry in entries:
            helpers.append(len(evidence) if entry.helper else None)
            if entry.helper:
                evidence.append(_source_reference(entry.helper))
        return {"rounding_helper_indices": helpers}

    def add_pair(left: FunctionInfo, right: FunctionInfo, finding: dict[str, Any]) -> None:
        if different_rounding(left, right):
            return
        indices = [len(evidence), len(evidence) + 1]
        evidence.extend((_source_reference(left), _source_reference(right)))
        if finding["match"] == "rounding_operation":
            finding = {**finding, **cite_rounding([left], [right])}
        functions.append({
            "new_symbol": left.function_name,
            "historical_symbol": right.function_name,
            "evidence_indices": indices,
            **finding,
        })

    contextual = []
    taken_left = paired_left | {fn.function_id for fn, _, _ in renamed}
    taken_right = paired_right | {fn.function_id for _, fn, _ in renamed}
    for left, right in rounding_matches:
        if (left.function_id in unmatched_new and right.function_id in unmatched_old
                and left.function_id not in taken_left and right.function_id not in taken_right):
            renamed.append((left, right, {"match": "rounding_operation"}))
            taken_left.add(left.function_id)
            taken_right.add(right.function_id)
    if read_new_definition and read_historical_definition and len(hash_examples) + len(renamed) < pair_limit:
        contextual = list(source_context_pairs(
            (fn for key, fn in unmatched_new.items() if key not in taken_left),
            (fn for key, fn in unmatched_old.items() if key not in taken_right),
            lambda fn: read_new_definition(_source_reference(fn)),
            lambda fn: read_historical_definition(_source_reference(fn)), pair_limit,
        ))
    # Include these candidates in the same sampling budget as the other rename evidence.
    renamed.extend((a, b, {"match": "name_and_source_context"}) for a, b in contextual)
    taken_left.update(a.function_id for a, _ in contextual)
    taken_right.update(b.function_id for _, b in contextual)
    if read_new_definition and read_historical_definition and len(renamed) + len(hash_examples) < pair_limit:
        for left, right in integer_pairs(
            new_functions, historical_functions, unmatched_new.keys() - taken_left, unmatched_old.keys() - taken_right,
            lambda fn: read_new_definition(_source_reference(fn)),
            lambda fn: read_historical_definition(_source_reference(fn)), pair_limit - len(renamed),
        ):
            renamed.append((left, right, {"match": "integer_operation"}))
            taken_left.add(left.function_id)
            taken_right.add(right.function_id)
    rename_limit = min(len(renamed), max(1, pair_limit // 3), pair_limit - int(bool(hash_examples or same_name)))
    remaining = pair_limit - rename_limit
    hash_limit = max((remaining + 1) // 2, remaining - len(same_name))
    for key in hash_examples[:hash_limit]:
        add_pair(new_hashes[key], historical_hashes[key], {
            "match": "same_code_hash", "status": "hash_match", "code_hash": key,
        })
    name_slots = remaining - len(functions)
    anchors = same_name[:name_slots]
    extracted_parts, inlined_parts = {}, {}
    if read_new_definition and read_historical_definition and anchors and name_slots > 1:
        extracted_parts = _function_parts(
            anchors, new, historical, unmatched_new.keys() - taken_left,
            read_new_definition, read_historical_definition, extracted=True)
        inlined_parts = _function_parts(
            anchors, historical, new, unmatched_old.keys() - taken_right,
            read_historical_definition, read_new_definition, extracted=False)
    part_slots = max(name_slots - len(anchors), name_slots // 3, int(name_slots > 1))
    for left, right, common_calls, match in anchors:
        if len(functions) >= remaining:
            break
        caller_index = len(evidence)
        add_pair(left, right, {
            "match": match, "status": "needs_review",
            "module": _function_module(left), "shared_resolved_callee_names": common_calls,
        })
        for kind, parts in (("extracted_helper", extracted_parts.get(left.function_id, [])),
                            ("inlined_helper", inlined_parts.get(right.function_id, []))):
            for helper in parts:
                if not part_slots or len(functions) >= remaining:
                    break
                extracted = kind == "extracted_helper"
                add_pair(helper if extracted else left, right if extracted else helper, {
                    "match": kind, "status": "needs_review", "caller_evidence_index": caller_index + (0 if extracted else 1),
                })
                part_slots -= 1
    for left, right, finding in renamed[:pair_limit - len(functions)]:
        add_pair(left, right, {**finding, "status": "needs_review"})

    for new_fn, old_fn in relocated[:pair_limit - len(functions)]:
        add_pair(new_fn, old_fn, {"match": "same_name_relocated_file", "status": "needs_review"})

    # Cite alternatives separately so they do not inflate the function-pair count.
    rounding_notes = []
    for left, right in rounding_conflicts[:pair_limit]:
        indices = [len(evidence), len(evidence) + 1]
        evidence.extend((_source_reference(left), _source_reference(right)))
        rounding_notes.append({"dimension": "rounding_conflict", "symbol": left.function_name, "evidence_indices": indices,
                               **cite_rounding([left], [right])})
    for a, b in rounding_options:
        if min(len(a), len(b)) != 1 or not 2 <= max(len(a), len(b)) <= 8:
            continue
        if (any(fn.function_id not in unmatched_new or fn.function_id in taken_left for fn in a)
                or any(fn.function_id not in unmatched_old or fn.function_id in taken_right for fn in b)):
            continue
        indices = list(range(len(evidence), len(evidence) + len(a) + len(b)))
        evidence.extend(_source_reference(fn) for fn in [*a, *b])
        rounding_notes.append({"dimension": "rounding_ambiguity", "evidence_indices": indices, **cite_rounding(a, b)})

    return ComparisonReport(
        new_project_id=new.project.project_id,
        historical_project_id=historical.project.project_id,
        architecture_comparison=architecture,
        module_comparison=modules,
        function_comparison=functions,
        code_similarity={
            "shared_function_hash_count": 0 if auxiliary_only else len(shared_hashes),
            "all_shared_function_hash_count": len(all_shared),
            "auxiliary_only_input": auxiliary_only,
            "new_function_hash_count": len(new_hashes) if primary_new else 0,
            "historical_function_hash_count": len(historical_hashes) if primary_old else 0,
            "new_auxiliary_functions": len(all_new) - len(primary_new),
            "historical_auxiliary_functions": len(all_old) - len(primary_old),
            "unique_same_name_and_module_candidates": len(name_pairs),
            "uncorroborated_generic_name_pairs": len(name_pairs) - len(same_name) - len(rounding_conflicts),
            "renamed_call_candidates": len(call_renames),
            "renamed_definition_candidates": len(exact_renames),
        },
        history_comparison={
            "new": baseline["history_comparison"]["left"],
            "historical": baseline["history_comparison"]["right"],
        },
        differences=[{"dimension": "architecture", "field": field, **row}
                     for field, row in architecture.items() if row["status"] == "different"]
        + [{"dimension": "module", **row} for row in modules if row["status"] != "shared"] + rounding_notes,
        evidence=evidence,
    )
