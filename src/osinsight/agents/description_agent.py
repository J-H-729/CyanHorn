from __future__ import annotations

import ast
import json
import re
from typing import Any

from .llm_client import LLMClient
from ..schemas import DescriptionReport


_THINK_BLOCK = re.compile(r"<think>.*?</think>", flags=re.DOTALL)


def _json_payload(text: str) -> dict[str, Any]:
    cleaned = _THINK_BLOCK.sub("", text).strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        cleaned = fenced.group(1).strip()

    candidates = [cleaned]
    start = cleaned.find("{")
    if start >= 0 and start > 0:
        candidates.append(cleaned[start:])

    last_error: Exception | None = None
    for candidate in candidates:
        try:
            payload = json.loads(candidate)
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError as error:
            last_error = error

        try:
            payload, _ = json.JSONDecoder().raw_decode(candidate)
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError as error:
            last_error = error

        try:
            payload = ast.literal_eval(candidate)
            if isinstance(payload, dict):
                return payload
        except (SyntaxError, ValueError):
            pass

        repaired = candidate.replace("“", '"').replace("”", '"').replace("’", "'")
        repaired = re.sub(r",\s*([}\]])", r"\1", repaired)
        repaired = re.sub(r"([{,]\s*)([A-Za-z_][A-Za-z0-9_-]*)(\s*:)", r'\1"\2"\3', repaired)
        try:
            payload = json.loads(repaired)
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError as error:
            last_error = error
        try:
            payload = ast.literal_eval(repaired)
            if isinstance(payload, dict):
                return payload
        except (SyntaxError, ValueError):
            pass

    if last_error is not None:
        snippet = cleaned[:240].replace("\n", "\\n")
        raise ValueError(f"LLM response was not valid JSON. Response starts with {snippet!r}") from last_error
    raise ValueError("LLM response did not contain a JSON object")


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
    elif isinstance(features, str):
        payload["technical_features"] = [features]
    return payload


def select_indexed_facts(llm: LLMClient, facts: list[str]) -> str:
    response = llm.ask(
        "/no_think\n你是操作系统竞赛评审助手。从以下已经核实的事实中选择最能帮助读者理解"
        "本次报告的两条，优先说明架构和源码特征。只返回 JSON，字段 sentences 为两个互异的整数编号。\n"
        + json.dumps(dict(enumerate(facts, start=1)), ensure_ascii=False),
        json_mode=True, max_tokens=128,
    )
    choices = _json_payload(response).get("sentences")
    if (not isinstance(choices, list) or len(choices) != 2 or
            not all(type(i) is int and 1 <= i <= len(facts) for i in choices) or choices[0] == choices[1]):
        raise ValueError("Invalid overview sentence selection")
    return "".join(facts[i - 1] for i in choices)


class DescriptionAgent:
    """Generates a source-grounded description from parser output."""

    def __init__(self, llm: LLMClient):
        self.llm = llm

    def summarize_project(self, project: dict[str, Any]) -> str:
        response = self.llm.ask(
            "/no_think\nWrite a factual Chinese overview in at most two short sentences. "
            "Use only the supplied project metadata and indexed counts. Leave unknown fields unresolved. "
            "Return only the overview in plain text.\n\n"
            f"Project metadata:\n{json.dumps(project, ensure_ascii=False)}",
            system="You summarize indexed operating-system project facts.",
            max_tokens=384,
        )
        overview = _THINK_BLOCK.sub("", response).strip()
        if not overview:
            raise ValueError("The description model did not return an overview")
        return overview

    def run(self, project: dict[str, Any], evidence: list[dict[str, Any]]) -> DescriptionReport:
        prompt = (
            "/no_think\nCreate a JSON-only operating-system project description. "
            "Use only the supplied metadata and evidence. Every technical claim "
            "must reference an evidence item. Mark uncertain claims as needs_review. "
            "Keep the overview to two sentences and list up to six modules and key functions. "
            "Keep the development history, technical features and evidence lists short.\n\n"
            f"Project:\n{json.dumps(project, ensure_ascii=False, indent=2)}\n\n"
            f"Evidence:\n{json.dumps(evidence, ensure_ascii=False, indent=2)}\n\n"
            "Return fields project_id, overview, architecture, modules, key_functions, "
            "development_history, technical_features, evidence. architecture must be "
            "a string and development_history must be a JSON array. Return strict JSON "
            "with double-quoted keys, no trailing commas, and no Markdown fences."
        )
        response = self.llm.ask(
            prompt,
            system="You are a careful operating-system source analyst.",
            json_mode=True,
        )
        try:
            payload = _json_payload(response)
        except ValueError:
            retry_prompt = (
                f"{prompt}\n\nThe previous response was incomplete or invalid. Return one compact, "
                "complete JSON object. Keep overview to two sentences, modules and "
                "key_functions to eight items each, development_history to three items, "
                "and technical_features to eight items."
            )
            config = getattr(self.llm, "config", None)
            retry_max_tokens = max(getattr(config, "max_tokens", 0) * 2, 4096)
            try:
                response = self.llm.ask(
                    retry_prompt,
                    system="You are a careful operating-system source analyst.",
                    json_mode=True,
                    max_tokens=retry_max_tokens,
                )
            except TypeError:
                raise
            payload = _json_payload(response)
        return DescriptionReport.model_validate(_normalize_description_payload(payload))

