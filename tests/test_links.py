import json
import subprocess
import tomllib

import pytest
from fastapi.testclient import TestClient

from indexa import cli
from indexa.ai import links
from indexa.server.app import ServerSettings, create_app


@pytest.fixture
def home(tmp_path):
    return tmp_path / "home"  # what conftest points links._home at


def test_cursor_link_keeps_other_servers(home):
    settings = home / ".cursor" / "mcp.json"
    settings.parent.mkdir(parents=True)
    settings.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "keep": 1}))

    assert "Linked Cursor" in links.link("cursor")
    data = json.loads(settings.read_text())
    assert data["keep"] == 1 and data["mcpServers"]["other"] == {"command": "x"}
    entry = data["mcpServers"]["indexa"]
    assert entry["args"] == ["-m", "indexa", "mcp"] and entry["command"].lower().endswith(("python", "python.exe"))
    assert links.linked("cursor")

    links.link("cursor", allow_private=True)  # relinking updates in place
    assert json.loads(settings.read_text())["mcpServers"]["indexa"]["args"][-1] == "--allow-private"

    assert links.unlink("cursor") == "Unlinked Cursor."
    assert json.loads(settings.read_text())["mcpServers"] == {"other": {"command": "x"}}
    assert links.unlink("cursor") == "Cursor wasn't linked."


def test_gemini_settings_with_comments_are_left_alone(home):
    settings = home / ".gemini" / "settings.json"
    settings.parent.mkdir(parents=True)
    original = '{\n  // my settings\n  "theme": "dark"\n}\n'
    settings.write_text(original)
    with pytest.raises(links.LinkError, match="by hand"):
        links.link("gemini")
    assert settings.read_text() == original


def test_gemini_link_sets_a_long_timeout(home):
    (home / ".gemini").mkdir(parents=True)
    links.link("gemini")
    entry = json.loads((home / ".gemini" / "settings.json").read_text())["mcpServers"]["indexa"]
    assert entry["timeout"] == links.TOOL_TIMEOUT_SECONDS * 1000


def test_codex_link_edits_only_its_own_table(home):
    config = home / ".codex" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text('model = "o4"\n\n[mcp_servers.other]\ncommand = "x"\n\n[profiles.fast]\nmodel = "mini"\n')

    links.link("codex")
    links.link("codex")  # twice: still one table
    text = config.read_text()
    assert text.count("[mcp_servers.indexa]") == 1
    data = tomllib.loads(text)
    assert data["mcp_servers"]["indexa"]["args"] == ["-m", "indexa", "mcp"]
    assert data["mcp_servers"]["indexa"]["tool_timeout_sec"] == links.TOOL_TIMEOUT_SECONDS
    assert data["mcp_servers"]["other"] == {"command": "x"} and data["profiles"]["fast"]["model"] == "mini"

    links.unlink("codex")
    data = tomllib.loads(config.read_text())
    assert "indexa" not in data["mcp_servers"] and data["model"] == "o4" and data["profiles"]["fast"]["model"] == "mini"


def test_broken_codex_config_is_not_touched(home):
    config = home / ".codex" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("this is = = not toml")
    with pytest.raises(links.LinkError, match="won't edit"):
        links.link("codex")
    assert config.read_text() == "this is = = not toml"


def test_claude_code_is_linked_through_its_own_cli(home, monkeypatch):
    monkeypatch.setattr(links, "_which", lambda name: "/bin/claude" if name == "claude" else None)
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    links.link("claude-code", run=run)
    assert calls[0][:7] == ["/bin/claude", "mcp", "add", "--scope", "user", "--transport", "stdio"]
    assert calls[0][7:10] == ["indexa", "--", links.server_command()[0]]

    # Already linked (as Claude Code records it): relinking removes first, then adds.
    home.mkdir(parents=True, exist_ok=True)
    (home / ".claude.json").write_text(json.dumps({"mcpServers": {"indexa": {}}, "oauthAccount": {"x": 1}}))
    calls.clear()
    links.link("claude-code", run=run)
    assert [c[1:3] for c in calls] == [["mcp", "remove"], ["mcp", "add"]]

    def failing(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 1, "", "Error: something broke\n")

    with pytest.raises(links.LinkError, match="something broke"):
        links.unlink("claude-code", run=failing)


def test_apps_that_are_not_installed_are_refused():
    with pytest.raises(links.LinkError, match="installed"):
        links.link("cursor")
    with pytest.raises(links.LinkError, match="unknown app"):
        links.link("notepad")


def test_manual_steps_show_the_exact_config():
    steps = links.manual_steps("claude-code")
    assert steps.startswith("claude mcp add --scope user --transport stdio indexa -- ")
    assert "[mcp_servers.indexa]" in links.manual_steps("codex")
    assert '"mcpServers"' in links.manual_steps("cursor")


def test_cli_link_commands(home, capsys):
    assert cli.main(["link"]) == 0
    assert "Claude Code" in capsys.readouterr().out
    assert cli.main(["link", "cursor"]) == cli.EXIT_USAGE  # not installed
    (home / ".cursor").mkdir(parents=True)
    assert cli.main(["link", "cursor"]) == 0
    assert cli.main(["link", "cursor", "--print"]) == 0
    assert '"indexa"' in capsys.readouterr().out
    assert cli.main(["unlink", "cursor"]) == 0
    assert cli.main(["link", "notepad"]) == cli.EXIT_USAGE


def test_link_endpoints(home):
    (home / ".cursor").mkdir(parents=True)
    client = TestClient(create_app(ServerSettings(static_dir=None)), base_url="http://localhost:8484", headers={"X-Indexa": "1"})
    rows = {row["id"]: row for row in client.get("/api/links").json()}
    assert rows["cursor"]["installed"] and not rows["cursor"]["linked"] and not rows["codex"]["installed"]

    linked = client.post("/api/links/cursor").json()
    assert linked["linked"] and "Linked Cursor" in linked["message"]
    assert client.post("/api/links/codex").status_code == 400
    assert client.post("/api/links/notepad").status_code == 404
    assert not client.delete("/api/links/cursor").json()["linked"]
    # Changing another app's settings needs the X-Indexa header.
    bare = TestClient(create_app(ServerSettings(static_dir=None)), base_url="http://localhost:8484")
    assert bare.post("/api/links/cursor").status_code == 403
