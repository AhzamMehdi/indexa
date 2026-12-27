"""Prompt packs: versioned YAML sets of prompts (V0-027), paired across languages by intent ID (V0-028).

A pack::

    schema_version: 1
    id: local-services-india
    name: Local services in an Indian city
    license: CC-BY-4.0
    languages: [en, hi-Latn]          # optional; every intent must then have each language
    review: {status: draft, notes: ...}  # optional; translations should be human-reviewed
    variables:
      category: What you offer, e.g. "dental clinic"
      city: City name
    prompts:
      - intent: best-in-city
        language: en
        text: What are the best {category} options in {city}?
      - intent: best-in-city
        language: hi-Latn
        text: "{city} mein sabse acche {category} kaun se hain?"

``{brand}`` is always available and filled from the brand profile.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

SCHEMA_VERSION = 1
MAX_PROMPTS = 200
BUILTIN_VARIABLES = {"brand": "The brand name from the brand profile"}

LANGUAGE_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "hi-Latn": "Hinglish (Hindi in Latin script)",
}

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
_VARIABLE = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
_TOP_LEVEL = {"schema_version", "id", "name", "version", "description", "license", "languages", "review", "variables", "prompts"}
_PROMPT_KEYS = {"intent", "language", "text"}


class PackError(ValueError):
    def __init__(self, source: str, problems: list[str]):
        self.source = source
        self.problems = problems
        super().__init__(f"{source}: " + "; ".join(problems))


@dataclass(frozen=True)
class PackPrompt:
    intent: str
    language: str
    text: str


@dataclass(frozen=True)
class Pack:
    id: str
    name: str
    prompts: tuple[PackPrompt, ...]
    version: str = "1"
    description: str = ""
    license: str = ""
    languages: tuple[str, ...] = ()
    variables: dict[str, str] = field(default_factory=dict)
    review_status: str = ""
    source: str = "inline"

    @property
    def intents(self) -> list[str]:
        return list(dict.fromkeys(p.intent for p in self.prompts))

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "license": self.license,
            "languages": list(self.languages) or sorted({p.language for p in self.prompts}),
            "variables": self.variables,
            "review_status": self.review_status,
            "prompt_count": len(self.prompts),
            "intent_count": len(self.intents),
            "source": self.source,
        }


@dataclass(frozen=True)
class RenderedPrompt:
    intent: str
    language: str
    text: str
    template: str


def language_name(tag: str) -> str:
    return LANGUAGE_NAMES.get(tag, tag)


def parse_pack(data: Any, source: str = "inline") -> Pack:
    """Validate a pack's data and build it. Collects every problem before failing."""
    problems: list[str] = []
    if not isinstance(data, dict):
        raise PackError(source, ["the pack must be a mapping of keys to values"])

    unknown = sorted(set(data) - _TOP_LEVEL)
    if unknown:
        problems.append(f"unknown keys: {', '.join(unknown)}")
    if data.get("schema_version") != SCHEMA_VERSION:
        problems.append(f"schema_version must be {SCHEMA_VERSION}")
    pack_id = data.get("id")
    if not isinstance(pack_id, str) or not _ID.match(pack_id):
        problems.append("id must be lowercase letters, digits and hyphens (2-63 characters)")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        problems.append("name is required")

    languages = data.get("languages") or []
    if not isinstance(languages, list) or not all(isinstance(lang, str) and _LANGUAGE.match(lang) for lang in languages):
        problems.append("languages must be a list of language tags such as en, hi or hi-Latn")
        languages = []
    if len(set(languages)) != len(languages):
        problems.append("languages has duplicates")

    variables = data.get("variables") or {}
    if not isinstance(variables, dict) or not all(isinstance(k, str) and re.fullmatch(r"[a-z_][a-z0-9_]*", k) for k in variables):
        problems.append("variables must map lowercase names to descriptions")
        variables = {}
    if "brand" in variables:
        problems.append("'brand' is built in and can't be redefined")
    known_variables = set(variables) | set(BUILTIN_VARIABLES)

    review = data.get("review") or {}
    if not isinstance(review, dict) or review.get("status", "draft") not in ("draft", "reviewed"):
        problems.append("review.status must be draft or reviewed")
        review = {}

    raw_prompts = data.get("prompts")
    prompts: list[PackPrompt] = []
    if not isinstance(raw_prompts, list) or not raw_prompts:
        problems.append("prompts must be a non-empty list")
        raw_prompts = []
    elif len(raw_prompts) > MAX_PROMPTS:
        problems.append(f"at most {MAX_PROMPTS} prompts per pack")

    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(raw_prompts, 1):
        where = f"prompt {index}"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be a mapping with intent, language and text")
            continue
        extra = sorted(set(item) - _PROMPT_KEYS)
        if extra:
            problems.append(f"{where}: unknown keys {', '.join(extra)}")
        intent, text = item.get("intent"), item.get("text")
        language = item.get("language") or (languages[0] if len(languages) == 1 else None)
        if not isinstance(intent, str) or not _ID.match(intent):
            problems.append(f"{where}: intent must be an ID like best-tools")
            continue
        where = f"prompt {index} ({intent})"
        if not isinstance(language, str) or not _LANGUAGE.match(language):
            problems.append(f"{where}: language is required (e.g. en, hi-Latn)")
            continue
        if languages and language not in languages:
            problems.append(f"{where}: language {language} isn't in the pack's languages")
        if not isinstance(text, str) or not (3 <= len(text.strip()) <= 2000):
            problems.append(f"{where}: text must be 3-2000 characters")
            continue
        for variable in _VARIABLE.findall(text):
            if variable not in known_variables:
                problems.append(f"{where}: uses {{{variable}}}, which isn't declared under variables")
        if (intent, language) in seen:
            problems.append(f"{where}: duplicate {language} prompt for this intent")
        seen.add((intent, language))
        prompts.append(PackPrompt(intent, language, text.strip()))

    # Paired languages: every intent is asked in every declared language, so
    # language comparisons are like for like.
    if languages and prompts:
        for intent in dict.fromkeys(p.intent for p in prompts):
            have = {p.language for p in prompts if p.intent == intent}
            missing = [lang for lang in languages if lang not in have]
            if missing:
                problems.append(f"intent {intent} has no {', '.join(missing)} prompt")

    if problems:
        raise PackError(source, problems)
    return Pack(
        id=pack_id,
        name=name.strip(),
        prompts=tuple(prompts),
        version=str(data.get("version", "1")),
        description=str(data.get("description", "")).strip(),
        license=str(data.get("license", "")),
        languages=tuple(languages),
        variables={k: str(v) for k, v in variables.items()},
        review_status=str(review.get("status", "")),
        source=source,
    )


def load_pack(path: str | Path) -> Pack:
    path = Path(path)
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise PackError(str(path), [f"can't read the file: {exc.strerror or exc}"]) from None
    except yaml.YAMLError as exc:
        raise PackError(str(path), [f"isn't valid YAML: {exc}"]) from None
    return parse_pack(data, str(path))


def inline_pack(prompts: list[str], language: str = "en", name: str = "My prompts") -> Pack:
    """A pack from prompts typed into the app: one intent per prompt."""
    data = {
        "schema_version": SCHEMA_VERSION,
        "id": "custom",
        "name": name,
        "prompts": [{"intent": f"prompt-{i}", "language": language, "text": text} for i, text in enumerate(prompts, 1)],
    }
    return parse_pack(data, "inline")


def builtin_packs() -> list[Pack]:
    """The starter packs shipped with Indexa (indexa/prompt_packs)."""
    root = resources.files("indexa") / "prompt_packs"
    packs = []
    for region in sorted(root.iterdir(), key=lambda p: p.name):
        if not region.is_dir():
            continue
        for file in sorted(region.iterdir(), key=lambda p: p.name):
            if file.name.endswith((".yaml", ".yml")):
                data = yaml.safe_load(file.read_text(encoding="utf-8"))
                packs.append(parse_pack(data, f"builtin:{region.name}/{file.name}"))
    return packs


def find_pack(ref: str) -> Pack:
    """A pack by built-in ID or file path."""
    for pack in builtin_packs():
        if pack.id == ref:
            return pack
    path = Path(ref)
    if path.suffix in (".yaml", ".yml") or path.exists():
        return load_pack(path)
    raise PackError(ref, ["no built-in pack with this ID, and no such file (run `indexa visibility packs`)"])


def render(pack: Pack, variables: dict[str, str]) -> list[RenderedPrompt]:
    """Fill in variables. ``name@lang`` values (e.g. ``city@hi``) override ``name``
    for prompts in that language. Every variable a prompt uses needs a value."""
    values = {k: v.strip() for k, v in variables.items() if isinstance(v, str) and v.strip()}

    def value(name: str, language: str) -> str | None:
        return values.get(f"{name}@{language}") or values.get(name)

    missing = sorted(
        {name for p in pack.prompts for name in _VARIABLE.findall(p.text) if value(name, p.language) is None}
    )
    if missing:
        raise PackError(pack.source, [f"needs a value for {', '.join('{' + m + '}' for m in missing)}"])
    return [
        RenderedPrompt(p.intent, p.language, _VARIABLE.sub(lambda m, lang=p.language: value(m.group(1), lang), p.text), p.text)
        for p in pack.prompts
    ]
