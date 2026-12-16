from __future__ import annotations

import dataclasses

from anchorline import config as config_module
from anchorline import llm_client


class _FakeResponse:
    def __init__(self, json_data: dict, status: int = 200):
        self._json = json_data
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._json


def test_no_api_key_returns_none_without_a_request(monkeypatch, isolated_state):
    called = []
    monkeypatch.setattr(llm_client.requests, "post", lambda *a, **k: called.append(1))
    result, _ = llm_client.call("system", "user")
    assert result is None
    assert called == []  # must not even attempt a network call with no key


def test_anthropic_provider_calls_the_anthropic_endpoint(monkeypatch, isolated_state):
    settings = dataclasses.replace(isolated_state, llm_provider="anthropic", llm_api_key="sk-test")
    monkeypatch.setattr(config_module, "SETTINGS", settings)

    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        return _FakeResponse({"content": [{"text": '{"action": "buy", "conviction": 0.8}'}]})

    monkeypatch.setattr(llm_client.requests, "post", fake_post)
    result, label = llm_client.call("system", "user")
    assert "anthropic.com" in captured["url"]
    assert result == {"action": "buy", "conviction": 0.8}
    assert label  # a model label is returned


def test_non_anthropic_provider_uses_openai_compatible_shape(monkeypatch, isolated_state):
    # This is the Gemini case: any provider other than "anthropic" with a base_url set.
    settings = dataclasses.replace(
        isolated_state, llm_provider="gemini", llm_api_key="gm-test",
        llm_base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        llm_model="gemini-2.0-flash",
    )
    monkeypatch.setattr(config_module, "SETTINGS", settings)

    captured = {}

    def fake_post(url, headers=None, json=None, **kwargs):
        captured["url"] = url
        captured["headers"] = headers
        captured["model"] = json["model"]
        return _FakeResponse({"choices": [{"message": {"content": '{"changes": []}'}}]})

    monkeypatch.setattr(llm_client.requests, "post", fake_post)
    result, label = llm_client.call("system", "user")
    assert captured["url"].startswith("https://generativelanguage.googleapis.com")
    assert captured["url"].endswith("/chat/completions")
    assert captured["headers"]["Authorization"] == "Bearer gm-test"
    assert captured["model"] == "gemini-2.0-flash"
    assert result == {"changes": []}
    assert label == "gemini-2.0-flash"


def test_openai_compatible_without_base_url_returns_none(monkeypatch, isolated_state):
    settings = dataclasses.replace(isolated_state, llm_provider="gemini", llm_api_key="gm-test", llm_base_url=None)
    monkeypatch.setattr(config_module, "SETTINGS", settings)
    called = []
    monkeypatch.setattr(llm_client.requests, "post", lambda *a, **k: called.append(1))
    result, _ = llm_client.call("system", "user")
    assert result is None
    assert called == []


def test_malformed_json_response_is_treated_as_no_result(monkeypatch, isolated_state):
    settings = dataclasses.replace(isolated_state, llm_provider="anthropic", llm_api_key="sk-test")
    monkeypatch.setattr(config_module, "SETTINGS", settings)
    monkeypatch.setattr(
        llm_client.requests, "post",
        lambda *a, **k: _FakeResponse({"content": [{"text": "not json at all"}]}),
    )
    result, _ = llm_client.call("system", "user")
    assert result is None
