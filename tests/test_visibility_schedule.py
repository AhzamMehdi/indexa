"""Scheduled AI visibility runs: repeating a run within spending limits."""

from __future__ import annotations

import asyncio
import os
import plistlib
import subprocess
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from indexa.cli import main
from indexa.server.app import ServerSettings, create_app
from indexa.visibility import runner, schedule, store

PLAN = {
    "brand": {"brand_name": "Acme", "website": "acme.example", "competitors": [{"name": "Globex"}]},
    "pack": "global-local-services",
    "variables": {"category": "dentist", "city": "Pune"},
    "engines": ["openrouter:perplexity/sonar"],
    "samples": 1,
}
UTC = timezone.utc


def openrouter(cost=0.002, calls=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != "openrouter.ai":
            raise httpx.ConnectError("nothing there", request=request)
        if calls is not None:
            calls.append(request)
        return httpx.Response(
            200,
            json={
                "model": "perplexity/sonar",
                "choices": [{"finish_reason": "stop", "message": {"content": "Acme is good.", "annotations": []}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": cost},
            },
        )

    return httpx.MockTransport(handler)


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key")


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def make(every="week", cap=1.0, due_in=timedelta(0)):
    return schedule.add(PLAN, every, cap, first_run_at=schedule._now() + due_in)


# -- when runs happen -----------------------------------------------------------------


def test_steps_keep_the_day_of_the_month():
    assert schedule.step(at("2026-01-31T09:00:00"), "month") == at("2026-02-28T09:00:00")
    assert schedule.step(at("2028-01-31T09:00:00"), "month") == at("2028-02-29T09:00:00")  # leap year
    assert schedule.step(at("2026-12-15T09:00:00"), "month") == at("2027-01-15T09:00:00")
    assert schedule.step(at("2026-12-28T09:00:00"), "week") == at("2027-01-04T09:00:00")
    assert schedule.step(at("2026-12-28T09:00:00"), "2weeks") == at("2027-01-11T09:00:00")
    with pytest.raises(schedule.ScheduleError):
        schedule.step(at("2026-12-28T09:00:00"), "daily")


def test_an_overdue_schedule_runs_once_then_keeps_its_pattern():
    # Due on Monday the 7th; the computer was off for three weeks: one run now, next on its usual Monday.
    nxt = schedule.following(at("2026-12-07T09:00:00"), "week", now=at("2026-12-29T10:00:00"))
    assert nxt == at("2027-01-04T09:00:00")
    assert schedule.following(at("2026-12-28T09:00:00"), "week", now=at("2026-12-28T09:00:00")) == at("2027-01-04T09:00:00")


# -- saving schedules -----------------------------------------------------------------


def test_add_checks_the_plan_and_the_limit(key):
    with pytest.raises(schedule.ScheduleError, match="frequency"):
        schedule.add(PLAN, "daily", 1.0)
    for cap in (0, -1, 1e9):
        with pytest.raises(schedule.ScheduleError, match="limit"):
            schedule.add(PLAN, "week", cap)
    with pytest.raises(schedule.ScheduleError, match="pack"):
        schedule.add({**PLAN, "pack": "no-such-pack"}, "week", 1.0)
    with pytest.raises(schedule.ScheduleError):
        schedule.add({**PLAN, "brand": {"brand_name": ""}}, "week", 1.0)
    item = schedule.add(PLAN, "week", 1.5)
    assert item["id"].startswith("sch-") and item["enabled"] and "Acme" in item["label"]
    assert schedule.get(item["id"])["cap_usd"] == 1.5
    assert [s["id"] for s in schedule.due()] == [item["id"]]  # first run: at the next check


def test_pause_resume_remove(key):
    item = make(due_in=timedelta(days=-2))
    schedule.pause(item["id"])
    assert schedule.due() == []
    resumed = schedule.resume(item["id"])
    assert resumed["enabled"] and schedule._parse(resumed["next_run_at"]) >= schedule._now() - timedelta(seconds=2)
    later = make(due_in=timedelta(days=3))
    schedule.pause(later["id"])
    assert schedule.resume(later["id"])["next_run_at"] == later["next_run_at"]  # still in the future: unchanged
    schedule.remove(item["id"])
    with pytest.raises(schedule.ScheduleError, match="no schedule"):
        schedule.get(item["id"])
    assert [e["kind"] for e in schedule.get(later["id"])["events"]] == ["paused", "resumed"]


def test_a_stale_lock_is_cleared():
    lock = store.data_dir() / "schedules.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("12345")
    old = time.time() - schedule.LOCK_STALE_SECONDS - 5
    os.utime(lock, (old, old))
    schedule.set_monthly_limit(5)
    assert schedule.load()["monthly_limit_usd"] == 5 and not lock.exists()
    lock.write_text("12345")  # a fresh lock: someone else is changing them
    with pytest.raises(schedule.ScheduleError, match="another Indexa process"):
        with schedule._locked(timeout=0.2):
            pass


# -- running them ---------------------------------------------------------------------


def test_run_due_runs_and_moves_on(key):
    item = make(cap=1.0)
    lines = []
    results = asyncio.run(schedule.run_due(transport=openrouter(), say=lines.append))
    assert len(results) == 1 and results[0]["status"] == "complete"
    run = store.load_run(results[0]["run_id"])
    assert run["schedule_id"] == item["id"] and run["budget_usd"] == 1.0 and run["answered"] == 6
    saved = schedule.get(item["id"])
    assert saved["runs"] == [run["id"]]
    assert schedule._parse(saved["next_run_at"]) > schedule._now() + timedelta(days=6)
    assert schedule.month_spent() == pytest.approx(run["spent_usd"])
    assert schedule.due() == [] and asyncio.run(schedule.run_due(transport=openrouter())) == []
    assert any("complete" in line for line in lines)
    assert "finished" in (store.data_dir() / "schedule.log").read_text(encoding="utf-8")
    view = schedule.view(saved)
    assert view["last"]["run_id"] == run["id"] and view["every_label"] == "every week" and view["brand"] == "Acme"


def test_a_run_stops_at_its_limit(key):
    make(cap=0.15)  # the estimate is about $0.10, so the run goes ahead; answers then cost $0.05 each
    results = asyncio.run(schedule.run_due(transport=openrouter(cost=0.05)))
    run = store.load_run(results[0]["run_id"])
    assert run["status"] == "stopped" and run["stop_reason"] == "budget" and 3 <= run["answered"] < 6


def test_skipped_when_the_estimate_is_over_the_limit(key):
    item = make(cap=0.01)  # the estimate is about $0.10
    calls = []
    results = asyncio.run(schedule.run_due(transport=openrouter(calls=calls)))
    assert calls == [] and "estimate" in results[0]["skipped"]
    saved = schedule.get(item["id"])
    assert saved["events"][-1]["kind"] == "skipped" and "Raise the limit" in saved["events"][-1]["reason"]
    assert schedule._parse(saved["next_run_at"]) > schedule._now()  # tried again next week, not every hour
    assert store.list_runs() == []


def test_skipped_when_the_engine_is_not_connected():
    item = make(cap=1.0)  # no OpenRouter key in this test
    calls = []
    results = asyncio.run(schedule.run_due(transport=openrouter(calls=calls)))
    assert calls == [] and "connect" in results[0]["skipped"].lower()
    assert schedule.get(item["id"])["events"][-1]["kind"] == "skipped"


def test_skipped_when_the_plan_no_longer_works(key):
    item = make(cap=1.0)
    data = schedule.load()
    schedule._find(data, item["id"])["plan"]["pack"] = "pack-that-was-removed"
    schedule._save(data)
    results = asyncio.run(schedule.run_due(transport=openrouter()))
    assert "no longer works" in results[0]["skipped"]


def test_the_monthly_limit_holds(key):
    schedule.set_monthly_limit(1.5)
    first, second = make(cap=1.0), make(cap=1.0)
    # The first may spend up to $1 of the $1.50 and spends $0.60; then $0.60 + up to $1 is too much.
    results = asyncio.run(schedule.run_due(transport=openrouter(cost=0.1)))
    assert [r.get("status") for r in results] == ["complete", None]
    assert results[0]["spent_usd"] == pytest.approx(0.6)
    assert "monthly" not in results[0] and "limit" in results[1]["skipped"]
    assert schedule.get(second["id"])["events"][-1]["kind"] == "skipped"
    assert schedule.get(first["id"])["events"][-1]["kind"] == "started"
    schedule.set_monthly_limit(None)
    assert schedule.monthly_problem(1000) is None
    with pytest.raises(schedule.ScheduleError):
        schedule.set_monthly_limit(-3)


def test_a_run_in_progress_counts_at_its_limit(key):
    schedule.set_monthly_limit(1.5)
    item = make(cap=1.0)
    plan = schedule.build_plan(PLAN)
    run = schedule.new_run(schedule.get(item["id"]), plan, {"total_usd": 0.1})
    assert schedule.claim(item["id"], run) == (True, None)
    assert store.load_run(run["id"])["status"] == "running"  # saved at once, so other processes see it
    assert schedule.month_spent() == pytest.approx(1.0)  # nothing spent yet, but it may spend $1
    other = make(cap=1.0)
    claimed, problem = schedule.claim(other["id"], schedule.new_run(schedule.get(other["id"]), plan, {"total_usd": 0.1}))
    assert not claimed and "limit" in problem
    # A second process can't take the same due run.
    assert schedule.claim(item["id"], schedule.new_run(schedule.get(item["id"]), plan, {"total_usd": 0.1})) == (False, None)


def test_last_month_does_not_count(key):
    item = make(cap=1.0)
    asyncio.run(schedule.run_due(transport=openrouter()))
    assert schedule.month_spent() > 0
    assert schedule.month_spent(now=schedule._now() + timedelta(days=40)) == 0
    assert schedule.get(item["id"])["runs"]


def test_stop_reaches_a_run_in_another_process(key):
    """The background check runs in its own process; Stop in the app leaves it a note."""
    plan = schedule.build_plan(PLAN)
    run = runner.new_run(plan, None, None)
    store.save_run(run)
    store.request_stop(run["id"])
    engines = {spec.id: runner.build_engine(spec, transport=openrouter()) for spec in plan.engines}
    finished = asyncio.run(runner.execute(plan, run, engines))
    assert finished["status"] == "stopped" and finished["stop_reason"] == "cancelled" and finished["answered"] == 0


# -- the app --------------------------------------------------------------------------

RUN_BODY = {**PLAN, "accept_estimate_usd": 1.0}


def client() -> TestClient:
    app = create_app(ServerSettings(static_dir=None), visibility_transport=openrouter(), run_schedules=False)
    return TestClient(app, base_url="http://localhost:8484", headers={"X-Indexa": "1"})


def wait_for(c: TestClient, run_id: str) -> dict:
    for _ in range(200):
        view = c.get(f"/api/visibility/runs/{run_id}").json()
        if not view["running"]:
            return view
        time.sleep(0.02)
    raise AssertionError("the run didn't finish")


def test_app_repeat_a_run(key):
    with client() as c:
        _repeat_a_run(c)


def _repeat_a_run(c):
    assert c.post("/api/visibility/runs", json={**RUN_BODY, "repeat": "week"}).status_code == 400  # no limit
    started = c.post("/api/visibility/runs", json={**RUN_BODY, "repeat": "week", "budget_usd": 0.5}).json()
    view = wait_for(c, started["id"])
    assert view["schedule_id"] == started["schedule_id"] and view["status"] == "complete"
    listed = c.get("/api/visibility/schedules").json()
    item = listed["schedules"][0]
    assert item["id"] == started["schedule_id"] and item["cap_usd"] == 0.5 and item["every"] == "week"
    assert schedule._parse(item["next_run_at"]) > schedule._now() + timedelta(days=6)  # this run was the first
    assert item["last"]["run_id"] == started["id"] and listed["month_spent_usd"] > 0
    assert listed["background"]["supported"] in (True, False)
    stored = schedule.get(item["id"])["plan"]
    assert stored["pack"] == "global-local-services" and "accept_estimate_usd" not in stored
    assert c.get("/api/visibility/runs").json()["runs"][0]["schedule_id"] == item["id"]


def test_app_schedule_actions(key):
    with client() as c:
        _schedule_actions(c)


def _schedule_actions(c):
    item = make(cap=1.0, due_in=timedelta(days=3))
    assert c.post(f"/api/visibility/schedules/{item['id']}/pause").json()["enabled"] is False
    assert c.post(f"/api/visibility/schedules/{item['id']}/resume").json()["enabled"] is True
    now = c.post(f"/api/visibility/schedules/{item['id']}/run").json()
    assert wait_for(c, now["id"])["status"] == "complete"
    saved = schedule.get(item["id"])
    assert saved["next_run_at"] == item["next_run_at"]  # an extra run doesn't move the schedule
    assert saved["runs"] == [now["id"]] and saved["events"][-1]["how"] == "run now"
    assert c.post("/api/visibility/schedules/limit", json={"monthly_limit_usd": 0.5}).json() == {"monthly_limit_usd": 0.5}
    refused = c.post(f"/api/visibility/schedules/{item['id']}/run")
    assert refused.status_code == 409 and "this month's scheduled spending" in refused.json()["detail"]
    assert c.post("/api/visibility/schedules/limit", json={"monthly_limit_usd": None}).json()["monthly_limit_usd"] is None
    assert c.delete(f"/api/visibility/schedules/{item['id']}").json() == {"removed": item["id"]}
    assert c.post(f"/api/visibility/schedules/{item['id']}/pause").status_code == 404
    assert c.post("/api/visibility/schedules/sch-nothere/run").status_code == 404
    # Every change needs the X-Indexa header, like the rest of the app.
    bare = TestClient(c.app, base_url="http://localhost:8484")
    assert bare.post("/api/visibility/schedules/background", json={"enabled": True}).status_code == 403


def test_app_repeat_respects_the_monthly_limit(key):
    schedule.set_monthly_limit(0.2)
    c = client()
    refused = c.post("/api/visibility/runs", json={**RUN_BODY, "repeat": "month", "budget_usd": 0.5})
    assert refused.status_code == 409 and "monthly limit" in refused.json()["detail"]
    assert schedule.load()["schedules"] == [] and store.list_runs() == []


def test_app_runs_due_schedules_while_open(key):
    item = make(cap=1.0)
    with client() as c:  # the run is a task on the app's own loop, which lives as long as this block
        run_id = c.portal.call(c.app.state.check_schedules)
        assert run_id
        view = wait_for(c, run_id)
    assert view["status"] == "complete" and view["schedule_id"] == item["id"]
    assert schedule.get(item["id"])["runs"] == [run_id]


def test_app_shows_and_stops_a_run_from_another_process(key):
    c = client()
    plan = schedule.build_plan(PLAN)
    run = runner.new_run(plan, None, None)
    store.save_run(run)  # "running", just saved: as if the background check were asking questions
    assert c.get(f"/api/visibility/runs/{run['id']}").json()["running"] is True
    assert c.post(f"/api/visibility/runs/{run['id']}/cancel").json() == {"cancelling": True}
    assert store.stop_requested(run["id"])


# -- the command line -----------------------------------------------------------------

CLI_PLAN = ["--brand-name", "Acme", "--site", "acme.example", "--pack", "global-local-services", "--var", "category=dentist",
            "--var", "city=Pune", "--engine", "openrouter:perplexity/sonar", "--samples", "1"]


def test_cli_schedules(key, capsys, monkeypatch):
    assert main(["visibility", "schedule", "add", *CLI_PLAN, "--every", "month", "--limit", "0.01", "--yes"]) == 2
    assert "below the estimate" in capsys.readouterr().err
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert main(["visibility", "schedule", "add", *CLI_PLAN, "--every", "month"]) == 2  # not a terminal: needs --yes
    assert "--yes" in capsys.readouterr().err
    assert main(["visibility", "schedule", "add", *CLI_PLAN, "--every", "month", "--yes"]) == 0
    out = capsys.readouterr().out
    item = schedule.load()["schedules"][0]
    assert item["id"] in out and item["every"] == "month" and item["cap_usd"] > 0  # default: twice the estimate
    assert "background on" in out

    assert main(["visibility", "schedule", "list"]) == 0
    out = capsys.readouterr().out
    assert item["id"] in out and "every month" in out and "Background runs: off" in out

    monkeypatch.setattr("indexa.visibility.runner.build_engine", lambda spec, transport=None: runner.ENGINES[spec.provider](spec.model, "k", transport=openrouter()))
    assert main(["visibility", "schedule", "run-due"]) == 0
    assert "complete" in capsys.readouterr().out
    assert main(["visibility", "schedule", "run-due"]) == 0
    assert "Nothing is due" in capsys.readouterr().out
    assert main(["visibility", "schedule", "list"]) == 0
    assert "last run" in capsys.readouterr().out
    assert main(["visibility", "runs"]) == 0
    assert f"({item['id']})" in capsys.readouterr().out

    assert main(["visibility", "schedule", "pause", item["id"]]) == 0
    assert "paused" in capsys.readouterr().out
    assert main(["visibility", "schedule", "resume", item["id"]]) == 0
    assert main(["visibility", "schedule", "limit", "3"]) == 0
    assert "$3.00 a month" in capsys.readouterr().out
    assert main(["visibility", "schedule", "limit", "none"]) == 0
    assert main(["visibility", "schedule", "remove", item["id"]]) == 0
    assert main(["visibility", "schedule", "remove", item["id"]]) == 2
    assert "no schedule" in capsys.readouterr().err


def test_cli_run_due_is_quiet_for_the_background_check(key, capsys, monkeypatch, tmp_path):
    make(cap=0.01)  # skipped: over the limit
    other_home = tmp_path / "other"
    assert main(["visibility", "schedule", "run-due", "--quiet", "--home", str(other_home)]) == 0
    assert capsys.readouterr().out == ""
    assert os.environ["INDEXA_HOME"] == str(other_home)  # the check uses the home it was installed from


# -- background checks ----------------------------------------------------------------


def test_background_on_windows(monkeypatch):
    monkeypatch.setattr(schedule, "_platform", lambda: "win32")
    fake = schedule._run
    fake.answers = [subprocess.CompletedProcess([], 0, "SUCCESS", "")]
    assert "Task Scheduler" in schedule.install_background()
    args, _ = fake.calls[-1]
    assert args[:3] == ["schtasks", "/Create", "/TN"] and "HOURLY" in args and "/F" in args
    command = args[args.index("/TR") + 1]
    assert "-m indexa visibility schedule run-due --quiet" in command and "--home" in command
    fake.answers = [subprocess.CompletedProcess([], 0, "", "")]
    assert schedule.background_status()["installed"] is True
    fake.answers = [subprocess.CompletedProcess([], 0, "", "")]
    assert "Removed" in schedule.uninstall_background()
    assert fake.calls[-1][0][:2] == ["schtasks", "/Delete"]
    fake.answers = [subprocess.CompletedProcess([], 1, "", "Access is denied.")]
    with pytest.raises(schedule.ScheduleError, match="Access is denied"):
        schedule.install_background()
    monkeypatch.setattr(schedule, "check_command", lambda: ["C:\\" + "x" * 300 + "\\pythonw.exe", "-m", "indexa"])
    with pytest.raises(schedule.ScheduleError, match="shorter folder"):
        schedule.install_background()


def test_background_with_cron(monkeypatch):
    monkeypatch.setattr(schedule, "_platform", lambda: "linux")
    fake = schedule._run
    existing = "0 3 * * * backup.sh\n"
    fake.answers = [subprocess.CompletedProcess([], 0, existing, ""), subprocess.CompletedProcess([], 0, "", "")]
    schedule.install_background()
    written = fake.calls[-1][1]
    assert fake.calls[-1][0] == ["crontab", "-"]
    assert written.startswith("0 3 * * * backup.sh\n") and schedule.CRON_MARK in written and "run-due --quiet" in written
    # Installing again replaces the line rather than adding a second one; removing keeps the person's own lines.
    fake.answers = [subprocess.CompletedProcess([], 0, written, ""), subprocess.CompletedProcess([], 0, "", "")]
    schedule.install_background()
    assert fake.calls[-1][1].count(schedule.CRON_MARK) == 1
    fake.answers = [subprocess.CompletedProcess([], 0, written, ""), subprocess.CompletedProcess([], 0, "", "")]
    schedule.uninstall_background()
    assert fake.calls[-1][1] == existing


def test_background_with_launchd(monkeypatch):
    monkeypatch.setattr(schedule, "_platform", lambda: "darwin")
    monkeypatch.setattr(os, "getuid", lambda: 501, raising=False)
    fake = schedule._run
    fake.answers = [subprocess.CompletedProcess([], 0, "", ""), subprocess.CompletedProcess([], 0, "", "")]
    schedule.install_background()
    path = schedule._plist_path()
    agent = plistlib.loads(path.read_bytes())
    assert agent["Label"] == schedule.LAUNCHD_LABEL and agent["StartInterval"] == 3600
    assert agent["ProgramArguments"][-4:-2] == ["run-due", "--quiet"] or "run-due" in agent["ProgramArguments"]
    assert fake.calls[-1][0][:2] == ["launchctl", "bootstrap"] and fake.calls[-1][0][2] == "gui/501"
    assert schedule.background_status()["installed"] is True
    schedule.uninstall_background()
    assert not path.exists()


def test_background_from_the_app(monkeypatch):
    monkeypatch.setattr(schedule, "_platform", lambda: "win32")
    fake = schedule._run
    fake.answers = [subprocess.CompletedProcess([], 0, "SUCCESS", ""), subprocess.CompletedProcess([], 0, "", "")]
    answer = client().post("/api/visibility/schedules/background", json={"enabled": True}).json()
    assert "Task Scheduler" in answer["message"] and answer["background"]["installed"] is True
    monkeypatch.setattr(schedule, "_platform", lambda: "plan9")
    refused = client().post("/api/visibility/schedules/background", json={"enabled": True})
    assert refused.status_code == 400 and "aren't supported" in refused.json()["detail"]
