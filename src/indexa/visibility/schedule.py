"""Scheduled AI visibility runs: the same plan, asked again every week, 2 weeks or month.

Scheduled runs spend money while nobody is watching, so:

* every schedule has a spending limit per run, set when the person saw the
  estimate, and each run stops when it reaches it;
* before each run the cost is estimated again; if the estimate is over the
  limit (prices or the plan changed), the run is skipped and the reason kept;
* an optional monthly limit across all schedules skips any run that could
  take the month's scheduled spending past it (a run in progress counts at its
  full limit until it finishes, so the monthly limit holds even when two runs
  start at once);
* if an engine is no longer connected, the run is skipped;
* an overdue schedule (the computer was off) runs once, not once for every
  period it missed.

Schedules run when they're due: while Indexa is open (the app checks every
few minutes) and, if the person turns on background runs, from an hourly
check registered with the operating system's scheduler (Task Scheduler on
Windows, launchd on macOS, cron on Linux), which runs
``indexa visibility schedule run-due``.

Several processes can look at the schedules at once (the app and the hourly
check), so every change is made under a lock file and a run is *claimed*,
which moves the schedule's next run on, before it starts.
"""

from __future__ import annotations

import calendar
import json
import os
import plistlib
import secrets
import shlex
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from indexa.paths import data_dir
from indexa.visibility import runner, store
from indexa.visibility.brand import BrandError, parse_profile
from indexa.visibility.engines import Location
from indexa.visibility.packs import PackError, find_pack, inline_pack

EVERY = {"week": "every week", "2weeks": "every 2 weeks", "month": "every month"}
MAX_CAP_USD = 10_000.0
MAX_SCHEDULES = 50
KEEP_EVENTS = 30
KEEP_RUNS = 100
LOCK_STALE_SECONDS = 120  # changes under the lock take milliseconds; an older lock was left by a crash


class ScheduleError(ValueError):
    """A schedule request that can't be carried out; the message is for the person."""


# -- time -----------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def step(moment: datetime, every: str) -> datetime:
    """One period later. A month later keeps the day of the month where it can (31 Jan → 28 or 29 Feb)."""
    if every == "week":
        return moment + timedelta(days=7)
    if every == "2weeks":
        return moment + timedelta(days=14)
    if every == "month":
        year, month = (moment.year + 1, 1) if moment.month == 12 else (moment.year, moment.month + 1)
        return moment.replace(year=year, month=month, day=min(moment.day, calendar.monthrange(year, month)[1]))
    raise ScheduleError(f"unknown frequency {every!r}; choose {', '.join(EVERY)}")


def following(scheduled: datetime, every: str, now: datetime) -> datetime:
    """The first scheduled time after ``now``: an overdue schedule runs once, then gets back on its pattern."""
    moment = step(scheduled, every)
    while moment <= now:
        moment = step(moment, every)
    return moment


# -- storage --------------------------------------------------------------------------


def _path() -> Path:
    return data_dir() / "schedules.json"


@contextmanager
def _locked(timeout: float = 10.0) -> Iterator[None]:
    path = data_dir() / "schedules.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    while True:
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                if time.time() - path.stat().st_mtime > LOCK_STALE_SECONDS:
                    path.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > deadline:
                raise ScheduleError("another Indexa process is changing the schedules; try again in a moment") from None
            time.sleep(0.05)
            continue
        os.write(handle, str(os.getpid()).encode())
        os.close(handle)
        break
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def load() -> dict[str, Any]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"schema_version": 1, "monthly_limit_usd": None, "schedules": []}
    except (OSError, ValueError) as exc:
        raise ScheduleError(f"couldn't read {_path()}: {exc}") from exc
    data.setdefault("monthly_limit_usd", None)
    data.setdefault("schedules", [])
    return data


def _save(data: dict[str, Any]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _find(data: dict[str, Any], schedule_id: str) -> dict[str, Any]:
    for item in data["schedules"]:
        if item["id"] == schedule_id:
            return item
    raise ScheduleError(f"no schedule {schedule_id!r} (see `indexa visibility schedule list`)")


def get(schedule_id: str) -> dict[str, Any]:
    return _find(load(), schedule_id)


def log(line: str) -> None:
    """Keep a short record of what scheduled checks did, for when nobody was watching."""
    path = data_dir() / "schedule.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.exists() and path.stat().st_size > 256_000:
            kept = path.read_text(encoding="utf-8", errors="replace").splitlines()[-500:]
            path.write_text("\n".join(kept) + "\n", encoding="utf-8")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{_iso(_now())} {line}\n")
    except OSError:
        pass  # a log that can't be written mustn't stop a run


def _event(item: dict[str, Any], kind: str, **details: Any) -> None:
    item["events"] = [*item.get("events", []), {"at": _iso(_now()), "kind": kind, **details}][-KEEP_EVENTS:]
    log(f"{item['id']} {kind} " + " ".join(f"{k}={v}" for k, v in details.items()))


# -- plans ----------------------------------------------------------------------------


def build_plan(plan: dict[str, Any]) -> runner.Plan:
    """The run a stored plan describes, checked the same way as a run started by hand."""
    try:
        profile = parse_profile(plan["brand"])
        prompts = [p for p in plan.get("prompts") or [] if p.strip()]
        if prompts:
            pack = inline_pack(prompts)
        elif plan.get("pack"):
            pack = find_pack(plan["pack"])
        else:
            raise ScheduleError("the schedule has no prompt pack or prompts")
        engines = [runner.parse_engine(spec) for spec in plan.get("engines") or []]
        location = Location(country=plan.get("country") or "", city=plan.get("city") or "") if (plan.get("country") or plan.get("city")) else None
        return runner.make_plan(
            profile,
            pack,
            engines,
            samples=int(plan.get("samples") or 3),
            variables=plan.get("variables") or {},
            languages=plan.get("languages") or None,
            location=location,
        )
    except (BrandError, PackError, runner.VisibilityError, KeyError) as exc:
        raise ScheduleError(str(exc)) from exc


def label(plan: runner.Plan) -> str:
    return f"{plan.profile.name} · {plan.pack.name} · {', '.join(e.label for e in plan.engines)}"


def add(
    plan: dict[str, Any],
    every: str,
    cap_usd: float,
    *,
    first_run_at: datetime | None = None,
    first_run_id: str | None = None,
) -> dict[str, Any]:
    """Save a schedule. Its first run is due at ``first_run_at`` (default: now, at the next check)."""
    if every not in EVERY:
        raise ScheduleError(f"unknown frequency {every!r}; choose {', '.join(EVERY)}")
    if not 0 < cap_usd <= MAX_CAP_USD:
        raise ScheduleError(f"the limit per run must be more than $0 and at most ${MAX_CAP_USD:,.0f}")
    built = build_plan(plan)
    now = _now()
    item: dict[str, Any] = {
        "id": "sch-" + secrets.token_hex(4),
        "created_at": _iso(now),
        "label": label(built),
        "every": every,
        "cap_usd": round(float(cap_usd), 2),
        "enabled": True,
        "plan": plan,
        "next_run_at": _iso(first_run_at or now),
        "runs": [first_run_id] if first_run_id else [],
        "events": [],
    }
    with _locked():
        data = load()
        if len(data["schedules"]) >= MAX_SCHEDULES:
            raise ScheduleError(f"there are already {MAX_SCHEDULES} schedules; remove one first")
        if first_run_id:
            _event(item, "started", run_id=first_run_id, how="when the schedule was made")
        else:
            log(f"{item['id']} created next={item['next_run_at']}")
        data["schedules"].append(item)
        _save(data)
    return item


def _change(schedule_id: str, change: Callable[[dict[str, Any], dict[str, Any]], None]) -> dict[str, Any]:
    with _locked():
        data = load()
        item = _find(data, schedule_id)
        change(data, item)
        _save(data)
        return item


def pause(schedule_id: str) -> dict[str, Any]:
    def change(_data: dict[str, Any], item: dict[str, Any]) -> None:
        item["enabled"] = False
        _event(item, "paused")

    return _change(schedule_id, change)


def resume(schedule_id: str) -> dict[str, Any]:
    """Turn a schedule back on. If its next run went past while it was paused, it's due now."""

    def change(_data: dict[str, Any], item: dict[str, Any]) -> None:
        item["enabled"] = True
        if _parse(item["next_run_at"]) < _now():
            item["next_run_at"] = _iso(_now())
        _event(item, "resumed")

    return _change(schedule_id, change)


def remove(schedule_id: str) -> None:
    """Delete a schedule. Its runs stay."""
    with _locked():
        data = load()
        _find(data, schedule_id)
        data["schedules"] = [s for s in data["schedules"] if s["id"] != schedule_id]
        _save(data)
    log(f"{schedule_id} removed")


def set_monthly_limit(limit_usd: float | None) -> None:
    if limit_usd is not None and not 0 < limit_usd <= MAX_CAP_USD * 10:
        raise ScheduleError("the monthly limit must be more than $0 (or none)")
    with _locked():
        data = load()
        data["monthly_limit_usd"] = round(float(limit_usd), 2) if limit_usd is not None else None
        _save(data)


def month_spent(now: datetime | None = None) -> float:
    """What scheduled runs have spent this calendar month (local time), from the runs themselves.
    A run still in progress counts at its limit: that's what it may yet spend."""
    local = (now or _now()).astimezone()
    total = 0.0
    root = store.runs_dir()
    if not root.is_dir():
        return 0.0
    for path in root.iterdir():
        if not store.RUN_ID.match(path.name):
            continue
        try:
            run = json.loads((path / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not run.get("schedule_id") or not run.get("created_at"):
            continue
        started = _parse(run["created_at"]).astimezone()
        if (started.year, started.month) != (local.year, local.month):
            continue
        spent = float(run.get("spent_usd") or 0.0)
        if store.running_elsewhere(run["id"]):
            spent = max(spent, float(run.get("budget_usd") or 0.0))
        total += spent
    return total


def monthly_problem(cap_usd: float) -> str | None:
    """Why a run that may spend ``cap_usd`` would break the monthly limit, if it would."""
    limit = load().get("monthly_limit_usd")
    if limit is None:
        return None
    spent = month_spent()
    if spent + cap_usd <= limit + 1e-9:
        return None
    return (
        f"it could take this month's scheduled spending past the ${limit:.2f} limit "
        f"(${spent:.2f} spent or set aside so far, and this run may spend up to ${cap_usd:.2f})"
    )


def due(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or _now()
    items = [s for s in load()["schedules"] if s.get("enabled") and _parse(s["next_run_at"]) <= now]
    return sorted(items, key=lambda s: s["next_run_at"])


# -- running --------------------------------------------------------------------------


async def prepare(item: dict[str, Any], *, pricing_transport=None) -> tuple[runner.Plan | None, dict[str, Any] | None, str | None]:
    """Build the run and check it may go ahead: (plan, estimate, None), or (…, the reason it may not)."""
    try:
        plan = build_plan(item["plan"])
    except ScheduleError as exc:
        return None, None, f"the plan no longer works: {exc}"
    problems = runner.check_engines(plan)
    if problems:
        return plan, None, " ".join(problems)
    estimate = await runner.estimate(plan, transport=pricing_transport)
    if estimate["total_usd"] > item["cap_usd"]:
        return plan, estimate, (
            f"the estimate is now ${estimate['total_usd']:.2f}, over this schedule's limit of ${item['cap_usd']:.2f} a run. "
            "Raise the limit or ask fewer questions."
        )
    return plan, estimate, None


def claim(schedule_id: str, run: dict[str, Any], *, on_schedule: bool = True, now: datetime | None = None) -> tuple[bool, str | None]:
    """Take a run of this schedule for this process: (True, None) to go ahead.

    Under the lock, so two processes can't both take it: checks it's due (``on_schedule``) and the monthly
    limit, then saves the run's record (which sets its limit aside for the month) and moves the schedule
    on. (False, reason) if the monthly limit stops it, in which case a due run is skipped; (False, None)
    if it isn't due any more, because another process took it."""
    now = now or _now()
    with _locked():
        data = load()
        try:
            item = _find(data, schedule_id)
        except ScheduleError:
            return False, None
        if on_schedule and (not item.get("enabled") or _parse(item["next_run_at"]) > now):
            return False, None
        problem = monthly_problem(float(run.get("budget_usd") or item["cap_usd"]))
        if on_schedule:
            item["next_run_at"] = _iso(following(_parse(item["next_run_at"]), item["every"], now))
        if problem:
            if on_schedule:
                _event(item, "skipped", reason=problem)
                _save(data)
            return False, problem
        store.save_run(run)
        item["runs"] = [*item.get("runs", []), run["id"]][-KEEP_RUNS:]
        _event(item, "started", run_id=run["id"], how="on schedule" if on_schedule else "run now")
        _save(data)
        return True, None


def skip(schedule_id: str, reason: str, now: datetime | None = None) -> None:
    """Record why a due run didn't happen, and move on to the next scheduled time."""
    now = now or _now()
    with _locked():
        data = load()
        try:
            item = _find(data, schedule_id)
        except ScheduleError:
            return
        if _parse(item["next_run_at"]) > now:
            return  # another process dealt with it
        item["next_run_at"] = _iso(following(_parse(item["next_run_at"]), item["every"], now))
        _event(item, "skipped", reason=reason)
        _save(data)


def new_run(item: dict[str, Any], plan: runner.Plan, estimate: dict[str, Any]) -> dict[str, Any]:
    run = runner.new_run(plan, estimate, item["cap_usd"])
    run["schedule_id"] = item["id"]
    return run


async def run_due(*, transport=None, pricing_transport=None, say: Callable[[str], None] = lambda _: None) -> list[dict[str, Any]]:
    """Run every due schedule, one after another, in this process (the background check). Returns what happened."""
    results = []
    for item in due():
        plan, estimate, problem = await prepare(item, pricing_transport=pricing_transport)
        if problem or plan is None or estimate is None:
            skip(item["id"], problem or "couldn't prepare the run")
            say(f"{item['label']}: skipped, {problem}")
            results.append({"schedule_id": item["id"], "skipped": problem})
            continue
        run = new_run(item, plan, estimate)
        claimed, problem = claim(item["id"], run)
        if problem:
            say(f"{item['label']}: skipped, {problem}")
            results.append({"schedule_id": item["id"], "skipped": problem})
        if not claimed:
            continue
        say(f"{item['label']}: asking {plan.answers} questions (up to ${item['cap_usd']:.2f})…")
        engines = {spec.id: runner.build_engine(spec, transport=transport) for spec in plan.engines}
        finished = await runner.execute(plan, run, engines)
        log(f"{item['id']} finished run_id={run['id']} status={finished['status']} spent={finished['spent_usd']:.4f}")
        say(f"{item['label']}: {finished['status']}, {finished['answered']} answers, about ${finished['spent_usd']:.2f} spent (run {run['id']})")
        results.append({"schedule_id": item["id"], "run_id": run["id"], "status": finished["status"], "spent_usd": finished["spent_usd"]})
    return results


def view(item: dict[str, Any]) -> dict[str, Any]:
    """A schedule with its latest run's outcome, read from the run itself."""
    last = None
    for run_id in reversed(item.get("runs", [])):
        try:
            run = store.load_run(run_id)
        except store.RunNotFound:
            continue
        last = {"run_id": run_id, "status": run.get("status"), "spent_usd": run.get("spent_usd"), "created_at": run.get("created_at")}
        break
    return {
        **{k: item.get(k) for k in ("id", "label", "every", "cap_usd", "enabled", "next_run_at", "created_at")},
        "every_label": EVERY.get(item["every"], item["every"]),
        "brand": (item["plan"].get("brand") or {}).get("brand_name"),
        "last": last,
        "events": list(reversed(item.get("events", [])))[:5],
    }


# -- background checks: an hourly entry in the operating system's scheduler ------------

TASK_NAME = "Indexa scheduled runs"
LAUNCHD_LABEL = "dev.indexa.scheduled-runs"
CRON_MARK = "# indexa-scheduled-runs"
TASK_COMMAND_LIMIT = 261  # Task Scheduler's limit for /TR


def _platform() -> str:
    return sys.platform


def _home() -> Path:
    return Path.home()


def _run(args: list[str], input: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, input=input, capture_output=True, text=True, timeout=30, check=False)


def check_command() -> list[str]:
    """What the hourly check runs: this Python, without a console window on Windows."""
    python = Path(sys.executable)
    if _platform() == "win32" and python.with_name("pythonw.exe").exists():
        python = python.with_name("pythonw.exe")
    command = [str(python), "-m", "indexa", "visibility", "schedule", "run-due", "--quiet"]
    if os.environ.get("INDEXA_HOME"):
        command += ["--home", os.environ["INDEXA_HOME"]]
    return command


def _plist_path() -> Path:
    return _home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"


def _cron_lines() -> list[str]:
    try:
        result = _run(["crontab", "-l"])
    except FileNotFoundError:
        raise ScheduleError("cron isn't installed, so background runs can't be turned on here") from None
    if result.returncode != 0:
        return []  # "no crontab for <user>"
    return result.stdout.splitlines()


def background_method() -> str | None:
    platform = _platform()
    if platform == "win32":
        return "Windows Task Scheduler"
    if platform == "darwin":
        return "launchd"
    if platform.startswith("linux") or "bsd" in platform:
        return "cron"
    return None


def background_status() -> dict[str, Any]:
    method = background_method()
    installed = False
    if method == "Windows Task Scheduler":
        try:
            installed = _run(["schtasks", "/Query", "/TN", TASK_NAME]).returncode == 0
        except FileNotFoundError:
            method = None
    elif method == "launchd":
        installed = _plist_path().exists()
    elif method == "cron":
        try:
            installed = any(CRON_MARK in line for line in _cron_lines())
        except ScheduleError:
            method = None
    command = check_command()
    shown = subprocess.list2cmdline(command) if _platform() == "win32" else shlex.join(command)
    return {"supported": method is not None, "method": method, "installed": installed, "command": shown}


def install_background() -> str:
    """Register the hourly check. Returns what was done, for the person."""
    method = background_method()
    command = check_command()
    if method == "Windows Task Scheduler":
        line = subprocess.list2cmdline(command)
        if len(line) > TASK_COMMAND_LIMIT:
            raise ScheduleError(
                f"the command is {len(line)} characters, more than Task Scheduler allows ({TASK_COMMAND_LIMIT}). "
                "Install Indexa in a shorter folder path."
            )
        result = _run(["schtasks", "/Create", "/TN", TASK_NAME, "/SC", "HOURLY", "/MO", "1", "/TR", line, "/F"])
        if result.returncode != 0:
            raise ScheduleError(f"Task Scheduler refused: {(result.stderr or result.stdout).strip()}")
        return f'Added "{TASK_NAME}" to Windows Task Scheduler: an hourly check while you\'re signed in.'
    if method == "launchd":
        path = _plist_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        logs = data_dir() / "schedule-launchd.log"
        logs.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            plistlib.dump(
                {"Label": LAUNCHD_LABEL, "ProgramArguments": command, "StartInterval": 3600, "RunAtLoad": False,
                 "StandardOutPath": str(logs), "StandardErrorPath": str(logs)},
                handle,
            )
        domain = f"gui/{os.getuid()}"  # type: ignore[attr-defined]  # macOS only
        _run(["launchctl", "bootout", domain, str(path)])  # in case an older copy is loaded
        result = _run(["launchctl", "bootstrap", domain, str(path)])
        if result.returncode != 0:
            raise ScheduleError(f"launchd refused: {(result.stderr or result.stdout).strip()}")
        return f"Added {path.name} to launchd: an hourly check while you're signed in."
    if method == "cron":
        lines = [line for line in _cron_lines() if CRON_MARK not in line]
        lines.append(f"17 * * * * {shlex.join(command)} {CRON_MARK}")
        result = _run(["crontab", "-"], input="\n".join(lines) + "\n")
        if result.returncode != 0:
            raise ScheduleError(f"cron refused: {(result.stderr or result.stdout).strip()}")
        return "Added an hourly check to your crontab."
    raise ScheduleError("background runs aren't supported on this system; schedules run while Indexa is open")


def uninstall_background() -> str:
    method = background_method()
    if method == "Windows Task Scheduler":
        result = _run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
        if result.returncode != 0 and background_status()["installed"]:
            raise ScheduleError(f"Task Scheduler refused: {(result.stderr or result.stdout).strip()}")
        return f'Removed "{TASK_NAME}" from Windows Task Scheduler.'
    if method == "launchd":
        path = _plist_path()
        if path.exists():
            _run(["launchctl", "bootout", f"gui/{os.getuid()}", str(path)])  # type: ignore[attr-defined]
            path.unlink()
        return "Removed the hourly check from launchd."
    if method == "cron":
        lines = _cron_lines()
        if any(CRON_MARK in line for line in lines):
            kept = [line for line in lines if CRON_MARK not in line]
            result = _run(["crontab", "-"], input="\n".join(kept) + ("\n" if kept else ""))
            if result.returncode != 0:
                raise ScheduleError(f"cron refused: {(result.stderr or result.stdout).strip()}")
        return "Removed the hourly check from your crontab."
    raise ScheduleError("background runs aren't supported on this system")
