"""LLM provider abstraction.

Supports OpenAI and Gemini behind one interface, plus a null provider so the
agent degrades to its deterministic engines when no key is configured.
"""

from __future__ import annotations

import json
import logging
import re
from abc import ABC, abstractmethod
from typing import Any

from ..core.config import settings

log = logging.getLogger(__name__)


class LLMUnavailable(RuntimeError):
    """Raised when no model is configured or the provider call fails."""


class LLMProvider(ABC):
    name: str = "none"
    available: bool = False

    @abstractmethod
    async def complete(self, system: str, user: str,
                       json_mode: bool = False) -> str: ...

    async def complete_json(self, system: str, user: str) -> Any:
        raw = await self.complete(system, user, json_mode=True)
        return parse_json(raw)


class NullProvider(LLMProvider):
    name = "heuristic"
    available = False

    async def complete(self, system: str, user: str, json_mode: bool = False) -> str:
        raise LLMUnavailable("no LLM provider configured")


class OpenAIProvider(LLMProvider):
    name = "openai"
    available = True

    def __init__(self) -> None:
        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(api_key=settings.openai_api_key,
                                   timeout=settings.llm_timeout_seconds)

    async def complete(self, system: str, user: str, json_mode: bool = False) -> str:
        kwargs: dict[str, Any] = {
            "model": settings.llm_model,
            "temperature": settings.llm_temperature,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        try:
            response = await self._client.chat.completions.create(**kwargs)
        except Exception as exc:  # noqa: BLE001
            raise LLMUnavailable(str(exc)) from exc
        return response.choices[0].message.content or ""


class GeminiProvider(LLMProvider):
    name = "gemini"
    available = True

    def __init__(self) -> None:
        from google import genai

        self._client = genai.Client(api_key=settings.gemini_api_key)

    async def complete(self, system: str, user: str, json_mode: bool = False) -> str:
        config: dict[str, Any] = {"system_instruction": system,
                                  "temperature": settings.llm_temperature}
        if json_mode:
            config["response_mime_type"] = "application/json"
        try:
            response = await self._client.aio.models.generate_content(
                model=settings.llm_model, contents=user, config=config)
        except Exception as exc:  # noqa: BLE001
            raise LLMUnavailable(str(exc)) from exc
        return response.text or ""


def parse_json(raw: str) -> Any:
    """Tolerant JSON extraction — models sometimes wrap output in prose/fences."""
    if not raw:
        raise LLMUnavailable("empty model response")
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(.+?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = text.find(opener), text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start: end + 1])
            except json.JSONDecodeError:
                continue
    raise LLMUnavailable("model did not return parseable JSON")


_provider: LLMProvider | None = None


def get_llm() -> LLMProvider:
    global _provider
    if _provider is not None:
        return _provider
    try:
        if settings.llm_provider == "openai" and settings.openai_api_key:
            _provider = OpenAIProvider()
        elif settings.llm_provider == "gemini" and settings.gemini_api_key:
            _provider = GeminiProvider()
        else:
            _provider = NullProvider()
    except Exception as exc:  # noqa: BLE001
        log.warning("LLM init failed (%s); using heuristic engine", exc)
        _provider = NullProvider()
    log.info("LLM provider: %s", _provider.name)
    return _provider
