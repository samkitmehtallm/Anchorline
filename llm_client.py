"""Single provider-aware LLM call, shared by every caller.

Both ``decide.py`` (buy/skip on news) and ``rules_email.py`` (parsing a
rule-change email) need the same thing: send a system prompt + user content,
get strict JSON back. This exists so that choosing a provider happens in
exactly one place — a caller that hard-codes its own request (as this
project's first draft of ``rules_email.py`` did) silently ignores whatever
the user configured in ``LLM_PROVIDER``.
"""
from __future__ import annotations

import json
import logging

import requests

from anchorline import config

log = logging.getLogger(__name__)


def _extract_json(text: str) -> dict | None:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


def _call_anthropic(system_prompt: str, user_content: str, max_tokens: int) -> dict | None:
    if not config.SETTINGS.llm_api_key:
        return None
    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": config.SETTINGS.llm_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": config.SETTINGS.llm_model or "claude-sonnet-5",
                "max_tokens": max_tokens,
                "system": system_prompt,
                "messages": [{"role": "user", "content": user_content}],
            },
            timeout=30,
        )
        resp.raise_for_status()
        text = resp.json()["content"][0]["text"]
        return _extract_json(text)
    except Exception as exc:  # noqa: BLE001 — any failure falls through to the caller's own fallback
        log.warning("anthropic call failed: %s", exc)
        return None


def _call_openai_compatible(system_prompt: str, user_content: str, max_tokens: int) -> dict | None:
    """Covers any provider that speaks the OpenAI chat-completions shape,
    which includes Gemini (``.../v1beta/openai``), Groq, and OpenRouter."""
    if not (config.SETTINGS.llm_api_key and config.SETTINGS.llm_base_url):
        return None
    try:
        resp = requests.post(
            f"{config.SETTINGS.llm_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {config.SETTINGS.llm_api_key}"},
            json={
                "model": config.SETTINGS.llm_model or "gpt-4o-mini",
                "max_tokens": max_tokens,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ],
                "temperature": 0.1,
            },
            timeout=30,
        )
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"]
        return _extract_json(text)
    except Exception as exc:  # noqa: BLE001
        log.warning("openai-compatible call failed: %s", exc)
        return None


def call(system_prompt: str, user_content: str, max_tokens: int = 300) -> tuple[dict | None, str]:
    """Returns ``(parsed_json_or_None, model_label)``. ``model_label`` is set
    even on failure isn't meaningful then — callers should only use it when
    the first element isn't ``None``."""
    if config.SETTINGS.llm_provider == "anthropic":
        return (
            _call_anthropic(system_prompt, user_content, max_tokens),
            config.SETTINGS.llm_model or "claude-sonnet-5",
        )
    return (
        _call_openai_compatible(system_prompt, user_content, max_tokens),
        config.SETTINGS.llm_model or "openai-compatible",
    )
