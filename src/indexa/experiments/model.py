"""The experiment data format and its storage (``data_dir()/experiments/<id>.json``).

One JSON file per experiment, matching ``schemas/experiment.v1.json``::

    {"schema_version": 1, "id": "pricing-faq", "name": ..., "hypothesis": ...,
     "site": "https://example.com/", "metric": "cited",
     "pages": [{"url": ..., "role": "treatment" | "control", "label": ...}],
     "changes": [{"id": "c1", "date": "2026-12-01", "description": ..., "pages": [...]}],
     "observations": [{"id": "o1", "date": "2026-11-24", "page": ..., "k": 2, "n": 10,
                       "source": {"type": "manual"} | {"type": "visibility-run", "run": ...},
                       "note": ...}],
     "created_at": ..., "updated_at": ...}

``k`` of ``n`` is the measurement: answers that cited the page (metric
``cited``) or listed it among their sources (``in_sources``), out of the
answers looked at.
"""

from __future__ import annotations

import json
import os
import re
import secrets
from datetime import date, datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator

from indexa.paths import data_dir

SCHEMA_VERSION = 1
METRICS = {
    "cited": "cited in the answer",
    "in_sources": "cited or listed among the answer's sources",
}
ROLES = ("treatment", "control")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")
MAX_PAGES = 50
MAX_OBSERVATIONS = 5000
MAX_TEXT = 2000


class ExperimentError(ValueError):
    """A problem the person can fix; the message says what."""


def schema() -> dict[str, Any]:
    return json.loads((resources.files("indexa") / "schemas" / "experiment.v1.json").read_text(encoding="utf-8"))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def page_key(url: str) -> str:
    """Compare pages without scheme, www., query, fragment or a trailing slash."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    path = parts.path.rstrip("/") or "/"
    return f"{host}{path}".lower() if host else url.strip().rstrip("/").lower()


def _date(value: str | None) -> str:
    if not value:
        return date.today().isoformat()
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ExperimentError(f"{value!r} isn't a date; use YYYY-MM-DD") from None


def _text(value: str | None, what: str, *, required: bool = False) -> str:
    value = " ".join((value or "").split())
    if required and not value:
        raise ExperimentError(f"{what} is required")
    if len(value) > MAX_TEXT:
        raise ExperimentError(f"{what} is longer than {MAX_TEXT} characters")
    return value


def _url(value: str) -> str:
    value = value.strip()
    parts = urlsplit(value if "://" in value else "https://" + value)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ExperimentError(f"{value!r} isn't a web page address")
    return parts.geturl()


def check(experiment: dict[str, Any]) -> None:
    """Raise ExperimentError unless the record matches the format and makes sense."""
    errors = sorted(Draft202012Validator(schema()).iter_errors(experiment), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        where = "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in first.absolute_path) or "the experiment"
        raise ExperimentError(f"{where}: {first.message}")
    keys = [page_key(p["url"]) for p in experiment["pages"]]
    if len(set(keys)) != len(keys):
        raise ExperimentError("a page is listed twice")
    known = set(keys)
    for obs in experiment["observations"]:
        if page_key(obs["page"]) not in known:
            raise ExperimentError(f"observation {obs['id']} is for {obs['page']}, which isn't in the experiment")
        if obs["k"] > obs["n"]:
            raise ExperimentError(f"observation {obs['id']} has more hits ({obs['k']}) than answers ({obs['n']})")


def new(
    experiment_id: str,
    *,
    name: str,
    site: str,
    treatment: list[str],
    control: list[str],
    hypothesis: str = "",
    metric: str = "cited",
) -> dict[str, Any]:
    if not _ID.match(experiment_id or ""):
        raise ExperimentError("the ID must be 3-64 lower-case letters, digits and hyphens, e.g. pricing-faq")
    if metric not in METRICS:
        raise ExperimentError(f"metric must be one of: {', '.join(METRICS)}")
    if not treatment:
        raise ExperimentError("name at least one treatment page (a page you will change)")
    if not control:
        raise ExperimentError("name at least one control page (a similar page you won't change)")
    if len(treatment) + len(control) > MAX_PAGES:
        raise ExperimentError(f"at most {MAX_PAGES} pages")
    stamp = now()
    experiment = {
        "schema_version": SCHEMA_VERSION,
        "id": experiment_id,
        "name": _text(name, "the name", required=True),
        "hypothesis": _text(hypothesis, "the hypothesis"),
        "site": _url(site),
        "metric": metric,
        "pages": [{"url": _url(u), "role": "treatment"} for u in treatment] + [{"url": _url(u), "role": "control"} for u in control],
        "changes": [],
        "observations": [],
        "created_at": stamp,
        "updated_at": stamp,
    }
    check(experiment)
    return experiment


def add_change(experiment: dict[str, Any], *, description: str, when: str | None = None, pages: list[str] | None = None) -> dict[str, Any]:
    treatment = {page_key(p["url"]): p["url"] for p in experiment["pages"] if p["role"] == "treatment"}
    chosen = []
    for url in pages or list(treatment.values()):
        key = page_key(url)
        if key not in treatment:
            raise ExperimentError(f"{url} isn't a treatment page; changes are recorded for treatment pages")
        chosen.append(treatment[key])
    change = {"id": f"c{len(experiment['changes']) + 1}", "date": _date(when), "description": _text(description, "the description", required=True), "pages": chosen}
    experiment["changes"].append(change)
    experiment["changes"].sort(key=lambda c: c["date"])
    return change


def add_observation(
    experiment: dict[str, Any], *, page: str, k: int, n: int, when: str | None = None, source: dict[str, Any] | None = None, note: str = ""
) -> dict[str, Any]:
    pages = {page_key(p["url"]): p["url"] for p in experiment["pages"]}
    key = page_key(page)
    if key not in pages:
        raise ExperimentError(f"{page} isn't one of the experiment's pages")
    if not (isinstance(k, int) and isinstance(n, int)) or n < 1 or not 0 <= k <= n:
        raise ExperimentError("an observation needs 0 ≤ hits ≤ answers, with at least one answer")
    if len(experiment["observations"]) >= MAX_OBSERVATIONS:
        raise ExperimentError(f"an experiment holds at most {MAX_OBSERVATIONS} observations")
    taken = {o["id"] for o in experiment["observations"]}
    number = len(experiment["observations"]) + 1
    while f"o{number}" in taken:
        number += 1
    obs = {
        "id": f"o{number}",
        "date": _date(when),
        "page": pages[key],
        "k": k,
        "n": n,
        "source": source or {"type": "manual"},
        "note": _text(note, "the note"),
    }
    experiment["observations"].append(obs)
    return obs


def observe_run(experiment: dict[str, Any], run_id: str, *, when: str | None = None) -> list[dict[str, Any]]:
    """One observation per page from a saved AI visibility run: unbranded answers that cite the page."""
    from indexa.visibility import store
    from indexa.visibility.analysis import ANSWERED

    try:
        run = store.load_run(run_id)
    except store.RunNotFound:
        raise ExperimentError(f"no AI visibility run {run_id!r} (see `indexa visibility runs`)") from None
    if any(o["source"].get("run") == run_id for o in experiment["observations"]):
        raise ExperimentError(f"run {run_id} is already recorded in this experiment")
    answers = [s for s in store.load_samples(run_id) if s.get("outcome") in ANSWERED and not s.get("branded")]
    if not answers:
        raise ExperimentError(f"run {run_id} has no answers to unbranded questions")
    day = when or (run.get("created_at") or "")[:10] or None
    out = []
    for page in experiment["pages"]:
        key = page_key(page["url"])
        hits = 0
        for sample in answers:
            links = list(sample.get("citations") or [])
            if experiment["metric"] == "in_sources":
                links += sample.get("sources") or []
            if any(page_key(link.get("url", "")) == key for link in links):
                hits += 1
        out.append(
            add_observation(
                experiment,
                page=page["url"],
                k=hits,
                n=len(answers),
                when=day,
                source={"type": "visibility-run", "run": run_id},
                note=f"{len(answers)} answers to unbranded questions",
            )
        )
    return out


def remove_observation(experiment: dict[str, Any], observation_id: str) -> None:
    before = len(experiment["observations"])
    experiment["observations"] = [o for o in experiment["observations"] if o["id"] != observation_id]
    if len(experiment["observations"]) == before:
        raise ExperimentError(f"no observation {observation_id!r}")


# ---------------------------------------------------------------- storage


def experiments_dir() -> Path:
    return data_dir() / "experiments"


def _path(experiment_id: str) -> Path:
    if not _ID.match(experiment_id or ""):
        raise LookupError(experiment_id)  # also keeps the ID from naming any other path
    return experiments_dir() / f"{experiment_id}.json"


def exists(experiment_id: str) -> bool:
    try:
        return _path(experiment_id).is_file()
    except LookupError:
        return False


def save(experiment: dict[str, Any], *, created: bool = False) -> None:
    experiment["updated_at"] = now()
    check(experiment)
    path = _path(experiment["id"])
    if created and path.exists():
        raise ExperimentError(f"there's already an experiment called {experiment['id']}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(4)}.tmp")
    temporary.write_text(json.dumps(experiment, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def load(experiment_id: str) -> dict[str, Any]:
    try:
        return json.loads(_path(experiment_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise LookupError(experiment_id) from None


def delete(experiment_id: str) -> None:
    try:
        _path(experiment_id).unlink()
    except FileNotFoundError:
        raise LookupError(experiment_id) from None


def list_all() -> list[dict[str, Any]]:
    root = experiments_dir()
    if not root.is_dir():
        return []
    out = []
    for path in sorted(root.glob("*.json")):
        try:
            e = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append(
            {
                "id": e.get("id"),
                "name": e.get("name"),
                "site": e.get("site"),
                "treatment": sum(p["role"] == "treatment" for p in e.get("pages", [])),
                "control": sum(p["role"] == "control" for p in e.get("pages", [])),
                "changes": len(e.get("changes", [])),
                "observations": len(e.get("observations", [])),
                "updated_at": e.get("updated_at"),
            }
        )
    return sorted(out, key=lambda e: e.get("updated_at") or "", reverse=True)
