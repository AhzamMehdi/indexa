"""Read, store and remove provider credentials.

Resolution order for a provider: its environment variables, then the OS
credential store, then (Anthropic only) the Anthropic CLI sign-in, which the
Anthropic SDK reads itself, so Indexa never touches that sign-in's files.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from indexa.ai.providers import get_provider
from indexa.paths import config_dir

SERVICE = "indexa"
_PREFERENCES = "connections.json"  # non-secret: which providers use a sign-in instead of a key


class CredentialStoreError(RuntimeError):
    pass


@dataclass(frozen=True)
class Credential:
    provider: str
    key: str | None
    source: str | None  # "env:NAME", "keychain", "sign-in" or None

    @property
    def connected(self) -> bool:
        return self.source is not None

    def describe(self) -> str:
        if self.source is None:
            return "not connected"
        if self.source.startswith("env:"):
            return f"from the {self.source[4:]} environment variable"
        if self.source == "keychain":
            return f"key stored in {store_name()}"
        return "using your Anthropic CLI sign-in"


def store_name() -> str:
    """A human name for the credential store in use."""
    backend = type(keyring.get_keyring()).__name__
    if "WinVault" in backend:
        return "Windows Credential Manager"
    if backend.startswith("macOS") or "Keychain" in backend:
        return "your macOS Keychain"
    if "SecretService" in backend or "KWallet" in backend:
        return "your desktop keyring"
    return "your system keyring"


def get(provider_id: str) -> Credential:
    provider = get_provider(provider_id)
    for var in provider.env_vars:
        value = os.environ.get(var, "").strip()
        if value:
            return Credential(provider_id, value, f"env:{var}")
    if provider.needs_key:
        try:
            stored = keyring.get_password(SERVICE, provider_id)
        except KeyringError:
            stored = None
        if stored:
            return Credential(provider_id, stored, "keychain")
    if provider.sign_in == "ant" and _preferences().get(provider_id, {}).get("use_sign_in"):
        return Credential(provider_id, None, "sign-in")
    return Credential(provider_id, None, None)


def store_key(provider_id: str, key: str) -> None:
    get_provider(provider_id)
    try:
        keyring.set_password(SERVICE, provider_id, key)
    except KeyringError as exc:
        var = get_provider(provider_id).env_vars[0] if get_provider(provider_id).env_vars else None
        hint = f" Set the {var} environment variable instead." if var else ""
        raise CredentialStoreError(f"No usable credential store on this computer ({type(exc).__name__}).{hint}") from None
    _set_sign_in(provider_id, False)


def use_sign_in(provider_id: str) -> None:
    """Remember that this provider authenticates with a CLI sign-in rather than a stored key."""
    if get_provider(provider_id).sign_in != "ant":
        raise ValueError(f"{provider_id} has no CLI sign-in")
    _set_sign_in(provider_id, True)


def delete(provider_id: str) -> bool:
    """Forget a stored key or sign-in. Returns whether anything was removed."""
    get_provider(provider_id)
    removed = False
    try:
        keyring.delete_password(SERVICE, provider_id)
        removed = True
    except PasswordDeleteError:
        pass
    except KeyringError as exc:
        raise CredentialStoreError(f"Couldn't update the credential store ({type(exc).__name__}).") from None
    if _preferences().get(provider_id, {}).get("use_sign_in"):
        _set_sign_in(provider_id, False)
        removed = True
    return removed


def _preferences() -> dict:
    try:
        data = json.loads((config_dir() / _PREFERENCES).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _set_sign_in(provider_id: str, enabled: bool) -> None:
    prefs = _preferences()
    if enabled:
        prefs[provider_id] = {"use_sign_in": True}
    elif provider_id in prefs:
        del prefs[provider_id]
    else:
        return
    path = config_dir() / _PREFERENCES
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
