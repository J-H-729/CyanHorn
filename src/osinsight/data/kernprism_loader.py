from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import cached_property
from importlib.resources import files
from pathlib import Path, PurePosixPath
from typing import Any, Iterator

from ..schemas import CallEdge, FunctionInfo, ProjectInfo
from ..source_paths import auxiliary_source


@dataclass(frozen=True)
class ProjectBundle:
    project: ProjectInfo
    functions: list[FunctionInfo]
    call_edges: list[CallEdge]
    structs: list[dict[str, Any]]
    commits: list[dict[str, Any]]
    build_coverage: dict[str, Any] | None = None
    build_evidence: list[dict[str, Any]] = field(default_factory=list)
    context_calls: list[dict[str, Any]] = field(default_factory=list)
    files: list[dict[str, Any]] = field(default_factory=list)


class KernPrismLoader:
    """Reads the verified A7.1 or A7.2 handoff without third-party libraries."""

    def __init__(self, data_root: str | Path):
        root = Path(data_root).resolve()
        self.manifest: dict[str, Any] | None = None
        self._project_directories: dict[tuple[str, str], Path] = {}
        self._metadata_evidence = {}
        if (root / "version_manifest.json").is_file():
            self.data_root = root
            self.format_version = "a7.2"
            self._metadata_evidence = json.loads(files(__package__).joinpath("historical_metadata.json").read_bytes())
            manifest = json.loads((root / "version_manifest.json").read_text(encoding="utf-8"))
            if not isinstance(manifest, dict):
                raise ValueError("version_manifest.json must contain an object")
            self.manifest = manifest
            projects = manifest.get("frozen_projects", [])
            if not isinstance(projects, list):
                raise ValueError("version_manifest.json frozen_projects must be a list")
            for project in projects:
                if not isinstance(project, dict):
                    raise ValueError("version_manifest.json frozen_projects entries must be objects")
                directory = project.get("directory")
                if not isinstance(directory, str) or not directory:
                    continue
                relative = PurePosixPath(directory)
                if relative.is_absolute() or ".." in relative.parts:
                    raise ValueError(f"Unsafe project directory in version_manifest.json: {directory}")
                project_id = project.get("project_id")
                commit_sha = project.get("commit_sha")
                if isinstance(project_id, str) and isinstance(commit_sha, str):
                    self._project_directories[(project_id, commit_sha)] = Path(*relative.parts)
            self.catalog_path = root / "version_manifest.json"
        elif (root / "handoff_catalog.jsonl").is_file():
            self.data_root = root
            self.format_version = "a7.1"
            self.catalog_path = self.data_root / "handoff_catalog.jsonl"
        elif (root / "01_dataset" / "handoff_catalog.jsonl").is_file():
            self.data_root = root / "01_dataset"
            self.format_version = "a7.1"
            self.catalog_path = self.data_root / "handoff_catalog.jsonl"
        else:
            raise FileNotFoundError("version_manifest.json or handoff_catalog.jsonl was not found")

    def default_source_root(self) -> Path | None:
        if self.format_version != "a7.2":
            return None
        from dotenv import dotenv_values

        configured = os.getenv("KERNPRISM_SOURCE_ROOT") or dotenv_values(Path.cwd() / ".env").get("KERNPRISM_SOURCE_ROOT")
        if configured:
            return Path(configured).expanduser().resolve()
        candidate = self.data_root.parent / "KernPrism_A7_2_Source_Snapshots" / "repos"
        return candidate if candidate.is_dir() else None

    def catalog(self) -> list[dict[str, Any]]:
        if self.format_version == "a7.2":
            assert self.manifest is not None
            projects = self.manifest.get("frozen_projects", [])
            if not isinstance(projects, list):
                raise ValueError("version_manifest.json frozen_projects must be a list")
            return list(projects)
        return list(self._read_jsonl(self.catalog_path))

    def _version_dir(self, project_id: str, commit_sha: str) -> Path:
        relative = self._project_directories.get((project_id, commit_sha))
        if relative is not None:
            return self.data_root / relative
        return self.data_root / project_id / commit_sha

    @staticmethod
    def _read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)

    def _iter_records(self, version_dir: Path, filename: str) -> Iterator[dict[str, Any]]:
        path = version_dir / filename
        if path.is_file():
            yield from self._read_jsonl(path)
        else:
            for part in sorted((version_dir / f"{filename}.parts").glob("part-*.jsonl")):
                yield from self._read_jsonl(part)

    def _records(self, version_dir: Path, filename: str) -> list[dict[str, Any]]:
        return list(self._iter_records(version_dir, filename))

    @staticmethod
    def _project_info(raw: dict[str, Any]) -> ProjectInfo:
        language = raw.get("language", [])
        if isinstance(language, str):
            language = [] if language in {"", "unknown"} else [language]
        return ProjectInfo.model_validate({**raw, "language": language})

    def project_info(self, project_id: str, commit_sha: str) -> ProjectInfo:
        version_dir = self._version_dir(project_id, commit_sha)
        project_path = version_dir / "project_info.json"
        raw = json.loads(project_path.read_text(encoding="utf-8"))
        evidence = self._metadata_evidence.get(project_id, {})
        if raw.get("project_id") == project_id and raw.get("commit_sha") == commit_sha == evidence.get("commit_sha"):
            for field, record in evidence["fields"].items():
                if not raw.get(field) or raw[field] == "unknown" or raw[field] == ["unknown"]:
                    raw[field] = record["value"]
        return self._project_info(raw)

    def iter_snapshot(self, project_id: str, commit_sha: str, table: str) -> Iterator[dict[str, Any]]:
        directories = {"files": "a2", "functions": "a3", "call_edges": "a3", "commits": "a5"}
        directory = directories[table]
        version_dir = self._version_dir(project_id, commit_sha)
        if self.format_version == "a7.2":
            if table == "call_edges":
                resolved = self._iter_records(version_dir / "a4", "call_resolution.jsonl")
                first = next(resolved, None)
                if first is not None:
                    yield first
                    yield from resolved
                    return
            version_dir = version_dir / directory
        yield from self._iter_records(version_dir, f"{table}.jsonl")

    def load_bundle(self, project_id: str, commit_sha: str) -> ProjectBundle:
        version_dir = self._version_dir(project_id, commit_sha)
        project = self.project_info(project_id, commit_sha)
        files = list(self.iter_snapshot(project_id, commit_sha, "files"))
        commits = list(self.iter_snapshot(project_id, commit_sha, "commits"))
        functions = [FunctionInfo.model_validate(row) for row in self.iter_snapshot(project_id, commit_sha, "functions")]
        call_edges = [CallEdge.model_validate(row) for row in self.iter_snapshot(project_id, commit_sha, "call_edges")]
        if self.format_version == "a7.2":
            structs = self._records(version_dir / "a3", "structs.jsonl")
            build_coverage = self._read_json(version_dir / "build_context" / "coverage.json")
            build_evidence = self._records(version_dir / "build_context", "evidence.jsonl")
            context_calls = self._records(version_dir / "build_context", "context_calls.jsonl")
        else:
            structs = self._records(version_dir, "structs.jsonl")
            build_coverage = None
            build_evidence = []
            context_calls = []
        return ProjectBundle(
            project=project,
            functions=functions,
            call_edges=call_edges,
            structs=structs,
            commits=commits,
            build_coverage=build_coverage,
            build_evidence=build_evidence,
            context_calls=context_calls,
            files=files,
        )

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any] | None:
        if not path.is_file():
            return None
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None

    def load_all_bundles(self) -> list[ProjectBundle]:
        return [self.load_bundle(row["project_id"], row["commit_sha"]) for row in self.catalog()]

    @cached_property
    def comparison_documents(self) -> tuple[dict[str, Any], ...]:
        """Only index metadata and usable project functions for this fixed catalog."""
        documents = []
        for row in self.catalog():
            key = row["project_id"], row["commit_sha"]
            doc = self.project_info(*key).model_dump()
            names, hashes, modules = [], set(), set()
            for fn in self.iter_snapshot(*key, "functions"):
                if (fn.get("parse_status") not in (None, "ok") or fn["start_line"] > fn["end_line"]
                        or auxiliary_source(fn["file_path"])):
                    continue
                names.append(fn["function_name"])
                if fn.get("code_hash"):
                    hashes.add(fn["code_hash"])
                if fn.get("module_path"):
                    modules.add(fn["module_path"])
            documents.append({**doc, "function_names": names, "module_paths": sorted(modules),
                              "function_hashes": frozenset(hashes)})
        return tuple(documents)

    def project_documents(self, *, exclude_project_id: str | None = None) -> list[dict[str, Any]]:
        documents = []
        for entry in self.catalog():
            if entry["project_id"] == exclude_project_id:
                continue
            bundle = self.load_bundle(entry["project_id"], entry["commit_sha"])
            project = bundle.project.model_dump()
            project["function_names"] = [function.function_name for function in bundle.functions]
            project["module_paths"] = sorted({function.module_path for function in bundle.functions if function.module_path})
            record_counts = {
                "functions": len(bundle.functions),
                "structs": len(bundle.structs),
                "call_edges": len(bundle.call_edges),
                "commits": len(bundle.commits),
            }
            if self.format_version == "a7.2":
                record_counts.update({
                    "files": len(bundle.files),
                    "build_evidence": len(bundle.build_evidence),
                    "context_calls": len(bundle.context_calls),
                })
                project["build_context"] = {
                    "status": (bundle.build_coverage or {}).get("status"),
                    "evidence_rows": len(bundle.build_evidence),
                    "context_calls": len(bundle.context_calls),
                }
            project["record_counts"] = record_counts
            documents.append(project)
        return documents

    def evidence_for(self, project_id: str, commit_sha: str) -> list[dict[str, Any]]:
        return self.bundle_evidence(self.load_bundle(project_id, commit_sha))

    @staticmethod
    def bundle_evidence(bundle: ProjectBundle) -> list[dict[str, Any]]:
        return [
            {
                "project_id": function.project_id,
                "file_path": function.file_path,
                "symbol": function.function_name,
                "start_line": function.start_line,
                "end_line": function.end_line,
                "claim": f"Function {function.function_name} is defined here",
                "evidence_status": "needs_review",
                "function_id": function.function_id,
                "code_hash": function.code_hash,
            }
            for function in bundle.functions
            if function.parse_status in {None, "ok"}
        ]

