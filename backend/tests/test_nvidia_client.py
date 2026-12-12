"""Tests for the shared NVIDIA NIM client (no network is used)."""
from __future__ import annotations

import json

import pytest

import app.services.nvidia_client as nvidia_module
from app.services.nvidia_client import (
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_REASONING_EFFORT,
    NvidiaClient,
    NvidiaUnavailable,
)


def test_defaults_match_the_shared_contract():
    client = NvidiaClient("test-key")
    assert client.model == DEFAULT_MODEL == "nvidia/nemotron-3-ultra-550b-a55b"
    assert client.base_url == DEFAULT_BASE_URL == "https://integrate.api.nvidia.com/v1"
    assert client.api_url == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert client.reasoning_effort == DEFAULT_REASONING_EFFORT == "medium"
    assert client.enabled is True


def test_payload_contains_model_messages_and_medium_reasoning():
    client = NvidiaClient("test-key")
    payload = client.build_payload("SYSTEM RULES", "USER DATA")

    assert payload["model"] == "nvidia/nemotron-3-ultra-550b-a55b"
    assert payload["reasoning_effort"] == "medium"
    assert payload["stream"] is False
    assert payload["response_format"] == {"type": "json_object"}
    assert payload["max_tokens"] == 4096
    assert payload["messages"] == [
        {"role": "system", "content": "SYSTEM RULES"},
        {"role": "user", "content": "USER DATA"},
    ]
    # The API key must never be part of the request body.
    assert "test-key" not in json.dumps(payload)


def test_invalid_reasoning_effort_falls_back_to_medium():
    assert NvidiaClient("key", reasoning_effort="extreme").reasoning_effort == "medium"
    assert NvidiaClient("key", reasoning_effort="HIGH").reasoning_effort == "high"
    assert NvidiaClient("key", reasoning_effort="").reasoning_effort == "medium"


def test_missing_key_never_calls_the_network(monkeypatch):
    called = {"post": False}

    def fake_post(*args, **kwargs):  # pragma: no cover - must not run
        called["post"] = True
        raise AssertionError("network must not be used without a key")

    monkeypatch.setattr(nvidia_module.requests, "post", fake_post)
    client = NvidiaClient("")
    assert client.enabled is False
    with pytest.raises(NvidiaUnavailable):
        client.chat_json("system", "user")
    assert called["post"] is False


def test_chat_json_builds_expected_http_request(monkeypatch):
    captured = {}

    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {
                "choices": [
                    {"message": {"content": json.dumps({"nutrition_analysis": {"summary": "ok"}})}}
                ]
            }

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update({"url": url, "headers": headers, "json": json, "timeout": timeout})
        return FakeResponse()

    monkeypatch.setattr(nvidia_module.requests, "post", fake_post)
    client = NvidiaClient("secret-key", timeout=12)
    result = client.chat_json("system prompt", "user prompt")

    assert captured["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer secret-key"
    assert captured["headers"]["Content-Type"] == "application/json"
    assert captured["json"]["model"] == DEFAULT_MODEL
    assert captured["json"]["reasoning_effort"] == "medium"
    assert captured["timeout"] == 12
    assert result == {"nutrition_analysis": {"summary": "ok"}}


def test_markdown_fenced_json_is_parsed(monkeypatch):
    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {"choices": [{"message": {"content": "```json\n{\"ok\": true}\n```"}}]}

    monkeypatch.setattr(nvidia_module.requests, "post", lambda *a, **k: FakeResponse())
    result = NvidiaClient("key").chat_json("s", "u")
    assert result == {"ok": True}


@pytest.mark.parametrize("status", [400, 401, 403, 429, 500, 503])
def test_http_errors_raise_without_leaking_the_key(monkeypatch, status):
    class FakeResponse:
        status_code = status

        @staticmethod
        def json():  # pragma: no cover - must not be called on error
            return {}

    monkeypatch.setattr(nvidia_module.requests, "post", lambda *a, **k: FakeResponse())
    client = NvidiaClient("super-secret-key")
    with pytest.raises(NvidiaUnavailable) as excinfo:
        client.chat_json("s", "u")
    assert "super-secret-key" not in str(excinfo.value)


def test_network_exception_becomes_unavailable(monkeypatch):
    def boom(*args, **kwargs):
        raise nvidia_module.requests.ConnectionError("connection refused")

    monkeypatch.setattr(nvidia_module.requests, "post", boom)
    with pytest.raises(NvidiaUnavailable):
        NvidiaClient("key").chat_json("s", "u")


def test_non_json_model_output_is_rejected(monkeypatch):
    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {"choices": [{"message": {"content": "I cannot answer in JSON."}}]}

    monkeypatch.setattr(nvidia_module.requests, "post", lambda *a, **k: FakeResponse())
    with pytest.raises(NvidiaUnavailable):
        NvidiaClient("key").chat_json("s", "u")


def test_truncated_response_is_rejected(monkeypatch):
    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {"content": '{"nutrition_analysis": '},
                    }
                ]
            }

    monkeypatch.setattr(nvidia_module.requests, "post", lambda *a, **k: FakeResponse())
    with pytest.raises(NvidiaUnavailable) as excinfo:
        NvidiaClient("key").chat_json("s", "u")
    assert "truncated" in str(excinfo.value).lower()


def test_list_content_parts_are_joined(monkeypatch):
    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": [
                                {"type": "text", "text": '{"ok": '},
                                {"type": "text", "text": "true}"},
                            ]
                        },
                    }
                ]
            }

    monkeypatch.setattr(nvidia_module.requests, "post", lambda *a, **k: FakeResponse())
    assert NvidiaClient("key").chat_json("s", "u") == {"ok": True}
