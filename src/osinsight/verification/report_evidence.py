from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from typing import Literal

from ..analysis.function_context import context_evidence, definition, generic_name_evidence
from ..analysis.function_parts import local_helper_calls, part_evidence
from ..analysis.integer_operations import integer_evidence
from ..analysis.rounding import rounding_ambiguity, rounding_callee, rounding_difference, rounding_evidence
from ..analysis.time_writeback import time_writeback_pair
from ..data import ProjectBundle
from ..schemas import ComparisonReport, EvidenceRef, FunctionInfo
from .source_comparison import describe_implementation
from .rust_modules import RustModuleHelpers


@lru_cache(maxsize=1)
def _measurements():
    return json.loads(files(__package__).joinpath("fixed_behavior.json").read_bytes())


def behavior_example(symbol, hashes, fragments=None):
    """Look up recorded host tests by both verified definitions, in either order."""
    data = _measurements()
    if symbol not in data["cases"]:
        return None
    expected = [item["hashes"][symbol] for item in data["sources"]]
    normalized = False
    if fragments and hashes != expected and hashes != expected[::-1]:
        # Git archive may convert the verified LF blob to CRLF or vice versa.
        # Keep the raw evidence hashes and try only a line-ending conversion here.
        converted = []
        for raw, digest in zip(fragments, hashes, strict=True):
            if not raw or sha256(raw).hexdigest() != digest:
                return None
            lf = raw.replace(b"\r\n", b"\n")
            alternate = sha256(lf if lf != raw else lf.replace(b"\n", b"\r\n")).hexdigest()
            converted.append(digest if digest in expected else alternate)
        hashes = converted
        normalized = True
    if hashes != expected and hashes != expected[::-1]:
        return None
    cases = []
    for case in data["cases"][symbol]:
        x, y = case["values"] if hashes == expected else reversed(case["values"])
        cases.append({"mode": case["mode"], "case": case["case"], "new": x, "historical": y})
    return {
        "compiler": data["compiler"], "target": data["target"], "flags": data["flags"],
        "line_endings_normalized": normalized,
        "cases": cases, "different": sum(row["new"] != row["historical"] for row in cases),
        "commits": [item["commit"] for item in (data["sources"] if hashes == expected else data["sources"][::-1])],
    }


@dataclass(frozen=True)
class EvidenceCheck:
    index_status: Literal["matched", "not_found", "ambiguous"]
    source_status: Literal["verified", "unavailable", "mismatch", "unchecked"]
    claim_status: Literal["verified", "needs_review", "unsupported"]
    reason: str
    source_hash: str | None = None


class ReportEvidenceValidator:
    """Verify report coordinates against the index and optional fixed Git objects."""

    def __init__(
        self, bundle: ProjectBundle, source_repo: Path | None = None, *, source_root: Path | None = None,
    ):
        self.project = bundle.project
        self.source_repos = [source_repo] if source_repo is not None else []
        if source_root is not None:
            project_id = self.project.project_id
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", project_id):
                candidate = source_root / f"{project_id}.git"
                if (candidate / "HEAD").is_file() and (candidate / "objects").is_dir() and candidate != source_repo:
                    self.source_repos.append(candidate)
        self.functions: dict[tuple[str, str], list[FunctionInfo]] = defaultdict(list)
        for function in bundle.functions:
            if (function.project_id, function.commit_sha) == (self.project.project_id, self.project.commit_sha):
                self.functions[(function.file_path, function.function_name)].append(function)
        self._blobs: dict[str, bytes | None] = {}
        self._call_edges = bundle.call_edges
        self._local_helpers = None
        self.module_helpers = RustModuleHelpers(self._blob, self.functions)
        self._verified_definitions: dict[tuple, tuple[FunctionInfo, bytes]] = {}

    def _blob(self, path: str) -> bytes | None:
        if path not in self._blobs:
            if not re.fullmatch(r"[a-fA-F0-9]{40}|[a-fA-F0-9]{64}", self.project.commit_sha):
                return None
            self._blobs[path] = None
            for repo in self.source_repos:
                try:
                    result = subprocess.run(
                        ["git", "-C", str(repo.resolve()), "cat-file", "blob", f"{self.project.commit_sha}:{path}"],
                        capture_output=True, check=False, timeout=15,
                    )
                except (OSError, subprocess.TimeoutExpired):
                    continue
                if result.returncode == 0:
                    self._blobs[path] = result.stdout
                    break
        return self._blobs[path]

    def check(self, ref: EvidenceRef) -> EvidenceCheck:
        path = PurePosixPath(ref.file_path)
        if (
            ref.project_id != self.project.project_id or not path.parts or path.is_absolute()
            or ".." in path.parts or any(char in ref.file_path for char in "\\:\x00")
            or ref.start_line > ref.end_line
        ):
            return EvidenceCheck("not_found", "unchecked", "unsupported", "Invalid project, source path or line range.")
        if not ref.symbol:
            return EvidenceCheck("not_found", "unchecked", "needs_review", "A function symbol is required to check the index.")
        candidates = [
            entry for entry in self.functions.get((ref.file_path, ref.symbol), [])
            if entry.start_line <= ref.start_line <= ref.end_line <= entry.end_line
        ]
        exact = [entry for entry in candidates if (entry.start_line, entry.end_line) == (ref.start_line, ref.end_line)]
        candidates = exact or candidates
        if not candidates:
            return EvidenceCheck("not_found", "unchecked", "unsupported", "No indexed function covers this path, symbol and range.")
        if len(candidates) != 1:
            return EvidenceCheck("ambiguous", "unchecked", "needs_review", "Multiple indexed definitions cover this range.")
        entry = candidates[0]
        if entry.parse_status not in {None, "ok"}:
            return EvidenceCheck("matched", "unchecked", "needs_review", "The indexed definition is only partially parsed.")
        blob = self._blob(ref.file_path)
        if blob is None:
            return EvidenceCheck("matched", "unavailable", "needs_review", "The fixed Git source blob is unavailable.")
        start, end = entry.start_byte, entry.end_byte
        if start is None or end is None or not entry.code_hash:
            return EvidenceCheck("matched", "unchecked", "needs_review", "The index lacks the byte range or recorded hash.")
        if start >= end or end > len(blob):
            return EvidenceCheck("matched", "mismatch", "unsupported", "The indexed byte range exceeds the fixed Git blob.")
        line_span = (blob.count(b"\n", 0, start) + 1, blob.count(b"\n", 0, end - 1) + 1)
        fragment = blob[start:end]
        digest = sha256(fragment).hexdigest()
        if line_span != (entry.start_line, entry.end_line) or digest != entry.code_hash.casefold():
            return EvidenceCheck("matched", "mismatch", "unsupported", "Source lines or SHA-256 differ from the index.")
        symbol = re.escape(ref.symbol.encode("utf-8"))
        if not re.search(rb"(?<![\w])" + symbol + rb"(?![\w])", fragment):
            return EvidenceCheck("matched", "mismatch", "unsupported", "The indexed symbol is absent from the source fragment.")
        supported_claims = {
            f"The source index records {ref.symbol} at this location.",
            f"Function {ref.symbol} is defined here",
        }
        if not exact or ref.claim not in supported_claims:
            return EvidenceCheck("matched", "verified", "needs_review", "Source bytes match. The written claim requires review.", digest)
        self._verified_definitions[(ref.file_path, ref.symbol, ref.start_line, ref.end_line)] = (entry, fragment)
        return EvidenceCheck("matched", "verified", "verified", "The fixed source matches the indexed function.", digest)

    def describe_verified(self, references: dict[int, EvidenceRef]) -> dict[int, dict]:
        selected = {index: self._verified_definitions[(ref.file_path, ref.symbol, ref.start_line, ref.end_line)]
                    for index, ref in references.items()}
        if not selected:
            return {}
        calls = {entry.function_id: [] for entry, _ in selected.values()}
        for edge in self._call_edges:
            if (edge.caller_id in calls and edge.project_id == self.project.project_id
                    and edge.commit_sha == self.project.commit_sha):
                calls[edge.caller_id].append(edge)
        return {index: describe_implementation(entry, fragment, calls[entry.function_id])
                for index, (entry, fragment) in selected.items()}

    def verified_fragment(self, ref: EvidenceRef) -> bytes | None:
        if self.check(ref).claim_status == "verified":
            return self._verified_definitions[(ref.file_path, ref.symbol, ref.start_line, ref.end_line)][1]
        return None

    def parsed_definition(self, ref):
        entry = self._verified_definitions.get((ref.file_path, ref.symbol, ref.start_line, ref.end_line))
        return definition(entry[1], ref.symbol, PurePosixPath(ref.file_path).suffix) if entry else None

    def cites_local_call(self, caller, helper):
        if self._local_helpers is None:
            entries = (fn for group in self.functions.values() for fn in group)
            self._local_helpers = local_helper_calls(entries, self._call_edges)
        def entry_id(ref):
            entry = self._verified_definitions.get((ref.file_path, ref.symbol, ref.start_line, ref.end_line))
            return entry[0].function_id if entry else None
        return entry_id(helper) in self._local_helpers.get(entry_id(caller), {})

    def rounding_helper_definition(self, caller, helper):
        spelling = rounding_callee(self.parsed_definition(caller))
        parsed = self.parsed_definition(helper)
        if not parsed or not spelling:
            return None
        if caller.file_path == helper.file_path:
            return parsed if spelling == helper.symbol and self.cites_local_call(caller, helper) else None
        entry = self._verified_definitions[(caller.file_path, caller.symbol, caller.start_line, caller.end_line)][0]
        binding = self.module_helpers.resolve(entry, spelling)
        expected = self._verified_definitions[(helper.file_path, helper.symbol, helper.start_line, helper.end_line)][0]
        return replace(binding, target=parsed) if binding and binding.target == expected else None


def _part_clue(pair, evidence, descriptions, new, historical):
    extracted = pair["match"] == "extracted_helper"
    index = pair.get("caller_evidence_index")
    if type(index) is not int or index not in descriptions:
        return None
    caller = evidence[index]
    left, right = (evidence[i] for i in pair["evidence_indices"])
    helper, peer = (left, right) if extracted else (right, left)
    local, other = (new, historical) if extracted else (historical, new)
    if (caller.project_id != helper.project_id or caller.symbol != peer.symbol
            or not caller.file_path == peer.file_path == helper.file_path
            or (peer.file_path, helper.symbol) in other.functions or not local.cites_local_call(caller, helper)):
        return None
    return part_evidence(local.parsed_definition(caller), other.parsed_definition(peer),
                         local.parsed_definition(helper), extracted=extracted)


def _rounding_helpers(item, evidence, descriptions, validators):
    callers = item["evidence_indices"]
    if "rounding_helper_indices" not in item:
        return [None] * len(callers)
    indices = item["rounding_helper_indices"]
    if not isinstance(indices, list) or len(indices) != len(callers):
        return None
    helpers = []
    for caller_index, index in zip(callers, indices):
        if index is None:
            helpers.append(None)
            continue
        if type(index) is not int or index not in descriptions or index in callers:
            return None
        caller, helper = evidence[caller_index], evidence[index]
        local = validators[caller.project_id]
        if caller.project_id != helper.project_id:
            return None
        parsed = local.rounding_helper_definition(caller, helper)
        if not parsed:
            return None
        helpers.append(parsed)
    return helpers


def _verify_rounding_note(note, evidence, descriptions, new, historical):
    indices = note.get("evidence_indices")
    if (not isinstance(indices, list) or not 2 <= len(indices) <= 9
            or not all(type(i) is int and i in descriptions for i in indices)):
        return None
    refs = [evidence[i] for i in indices]
    unique = {(r.project_id, r.file_path, r.start_line, r.end_line, r.symbol) for r in refs}
    if len(unique) != len(refs):
        return None
    left = [r for r in refs if r.project_id == new.project.project_id]
    right = [r for r in refs if r.project_id == historical.project.project_id]
    if not left or not right or refs != left + right:
        return None
    helpers = _rounding_helpers(note, evidence, descriptions, {new.project.project_id: new,
                                                              historical.project.project_id: historical})
    if helpers is None:
        return None
    if note["dimension"] == "rounding_conflict":
        if len(refs) != 2 or left[0].symbol != right[0].symbol or left[0].symbol != note.get("symbol"):
            return None
        return rounding_difference(new.parsed_definition(left[0]), historical.parsed_definition(right[0]), helpers)
    if min(len(left), len(right)) == 1 and len(refs) >= 3:
        return rounding_ambiguity([new.parsed_definition(r) for r in left] +
                                  [historical.parsed_definition(r) for r in right], helpers)
    return None


def verify_comparison(
    report: ComparisonReport, new: ReportEvidenceValidator, historical: ReportEvidenceValidator,
) -> tuple[ComparisonReport, list[EvidenceCheck]]:
    validators = {new.project.project_id: new, historical.project.project_id: historical}
    checks = []
    for ref in report.evidence:
        if validator := validators.get(ref.project_id):
            checks.append(validator.check(ref))
        else:
            checks.append(EvidenceCheck("not_found", "unchecked", "unsupported", "Project is outside the comparison."))
    evidence = [
        ref.model_copy(update={"evidence_status": check.claim_status})
        for ref, check in zip(report.evidence, checks, strict=True)
    ]
    descriptions = {}
    for project_id, validator in validators.items():
        descriptions.update(validator.describe_verified({
            index: ref for index, ref in enumerate(evidence)
            if ref.project_id == project_id and checks[index].claim_status == "verified"
        }))
    pairs = []
    for pair in report.function_comparison:
        pair = {key: value for key, value in pair.items()
                if key not in {"implementation_comparison", "observed_difference", "source_clue", "behavior_example"}}
        indices = pair.get("evidence_indices")
        status = "unsupported"
        if (
            isinstance(indices, list) and len(indices) == 2
            and all(type(index) is int and 0 <= index < len(evidence) for index in indices)
            and [(evidence[index].project_id, evidence[index].symbol) for index in indices] == [
                (new.project.project_id, pair.get("new_symbol")),
                (historical.project.project_id, pair.get("historical_symbol")),
            ]
        ):
            selected = [checks[index] for index in indices]
            if all(check.claim_status != "unsupported" for check in selected):
                status = "needs_review"
                if pair.get("match") in {"extracted_helper", "inlined_helper"}:
                    clue = None
                    if all(i in descriptions for i in indices):
                        clue = _part_clue(pair, evidence, descriptions, new, historical)
                    if clue:
                        pair["source_clue"] = clue
                        pair["implementation_comparison"] = [descriptions[i] for i in indices]
                    else:
                        status = "unsupported"
                elif pair.get("match") == "same_code_hash" and all(
                    check.claim_status == "verified" for check in selected
                ):
                    expected = pair.get("code_hash")
                    status = "verified" if isinstance(expected, str) and all(
                        check.source_hash == expected.casefold() for check in selected
                    ) else "unsupported"
                elif (pair.get("match") in {"same_name_and_module", "same_name_return_shape", "similar_calls", "renamed_definition",
                                            "same_name_relocated_file", "name_and_source_context", "integer_operation",
                                            "rounding_operation"} and all(i in descriptions for i in indices)
                      and selected[0].source_hash != selected[1].source_hash):
                    if pair["match"] in {"name_and_source_context", "same_name_return_shape", "integer_operation",
                                         "rounding_operation"}:
                        defs = [validators[ref.project_id].parsed_definition(ref) for ref in (evidence[i] for i in indices)]
                        if pair["match"] == "same_name_return_shape":
                            same_path = evidence[indices[0]].file_path == evidence[indices[1]].file_path
                            clue = generic_name_evidence(*defs) if same_path else None
                        elif pair["match"] == "integer_operation":
                            paths = [PurePosixPath(evidence[i].file_path).with_suffix("") for i in indices]
                            clue = integer_evidence(*defs) if paths[0] == paths[1] else None
                        elif pair["match"] == "rounding_operation":
                            helpers = _rounding_helpers(pair, evidence, descriptions, validators)
                            clue = rounding_evidence(*defs, helpers) if helpers is not None else None
                        else:
                            clue = context_evidence(*defs)
                        if not clue:
                            pairs.append({**pair, "verification_status": "unsupported"})
                            continue
                        pair["source_clue"] = clue
                    pair["implementation_comparison"] = [descriptions[i] for i in indices]
                    if pair["new_symbol"] == pair["historical_symbol"] and pair["new_symbol"] in _measurements()["cases"]:
                        fragments = [validator.verified_fragment(evidence[i])
                                     for validator, i in zip((new, historical), indices)]
                        measured = behavior_example(pair["new_symbol"], [check.source_hash for check in selected], fragments)
                        if measured:
                            pair["behavior_example"] = measured
                    left, right = (descriptions[i].get("return_literal") for i in indices)
                    if left is not None and right is not None and left != right:
                        pair["observed_difference"] = f"返回语句的字面量不同。待比作品为 {left}，历史作品为 {right}。"
                    new_order, old_order = (descriptions[i].get("call_order") for i in indices)
                    if new_order and old_order and new_order != old_order and sorted(new_order) == sorted(old_order):
                        pair["observed_difference"] = (f"函数体中的调用顺序不同。待比作品为 {' → '.join(new_order)}，"
                                                       f"历史作品为 {' → '.join(old_order)}。")
                    types = [descriptions[i].get("declared_return") for i in indices]
                    if all(types) and types[0] != types[1]:
                        labels = [t + ("（指针）" if t.endswith("*") else "") for t in types]
                        claim = f"声明的返回类型不同。待比作品为 {labels[0]}，历史作品为 {labels[1]}。"
                        pair["observed_difference"] = claim + pair.get("observed_difference", "")
                    copies = [descriptions[i].get("copy_observation") for i in indices]
                    if all(copies) and copies[0] != copies[1]:
                        pair["observed_difference"] = (f"待比作品中，{copies[0]}。历史作品中，{copies[1]}。"
                                                       + pair.get("observed_difference", ""))
                    if pair["new_symbol"] in {"gettimeofday", "sys_gettimeofday"}:
                        flow = time_writeback_pair(new.parsed_definition(evidence[indices[0]]),
                                                   historical.parsed_definition(evidence[indices[1]]))
                        if flow and flow[0].boundary != flow[1].boundary:
                            pair["observed_difference"] = (
                                f"待比作品有 {flow[0].boundary}。历史作品有 {flow[1].boundary}。"
                                + pair.get("observed_difference", "")
                            )
        pairs.append({**pair, "verification_status": status})
    differences = []
    for difference in report.differences:
        if difference.get("dimension") not in {"rounding_conflict", "rounding_ambiguity"}:
            differences.append(difference)
            continue
        clue = _verify_rounding_note(difference, evidence, descriptions, new, historical)
        if clue:
            differences.append({**difference, "source_clue": clue})
    return report.model_copy(update={"evidence": evidence, "function_comparison": pairs, "differences": differences}), checks
