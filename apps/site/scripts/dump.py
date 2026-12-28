"""Prints Indexa's commands, audit rules and MCP tools as JSON, read from the code itself."""

import argparse
import asyncio
import json
import sys

from indexa import __version__
from indexa.audit.registry import all_rules
from indexa.cli import _parser
from indexa.mcp_server import create_server


def options(parser: argparse.ArgumentParser) -> list[dict]:
    found = []
    for action in parser._actions:
        if isinstance(action, (argparse._HelpAction, argparse._VersionAction, argparse._SubParsersAction)):
            continue
        found.append(
            {
                "name": action.dest,
                # the long form reads better in a copied command
                "flag": max(action.option_strings, key=len) if action.option_strings else None,
                "short": next((s for s in action.option_strings if not s.startswith("--")), None),
                "help": action.help or "",
                "choices": list(action.choices) if action.choices else None,
                "takesValue": action.nargs != 0,
                "repeatable": isinstance(action, argparse._AppendAction),
                "required": bool(action.required),
            }
        )
    return found


def walk(parser: argparse.ArgumentParser, path: str, found: dict) -> dict:
    subs = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    if not subs or not path:
        found[path] = options(parser)
    for sub in subs:
        for name, child in sub.choices.items():
            walk(child, f"{path} {name}".strip(), found)
    return found


async def tools() -> list[dict]:
    return [
        {"name": t.name, "description": " ".join((t.description or "").split())}
        for t in await create_server().list_tools()
    ]


json.dump(
    {
        "version": __version__,
        "commands": walk(_parser(), "", {}),
        "rules": [
            {
                "id": r.id,
                "title": r.title,
                "category": r.category,
                "severity": r.severity.value,
                "description": r.description,
                "recommendation": r.recommendation,
                "references": list(r.references),
            }
            for r in all_rules()
        ],
        "mcpTools": asyncio.run(tools()),
    },
    sys.stdout,
    indent=1,
)
