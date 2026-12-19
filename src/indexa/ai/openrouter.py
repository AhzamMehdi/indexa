"""OpenRouter browser sign-in (OAuth with PKCE).

Flow, per https://openrouter.ai/docs/use-cases/oauth-pkce : send the user to
``/auth`` with a SHA-256 code challenge; OpenRouter redirects back to a
localhost callback with ``code`` (and our ``state``); exchanging the code with
the matching verifier returns an API key.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx

AUTH_URL = "https://openrouter.ai/auth"
EXCHANGE_URL = "https://openrouter.ai/api/v1/auth/keys"
FLOW_LIFETIME = 600.0  # OpenRouter codes expire after 10 minutes


class OpenRouterError(RuntimeError):
    pass


@dataclass
class Flow:
    verifier: str = field(default_factory=lambda: secrets.token_urlsafe(64))
    state: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    created: float = field(default_factory=time.monotonic)

    @property
    def challenge(self) -> str:
        digest = hashlib.sha256(self.verifier.encode("ascii")).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")

    @property
    def expired(self) -> bool:
        return time.monotonic() - self.created > FLOW_LIFETIME

    def authorize_url(self, callback_url: str) -> str:
        query = {
            "callback_url": callback_url,
            "code_challenge": self.challenge,
            "code_challenge_method": "S256",
            "state": self.state,
            "key_label": "Indexa",
        }
        return f"{AUTH_URL}?{urlencode(query)}"


class PendingFlows:
    """Sign-ins started but not yet finished, keyed by state."""

    def __init__(self) -> None:
        self._flows: dict[str, Flow] = {}

    def start(self) -> Flow:
        self._flows = {s: f for s, f in self._flows.items() if not f.expired}
        flow = Flow()
        self._flows[flow.state] = flow
        return flow

    def finish(self, state: str | None) -> Flow:
        flow = self._flows.pop(state or "", None)
        if flow is None or flow.expired:
            raise OpenRouterError("This sign-in link has expired or was already used. Start again.")
        return flow


async def exchange(code: str, flow: Flow, *, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Trade the callback's code for an API key."""
    body = {"code": code, "code_verifier": flow.verifier, "code_challenge_method": "S256"}
    try:
        async with httpx.AsyncClient(timeout=20.0, transport=transport) as client:
            response = await client.post(EXCHANGE_URL, json=body)
    except httpx.HTTPError:
        raise OpenRouterError("Couldn't reach OpenRouter. Check your internet connection.") from None
    if response.status_code != 200:
        raise OpenRouterError(f"OpenRouter didn't accept the sign-in (HTTP {response.status_code}). Start again.")
    try:
        key = response.json().get("key")
    except ValueError:
        key = None
    if not isinstance(key, str) or not key:
        raise OpenRouterError("OpenRouter's response had no key.")
    return key
