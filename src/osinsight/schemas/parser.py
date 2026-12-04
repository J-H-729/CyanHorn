from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class FunctionInfo(BaseModel):
    project_id: str
    file_path: str
    function_id: str
    function_name: str
    commit_sha: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    start_byte: int | None = Field(default=None, ge=0)
    end_byte: int | None = Field(default=None, ge=0)
    code_hash: str | None = None
    parse_status: str | None = None
    module_path: str | None = None
    signature_variants: list[dict[str, Any]] = Field(default_factory=list)


class CallEdge(BaseModel):
    project_id: str
    commit_sha: str
    caller_id: str
    callee_id: str | None = None
    callee: str | None = None
    callee_path: str | None = None
    resolution: str
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    candidate_ids: list[str] = Field(default_factory=list)
    reason: str | None = None

