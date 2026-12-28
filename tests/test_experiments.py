"""Experiments (V0-029): the data format, observations, analysis, CLI, app and MCP."""

from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator
from test_visibility import answer, mcp_call, saved_run

from indexa.cli import main
from indexa.experiments import analysis, model
from indexa.visibility.engines import Answer, link

SITE = "https://acme.example/"
TREAT = "https://acme.example/pricing"
CONTROL = "https://acme.example/features"


def experiment(**kw):
    defaults = dict(name="FAQ on pricing", site=SITE, treatment=[TREAT], control=[CONTROL], hypothesis="An FAQ gets it cited more")
    return model.new("pricing-faq", **{**defaults, **kw})


def test_schema_is_valid_and_matches_new_records():
    Draft202012Validator.check_schema(model.schema())
    e = experiment()
    model.check(e)
    assert [p["role"] for p in e["pages"]] == ["treatment", "control"]
    assert e["schema_version"] == 1 and e["metric"] == "cited"


@pytest.mark.parametrize(
    ("kw", "fragment"),
    [
        ({"treatment": []}, "treatment page"),
        ({"control": []}, "control page"),
        ({"control": [TREAT + "/"]}, "listed twice"),
        ({"metric": "vibes"}, "metric must be"),
        ({"name": "  "}, "name is required"),
        ({"site": "ftp://x"}, "isn't a web page address"),
    ],
)
def test_bad_experiments_are_refused(kw, fragment):
    with pytest.raises(model.ExperimentError, match=fragment):
        experiment(**kw)


def test_ids_cannot_name_other_paths():
    with pytest.raises(model.ExperimentError, match="lower-case"):
        model.new("../x", name="x", site=SITE, treatment=[TREAT], control=[CONTROL])
    for bad in ("../x", "A", "x/y"):
        with pytest.raises(LookupError):
            model.load(bad)


def test_observations_are_checked():
    e = experiment()
    with pytest.raises(model.ExperimentError, match="isn't one of the experiment's pages"):
        model.add_observation(e, page="https://other.example/", k=1, n=2)
    with pytest.raises(model.ExperimentError, match="hits"):
        model.add_observation(e, page=TREAT, k=3, n=2)
    with pytest.raises(model.ExperimentError, match="isn't a date"):
        model.add_observation(e, page=TREAT, k=1, n=2, when="next tuesday")
    obs = model.add_observation(e, page="http://www.acme.example/pricing/", k=1, n=2, when="2026-11-02")
    assert obs["page"] == TREAT and obs["id"] == "o1"  # the same page, written differently
    with pytest.raises(model.ExperimentError, match="treatment page"):
        model.add_change(e, description="x", pages=[CONTROL])


def test_storage_round_trip_and_listing():
    e = experiment()
    model.save(e, created=True)
    with pytest.raises(model.ExperimentError, match="already an experiment"):
        model.save(experiment(), created=True)
    assert model.load("pricing-faq")["name"] == "FAQ on pricing"
    assert model.list_all()[0] == {**model.list_all()[0], "id": "pricing-faq", "treatment": 1, "control": 1}
    model.delete("pricing-faq")
    assert model.list_all() == []


def record(e, day, treat, control, n=10):
    model.add_observation(e, page=TREAT, k=treat, n=n, when=day)
    model.add_observation(e, page=CONTROL, k=control, n=n, when=day)


def test_analysis_compares_baseline_with_after_against_control():
    e = experiment()
    record(e, "2026-11-02", 2, 3)
    record(e, "2026-11-09", 2, 3)
    model.add_change(e, description="Added an FAQ section", when="2026-11-15")
    record(e, "2026-11-23", 5, 3)
    record(e, "2026-11-30", 6, 3)
    result = analysis.analyse(e)
    assert result["status"] == "running" and result["change_date"] == "2026-11-15"
    t, c = result["groups"]["treatment"], result["groups"]["control"]
    assert (t["baseline"]["k"], t["baseline"]["n"], t["after"]["k"], t["after"]["n"]) == (4, 20, 11, 20)
    assert t["change"]["change"] == pytest.approx(0.35) and t["change"]["verdict"] == "up"
    assert c["change"]["change"] == 0 and c["change"]["verdict"] == "unclear"
    did = result["difference_in_differences"]
    assert did["difference"] == pytest.approx(0.35) and did["low"] < did["difference"] < did["high"]
    assert [w["phase"] for w in result["weekly"]] == ["baseline", "change", "after", "after"]  # 15 Nov is in the week of 9 Nov
    assert any("only 20 answers" in n for n in result["notes"])
    text = analysis.to_markdown(result)
    assert "| Treatment | 20% (4/20" in text and "Added an FAQ section" in text and "can't prove" in text


def test_analysis_states():
    e = experiment()
    assert analysis.analyse(e)["status"] == "no observations yet"
    record(e, "2026-11-02", 1, 1)
    assert analysis.analyse(e)["status"] == "baseline"
    assert analysis.analyse(e)["difference_in_differences"] is None
    model.add_change(e, description="x", when="2026-11-10")
    assert analysis.analyse(e)["status"] == "waiting for measurements after the change"
    late = experiment()
    model.add_change(late, description="x", when="2026-11-01")
    record(late, "2026-11-02", 1, 1)
    assert any("no baseline" in n for n in analysis.analyse(late)["notes"])


def test_observations_from_a_visibility_run_count_page_citations():
    def script(prompt, n):
        cites = [link(TREAT + "?utm=x")] if n % 2 else [link(CONTROL), link("https://other.example/")]
        return Answer("Acme is good.", "answered", cites, [link(SITE)], [], {"input_tokens": 1, "output_tokens": 1, "searches": 1}, "fake")

    run = saved_run(["Best CRM?", "Cheapest CRM?"], script, samples=2)
    e = experiment()
    added = model.observe_run(e, run["id"])
    by_page = {o["page"]: o for o in added}
    assert (by_page[TREAT]["k"], by_page[TREAT]["n"]) == (2, 4)
    assert (by_page[CONTROL]["k"], by_page[CONTROL]["n"]) == (2, 4)
    assert by_page[TREAT]["source"] == {"type": "visibility-run", "run": run["id"]} and by_page[TREAT]["date"] == run["created_at"][:10]
    with pytest.raises(model.ExperimentError, match="already recorded"):
        model.observe_run(e, run["id"])
    with pytest.raises(model.ExperimentError, match="no AI visibility run"):
        model.observe_run(e, "20260101-000000-abcdef")


def test_branded_questions_are_left_out():
    run = saved_run(["What is {brand}?"], lambda p, n: answer("Acme is fine."))
    with pytest.raises(model.ExperimentError, match="no answers to unbranded questions"):
        model.observe_run(experiment(), run["id"])


def test_cli_end_to_end(capsys, monkeypatch):
    assert main(["experiment", "create", "pricing-faq", "--name", "FAQ on pricing", "--site", SITE, "--treatment", TREAT, "--control", CONTROL]) == 0
    for day, k in (("2026-11-02", "2"), ("2026-11-23", "6")):
        assert main(["experiment", "observe", "pricing-faq", "--page", TREAT, "--cited", k, "--of", "10", "--date", day]) == 0
        assert main(["experiment", "observe", "pricing-faq", "--page", CONTROL, "--cited", "3", "--of", "10", "--date", day]) == 0
    assert main(["experiment", "change", "pricing-faq", "--description", "Added an FAQ", "--date", "2026-11-15"]) == 0
    assert main(["experiment", "observe", "pricing-faq", "--page", TREAT]) == 2
    capsys.readouterr()
    assert main(["experiment", "analyze", "pricing-faq"]) == 0
    assert "Treatment's change minus control's" in capsys.readouterr().out
    assert main(["experiment", "show", "pricing-faq", "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert len(data["experiment"]["observations"]) == 4
    assert main(["experiment", "forget", "pricing-faq", "o1"]) == 0
    assert main(["experiment", "list"]) == 0
    assert "3 observations" in capsys.readouterr().out
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert main(["experiment", "remove", "pricing-faq"]) == 2
    assert main(["experiment", "remove", "pricing-faq", "-y"]) == 0
    assert main(["experiment", "show", "pricing-faq"]) == 2
    assert "no experiment" in capsys.readouterr().err


def test_app_and_mcp():
    from fastapi.testclient import TestClient

    from indexa.server.app import ServerSettings, create_app

    with TestClient(create_app(ServerSettings(static_dir=None), run_schedules=False), base_url="http://localhost:8484", headers={"X-Indexa": "1"}) as client:
        body = {"id": "pricing-faq", "name": "FAQ", "site": SITE, "treatment": [TREAT], "control": [CONTROL]}
        assert client.post("/api/experiments", json=body).status_code == 200
        again = client.post("/api/experiments", json=body)
        assert again.status_code == 400 and again.json()["detail"].startswith("There's already")
        state = client.post("/api/experiments/pricing-faq/observations", json={"page": TREAT, "k": 2, "n": 10, "date": "2026-11-02"}).json()
        assert state["analysis"]["status"] == "baseline"
        assert client.post("/api/experiments/pricing-faq/observations", json={"page": TREAT}).status_code == 400
        state = client.post("/api/experiments/pricing-faq/changes", json={"description": "FAQ added", "date": "2026-11-10"}).json()
        assert state["experiment"]["changes"][0]["id"] == "c1"
        state = client.delete("/api/experiments/pricing-faq/observations/o1").json()
        assert state["experiment"]["observations"] == []
        assert "attachment" in client.get("/api/experiments/pricing-faq/report.md").headers["content-disposition"]
        assert client.get("/api/experiments").json()["experiments"][0]["id"] == "pricing-faq"
        assert client.get("/api/experiments/..%2Fx").status_code == 404
        error, text = mcp_call("experiment_report", experiment_id="pricing-faq")
        assert not error and "# Experiment: FAQ" in text
        assert "pricing-faq" in mcp_call("list_experiments")[1]
        assert client.delete("/api/experiments/pricing-faq").status_code == 200
        assert client.get("/api/experiments/pricing-faq").status_code == 404
