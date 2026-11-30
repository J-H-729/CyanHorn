from __future__ import annotations

import json
import re
from typing import Any

from .llm_client import LLMClient
from ..schemas import DescriptionReport


def _json_payload(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"<think>.*?</think>", "", cleaned, flags=re.DOTALL).strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0]
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        if start < 0:
            raise
        payload, _ = json.JSONDecoder().raw_decode(cleaned[start:])
        return payload


def _normalize_description_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Align common model shorthand with the stable report schema."""
    architecture = payload.get("architecture")
    if isinstance(architecture, dict):
        payload["architecture"] = ", ".join(
            f"{key}={value}" for key, value in architecture.items()
        )
    history = payload.get("development_history")
    if isinstance(history, dict):
        payload["development_history"] = [history]
    elif isinstance(history, str):
        payload["development_history"] = [{"summary": history}]
    modules = payload.get("modules")
    if isinstance(modules, dict):
        payload["modules"] = [
            {"name": key, "details": value} for key, value in modules.items()
        ]
    elif isinstance(modules, list):
        payload["modules"] = [
            item if isinstance(item, dict) else {"name": str(item)}
            for item in modules
        ]
    key_functions = payload.get("key_functions")
    if isinstance(key_functions, dict):
        payload["key_functions"] = [
            {"name": key, "details": value} for key, value in key_functions.items()
        ]
    elif isinstance(key_functions, list):
        payload["key_functions"] = [
            item if isinstance(item, dict) else {"name": str(item)}
            for item in key_functions
        ]
    features = payload.get("technical_features")
    if isinstance(features, dict):
        payload["technical_features"] = [
            f"{key}={value}" for key, value in features.items()
        ]
    return payload


class DescriptionAgent:
    """Generates a source-grounded description from parser output."""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def run(self, project: dict[str, Any], evidence: list[dict[str, Any]]) -> DescriptionReport:
        prompt = (
            "/no_think\nCreate a JSON-only operating-system project description. "
            "Use only the supplied metadata and evidence. Every technical claim "
            "must reference an evidence item. Mark uncertain claims as needs_review.\n\n"
            f"Project:\n{json.dumps(project, ensure_ascii=False, indent=2)}\n\n"
            f"Evidence:\n{json.dumps(evidence, ensure_ascii=False, indent=2)}\n\n"
            "Return fields project_id, overview, architecture, modules, key_functions, "
            "development_history, technical_features, evidence. architecture must be "
            "a string and development_history must be a JSON array."
        )
        response = self.llm.ask(
            prompt,
            system="You are a careful operating-system source analyst.",
            json_mode=True,
        )
        return DescriptionReport.model_validate(_normalize_description_payload(_json_payload(response)))

