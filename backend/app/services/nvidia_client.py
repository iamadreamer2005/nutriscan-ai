"""Shared NVIDIA NIM client.

Every AI-powered feature goes through this single client so the model, base
URL, reasoning effort and safety settings cannot drift between features.

The API key lives only in the server environment. It is never logged, returned
to clients, or shipped to the web frontend or the Android app.
"""
from __future__ import annotations

import json
import logging
import re

import requests

logger = logging.getLogger(__name__)

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)

# The public contract required by the project brief.
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_REASONING_EFFORT = "medium"
ALLOWED_REASONING_EFFORTS = {"low", "medium", "high"}


class NvidiaUnavailable(Exception):
    """Raised when the NVIDIA API cannot produce a usable answer."""


class NvidiaClient:
    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        api_url: str = "",
        timeout: float = 45.0,
        # Reasoning models spend completion tokens on hidden thinking. The old
        # 1600-token budget was routinely exhausted before the JSON answer.
        max_tokens: int = 4096,
        temperature: float = 0.2,
        base_url: str = DEFAULT_BASE_URL,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
    ):
        self.api_key = api_key or ""
        self.model = model or DEFAULT_MODEL
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.api_url = api_url or f"{self.base_url}/chat/completions"
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.temperature = temperature
        effort = (reasoning_effort or DEFAULT_REASONING_EFFORT).strip().lower()
        self.reasoning_effort = effort if effort in ALLOWED_REASONING_EFFORTS else DEFAULT_REASONING_EFFORT

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    def build_payload(self, system_prompt: str, user_prompt: str) -> dict:
        """Build the request body. Kept separate so it can be unit-tested."""
        return {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
            "top_p": 0.7,
            "max_tokens": self.max_tokens,
            "reasoning_effort": self.reasoning_effort,
            # Force structured output instead of relying on the prompt alone;
            # the coordinator validates the shape again as defence in depth.
            "response_format": {"type": "json_object"},
            "stream": False,
        }

    def chat_json(self, system_prompt: str, user_prompt: str) -> dict:
        """Send one OpenAI-compatible chat completion and parse the JSON reply."""
        if not self.enabled:
            raise NvidiaUnavailable("NVIDIA_API_KEY is not configured.")

        payload = self.build_payload(system_prompt, user_prompt)
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            response = requests.post(
                self.api_url, headers=headers, json=payload, timeout=self.timeout
            )
        except requests.RequestException as exc:
            # Log only the exception type: never the request headers or key.
            logger.warning("NVIDIA request failed: %s", type(exc).__name__)
            raise NvidiaUnavailable("NVIDIA API request failed.") from exc

        if response.status_code in (401, 403):
            logger.error("NVIDIA rejected the configured API key (HTTP %s).", response.status_code)
            raise NvidiaUnavailable("NVIDIA API key was rejected.")
        if response.status_code == 429:
            logger.warning("NVIDIA rate limit reached.")
            raise NvidiaUnavailable("NVIDIA API rate limit reached.")
        if response.status_code >= 400:
            logger.warning("NVIDIA API returned HTTP %s.", response.status_code)
            raise NvidiaUnavailable(f"NVIDIA API returned HTTP {response.status_code}.")

        try:
            body = response.json()
            choice = body["choices"][0]
            message = choice["message"]
            content = message.get("content")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise NvidiaUnavailable("NVIDIA API returned an unexpected payload.") from exc

        finish_reason = str(choice.get("finish_reason") or "").lower()
        if finish_reason in {"length", "max_tokens"}:
            raise NvidiaUnavailable(
                "NVIDIA response was truncated before a complete JSON answer was produced."
            )
        if isinstance(content, list):
            content = "".join(
                part.get("text", "")
                for part in content
                if isinstance(part, dict)
            )
        parsed = self._extract_json(content)
        if parsed is None:
            raise NvidiaUnavailable("NVIDIA response did not contain valid JSON.")
        return parsed

    @staticmethod
    def _extract_json(content: str) -> dict | None:
        if not isinstance(content, str):
            return None
        text = content.strip()
        # Remove markdown fences if the model ignored the instruction.
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]
        candidates = [text]
        match = _JSON_BLOCK_RE.search(text)
        if match:
            candidates.append(match.group(0))
        for candidate in candidates:
            try:
                parsed = json.loads(candidate)
            except (ValueError, TypeError):
                continue
            if isinstance(parsed, dict):
                return parsed
        return None
