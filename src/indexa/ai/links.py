"""Link Indexa to AI coding apps as an MCP server.

Once linked, the app's own AI (Claude Code, Codex, Cursor or Gemini CLI,
running under the user's own plan with that app) can call Indexa's read-only
checks, then explain the results or fix the site's code. Indexa never uses
those apps' sign-ins itself: their providers' terms reserve subscription
credentials for their own apps.

Each app is linked at user level, so Indexa is available in every project.
Claude Code is configured through its own ``claude mcp`` command; the others
through their documented config files, editing only Indexa's own entry.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SERVER_NAME = "indexa"
TOOL_TIMEOUT_SECONDS = 900  # big audits take a while; apps default to about a minute


class LinkError(RuntimeError):
    pass


@dataclass(frozen=True)
class App:
    id: str
    name: str
    docs_url: str


APPS: dict[str, App] = {
    a.id: a
    for a in (
        App("claude-code", "Claude Code", "https://code.claude.com/docs/en/mcp"),
        App("codex", "Codex", "https://developers.openai.com/codex/mcp"),
        App("cursor", "Cursor", "https://cursor.com/docs/context/mcp"),
        App("gemini", "Gemini CLI", "https://geminicli.com/docs/tools/mcp-server/"),
    )
}

Runner = Callable[..., subprocess.CompletedProcess]

# Seams for tests, which must never read or change the real apps' settings.
_which = shutil.which


def get_app(app_id: str) -> App:
    try:
        return APPS[app_id]
    except KeyError:
        raise LinkError(f"unknown app {app_id!r} (choose from {', '.join(APPS)})") from None


def server_command(allow_private: bool = False) -> list[str]:
    """How an app starts Indexa's MCP server: this Python, so it works in any virtualenv."""
    command = [sys.executable, "-m", "indexa", "mcp"]
    if allow_private:
        command.append("--allow-private")
    return command


def _join(command: list[str]) -> str:
    return subprocess.list2cmdline(command) if sys.platform == "win32" else shlex.join(command)


# -- where each app keeps its settings ----------------------------------------------


def _home() -> Path:
    return Path.home()


def claude_settings() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(base) / ".claude.json" if base else _home() / ".claude.json"


def codex_settings() -> Path:
    return Path(os.environ.get("CODEX_HOME") or _home() / ".codex") / "config.toml"


def cursor_settings() -> Path:
    return _home() / ".cursor" / "mcp.json"


def gemini_settings() -> Path:
    return _home() / ".gemini" / "settings.json"


SETTINGS_FILE: dict[str, Callable[[], Path]] = {
    "claude-code": claude_settings,
    "codex": codex_settings,
    "cursor": cursor_settings,
    "gemini": gemini_settings,
}


def installed(app_id: str) -> bool:
    if app_id == "claude-code":
        return _which("claude") is not None
    if app_id == "codex":
        return _which("codex") is not None or codex_settings().parent.is_dir()
    if app_id == "cursor":
        return cursor_settings().parent.is_dir() or any(_which(c) for c in ("cursor", "cursor-agent"))
    if app_id == "gemini":
        return _which("gemini") is not None or gemini_settings().parent.is_dir()
    raise LinkError(f"unknown app {app_id!r}")


def linked(app_id: str) -> bool:
    """Whether the app's user settings list Indexa. Reads only that entry."""
    get_app(app_id)
    path = SETTINGS_FILE[app_id]()
    try:
        if app_id == "codex":
            servers = tomllib.loads(path.read_text(encoding="utf-8")).get("mcp_servers", {})
        else:
            servers = json.loads(path.read_text(encoding="utf-8")).get("mcpServers", {})
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(servers, dict) and SERVER_NAME in servers


def manual_steps(app_id: str, allow_private: bool = False) -> str:
    """What to do by hand when automatic linking isn't possible."""
    command = server_command(allow_private)
    if app_id == "claude-code":
        return f"claude mcp add --scope user --transport stdio {SERVER_NAME} -- {_join(command)}"
    if app_id == "codex":
        return f"Add to {codex_settings()}:\n\n{_codex_table(command)}"
    entry = _json_entry(app_id, command)
    return f"Add to {SETTINGS_FILE[app_id]()}:\n\n" + json.dumps({"mcpServers": {SERVER_NAME: entry}}, indent=2)


def link_status(app_id: str) -> dict[str, Any]:
    app = get_app(app_id)
    return {
        "id": app.id,
        "name": app.name,
        "installed": installed(app_id),
        "linked": linked(app_id),
        "settings_file": str(SETTINGS_FILE[app_id]()),
        "docs_url": app.docs_url,
        "manual": manual_steps(app_id),
    }


# -- linking ----------------------------------------------------------------------------


def link(app_id: str, *, allow_private: bool = False, run: Runner = subprocess.run) -> str:
    """Add (or update) Indexa in the app's user settings. Returns a message for the user."""
    app = get_app(app_id)
    if not installed(app_id):
        raise LinkError(f"{app.name} doesn't seem to be installed on this computer.")
    command = server_command(allow_private)
    if app_id == "claude-code":
        if linked(app_id):
            _claude(["mcp", "remove", SERVER_NAME, "--scope", "user"], run)
        _claude(["mcp", "add", "--scope", "user", "--transport", "stdio", SERVER_NAME, "--", *command], run)
    elif app_id == "codex":
        _edit_codex(command)
    else:
        _edit_json(app_id, lambda servers: servers.__setitem__(SERVER_NAME, _json_entry(app_id, command)))
    return f"Linked {app.name}. Start a new {app.name} session, then ask it to audit your site with Indexa."


def unlink(app_id: str, *, run: Runner = subprocess.run) -> str:
    app = get_app(app_id)
    if not linked(app_id):
        return f"{app.name} wasn't linked."
    if app_id == "claude-code":
        if not installed(app_id):
            raise LinkError("The `claude` command wasn't found, so its settings can't be changed.")
        _claude(["mcp", "remove", SERVER_NAME, "--scope", "user"], run)
    elif app_id == "codex":
        _edit_codex(None)
    else:
        _edit_json(app_id, lambda servers: servers.pop(SERVER_NAME, None))
    return f"Unlinked {app.name}."


def _claude(args: list[str], run: Runner) -> None:
    executable = _which("claude")
    if executable is None:
        raise LinkError("The `claude` command wasn't found. Install Claude Code, or run:\n" + manual_steps("claude-code"))
    try:
        result = run([executable, *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LinkError(f"Couldn't run `claude mcp`: {exc}") from None
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        raise LinkError(f"`claude mcp {args[1]}` failed: {detail[-1][:300] if detail else result.returncode}")


def _json_entry(app_id: str, command: list[str]) -> dict[str, Any]:
    entry: dict[str, Any] = {"command": command[0], "args": command[1:]}
    if app_id == "gemini":
        entry["timeout"] = TOOL_TIMEOUT_SECONDS * 1000  # milliseconds
    return entry


def _edit_json(app_id: str, change: Callable[[dict], Any]) -> None:
    path = SETTINGS_FILE[app_id]()
    name = APPS[app_id].name
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except ValueError:
        raise LinkError(
            f"{path} isn't plain JSON (it may contain comments), so Indexa won't edit it. "
            f"Add this by hand:\n{manual_steps(app_id)}"
        ) from None
    except OSError as exc:
        raise LinkError(f"Couldn't read {name}'s settings: {exc}") from None
    if not isinstance(data, dict) or not isinstance(data.setdefault("mcpServers", {}), dict):
        raise LinkError(f"{path} has an unexpected layout, so Indexa won't edit it.")
    change(data["mcpServers"])
    _write(path, json.dumps(data, indent=2) + "\n")


def _codex_table(command: list[str]) -> str:
    args = ", ".join(json.dumps(a) for a in command[1:])
    return (
        f"[mcp_servers.{SERVER_NAME}]\n"
        f"command = {json.dumps(command[0])}\n"
        f"args = [{args}]\n"
        f"tool_timeout_sec = {TOOL_TIMEOUT_SECONDS}\n"
    )


def _without_indexa_table(text: str) -> str:
    """Remove [mcp_servers.indexa] and its sub-tables, leaving everything else as written."""
    own = (f"[mcp_servers.{SERVER_NAME}]", f"[mcp_servers.{SERVER_NAME}.")
    kept, skipping = [], False
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if stripped.startswith("["):
            skipping = stripped.startswith(own)
        if not skipping:
            kept.append(line)
    return "".join(kept)


def _edit_codex(command: list[str] | None) -> None:
    """Add Indexa's table to Codex's config.toml, or remove it when ``command`` is None."""
    path = codex_settings()
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        tomllib.loads(text)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise LinkError(f"Couldn't read {path} ({exc}), so Indexa won't edit it.") from None
    text = _without_indexa_table(text)
    if command is not None:
        text = text.rstrip("\n") + ("\n\n" if text.strip() else "") + _codex_table(command)
    try:
        servers = tomllib.loads(text).get("mcp_servers", {})
    except tomllib.TOMLDecodeError:
        servers = None
    if servers is None or (SERVER_NAME in servers) != (command is not None):
        raise LinkError(f"Indexa couldn't update {path} safely. Edit it by hand:\n{manual_steps('codex')}")
    _write(path, text)


def _write(path: Path, text: str) -> None:
    """Replace the file in one step, so a crash can't leave it half-written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".indexa-tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
