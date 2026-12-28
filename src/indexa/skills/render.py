"""Show skill results: one view for every skill, built-in or contributed.

:func:`view` turns an accepted output into a small tree of nodes (text,
values, lists, code, evidence, groups) using the skill's output schema for
labels; the app draws that tree and :func:`markdown` writes it, so both show
the same thing and a new skill needs no new display code.

A string whose schema has ``contentMediaType`` (``text/html``,
``application/ld+json``, ``text/plain``...) is shown as code to copy. It is
never run or rendered as HTML.
"""

from __future__ import annotations

import re
from typing import Any

from indexa.skills.spec import SkillError, find_skill

TITLE_KEYS = ("title", "name", "heading", "page", "url", "question", "claim", "point", "where")
LANGUAGES = {
    "text/html": "html",
    "application/ld+json": "json",
    "application/json": "json",
    "text/markdown": "markdown",
    "text/plain": "text",
    "text/css": "css",
    "application/javascript": "javascript",
    "text/x-php": "php",
    "application/x-httpd-php": "php",
}


def humanize(key: str) -> str:
    words = key.replace("_", " ").replace("-", " ").strip()
    return (words[:1].upper() + words[1:]) if words else key


def _sub(schema: dict[str, Any] | None, key: str | None = None, item: bool = False) -> dict[str, Any]:
    if not isinstance(schema, dict):
        return {}
    if item:
        found = schema.get("items")
        return found if isinstance(found, dict) else {}
    props = schema.get("properties")
    return props.get(key, {}) if isinstance(props, dict) and isinstance(props.get(key), dict) else {}


def _node(key: str | None, value: Any, schema: dict[str, Any], evidence: dict[str, str]) -> dict[str, Any] | None:
    label = schema.get("title") or (humanize(key) if key else None)
    if value is None or value == "" or value == [] or value == {}:
        return None
    if key == "evidence" and isinstance(value, list):
        return {"type": "evidence", "refs": [{"id": str(ref), "label": evidence.get(str(ref), "")} for ref in value]}
    if isinstance(value, str):
        media = schema.get("contentMediaType")
        if media:
            return {"type": "code", "label": label, "language": LANGUAGES.get(media, "text"), "text": value}
        return {"type": "text", "label": label, "text": value}
    if isinstance(value, bool):
        return {"type": "value", "label": label, "text": "yes" if value else "no"}
    if isinstance(value, (int, float)):
        return {"type": "value", "label": label, "text": f"{value:g}" if isinstance(value, float) else str(value)}
    if isinstance(value, list):
        item_schema = _sub(schema, item=True)
        if all(isinstance(v, str) for v in value) and not item_schema.get("contentMediaType"):
            return {"type": "list", "label": label, "items": value}
        children = [n for n in (_node(None, v, item_schema, evidence) for v in value) if n]
        return {"type": "items", "label": label, "items": children} if children else None
    if isinstance(value, dict):
        title = next((value[k] for k in TITLE_KEYS if isinstance(value.get(k), str) and value.get(k)), None)
        title_key = next((k for k in TITLE_KEYS if value.get(k) == title), None) if title else None
        language = value.get("language") if isinstance(value.get("language"), str) else None
        children = []
        for k, v in value.items():
            if k == title_key:
                continue
            n = _node(k, v, _sub(schema, k), evidence)
            if n and n["type"] == "code" and language:
                n["language"] = language
            if n:
                children.append(n)
        if language and any(c["type"] == "code" for c in children):
            children = [c for c in children if not (c["type"] == "text" and c.get("label") == humanize("language"))]
        return {"type": "group", "label": label, "title": title, "children": children}
    return {"type": "text", "label": label, "text": str(value)}


def view(output: dict[str, Any], schema: dict[str, Any], evidence: dict[str, str]) -> list[dict[str, Any]]:
    node = _node(None, output, schema, evidence)
    return node["children"] if node else []


def schema_for(result: dict[str, Any]) -> dict[str, Any]:
    """The output schema of the skill that produced a result, when it's still installed at that version."""
    try:
        skill = find_skill(result["skill"]["id"])
    except SkillError:
        return {}
    return skill.output_schema if skill.version == result["skill"]["version"] else {}


def job_view(job: dict[str, Any]) -> dict[str, Any]:
    """A job with each accepted result's view added."""
    out = dict(job)
    out["results"] = []
    for result in job.get("results", []):
        item = dict(result)
        if result.get("status") == "accepted" and isinstance(result.get("output"), dict):
            item["view"] = view(result["output"], schema_for(result), result.get("evidence") or {})
        out["results"].append(item)
    return out


# ---------------------------------------------------------------- Markdown


def _fence(text: str, language: str = "") -> str:
    longest = max((len(m) for m in re.findall(r"`+", text)), default=0)
    ticks = "`" * max(3, longest + 1)
    return f"{ticks}{language}\n{text.rstrip()}\n{ticks}"


def _one_line(text: Any) -> str:
    """Outside text (model output, page addresses) as inert Markdown: no links, images or HTML."""
    from indexa.visibility.report import _escape

    return _escape(text)


def _lines(text: Any) -> str:
    return "  \n".join(_one_line(line) for line in str(text).splitlines() if line.strip())


def _md(node: dict[str, Any], depth: int) -> list[str]:
    kind, label = node["type"], node.get("label")
    label = _one_line(label) if label else label
    if kind == "evidence":
        refs = ", ".join(f"{_one_line(r['id'])} ({_one_line(r['label'])})" if r["label"] else _one_line(r["id"]) for r in node["refs"])
        return [f"*Based on: {refs}*", ""]
    if kind == "value":
        return [f"**{label}:** {_one_line(node['text'])}", ""]
    if kind == "text":
        short = "\n" not in node["text"] and len(node["text"]) < 160
        return ([f"**{label}:** {_one_line(node['text'])}"] if label and short else ([f"**{label}**", ""] if label else []) + [_lines(node["text"])]) + [""]
    if kind == "code":
        language = re.sub(r"[^a-z0-9+-]", "", node["language"].lower()) if node["language"] != "text" else ""
        return ([f"**{label}**", ""] if label else []) + [_fence(node["text"], language), ""]
    if kind == "list":
        return ([f"**{label}**", ""] if label else []) + [f"- {_one_line(i)}" for i in node["items"]] + [""]
    if kind == "items":
        lines = [f"{'#' * min(depth, 6)} {label}", ""] if label else []
        for n, item in enumerate(node["items"], 1):
            if item["type"] == "group":
                lines += [f"{'#' * min(depth + 1, 6)} {n}. {_one_line(item.get('title') or item.get('label') or '')}".rstrip(), ""]
                for child in item["children"]:
                    lines += _md(child, depth + 2)
            else:
                lines += _md(item, depth + 1)
        return lines
    if kind == "group":
        heading = node.get("title") or label
        lines = [f"{'#' * min(depth, 6)} {_one_line(heading)}", ""] if heading else []
        for child in node["children"]:
            lines += _md(child, depth + 1)
        return lines
    return []


def markdown(job: dict[str, Any]) -> str:
    shown = job_view(job)
    engine = (job.get("engine") or {}).get("label") or (job.get("engine") or {}).get("id", "")
    lines = ["# Indexa skill results", ""]
    about = [f"Run {job['id']} on {job.get('created_at', '')}", f"with {_one_line(engine)}"]
    if job.get("site"):
        about.append(f"for {_one_line(job['site'])}")
    if job.get("run"):
        about.append(f"from AI visibility run {job['run']}")
    lines += [" ".join(about) + ".", ""]
    lines += [
        f"Cost: ${job.get('spent_usd', 0.0):.4f} (limit ${job.get('budget_usd', 0.0):.2f}).",
        "",
        "> Suggestions written by an AI model from the data Indexa gathered. Review each one before you change your site; "
        "nothing here has been applied, and code is for you to check and copy by hand.",
        "",
    ]
    for result in shown["results"]:
        skill = result["skill"]
        lines += [f"## {_one_line(skill['name'])}", "", f"`{skill['id']}` {skill['version']} · {result['status']}", ""]
        if result["status"] == "accepted":
            for node in result.get("view", []):
                lines += _md(node, 3)
        else:
            lines += [f"- {_one_line(p)}" for p in result.get("problems") or ["no result"]] + [""]
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- without AI


def recommendations(report: dict[str, Any], limit_pages: int = 10) -> list[dict[str, Any]]:
    """The audit's own recommendations, one per rule, worst first: what ``indexa fix`` shows without AI."""
    grouped: dict[str, dict[str, Any]] = {}
    order = {"error": 0, "warning": 1, "notice": 2}
    for finding in report.get("findings", []):
        item = grouped.setdefault(
            finding["rule_id"],
            {
                "rule_id": finding["rule_id"],
                "title": finding["title"],
                "severity": finding["severity"],
                "recommendation": finding["recommendation"],
                "pages": [],
                "count": 0,
            },
        )
        item["count"] += 1
        if finding.get("url") and len(item["pages"]) < limit_pages:
            item["pages"].append(finding["url"])
    return sorted(grouped.values(), key=lambda i: (order[i["severity"]], -i["count"], i["rule_id"]))


def recommendations_markdown(report: dict[str, Any]) -> str:
    items = recommendations(report)
    lines = [f"# What to fix on {_one_line(report['site']['start_url'])}", ""]
    if not items:
        return "\n".join(lines + ["The audit found nothing to fix.", ""])
    lines += [
        "These are the audit's standard recommendations, worst first. Connect an AI provider "
        "(`indexa connect`) and run `indexa fix` again for fixes written for these pages and your platform.",
        "",
    ]
    for n, item in enumerate(items, 1):
        lines += [f"## {n}. {item['title']} ({item['severity']}, {item['count']}×)", "", item["recommendation"], ""]
        lines += [f"- {_one_line(url)}" for url in item["pages"]]
        if item["count"] > len(item["pages"]) and item["pages"]:
            lines.append(f"- and {item['count'] - len(item['pages'])} more")
        lines += ["", f"Rule: `{item['rule_id']}`", ""]
    return "\n".join(lines).rstrip() + "\n"
