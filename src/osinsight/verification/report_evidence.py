from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import subprocess
from typing import Literal

from ..data import ProjectBundle
from ..schemas import ComparisonReport, EvidenceRef, FunctionInfo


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
        self.source_repo = source_repo
        if source_repo is None and source_root is not None:
            project_id = self.project.project_id
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", project_id):
                candidate = source_root / f"{project_id}.git"
                if (candidate / "HEAD").is_file() and (candidate / "objects").is_dir():
                    self.source_repo = candidate
        self.functions: dict[tuple[str, str], list[FunctionInfo]] = defaultdict(list)
        for function in bundle.functions:
            if (function.project_id, function.commit_sha) == (self.project.project_id, self.project.commit_sha):
                self.functions[(function.file_path, function.function_name)].append(function)
        self._blobs: dict[str, bytes | None] = {}

    def _blob(self, path: str) -> bytes | None:
        if path not in self._blobs:
            if self.source_repo is None or not re.fullmatch(r"[a-fA-F0-9]{40}|[a-fA-F0-9]{64}", self.project.commit_sha):
                return None
            try:
                result = subprocess.run(
                    ["git", "-C", str(self.source_repo.resolve()), "cat-file", "blob", f"{self.project.commit_sha}:{path}"],
                    capture_output=True, check=False, timeout=15,
                )
                self._blobs[path] = result.stdout if result.returncode == 0 else None
            except (OSError, subprocess.TimeoutExpired):
                self._blobs[path] = None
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
        return EvidenceCheck("matched", "verified", "verified", "The fixed source matches the indexed function.", digest)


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
    pairs = []
    for pair in report.function_comparison:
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
                if pair.get("match") == "same_code_hash" and all(
                    check.claim_status == "verified" for check in selected
                ):
                    expected = pair.get("code_hash")
                    status = "verified" if isinstance(expected, str) and all(
                        check.source_hash == expected.casefold() for check in selected
                    ) else "unsupported"
        pairs.append({**pair, "verification_status": status})
    return report.model_copy(update={"evidence": evidence, "function_comparison": pairs}), checks
