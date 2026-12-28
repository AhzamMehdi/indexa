"""Saved AI visibility runs and the usage ledger, kept on this computer.

Layout under :func:`indexa.paths.data_dir`::

    visibility/<run id>/run.json       what was asked, of which engines, and the estimate
    visibility/<run id>/samples.jsonl  one answer per line, stored as received
    usage.jsonl                        one line per paid AI call (PRD §8.6)
"""

from __future__ import annotations

import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from indexa.paths import data_dir

RUN_ID = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{6}$")


class RunNotFound(LookupError):
    pass


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_run_id() -> str:
    return f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"


def runs_dir() -> Path:
    return data_dir() / "visibility"


def run_dir(run_id: str) -> Path:
    if not RUN_ID.match(run_id):  # also keeps the ID from naming any other path
        raise RunNotFound(run_id)
    return runs_dir() / run_id


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def save_run(run: dict[str, Any]) -> None:
    _write_json(run_dir(run["id"]) / "run.json", run)


def append_sample(run_id: str, sample: dict[str, Any]) -> None:
    path = run_dir(run_id) / "samples.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(sample, ensure_ascii=False) + "\n")


def save_samples(run_id: str, samples: list[dict[str, Any]]) -> None:
    """Replace a run's samples in one step (paste mode, where answers can be edited)."""
    path = run_dir(run_id) / "samples.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in samples), encoding="utf-8")
    os.replace(temporary, path)


def load_run(run_id: str) -> dict[str, Any]:
    path = run_dir(run_id) / "run.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RunNotFound(run_id) from None


def load_samples(run_id: str) -> list[dict[str, Any]]:
    path = run_dir(run_id) / "samples.jsonl"
    if not path.exists():
        return []
    samples = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            samples.append(json.loads(line))
        except ValueError:
            continue  # a line cut short by a crash
    return samples


def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    root = runs_dir()
    if not root.is_dir():
        return []
    out = []
    for path in sorted((p for p in root.iterdir() if RUN_ID.match(p.name)), reverse=True)[:limit]:
        try:
            run = json.loads((path / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append(
            {
                "id": run["id"],
                "created_at": run.get("created_at"),
                "status": run.get("status"),
                "brand": (run.get("brand") or {}).get("brand_name"),
                "pack": (run.get("pack") or {}).get("name"),
                "engines": [e.get("label", e.get("id")) for e in run.get("engines", [])],
                "planned": run.get("planned"),
                "done": run.get("done"),
                "mode": run.get("mode", "api"),
                "schedule_id": run.get("schedule_id"),
                "spent_usd": run.get("spent_usd"),
            }
        )
    return out


ALIVE_SECONDS = 15 * 60  # a running run saves after every answer, and one answer can take ~10 minutes with retries


def running_elsewhere(run_id: str) -> bool:
    """True if the run is "running" and its record changed recently: another process (the background check,
    or a second copy of the app) is working on it."""
    path = run_dir(run_id) / "run.json"
    try:
        run = json.loads(path.read_text(encoding="utf-8"))
        return run.get("status") == "running" and time.time() - path.stat().st_mtime < ALIVE_SECONDS
    except (OSError, ValueError):
        return False


def request_stop(run_id: str) -> None:
    """Ask whichever process runs this to stop before its next question."""
    (run_dir(run_id) / "stop").touch()


def stop_requested(run_id: str) -> bool:
    return (run_dir(run_id) / "stop").exists()


def mark_interrupted() -> None:
    """Runs left "running" by a closed app can't resume; say so. Runs that are still being worked on by
    another process (their record changed in the last 15 minutes) are left alone."""
    root = runs_dir()
    if not root.is_dir():
        return
    for path in root.iterdir():
        if not RUN_ID.match(path.name):
            continue
        try:
            run = json.loads((path / "run.json").read_text(encoding="utf-8"))
            if time.time() - (path / "run.json").stat().st_mtime < ALIVE_SECONDS:
                continue
        except (OSError, ValueError):
            continue
        if run.get("status") == "running":
            run.update(status="stopped", stop_reason="interrupted", finished_at=run.get("finished_at") or now())
            _write_json(path / "run.json", run)


def record_usage(entry: dict[str, Any]) -> None:
    path = data_dir() / "usage.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"at": now(), **entry}, ensure_ascii=False) + "\n")


def usage_history(limit_per_engine: int = 50) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Recent usage of each (provider, model), for calibrating estimates."""
    path = data_dir() / "usage.jsonl"
    history: dict[tuple[str, str], list[dict[str, Any]]] = {}
    if not path.exists():
        return history
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("operation") != "visibility.answer":
            continue
        key = (entry.get("provider", ""), entry.get("model", ""))
        history.setdefault(key, []).append(entry)
    return {k: v[-limit_per_engine:] for k, v in history.items()}
