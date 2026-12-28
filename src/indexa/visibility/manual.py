"""Paste mode: measuring the AI apps people use, with answers copied by hand.

Provider APIs can be measured automatically, but ChatGPT, Perplexity,
Gemini and the other consumer apps can't be. Automating them would break
their terms. In paste mode, Indexa shows the questions, the person asks each
one in the app and pastes the answer back, and Indexa analyses it.

Pasted answers are stored as samples in the same format as API answers, with
engine IDs such as ``app:chatgpt``. Reports, comparisons and trends
therefore work unchanged. A paste run stays ``open`` while answers are
being added, and the person finishes it when they're done. Nothing is sent
anywhere, and it costs nothing.

Every link that came with the answer counts as a citation: links in the
pasted text, and any the person adds from the app's list of sources.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from indexa import __version__
from indexa.visibility import store
from indexa.visibility.analysis import MANUAL_DISCLAIMER
from indexa.visibility.brand import BrandProfile
from indexa.visibility.engines import link, unique
from indexa.visibility.packs import Pack
from indexa.visibility.runner import MAX_SAMPLES, VisibilityError, render_prompts

APPS: dict[str, dict[str, str | None]] = {
    "chatgpt": {"label": "ChatGPT app", "url": "https://chatgpt.com/"},
    "perplexity": {"label": "Perplexity app", "url": "https://www.perplexity.ai/"},
    "gemini": {"label": "Gemini app", "url": "https://gemini.google.com/"},
    "claude": {"label": "Claude app", "url": "https://claude.ai/"},
    "copilot": {"label": "Microsoft Copilot", "url": "https://copilot.microsoft.com/"},
    "google-ai": {"label": "Google AI Overviews / AI Mode", "url": "https://www.google.com/"},
    "meta-ai": {"label": "Meta AI", "url": "https://www.meta.ai/"},
    "other": {"label": "Another AI app", "url": None},
}

MAX_ANSWERS = 500  # slots in one paste run: each is typed by hand
MAX_ANSWER_CHARS = 50_000
MAX_SOURCES_CHARS = 10_000
MAX_LINKS = 200
SLOT_KEY = re.compile(r"^(\d{1,4})\.([a-z][a-z-]{0,30})\.(\d{1,2})$")

DISCLAIMER = MANUAL_DISCLAIMER

TIPS = [
    "Ask each question in a new chat, and start a new chat for each extra answer to the same question.",
    "Use a private window or stay signed out where the app allows it, so your history and memory don't shape the answer.",
    "Ask the question exactly as written. Don't mention your brand or that you're checking.",
    "Copy the whole answer with the app's copy button, which usually keeps the links. "
    "If the app lists sources separately, paste those links too.",
]


class ManualError(ValueError):
    """A paste-mode request that can't be carried out; the message is for the person."""


def app_engine(app: str) -> dict[str, Any]:
    if app not in APPS:
        raise VisibilityError(f"unknown app {app!r}; choose from {', '.join(APPS)}")
    return {"id": f"app:{app}", "provider": "app", "model": app, "label": APPS[app]["label"], "web_search": None, "url": APPS[app]["url"]}


def new_run(
    profile: BrandProfile,
    pack: Pack,
    apps: list[str],
    *,
    samples: int = 1,
    variables: dict[str, str] | None = None,
    languages: list[str] | None = None,
) -> dict[str, Any]:
    """Create and save an open paste run: the questions to ask in each app."""
    if not apps:
        raise VisibilityError("choose at least one app to ask")
    if len(set(apps)) != len(apps):
        raise VisibilityError("the same app is listed twice")
    engines = [app_engine(app) for app in apps]
    if not 1 <= samples <= MAX_SAMPLES:
        raise VisibilityError(f"answers per question must be between 1 and {MAX_SAMPLES}")
    prompts = render_prompts(profile, pack, variables, languages)
    planned = len(prompts) * len(engines) * samples
    if planned > MAX_ANSWERS:
        raise VisibilityError(f"that's {planned} answers to paste; the limit is {MAX_ANSWERS} per run. Ask fewer questions or apps.")
    run = {
        "schema_version": 1,
        "id": store.new_run_id(),
        "mode": "manual",
        "created_at": store.now(),
        "finished_at": None,
        "status": "open",
        "stop_reason": None,
        "indexa_version": __version__,
        "brand": profile.to_dict(),
        "pack": pack.summary(),
        "variables": dict(variables or {}),
        "prompts": [{"intent": p.intent, "language": p.language, "text": p.text, "branded": "{brand}" in p.template} for p in prompts],
        "engines": engines,
        "samples_per_prompt": samples,
        "location": None,
        "estimate": None,
        "budget_usd": None,
        "planned": planned,
        "done": 0,
        "answered": 0,
        "errors": 0,
        "skipped": 0,
        "spent_usd": 0.0,
        "engine_errors": {},
    }
    store.save_run(run)
    store.save_samples(run["id"], [])
    return run


def load(run_id: str) -> dict[str, Any]:
    run = store.load_run(run_id)
    if run.get("mode") != "manual":
        raise ManualError("That run asked the AI providers' APIs; answers can only be pasted into a paste-mode run.")
    return run


def slots(run: dict[str, Any], samples: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Every answer to collect, in the order to ask them, with what's been pasted so far."""
    pasted = {s.get("slot"): s for s in (samples if samples is not None else store.load_samples(run["id"]))}
    out = []
    for number in range(1, run["samples_per_prompt"] + 1):
        for index, prompt in enumerate(run["prompts"]):
            for engine in run["engines"]:
                key = f"{index}.{engine['model']}.{number}"
                sample = pasted.get(key)
                out.append(
                    {
                        "key": key,
                        "intent": prompt["intent"],
                        "language": prompt["language"],
                        "prompt": prompt["text"],
                        "branded": prompt["branded"],
                        "engine": engine["id"],
                        "label": engine["label"],
                        "url": engine.get("url"),
                        "sample": number,
                        "answer": sample.get("text") if sample else None,
                        "sources": sample.get("pasted_sources", "") if sample else "",
                        "links": len(sample.get("citations") or []) if sample else 0,
                    }
                )
    return out


_MARKDOWN_LINK = re.compile(r"\[([^\]\n]{0,300})\]\((https?://[^\s)]+)\)")
_URL = re.compile(r"https?://[^\s<>\"'`\[\]{}|\\^]+", re.IGNORECASE)
_BARE_DOMAIN = re.compile(r"^(?:www\.)?[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,24}(?:/\S*)?$", re.IGNORECASE)
_TRAILING = ".,;:!?)]}'\"»”’"


def _clean_url(url: str) -> str | None:
    url = url.strip()
    while url and url[-1] in _TRAILING:
        if url[-1] == ")" and url.count("(") >= url.count(")"):
            break  # e.g. https://en.wikipedia.org/wiki/Acme_(company)
        url = url[:-1]
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or "." not in parts.hostname:
        return None
    return url[:2048]


def extract_links(text: str, *, bare_domains: bool = False) -> list[dict[str, str]]:
    """Links in pasted text: Markdown links, plain URLs and, if allowed, bare domains such as ``example.com``.

    Bare domains are only read from the sources box, where a person may type
    them. In an answer, a domain in a sentence is a mention, not a citation."""
    found: list[dict[str, str] | None] = []
    for title, url in _MARKDOWN_LINK.findall(text):
        cleaned = _clean_url(url)
        if cleaned:
            found.append(link(cleaned, title))
    without_markdown = _MARKDOWN_LINK.sub(" ", text)
    for url in _URL.findall(without_markdown):
        cleaned = _clean_url(url)
        if cleaned:
            found.append(link(cleaned))
    if bare_domains:
        for token in re.split(r"[\s,]+", without_markdown):
            token = token.strip().strip(_TRAILING)
            if token and "://" not in token and _BARE_DOMAIN.match(token):
                cleaned = _clean_url("https://" + token)
                if cleaned:
                    found.append(link(cleaned))
    return unique(found)[:MAX_LINKS]


def save_answer(run_id: str, key: str, text: str, sources: str = "") -> dict[str, Any] | None:
    """Store, replace or (with empty text) remove the answer for one slot; returns the sample stored."""
    run = load(run_id)
    if run["status"] != "open":
        raise ManualError("This run is finished. Reopen it to change its answers.")
    text, sources = (text or "").strip(), (sources or "").strip()
    if len(text) > MAX_ANSWER_CHARS:
        raise ManualError(f"That answer is over {MAX_ANSWER_CHARS:,} characters. Paste just the AI's answer.")
    if len(sources) > MAX_SOURCES_CHARS:
        raise ManualError(f"The links are over {MAX_SOURCES_CHARS:,} characters.")
    match = SLOT_KEY.match(key or "")
    slot = next((s for s in slots(run, []) if s["key"] == key), None) if match else None
    if slot is None:
        raise ManualError("That question isn't part of this run.")

    samples = [s for s in store.load_samples(run_id) if s.get("slot") != key]
    sample = None
    if text:
        links = unique([*extract_links(text), *extract_links(sources, bare_domains=True)])[:MAX_LINKS]
        engine = next(e for e in run["engines"] if e["id"] == slot["engine"])
        sample = {
            "id": max((s.get("id", 0) for s in samples), default=0) + 1,
            "slot": key,
            "engine": engine["id"],
            "provider": "app",
            "model": engine["model"],
            "intent": slot["intent"],
            "language": slot["language"],
            "prompt": slot["prompt"],
            "branded": slot["branded"],
            "sample": slot["sample"],
            "at": store.now(),
            "outcome": "answered",
            "text": text,
            "citations": links,
            "sources": links,
            "pasted_sources": sources,
            "queries": [],
            "usage": {},
            "cost_usd": 0.0,
            "cost_reported": False,
            "pasted": True,
        }
        samples.append(sample)
    order = {s["key"]: n for n, s in enumerate(slots(run, []))}
    samples.sort(key=lambda s: order.get(s.get("slot"), len(order)))
    store.save_samples(run_id, samples)
    run.update(done=len(samples), answered=len(samples))
    store.save_run(run)
    return sample


def finish(run_id: str) -> dict[str, Any]:
    run = load(run_id)
    if run["status"] == "open":
        answered = len(store.load_samples(run_id))
        run.update(status="complete" if answered >= run["planned"] else "stopped", finished_at=store.now())
        run["stop_reason"] = None if run["status"] == "complete" else "finished with some answers missing"
        store.save_run(run)
    return run


def reopen(run_id: str) -> dict[str, Any]:
    run = load(run_id)
    run.update(status="open", finished_at=None, stop_reason=None)
    store.save_run(run)
    return run


# -- answers file, for the command line ---------------------------------------------

_FILE_HEADER = re.compile(r"<!--\s*indexa-paste\s+run=(\d{8}-\d{6}-[0-9a-f]{6})\s*-->")
_SLOT_HEADING = re.compile(r"^## \[(\d{1,4}\.[a-z][a-z-]{0,30}\.\d{1,2})\]")
_ANSWER_MARK = "Answer:"
_LINKS_MARK = "Links (optional, one per line):"


def to_file(run: dict[str, Any]) -> str:
    """A Markdown file to fill in: every question, with room for its answer."""
    lines = [
        f"<!-- indexa-paste run={run['id']} -->",
        f"# {run['brand']['brand_name']}: {run['pack']['name']} (answers pasted from AI apps)",
        "",
        "Ask each question below in the app named in its heading, then paste the answer under **Answer:**. "
        "Leave an answer empty to skip it. When you're done, run:",
        "",
        "    indexa visibility import THIS_FILE",
        "",
        *[f"- {tip}" for tip in TIPS],
        "",
        "Keep each heading line as it is: Indexa uses it to match the answer to its question.",
    ]
    for slot in slots(run):
        lines += [
            "",
            f"## [{slot['key']}] {slot['label']} · {slot['intent']} ({slot['language']}) · answer {slot['sample']}",
            "",
            f"> {slot['prompt']}",
            "",
            _ANSWER_MARK,
            "",
            slot["answer"] or "",
            "",
            _LINKS_MARK,
            "",
            slot["sources"] or "",
        ]
    return "\n".join(lines).rstrip() + "\n"


def parse_file(content: str) -> tuple[str, dict[str, tuple[str, str]]]:
    """The run ID and each slot's (answer, links) from a filled-in answers file."""
    header = _FILE_HEADER.search(content)
    if not header:
        raise ManualError("This isn't an Indexa answers file: its first line should be <!-- indexa-paste run=... -->.")
    answers: dict[str, tuple[str, str]] = {}
    key, body = None, []

    def flush() -> None:
        if key is None:
            return
        lines = list(body)
        while lines and (not lines[0].strip() or lines[0].startswith(">")):
            lines.pop(0)  # the question
        text = "\n".join(lines)
        answer, _, links = text.partition(_LINKS_MARK)
        answer = answer.strip()
        if answer.startswith(_ANSWER_MARK):
            answer = answer[len(_ANSWER_MARK):].strip()
        answers[key] = (answer, links.strip())

    for line in content.splitlines():
        heading = _SLOT_HEADING.match(line)
        if heading:
            flush()
            key, body = heading.group(1), []
        elif key is not None:
            body.append(line)
    flush()
    return header.group(1), answers


def import_file(content: str, *, finish_run: bool = True) -> tuple[dict[str, Any], int]:
    """Save every answer in a filled-in file to its run; returns the run and how many answers it now has."""
    run_id, answers = parse_file(content)
    run = load(run_id)
    if run["status"] != "open":
        reopen(run_id)
    known = {s["key"] for s in slots(run, [])}
    unknown = sorted(set(answers) - known)
    if unknown:
        raise ManualError(f"The file has questions this run doesn't: {', '.join(unknown[:5])}. Was a heading changed?")
    for key, (answer, links) in answers.items():
        save_answer(run_id, key, answer, links)
    run = finish(run_id) if finish_run else load(run_id)
    return run, len(store.load_samples(run_id))
