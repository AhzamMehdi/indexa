"""Check a model's reply before it's accepted (V0-020).

A reply is accepted only when it is one JSON object that matches the skill's
output schema and every ``evidence`` reference names an item that was sent.
Anything else is rejected with the reasons, and nothing from it is shown as a
result. Text in the output is kept as text: it is never run, and code in it is
shown only as code to copy.
"""

from __future__ import annotations

import json
import re
from typing import Any

from jsonschema import Draft202012Validator

MAX_PROBLEMS = 12
_FENCE = re.compile(r"^```[a-zA-Z]*\s*\n(.*)\n```\s*$", re.S)


def extract_json(text: str) -> tuple[Any, str | None]:
    """The JSON value in a reply: the whole reply, or one fenced block. (value, problem)."""
    stripped = text.strip()
    match = _FENCE.match(stripped)
    if match:
        stripped = match.group(1).strip()
    try:
        return json.loads(stripped), None
    except ValueError:
        pass
    # Some models add a sentence before or after; take the outermost object if it parses on its own.
    start, end = stripped.find("{"), stripped.rfind("}")
    if 0 <= start < end:
        try:
            return json.loads(stripped[start : end + 1]), None
        except ValueError as exc:
            return None, f"the reply isn't valid JSON ({exc.msg} at character {exc.pos})"
    return None, "the reply has no JSON object"


def _evidence_refs(node: Any, path: str = "$") -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = []
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{path}.{key}"
            if key == "evidence" and isinstance(value, list):
                found.extend((f"{here}[{i}]", item) for i, item in enumerate(value))
            else:
                found.extend(_evidence_refs(value, here))
    elif isinstance(node, list):
        for i, item in enumerate(node):
            found.extend(_evidence_refs(item, f"{path}[{i}]"))
    return found


def validate_output(text: str, schema: dict[str, Any], known_ids: set[str]) -> tuple[dict[str, Any] | None, list[str]]:
    """(the accepted output, []) or (None, the reasons it was rejected)."""
    value, problem = extract_json(text)
    if problem:
        return None, [problem]
    if not isinstance(value, dict):
        return None, ["the reply must be a JSON object"]
    problems = []
    for error in sorted(Draft202012Validator(schema).iter_errors(value), key=lambda e: list(e.absolute_path)):
        where = "$" + "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in error.absolute_path)
        problems.append(f"{where}: {error.message[:200]}")
        if len(problems) >= MAX_PROBLEMS:
            break
    unknown = [(where, ref) for where, ref in _evidence_refs(value) if not isinstance(ref, str) or ref not in known_ids]
    for where, ref in unknown[: MAX_PROBLEMS - len(problems)]:
        problems.append(f"{where}: {ref!r} isn't one of the inputs that were sent")
    if problems:
        return None, problems
    return value, []
