"""Paste mode: answers copied by hand from the AI apps."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from indexa.cli import main
from indexa.server.app import ServerSettings, create_app
from indexa.visibility import analysis, compare, manual, report, runner, store
from indexa.visibility.brand import parse_profile
from indexa.visibility.packs import inline_pack


def profile():
    return parse_profile(
        {"brand_name": "Acme", "website": "acme.example", "competitors": [{"name": "Globex", "website": "globex.example"}]}
    )


def paste_run(apps=("chatgpt",), samples=1, prompts=("Best CRM?", "What is {brand}?")):
    return manual.new_run(profile(), inline_pack(list(prompts)), list(apps), samples=samples)


# -- links ----------------------------------------------------------------------------


def test_extract_links():
    text = (
        "Try [Acme](https://acme.example/pricing). Or https://globex.example/crm, which is fine.\n"
        "See https://en.wikipedia.org/wiki/Acme_(company) and (https://g2.example/crm).\n"
        "Not links: javascript:alert(1), ftp://files.example/x, http://localhost/x, acme.example mentioned in text."
    )
    urls = [link["url"] for link in manual.extract_links(text)]
    assert urls == [
        "https://acme.example/pricing",
        "https://globex.example/crm",
        "https://en.wikipedia.org/wiki/Acme_(company)",
        "https://g2.example/crm",
    ]
    assert manual.extract_links("[Acme](https://acme.example/)")[0]["title"] == "Acme"
    boxed = manual.extract_links("acme.example/blog\nwww.globex.example, https://acme.example/blog", bare_domains=True)
    # The same URL typed bare and in full counts once.
    assert [(link["url"], link["domain"]) for link in boxed] == [("https://acme.example/blog", "acme.example"), ("https://www.globex.example", "globex.example")]


# -- runs and answers -----------------------------------------------------------------


def test_new_paste_run():
    run = paste_run(apps=("chatgpt", "perplexity"), samples=2)
    assert run["mode"] == "manual" and run["status"] == "open" and run["planned"] == 8
    assert [e["id"] for e in run["engines"]] == ["app:chatgpt", "app:perplexity"]
    slots = manual.slots(run)
    # Every question once in each app, then every question again.
    assert [s["key"] for s in slots[:4]] == ["0.chatgpt.1", "0.perplexity.1", "1.chatgpt.1", "1.perplexity.1"]
    assert slots[3]["prompt"] == "What is Acme?" and slots[3]["branded"] and slots[-1]["sample"] == 2
    assert slots[0]["url"] == "https://chatgpt.com/" and slots[0]["answer"] is None
    for apps, samples, message in [((), 1, "at least one app"), (("chatgpt", "chatgpt"), 1, "twice"), (("myspace",), 1, "unknown app"), (("chatgpt",), 11, "between 1 and 10")]:
        with pytest.raises(runner.VisibilityError, match=message):
            paste_run(apps=apps, samples=samples)
    with pytest.raises(runner.VisibilityError, match="limit is 500"):
        paste_run(apps=tuple(manual.APPS), samples=10, prompts=[f"Question number {n}?" for n in range(10)])


def test_save_replace_and_remove_answers():
    run = paste_run()
    sample = manual.save_answer(run["id"], "0.chatgpt.1", "  Acme is best: https://acme.example/  ", "globex.example")
    assert sample["text"] == "Acme is best: https://acme.example/"
    assert [c["domain"] for c in sample["citations"]] == ["acme.example", "globex.example"]
    assert sample["engine"] == "app:chatgpt" and sample["cost_usd"] == 0.0 and sample["outcome"] == "answered"
    manual.save_answer(run["id"], "1.chatgpt.1", "Acme is a CRM.")
    manual.save_answer(run["id"], "0.chatgpt.1", "Globex, mostly.")  # replaces
    samples = store.load_samples(run["id"])
    assert [(s["slot"], s["text"]) for s in samples] == [("0.chatgpt.1", "Globex, mostly."), ("1.chatgpt.1", "Acme is a CRM.")]
    assert manual.save_answer(run["id"], "1.chatgpt.1", "   ") is None  # removes
    assert len(store.load_samples(run["id"])) == 1 and store.load_run(run["id"])["done"] == 1
    for key in ("9.chatgpt.1", "0.perplexity.1", "0.chatgpt.2", "nonsense"):
        with pytest.raises(manual.ManualError, match="isn't part of this run"):
            manual.save_answer(run["id"], key, "x")
    with pytest.raises(manual.ManualError, match="over 50,000"):
        manual.save_answer(run["id"], "0.chatgpt.1", "x" * 50_001)


def test_finish_and_reopen():
    run = paste_run()
    manual.save_answer(run["id"], "0.chatgpt.1", "Acme.")
    assert manual.finish(run["id"])["status"] == "stopped"  # one answer missing
    with pytest.raises(manual.ManualError, match="finished"):
        manual.save_answer(run["id"], "1.chatgpt.1", "Acme.")
    assert manual.reopen(run["id"])["status"] == "open"
    manual.save_answer(run["id"], "1.chatgpt.1", "Acme.")
    finished = manual.finish(run["id"])
    assert finished["status"] == "complete" and finished["stop_reason"] is None and finished["finished_at"]
    store.mark_interrupted()  # leaves paste runs alone
    reopened = manual.reopen(run["id"])
    store.mark_interrupted()
    assert store.load_run(reopened["id"])["status"] == "open"


def test_api_runs_refuse_pasted_answers():
    p = runner.make_plan(profile(), inline_pack(["Best CRM?"]), [runner.parse_engine("ollama:llama3.2")], samples=1)
    run = runner.new_run(p, None, None)
    store.save_run(run)
    with pytest.raises(manual.ManualError, match="APIs"):
        manual.save_answer(run["id"], "0.ollama.1", "x")


def test_reports_compare_and_trend_work_on_pasted_answers():
    first = paste_run(apps=("chatgpt", "perplexity"))
    manual.save_answer(first["id"], "0.chatgpt.1", "Globex.")
    manual.save_answer(first["id"], "0.perplexity.1", "Globex and Acme ([site](https://acme.example)).")
    manual.save_answer(first["id"], "1.chatgpt.1", "Acme is a CRM.")
    manual.finish(first["id"])
    built = analysis.build_report(store.load_run(first["id"]), store.load_samples(first["id"]), profile())
    assert built["run"]["mode"] == "manual" and built["run"]["apps"] == ["chatgpt", "perplexity"]
    assert built["disclaimer"].startswith("Answers were pasted by hand")
    assert built["overall"]["mentioned"]["k"] == 1 and built["overall"]["mentioned"]["n"] == 2
    assert [e["label"] for e in built["by_engine"]] == ["ChatGPT app", "Perplexity app"]
    markdown = report.to_markdown(built)
    assert "Answers: 3 of 4 pasted from the apps" in markdown and "None: the answers were pasted by hand" in markdown
    assert "Spent" not in report.summary_text(built)

    second = paste_run(apps=("chatgpt", "perplexity"))
    manual.save_answer(second["id"], "0.chatgpt.1", "Acme, clearly.")
    manual.save_answer(second["id"], "0.perplexity.1", "Acme.")
    result = compare.compare_saved(first["id"], second["id"])
    assert result["questions_compared"] == 2 and result["overall"]["mentioned"]["after"]["k"] == 2
    assert len(compare.trend("Acme")["runs"]) == 2


# -- the answers file -----------------------------------------------------------------


def fill(content: str, key: str, answer: str, links: str = "") -> str:
    start = content.index(f"## [{key}]")
    end = content.find("\n## [", start + 5)
    end = len(content) if end == -1 else end
    block = content[start:end].replace("Answer:\n\n", f"Answer:\n\n{answer}\n", 1)
    block = block.replace("Links (optional, one per line):\n\n", f"Links (optional, one per line):\n\n{links}\n", 1)
    return content[:start] + block + content[end:]


def test_answers_file_round_trip():
    run = paste_run(apps=("chatgpt", "gemini"))
    content = manual.to_file(run)
    assert content.startswith(f"<!-- indexa-paste run={run['id']} -->")
    assert "## [1.gemini.1] Gemini app · prompt-2 (en) · answer 1" in content and "> What is Acme?" in content
    answer = "Picks:\n\n1. Acme\n2. Globex\n\n> Tip: try the free plans.\n\nSee https://acme.example/."
    content = fill(content, "0.chatgpt.1", answer, "globex.example")
    content = fill(content, "1.gemini.1", "Acme is a CRM.")
    run_id, answers = manual.parse_file(content)
    assert run_id == run["id"] and answers["0.chatgpt.1"] == (answer, "globex.example") and answers["0.gemini.1"] == ("", "")

    finished, answered = manual.import_file(content)
    assert answered == 2 and finished["status"] == "stopped"
    samples = {s["slot"]: s for s in store.load_samples(run["id"])}
    assert samples["0.chatgpt.1"]["text"] == answer and len(samples["0.chatgpt.1"]["citations"]) == 2
    # Importing again changes nothing, and the file written for the run now holds its answers.
    assert manual.import_file(content)[1] == 2
    assert answer in manual.to_file(store.load_run(run["id"]))


def test_answers_file_problems():
    with pytest.raises(manual.ManualError, match="isn't an Indexa answers file"):
        manual.parse_file("# My notes\n")
    run = paste_run()
    changed = manual.to_file(run).replace("## [1.chatgpt.1]", "## [7.chatgpt.1]")
    with pytest.raises(manual.ManualError, match="7.chatgpt.1"):
        manual.import_file(changed)
    with pytest.raises(store.RunNotFound):
        manual.import_file("<!-- indexa-paste run=20990101-000000-000000 -->\n")


# -- command line ---------------------------------------------------------------------


def test_cli_paste_and_import(tmp_path, capsys):
    path = tmp_path / "answers.md"
    code = main(
        ["visibility", "paste", "--brand-name", "Acme", "--site", "acme.example", "--prompt", "Best CRM?", "--app", "chatgpt", "--app", "copilot", "-o", str(path)]
    )
    assert code == 0 and "Wrote 2 questions to ask (ChatGPT app, Microsoft Copilot)" in capsys.readouterr().out
    assert main(["visibility", "import", str(path)]) == 2  # nothing pasted yet
    assert "no answers in the file yet" in capsys.readouterr().err
    path.write_text(fill(path.read_text(encoding="utf-8"), "0.copilot.1", "Acme, see https://acme.example."), encoding="utf-8")
    assert main(["visibility", "import", str(path), "--keep-open"]) == 0
    out, err = capsys.readouterr()
    assert "Saved 1 of 2 answers" in err and "(open)" in err and "Microsoft Copilot: mentioned 100% (1/1)" in out
    assert main(["visibility", "runs"]) == 0 and "pasted 1/2" in capsys.readouterr().out
    assert main(["visibility", "import", str(path), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["run"]["status"] == "stopped"
    assert main(["visibility", "paste", "--brand-name", "Acme", "--prompt", "Best CRM?", "--app", "chatgpt", "--samples", "0", "-o", str(path)]) == 2
    assert main(["visibility", "import", str(tmp_path / "missing.md")]) == 2


# -- the app --------------------------------------------------------------------------


def client() -> TestClient:
    return TestClient(create_app(ServerSettings(static_dir=None)), base_url="http://localhost:8484", headers={"X-Indexa": "1"})


def test_app_paste_flow():
    body = {"brand": {"brand_name": "Acme", "website": "acme.example"}, "prompts": ["Best CRM?", "What is {brand}?"], "apps": ["perplexity"]}
    with client() as c:
        apps = c.get("/api/visibility/apps").json()
        assert apps["apps"][0] == {"id": "chatgpt", "label": "ChatGPT app", "url": "https://chatgpt.com/"} and apps["tips"]
        run_id = c.post("/api/visibility/paste", json=body).json()["id"]
        view = c.get(f"/api/visibility/runs/{run_id}/slots").json()
        assert view["status"] == "open" and view["planned"] == 2 and view["slots"][1]["prompt"] == "What is Acme?"

        saved = c.post(f"/api/visibility/runs/{run_id}/paste", json={"key": "0.perplexity.1", "text": "Acme! https://acme.example", "sources": "g2.example"}).json()
        assert saved["answered"] == 1 and saved["slot"]["links"] == 2 and saved["slot"]["sources"] == "g2.example"
        bad = c.post(f"/api/visibility/runs/{run_id}/paste", json={"key": "5.perplexity.1", "text": "x"})
        assert bad.status_code == 400 and "isn't part" in bad.json()["detail"]

        status = c.get(f"/api/visibility/runs/{run_id}").json()
        assert status["status"] == "open" and not status["running"] and status["report"]["run"]["mode"] == "manual"
        assert c.post(f"/api/visibility/runs/{run_id}/finish").json()["status"] == "stopped"
        assert c.post(f"/api/visibility/runs/{run_id}/paste", json={"key": "1.perplexity.1", "text": "x"}).status_code == 400
        assert c.post(f"/api/visibility/runs/{run_id}/reopen").json()["status"] == "open"
        file = c.get(f"/api/visibility/runs/{run_id}/answers-file.md")
        assert file.status_code == 200 and "attachment" in file.headers["content-disposition"] and "Acme! https://acme.example" in file.text

        assert c.post("/api/visibility/paste", json={**body, "apps": ["myspace"]}).status_code == 400
        assert c.post("/api/visibility/paste", json={**body, "prompts": None}).status_code == 400
        assert c.get("/api/visibility/runs/20990101-000000-000000/slots").status_code == 404
        # Requests that change something still need the app's header.
        assert c.post(f"/api/visibility/runs/{run_id}/finish", headers={"X-Indexa": ""}).status_code == 403
