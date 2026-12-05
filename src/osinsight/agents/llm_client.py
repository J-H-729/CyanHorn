from __future__ import annotations

import logging
import json
import os
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from dotenv import load_dotenv
try:
    from openai import OpenAI
except ImportError:  # Optional until an online LLM call is requested.
    OpenAI = None  # type: ignore[assignment,misc]


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMConfig:
    api_key: str
    model: str
    base_url: str | None = None
    timeout: float = 60.0
    max_retries: int = 2
    max_tokens: int = 4096

    @classmethod
    def from_env(cls) -> "LLMConfig":
        load_dotenv()
        api_key = os.getenv("LLM_API_KEY", "").strip()
        model = os.getenv("LLM_MODEL", "").strip()
        if not api_key:
            raise ValueError("LLM_API_KEY is not configured")
        if not model:
            raise ValueError("LLM_MODEL is not configured")
        return cls(
            api_key=api_key,
            model=model,
            base_url=os.getenv("LLM_BASE_URL") or None,
            timeout=float(os.getenv("LLM_TIMEOUT", "60")),
            max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
            max_tokens=int(os.getenv("LLM_MAX_TOKENS", "4096")),
        )


class LLMClient:
    """Single OpenAI-compatible entry point for all agent model calls."""

    def __init__(self, config: LLMConfig):
        if OpenAI is None:
            raise RuntimeError("Install project dependencies before creating an LLMClient")
        client_args: dict[str, Any] = {
            "api_key": config.api_key,
            "timeout": config.timeout,
            "max_retries": 0,
        }
        if config.base_url:
            client_args["base_url"] = config.base_url
        self._client = OpenAI(**client_args)
        self.config = config

    def _ollama_endpoint(self) -> str | None:
        if not self.config.base_url:
            return None
        parsed = urlparse(self.config.base_url)
        if parsed.hostname not in {"localhost", "127.0.0.1", "::1"} or parsed.port != 11434:
            return None
        return f"{parsed.scheme}://{parsed.netloc}/api/chat"

    def _ask_ollama(
        self,
        endpoint: str,
        messages: list[dict[str, str]],
        *,
        temperature: float,
        json_mode: bool,
        max_tokens: int | None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens or self.config.max_tokens,
            },
        }
        if json_mode:
            payload["format"] = "json"
        request = Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=self.config.timeout) as response:
            body = json.load(response)
        content = body.get("message", {}).get("content") if isinstance(body, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Ollama returned an empty response")
        return content

    def ask(
        self,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float = 0.0,
        json_mode: bool = False,
        max_tokens: int | None = None,
    ) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            started = time.monotonic()
            try:
                ollama_endpoint = self._ollama_endpoint()
                if ollama_endpoint:
                    content = self._ask_ollama(
                        ollama_endpoint, messages, temperature=temperature,
                        json_mode=json_mode, max_tokens=max_tokens,
                    )
                    logger.info("LLM model=%s duration=%.2fs attempt=%d", self.config.model, time.monotonic() - started, attempt + 1)
                    return content
                request = {
                    "model": self.config.model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens or self.config.max_tokens,
                }
                if json_mode:
                    request["response_format"] = {"type": "json_object"}
                response = self._client.chat.completions.create(
                    **request,
                )
                content = response.choices[0].message.content
                if not content:
                    raise RuntimeError("LLM returned an empty response")
                logger.info("LLM model=%s duration=%.2fs attempt=%d", self.config.model, time.monotonic() - started, attempt + 1)
                return content
            except Exception as error:
                last_error = error
                logger.debug("LLM model=%s duration=%.2fs attempt=%d error=%s",
                             self.config.model, time.monotonic() - started, attempt + 1, type(error).__name__)
                if attempt < self.config.max_retries:
                    time.sleep(2**attempt)
        raise RuntimeError("LLM request failed after retries") from last_error

