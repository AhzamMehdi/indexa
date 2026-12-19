"""Check that a credential works with one cheap, read-only request.

Messages never include the key, and responses are reduced to a yes/no plus a
short reason.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass

import httpx

TIMEOUT = 15.0


@dataclass(frozen=True)
class Check:
    ok: bool
    message: str


def ollama_url() -> str:
    host = os.environ.get("OLLAMA_HOST", "").strip() or "127.0.0.1:11434"
    return host if "://" in host else f"http://{host}"


async def check(provider_id: str, key: str | None, *, transport: httpx.AsyncBaseTransport | None = None) -> Check:
    if provider_id == "anthropic":
        return await asyncio.to_thread(_check_anthropic, key)
    if provider_id == "ollama":
        return await _check_ollama(transport)
    if provider_id == "pagespeed":
        # PageSpeed has no free "who am I" call; a bad key shows up on the first run.
        return Check(True, "Saved. It will be used the next time you measure Core Web Vitals.")
    if not key:
        return Check(False, "No key to check.")
    requests = {
        "openai": ("https://api.openai.com/v1/models", {"Authorization": f"Bearer {key}"}),
        "gemini": ("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1", {"x-goog-api-key": key}),
        "openrouter": ("https://openrouter.ai/api/v1/key", {"Authorization": f"Bearer {key}"}),
    }
    if provider_id not in requests:
        return Check(False, f"Don't know how to check {provider_id}.")
    url, headers = requests[provider_id]
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, transport=transport) as client:
            response = await client.get(url, headers=headers)
    except httpx.HTTPError:
        return Check(False, f"Couldn't reach {httpx.URL(url).host}. Check your internet connection.")
    if response.status_code == 200:
        return Check(True, "Connected.")
    if response.status_code in (400, 401, 403):
        return Check(False, f"The key was rejected (HTTP {response.status_code}). Check that you copied all of it.")
    return Check(False, f"The provider returned HTTP {response.status_code}. Try again later.")


def _check_anthropic(key: str | None) -> Check:
    """Uses the official SDK. Without a key, the SDK resolves its own
    credentials, including an ``ant auth login`` sign-in."""
    import anthropic

    try:
        client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=TIMEOUT) if key else anthropic.Anthropic(
            max_retries=0, timeout=TIMEOUT
        )
        client.models.list(limit=1)
    except anthropic.AuthenticationError:
        return Check(False, "Anthropic rejected the credentials (HTTP 401).")
    except anthropic.PermissionDeniedError:
        return Check(False, "These credentials can't list models (HTTP 403). Check the key's workspace and permissions.")
    except anthropic.APIConnectionError:
        return Check(False, "Couldn't reach the Claude API. Check your internet connection.")
    except anthropic.APIStatusError as exc:
        return Check(False, f"The Claude API returned HTTP {exc.status_code}. Try again later.")
    except anthropic.AnthropicError:
        if key:
            return Check(False, "The Claude API request failed.")
        return Check(False, "No Claude sign-in found. Run `ant auth login` in a terminal first, or paste an API key.")
    return Check(True, "Connected to the Claude API.")


async def _check_ollama(transport: httpx.AsyncBaseTransport | None) -> Check:
    base = ollama_url()
    try:
        async with httpx.AsyncClient(timeout=2.0, transport=transport) as client:
            response = await client.get(f"{base}/api/tags")
        models = response.json().get("models", []) if response.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        models = None
    if models is None:
        return Check(False, f"Ollama isn't running at {base}. Install it and start it, then check again.")
    if not models:
        return Check(True, "Ollama is running, but has no models yet. Pull one with `ollama pull <model>`.")
    return Check(True, f"Ollama is running with {len(models)} model{'s' if len(models) != 1 else ''}.")
