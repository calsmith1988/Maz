"""
Native LLM runtime with fallback tracking.
Replaces legacy backend.integrations.llm_provider adapter.

Supports two modes:
1. Configured: when OPENAI_API_KEY (or MAZ_LLM_API_KEY) is set, makes real API calls.
2. Unconfigured: returns a structured "no LLM configured" response without failing.

All core decision paths (insights, policy, execution) are deterministic and
do not require LLM. This runtime is used only for:
- Strategy review (advanced_intelligence, deferred)
- Natural-language summary enrichment (optional)
"""

import json
import os
from dataclasses import dataclass, field
from typing import Any


@dataclass
class LLMStats:
    primary_calls: int = 0
    primary_failures: int = 0
    fallback_attempts: int = 0
    fallback_successes: int = 0
    fallback_failures: int = 0
    by_model: dict[str, int] = field(default_factory=dict)


class LLMRuntime:
    """
    Native LLM provider with stats tracking and graceful degradation.
    """

    def __init__(
        self,
        *,
        api_key: str = "",
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        legacy_provider: Any | None = None,
    ) -> None:
        self.stats = LLMStats()
        self._api_key = api_key or os.environ.get("MAZ_LLM_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")
        self._model = model
        self._base_url = base_url
        self._legacy_provider = legacy_provider

    @property
    def configured(self) -> bool:
        return bool(self._api_key) or self._legacy_provider is not None

    async def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        system: str = "",
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        self.stats.primary_calls += 1

        if self._legacy_provider is not None:
            return await self._chat_legacy(messages=messages, system=system, tools=tools)

        if not self._api_key:
            return {
                "text": "[LLM not configured — deterministic path only]",
                "tool_calls": [],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "model": "none",
            }

        return await self._chat_native(messages=messages, system=system, tools=tools)

    async def _chat_native(
        self,
        *,
        messages: list[dict[str, Any]],
        system: str = "",
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Make a real OpenAI-compatible API call via aiohttp."""
        try:
            import aiohttp
        except ImportError:
            self.stats.primary_failures += 1
            return {
                "text": "[aiohttp not available for LLM calls]",
                "tool_calls": [],
                "usage": {},
                "model": self._model,
            }

        request_messages = []
        if system:
            request_messages.append({"role": "system", "content": system})
        request_messages.extend(messages)

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": request_messages,
        }
        if tools:
            payload["tools"] = tools

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self._base_url}/chat/completions",
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=60),
                ) as resp:
                    if resp.status != 200:
                        body = await resp.text()
                        self.stats.primary_failures += 1
                        return {
                            "text": f"[LLM error {resp.status}: {body[:200]}]",
                            "tool_calls": [],
                            "usage": {},
                            "model": self._model,
                        }
                    data = await resp.json()
        except Exception as exc:
            self.stats.primary_failures += 1
            return {
                "text": f"[LLM call failed: {exc}]",
                "tool_calls": [],
                "usage": {},
                "model": self._model,
            }

        choice = data.get("choices", [{}])[0]
        message = choice.get("message", {})
        text = message.get("content", "")
        tool_calls = [
            {
                "id": tc.get("id", ""),
                "function": tc.get("function", {}),
                "type": tc.get("type", "function"),
            }
            for tc in (message.get("tool_calls") or [])
        ]
        usage = data.get("usage", {})

        model_key = data.get("model", self._model)
        self.stats.by_model[model_key] = self.stats.by_model.get(model_key, 0) + 1

        return {
            "text": text,
            "tool_calls": tool_calls,
            "usage": usage,
            "model": model_key,
        }

    async def _chat_legacy(
        self,
        *,
        messages: list[dict[str, Any]],
        system: str = "",
        tools: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Delegate to injected legacy provider (for backward compatibility in tests)."""
        try:
            response = await self._legacy_provider.chat(
                messages=messages, system=system, tools=tools,
            )
            stats = self._legacy_provider.get_stats()
            self.stats.primary_calls = int(stats.get("primary_calls", 0))
            self.stats.primary_failures = int(stats.get("primary_failures", 0))
            self.stats.fallback_attempts = int(stats.get("fallback_attempts", 0))
            self.stats.fallback_successes = int(stats.get("fallback_successes", 0))
            self.stats.fallback_failures = int(stats.get("fallback_failures", 0))
            return {
                "text": response.text,
                "tool_calls": [tc.__dict__ for tc in response.tool_calls],
                "usage": response.usage,
            }
        except Exception as exc:
            self.stats.primary_failures += 1
            return {
                "text": f"[Legacy LLM failed: {exc}]",
                "tool_calls": [],
                "usage": {},
            }

    def get_stats(self) -> dict[str, Any]:
        return {
            "primary_calls": self.stats.primary_calls,
            "primary_failures": self.stats.primary_failures,
            "fallback_attempts": self.stats.fallback_attempts,
            "fallback_successes": self.stats.fallback_successes,
            "fallback_failures": self.stats.fallback_failures,
            "by_model": dict(self.stats.by_model),
            "configured": self.configured,
        }
