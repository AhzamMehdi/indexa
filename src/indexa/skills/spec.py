"""Skill definitions: a folder with ``skill.yaml`` and ``instructions.md``.

``skill.yaml``::

    id: seo-remediation            # lower-case letters, digits and hyphens
    version: 1.0.0                 # semantic version, recorded with every run
    name: Fixes for audit findings
    summary: One line on what it does.
    license: AGPL-3.0-or-later
    inputs: [findings, pages, site]  # what Indexa fetches and sends (see INPUTS)
    fields:                        # optional: things the person can tell it
      stack:
        label: Platform
        help: e.g. WordPress with Yoast, Next.js, Shopify
        required: false
    max_output_tokens: 12000       # hard cap on the reply
    expected_output_tokens: 4000   # used for the estimate
    output_schema: {...}           # JSON Schema (draft 2020-12) for the reply

The output schema must describe an object. Wherever the output refers to the
data it was given, it uses an ``evidence`` array of input IDs (``F3``,
``P1``, ...); the runner rejects replies whose evidence points to anything
that wasn't sent.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from indexa.paths import config_dir

# What a skill can ask Indexa to fetch. The values are shown to the person before anything is sent.
INPUTS: dict[str, str] = {
    "findings": "audit findings (rule, page, message, the standard recommendation)",
    "pages": "page facts: address, title, description, headings, structured-data types, word count",
    "page_text": "the start of each page's visible text",
    "jsonld": "each page's structured data (JSON-LD)",
    "site": "robots.txt, sitemap addresses and llms.txt",
    "brand": "the brand profile: name, website, other names, competitors, official descriptions",
    "visibility": "AI visibility results: mention and citation rates, by engine and language, most-cited sites",
    "answers": "excerpts of the AI answers, with the sentences that name the brand",
}
SITE_INPUTS = {"findings", "pages", "page_text", "jsonld", "site"}  # need a crawl (--site)
RUN_INPUTS = {"brand", "visibility", "answers"}  # need a saved visibility run (--run)
MAX_SKILLS_PER_REQUEST = 20  # PRD §7.1
MAX_OUTPUT_TOKENS = 32000
_ID = re.compile(r"^[a-z][a-z0-9-]{1,48}[a-z0-9]$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_FIELD = re.compile(r"^[a-z][a-z0-9_]{0,30}$")
MAX_INSTRUCTIONS_CHARS = 20000


class SkillError(ValueError):
    """A skill that can't be loaded or used; the message says what to fix."""


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    help: str = ""
    required: bool = False


@dataclass(frozen=True)
class Skill:
    id: str
    version: str
    name: str
    summary: str
    license: str
    inputs: tuple[str, ...]
    instructions: str
    output_schema: dict[str, Any]
    max_output_tokens: int = 8000
    expected_output_tokens: int = 3000
    fields: tuple[Field, ...] = ()
    source: str = "built-in"

    @property
    def needs_site(self) -> bool:
        return bool(SITE_INPUTS & set(self.inputs))

    @property
    def needs_run(self) -> bool:
        return bool(RUN_INPUTS & set(self.inputs))

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "version": self.version,
            "name": self.name,
            "summary": self.summary,
            "license": self.license,
            "inputs": [{"id": i, "description": INPUTS[i]} for i in self.inputs],
            "fields": [{"name": f.name, "label": f.label, "help": f.help, "required": f.required} for f in self.fields],
            "needs_site": self.needs_site,
            "needs_run": self.needs_run,
            "source": self.source,
        }


def parse_skill(data: Any, instructions: str, source: str) -> Skill:
    """Check a definition and build the skill; every problem is reported at once."""
    problems: list[str] = []
    if not isinstance(data, dict):
        raise SkillError(f"{source}: skill.yaml must be a mapping")

    def text(key: str, *, required: bool = True, limit: int = 300) -> str:
        value = data.get(key)
        if value is None and not required:
            return ""
        if not isinstance(value, str) or not value.strip():
            problems.append(f"`{key}` must be a non-empty string")
            return ""
        if len(value) > limit:
            problems.append(f"`{key}` is longer than {limit} characters")
        return " ".join(value.split())

    skill_id = text("id", limit=50)
    if skill_id and not _ID.match(skill_id):
        problems.append("`id` must be 3-50 lower-case letters, digits and hyphens")
    version = str(data.get("version", ""))
    if not _VERSION.match(version):
        problems.append("`version` must be a semantic version such as 1.0.0")
    name, summary = text("name", limit=80), text("summary")
    license_id = text("license", limit=60)

    inputs = data.get("inputs")
    if not isinstance(inputs, list) or not inputs or not all(isinstance(i, str) for i in inputs):
        problems.append(f"`inputs` must list one or more of: {', '.join(INPUTS)}")
        inputs = []
    unknown = [i for i in inputs if i not in INPUTS]
    if unknown:
        problems.append(f"unknown inputs {', '.join(unknown)} (choose from {', '.join(INPUTS)})")
    if len(set(inputs)) != len(inputs):
        problems.append("`inputs` lists an input twice")

    fields: list[Field] = []
    raw_fields = data.get("fields") or {}
    if not isinstance(raw_fields, dict):
        problems.append("`fields` must be a mapping of field name to {label, help, required}")
        raw_fields = {}
    for key, spec in raw_fields.items():
        if not isinstance(key, str) or not _FIELD.match(key):
            problems.append(f"field name {key!r} must be lower-case letters, digits and underscores")
            continue
        spec = spec if isinstance(spec, dict) else {}
        label = spec.get("label")
        if not isinstance(label, str) or not label.strip():
            problems.append(f"field `{key}` needs a `label`")
            continue
        fields.append(Field(key, label.strip(), str(spec.get("help") or "").strip(), bool(spec.get("required", False))))

    limits: dict[str, int] = {}
    for key, default in (("max_output_tokens", 8000), ("expected_output_tokens", 3000)):
        value = data.get(key, default)
        if not isinstance(value, int) or isinstance(value, bool) or not 100 <= value <= MAX_OUTPUT_TOKENS:
            problems.append(f"`{key}` must be a whole number from 100 to {MAX_OUTPUT_TOKENS}")
            value = default
        limits[key] = value
    if limits["expected_output_tokens"] > limits["max_output_tokens"]:
        problems.append("`expected_output_tokens` can't be more than `max_output_tokens`")

    schema = data.get("output_schema")
    if not isinstance(schema, dict) or schema.get("type") != "object":
        problems.append("`output_schema` must be a JSON Schema for an object")
        schema = {"type": "object"}
    else:
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as exc:
            problems.append(f"`output_schema` isn't a valid JSON Schema: {exc.message}")
        for value in _unquoted_booleans(schema):
            word = "yes/on/true" if value else "no/off/false"
            problems.append(f"a text `enum` contains {value}: put quotes around the value, because YAML reads an unquoted {word} as {str(value).lower()}")
        if "evidence" not in _schema_keys(schema):
            problems.append("`output_schema` must have `evidence` arrays (input IDs) wherever the output rests on the data")

    if not instructions.strip():
        problems.append("instructions.md is empty")
    elif len(instructions) > MAX_INSTRUCTIONS_CHARS:
        problems.append(f"instructions.md is longer than {MAX_INSTRUCTIONS_CHARS} characters")

    if problems:
        raise SkillError(f"{source}: " + "; ".join(problems))
    return Skill(
        id=skill_id,
        version=version,
        name=name,
        summary=summary,
        license=license_id,
        inputs=tuple(inputs),
        instructions=instructions.strip(),
        output_schema=schema,
        max_output_tokens=limits["max_output_tokens"],
        expected_output_tokens=limits["expected_output_tokens"],
        fields=tuple(fields),
        source=source,
    )


def _unquoted_booleans(node: Any) -> list[bool]:
    """Booleans in the ``enum`` of a string, which no reply could ever match (unquoted ``yes`` or ``no`` in YAML)."""
    found: list[bool] = []
    if isinstance(node, dict):
        if node.get("type") == "string" and isinstance(node.get("enum"), list):
            found += [v for v in node["enum"] if isinstance(v, bool)]
        for value in node.values():
            found += _unquoted_booleans(value)
    elif isinstance(node, list):
        for item in node:
            found += _unquoted_booleans(item)
    return found


def _schema_keys(node: Any) -> set[str]:
    """Every property name anywhere in a schema."""
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "properties" and isinstance(value, dict):
                found |= set(value)
            found |= _schema_keys(value)
    elif isinstance(node, list):
        for item in node:
            found |= _schema_keys(item)
    return found


def load_skill(folder: str | Path) -> Skill:
    folder = Path(folder)
    definition, instructions = folder / "skill.yaml", folder / "instructions.md"
    if not definition.is_file():
        raise SkillError(f"{folder}: no skill.yaml")
    if not instructions.is_file():
        raise SkillError(f"{folder}: no instructions.md")
    try:
        data = yaml.safe_load(definition.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SkillError(f"{definition}: not valid YAML ({exc})") from None
    return parse_skill(data, instructions.read_text(encoding="utf-8"), str(folder))


def builtin_skills() -> list[Skill]:
    root = resources.files("indexa.skills") / "builtin"
    out = []
    for entry in sorted(root.iterdir(), key=lambda e: e.name):
        if entry.is_dir() and (entry / "skill.yaml").is_file():
            data = yaml.safe_load((entry / "skill.yaml").read_text(encoding="utf-8"))
            out.append(parse_skill(data, (entry / "instructions.md").read_text(encoding="utf-8"), "built-in"))
    return out


def user_skills_dir() -> Path:
    """Where a person's own skills live: one folder per skill."""
    return config_dir() / "skills"


def user_skills() -> tuple[list[Skill], list[str]]:
    """The person's own skills, and the problems with any that don't load."""
    root = user_skills_dir()
    skills, problems = [], []
    if root.is_dir():
        for folder in sorted(p for p in root.iterdir() if p.is_dir()):
            try:
                skill = load_skill(folder)
            except SkillError as exc:
                problems.append(str(exc))
                continue
            skills.append(skill)
    return skills, problems


def all_skills() -> list[Skill]:
    """Built-in skills, then the person's own; a person's skill can't replace a built-in one."""
    builtin = builtin_skills()
    taken = {s.id for s in builtin}
    mine, _ = user_skills()
    return builtin + [s for s in mine if s.id not in taken]


def find_skill(ref: str) -> Skill:
    """A skill by ID, or a skill folder by path."""
    path = Path(ref)
    if (path / "skill.yaml").is_file():
        return load_skill(path)
    for skill in all_skills():
        if skill.id == ref:
            return skill
    raise SkillError(f"no skill {ref!r} (see `indexa skills list`)")
