from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from ..schemas import CallEdge, FunctionInfo, ProjectInfo


@dataclass(frozen=True)
class ProjectBundle:
    project: ProjectInfo
    functions: list[FunctionInfo]
    call_edges: list[CallEdge]
    structs: list[dict[str, Any]]
    commits: list[dict[str, Any]]


class KernPrismLoader:
    """Reads the verified A7.1 handoff without requiring third-party libraries."""

    def __init__(self, data_root: str | Path):
        root = Path(data_root).resolve()
        if (root / "handoff_catalog.jsonl").is_file():
            self.data_root = root
        elif (root / "01_dataset" / "handoff_catalog.jsonl").is_file():
            self.data_root = root / "01_dataset"
        else:
            raise FileNotFoundError("handoff_catalog.jsonl was not found")
        self.catalog_path = self.data_root / "handoff_catalog.jsonl"

    def catalog(self) -> list[dict[str, Any]]:
        return list(self._read_jsonl(self.catalog_path))

    def _version_dir(self, project_id: str, commit_sha: str) -> Path:
        return self.data_root / project_id / commit_sha

    @staticmethod
    def _read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)

    def _records(self, version_dir: Path, filename: str) -> list[dict[str, Any]]:
        path = version_dir / filename
        if path.is_file():
            return list(self._read_jsonl(path))
        parts_dir = version_dir / f"{filename}.parts"
        if parts_dir.is_dir():
            records: list[dict[str, Any]] = []
            for part in sorted(parts_dir.glob("part-*.jsonl")):
                records.extend(self._read_jsonl(part))
            return records
        return []

    @staticmethod
    def _project_info(raw: dict[str, Any]) -> ProjectInfo:
        language = raw.get("language", [])
        if isinstance(language, str):
            language = [] if language in {"", "unknown"} else [language]
        return ProjectInfo.model_validate({**raw, "language": language})

    def load_bundle(self, project_id: str, commit_sha: str) -> ProjectBundle:
        version_dir = self._version_dir(project_id, commit_sha)
        project_path = version_dir / "project_info.json"
        if not project_path.is_file():
            raise FileNotFoundError(project_path)
        project = self._project_info(json.loads(project_path.read_text(encoding="utf-8")))
        functions = [FunctionInfo.model_validate(row) for row in self._records(version_dir, "functions.jsonl")]
        call_edges = [CallEdge.model_validate(row) for row in self._records(version_dir, "call_edges.jsonl")]
        return ProjectBundle(
            project=project,
            functions=functions,
            call_edges=call_edges,
            structs=self._records(version_dir, "structs.jsonl"),
            commits=self._records(version_dir, "commits.jsonl"),
        )

    def load_all_bundles(self) -> list[ProjectBundle]:
        return [self.load_bundle(row["project_id"], row["commit_sha"]) for row in self.catalog()]

    def project_documents(self) -> list[dict[str, Any]]:
        documents = []
        for bundle in self.load_all_bundles():
            project = bundle.project.model_dump()
            project["function_names"] = [function.function_name for function in bundle.functions]
            project["module_paths"] = sorted({function.module_path for function in bundle.functions if function.module_path})
            project["record_counts"] = {
                "functions": len(bundle.functions),
                "structs": len(bundle.structs),
                "call_edges": len(bundle.call_edges),
                "commits": len(bundle.commits),
            }
            documents.append(project)
        return documents

    def evidence_for(self, project_id: str, commit_sha: str) -> list[dict[str, Any]]:
        bundle = self.load_bundle(project_id, commit_sha)
        return [
            {
                "project_id": function.project_id,
                "file_path": function.file_path,
                "symbol": function.function_name,
                "start_line": function.start_line,
                "end_line": function.end_line,
                "claim": f"Function {function.function_name} is defined here",
                "evidence_status": "needs_review" if function.parse_status != "ok" else "verified",
                "function_id": function.function_id,
                "code_hash": function.code_hash,
            }
            for function in bundle.functions
            if function.parse_status in {None, "ok"}
        ]

