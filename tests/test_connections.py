import base64
import hashlib

import httpx
import keyring
import pytest
from keyring.errors import NoKeyringError

from indexa import cli
from indexa.ai import credentials, verify
from indexa.ai.openrouter import Flow, OpenRouterError, PendingFlows


def test_environment_variable_wins_over_stored_key(monkeypatch, isolated_credentials):
    credentials.store_key("gemini", "stored-key-123")
    assert credentials.get("gemini").source == "keychain"
    monkeypatch.setenv("GOOGLE_API_KEY", "env-key-456")
    cred = credentials.get("gemini")
    assert (cred.key, cred.source) == ("env-key-456", "env:GOOGLE_API_KEY")
    monkeypatch.setenv("GEMINI_API_KEY", "env-key-789")  # first variable listed takes priority
    assert credentials.get("gemini").source == "env:GEMINI_API_KEY"


def test_sign_in_preference_is_not_a_secret(tmp_path, isolated_credentials):
    credentials.use_sign_in("anthropic")
    cred = credentials.get("anthropic")
    assert cred.connected and cred.key is None and cred.source == "sign-in"
    assert isolated_credentials.items == {}  # nothing secret stored
    # storing a key replaces the sign-in, and disconnecting clears both
    credentials.store_key("anthropic", "sk-ant-key-123")
    assert credentials.get("anthropic").source == "keychain"
    assert credentials.delete("anthropic") is True
    assert not credentials.get("anthropic").connected
    assert credentials.delete("anthropic") is False
    with pytest.raises(ValueError):
        credentials.use_sign_in("openai")


def test_missing_credential_store_gives_a_way_out(monkeypatch):
    def broken(*args):
        raise NoKeyringError("no backend")

    monkeypatch.setattr(keyring, "set_password", broken)
    with pytest.raises(credentials.CredentialStoreError, match="OPENAI_API_KEY"):
        credentials.store_key("openai", "sk-123456789")


def test_pkce_challenge_is_s256_of_verifier():
    flow = Flow()
    expected = base64.urlsafe_b64encode(hashlib.sha256(flow.verifier.encode()).digest()).rstrip(b"=").decode()
    assert flow.challenge == expected
    assert 43 <= len(flow.verifier) <= 128
    url = httpx.URL(flow.authorize_url("http://localhost:1234/callback"))
    assert url.params["code_challenge"] == expected and url.params["state"] == flow.state


def test_expired_flows_are_refused(monkeypatch):
    flows = PendingFlows()
    flow = flows.start()
    flow.created -= 601
    with pytest.raises(OpenRouterError, match="expired"):
        flows.finish(flow.state)


@pytest.mark.parametrize(
    "status, ok, words",
    [(200, True, "Connected"), (401, False, "rejected"), (500, False, "HTTP 500")],
)
async def _check_openai(status, ok, words):
    transport = httpx.MockTransport(lambda r: httpx.Response(status, json={}))
    result = await verify.check("openai", "sk-123", transport=transport)
    assert result.ok is ok and words in result.message and "sk-123" not in result.message


@pytest.mark.parametrize("status, ok, words", [(200, True, "Connected"), (401, False, "rejected"), (500, False, "HTTP 500")])
def test_provider_check_never_echoes_the_key(status, ok, words):
    import asyncio

    asyncio.run(_check_openai(status, ok, words))


def test_ollama_reports_models():
    import asyncio

    transport = httpx.MockTransport(lambda r: httpx.Response(200, json={"models": [{"name": "llama3"}]}))
    result = asyncio.run(verify.check("ollama", None, transport=transport))
    assert result.ok and "1 model" in result.message


# -- CLI -------------------------------------------------------------------------------


def test_cli_connect_stores_a_checked_key(monkeypatch, capsys, isolated_credentials):
    monkeypatch.setattr("getpass.getpass", lambda prompt: "sk-typed-key-123")
    monkeypatch.setattr(verify, "check", _fake_check)
    assert cli.main(["connect", "openai"]) == 0
    assert isolated_credentials.items == {("indexa", "openai"): "sk-typed-key-123"}
    out = capsys.readouterr().out
    assert "Connected OpenAI" in out and "sk-typed-key-123" not in out

    assert cli.main(["connections"]) == 0
    assert "OpenAI" in capsys.readouterr().out

    assert cli.main(["disconnect", "openai"]) == 0
    assert isolated_credentials.items == {}


def test_cli_connect_refuses_a_bad_key(monkeypatch, isolated_credentials):
    monkeypatch.setattr("getpass.getpass", lambda prompt: "sk-bad")
    monkeypatch.setattr(verify, "check", _fake_check)
    assert cli.main(["connect", "openai"]) == cli.EXIT_USAGE
    assert isolated_credentials.items == {}


def test_cli_rejects_unknown_provider():
    assert cli.main(["connect", "nope"]) == cli.EXIT_USAGE
    assert cli.main(["disconnect", "nope"]) == cli.EXIT_USAGE


def test_plain_indexa_opens_the_app(monkeypatch):
    calls = []
    monkeypatch.setattr("indexa.server.launch.run", lambda **kwargs: calls.append(kwargs))
    assert cli.main(["--no-browser", "--port", "9123"]) == 0
    assert cli.main(["ui", "--allow-private"]) == 0
    assert calls == [
        {"port": 9123, "open_browser": False, "allow_private": False},
        {"port": None, "open_browser": True, "allow_private": True},
    ]


async def _fake_check(provider_id, key, transport=None):
    return verify.Check(key == "sk-typed-key-123", "Connected." if key == "sk-typed-key-123" else "The key was rejected.")
