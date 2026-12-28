"""AI visibility: packs, brand matching, engines, analysis, runs, CLI, API and MCP."""

from __future__ import annotations

import asyncio
import json
import os
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from indexa.cli import main
from indexa.mcp_server import create_server
from indexa.server.app import ServerSettings, create_app
from indexa.visibility import analysis, costs, report, runner, stats, store
from indexa.visibility.brand import BrandError, Entity, Matcher, domain_of, normalise, parse_profile, same_site
from indexa.visibility.costs import refresh_openrouter_rates as real_refresh_openrouter_rates
from indexa.visibility.engines import (
    AnthropicEngine,
    Answer,
    Engine,
    EngineError,
    GeminiEngine,
    Location,
    OllamaEngine,
    OpenAIEngine,
    OpenRouterEngine,
    backoff,
    link,
)
from indexa.visibility.packs import PackError, builtin_packs, find_pack, inline_pack, load_pack, parse_pack, render


def profile(**extra):
    return parse_profile(
        {
            "brand_name": "Acme",
            "website": "https://www.acme.example",
            "aliases": ["Acme CRM"],
            "competitors": [{"name": "Globex", "website": "globex.example"}, "Initech"],
            **extra,
        }
    )


def pack_data(**overrides):
    data = {
        "schema_version": 1,
        "id": "test-pack",
        "name": "Test pack",
        "languages": ["en", "hi-Latn"],
        "variables": {"city": "City"},
        "prompts": [
            {"intent": "best", "language": "en", "text": "Best CRM in {city}?"},
            {"intent": "best", "language": "hi-Latn", "text": "{city} mein sabse accha CRM?"},
        ],
    }
    data.update(overrides)
    return data


# -- prompt packs -------------------------------------------------------------------


def test_builtin_packs_are_valid_and_paired():
    packs = {p.id: p for p in builtin_packs()}
    assert {"global-saas", "global-local-services", "india-local-services", "india-d2c"} <= set(packs)
    india = packs["india-local-services"]
    assert india.languages == ("en", "hi", "hi-Latn")
    for intent in india.intents:
        assert {p.language for p in india.prompts if p.intent == intent} == {"en", "hi", "hi-Latn"}
    assert india.review_status == "draft"
    assert all(p.license == "CC-BY-4.0" for p in packs.values())


def test_pack_problems_are_all_reported():
    data = pack_data(
        id="Bad ID",
        prompts=[
            {"intent": "best", "language": "en", "text": "Best CRM in {town}?"},
            {"intent": "best", "language": "en", "text": "Duplicate"},
            {"intent": "other", "language": "fr", "text": "Bonjour?"},
        ],
    )
    with pytest.raises(PackError) as caught:
        parse_pack(data)
    problems = " | ".join(caught.value.problems)
    assert "id must be" in problems
    assert "{town}" in problems
    assert "duplicate en prompt" in problems
    assert "language fr isn't in the pack's languages" in problems
    assert "intent best has no hi-Latn prompt" in problems


def test_brand_is_builtin_and_cannot_be_redefined():
    with pytest.raises(PackError, match="built in"):
        parse_pack(pack_data(variables={"brand": "x"}))
    pack = inline_pack(["What is {brand}?"])
    assert render(pack, {"brand": "Acme"})[0].text == "What is Acme?"


def test_render_uses_per_language_values_and_requires_every_variable():
    pack = parse_pack(pack_data())
    rendered = render(pack, {"city": "Pune", "city@hi-Latn": "Poona"})
    assert [r.text for r in rendered] == ["Best CRM in Pune?", "Poona mein sabse accha CRM?"]
    assert rendered[0].template == "Best CRM in {city}?"
    with pytest.raises(PackError, match=r"needs a value for \{city\}"):
        render(pack, {"city": "  "})


def test_load_pack_reports_yaml_errors(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("prompts: [unclosed", encoding="utf-8")
    with pytest.raises(PackError, match="isn't valid YAML"):
        load_pack(bad)
    good = tmp_path / "good.yaml"
    good.write_text(json.dumps(pack_data()), encoding="utf-8")  # JSON is valid YAML
    assert find_pack(str(good)).id == "test-pack"
    with pytest.raises(PackError, match="no built-in pack"):
        find_pack("nope")


# -- brand matching -----------------------------------------------------------------


def test_matching_is_whole_word_and_case_insensitive():
    acme = Matcher(("Acme", "Acme CRM"))
    assert acme.first(normalise("I'd pick ACME's pricing")) == 9
    assert acme.first(normalise("Acmeville is a town")) is None
    assert acme.first(normalise("try acme\ncrm today")) == 4
    assert acme.count(normalise("Acme, then Acme again")) == 2
    hindi = Matcher(("स्माइलकेयर",))
    assert hindi.first(normalise("पुणे में स्माइलकेयर अच्छा है")) is not None


def test_domains_and_sites():
    assert domain_of("https://www.Acme.example/pricing") == "acme.example"
    assert domain_of("acme.example") == "acme.example"
    assert same_site("blog.acme.example", "acme.example")
    assert not same_site("notacme.example", "acme.example")
    assert Entity("Acme", website="https://acme.example").names == ("Acme", "acme.example")


def test_profile_needs_a_name():
    with pytest.raises(BrandError, match="brand_name"):
        parse_profile({"website": "acme.example"})
    with pytest.raises(BrandError, match="competitor"):
        parse_profile({"brand_name": "Acme", "competitors": [{}]})


# -- statistics ---------------------------------------------------------------------


def test_wilson_interval():
    low, high = stats.wilson(5, 10)
    assert round(low, 4) == 0.2366 and round(high, 4) == 0.7634
    assert stats.wilson(0, 10)[0] == 0.0 and round(stats.wilson(0, 10)[1], 4) == 0.2775
    assert stats.wilson(0, 0) is None
    assert stats.describe(stats.rate(2, 5)) == "40% (2/5, 95% CI 12%–77%)"
    assert stats.describe(stats.rate(0, 0)) == "no answers"


# -- costs --------------------------------------------------------------------------


def test_rates_are_conservative_for_unknown_models():
    known = costs.rates("anthropic", "claude-opus-5-5")
    assert (known.input, known.output, known.search, known.known) == (4.0, 20.0, 0.01, True)
    unknown = costs.rates("openai", "gpt-unknown")
    assert not unknown.known and unknown.input == max(m["input"] for m in costs.provider_info("openai")["models"].values())
    haiku = costs.rates("anthropic", "claude-haiku-5-5")
    assert haiku.cost(100_000, 0, 0) == pytest.approx(0.01)  # up to 100k-token prompts: $0.10/M
    assert haiku.cost(200_000, 0, 0) == pytest.approx(0.1)  # longer prompts: $0.50/M
    assert costs.rates("ollama", "llama3").cost(10**6, 10**6, 5) == 0


def test_answer_cost_prefers_the_providers_figure():
    assert costs.answer_cost("openrouter", "perplexity/sonar", {"reported_cost_usd": 0.0123, "input_tokens": 10**6}) == (0.0123, True)
    cost, reported = costs.answer_cost("anthropic", "claude-opus-5-5", {"input_tokens": 1000, "output_tokens": 500, "searches": 2})
    assert not reported and cost == pytest.approx(1000 * 4 / 1e6 + 500 * 20 / 1e6 + 0.02)


def test_estimate_learns_from_past_answers():
    first = costs.estimate([("anthropic", "claude-opus-5-5")], 10)
    assert first["engines"][0]["basis"].startswith("rough assumption")
    history = {("anthropic", "claude-opus-5-5"): [{"input_tokens": 1000, "output_tokens": 100, "searches": 1}] * 5}
    learned = costs.estimate([("anthropic", "claude-opus-5-5")], 10, history)
    row = learned["engines"][0]
    assert row["basis"] == "average of your last 5 answers from this model"
    assert row["per_answer_usd"] == pytest.approx(1000 * 4 / 1e6 + 100 * 20 / 1e6 + 0.01)
    assert learned["total_usd"] == pytest.approx(row["per_answer_usd"] * 10)


def test_openrouter_live_prices():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers  # the public list needs no key
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "perplexity/sonar", "pricing": {"prompt": "0.000002", "completion": "0.000003", "web_search": "0.006"}},
                    {"id": "openrouter/auto", "pricing": {"prompt": "-1", "completion": "-1"}},
                ]
            },
        )

    assert asyncio.run(real_refresh_openrouter_rates(transport=httpx.MockTransport(handler)))
    r = costs.rates("openrouter", "perplexity/sonar")
    assert (r.input, r.output, r.search) == pytest.approx((2.0, 3.0, 0.006))
    assert "openrouter/auto" not in costs._live_cache["rates"]


# -- engines ------------------------------------------------------------------------


class Recorder:
    """Answers requests with canned replies and keeps what was sent. ``http`` is the
    HTTP library in use: httpx, or httpx2 for the Anthropic SDK."""

    def __init__(self, *responses, http=httpx):
        self.responses = list(responses)
        self.requests = []
        self.http = http

    def __call__(self, request):
        self.requests.append(request)
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, tuple):  # (status, json body)
            return self.http.Response(item[0], json=item[1])
        return item if isinstance(item, httpx.Response) else self.http.Response(200, json=item)

    def body(self, index: int = -1) -> dict:
        return json.loads(self.requests[index].content)

    def transport(self):
        return self.http.MockTransport(self)


def claude(*responses):
    import httpx2

    return Recorder(*responses, http=httpx2)


def ask(engine: Engine, prompt: str = "Best CRM?", location: Location | None = None) -> Answer:
    return asyncio.run(engine.ask(prompt, location))


ANTHROPIC_REPLY = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "model": "claude-opus-5-5",
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "content": [
        {"type": "text", "text": "Let me look. "},
        {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": "best crm agencies"}},
        {
            "type": "web_search_tool_result",
            "tool_use_id": "srvtoolu_1",
            "content": [
                {"type": "web_search_result", "url": "https://acme.example/crm", "title": "Acme CRM", "encrypted_content": "x", "page_age": None},
                {"type": "web_search_result", "url": "https://review.example/top", "title": "Top CRMs", "encrypted_content": "y", "page_age": None},
            ],
        },
        {
            "type": "text",
            "text": "Acme is popular with agencies.",
            "citations": [
                {"type": "web_search_result_location", "url": "https://review.example/top", "title": "Top CRMs", "encrypted_index": "z", "cited_text": "Acme..."}
            ],
        },
    ],
    "usage": {"input_tokens": 1200, "output_tokens": 300, "server_tool_use": {"web_search_requests": 1}},
}


def test_anthropic_answer_citations_sources_and_usage():
    recorder = claude(ANTHROPIC_REPLY)
    engine = AnthropicEngine("claude-opus-5-5", "sk-ant-test", transport=recorder.transport())
    answer = ask(engine, location=Location(country="in", city="Pune"))
    assert answer.outcome == "answered"
    assert answer.text == "Let me look. Acme is popular with agencies."
    assert [c["domain"] for c in answer.citations] == ["review.example"]
    assert [s["domain"] for s in answer.sources] == ["acme.example", "review.example"]
    assert answer.queries == ["best crm agencies"]
    assert answer.usage == {"input_tokens": 1200, "output_tokens": 300, "searches": 1}
    sent = recorder.body()
    tool = sent["tools"][0]
    assert tool["type"] == "web_search_20260318" and tool["allowed_callers"] == ["direct"]
    assert tool["user_location"] == {"type": "approximate", "country": "IN", "city": "Pune"}
    assert "fallbacks" not in sent  # a fallback model would change what is measured
    assert "sk-ant-test" in recorder.requests[0].headers["authorization"]


def test_anthropic_resumes_a_paused_turn():
    paused = {**ANTHROPIC_REPLY, "stop_reason": "pause_turn", "content": ANTHROPIC_REPLY["content"][:3]}
    rest = {**ANTHROPIC_REPLY, "content": ANTHROPIC_REPLY["content"][3:], "usage": {"input_tokens": 100, "output_tokens": 50}}
    recorder = claude(paused, rest)
    answer = ask(AnthropicEngine("claude-opus-5-5", "k-test-123", transport=recorder.transport()))
    assert len(recorder.requests) == 2
    second = recorder.body(1)
    assert [m["role"] for m in second["messages"]] == ["user", "assistant"]
    assert second["messages"][1]["content"][1]["type"] == "server_tool_use"
    assert answer.outcome == "answered" and answer.usage["input_tokens"] == 1300 and len(answer.citations) == 1


def test_anthropic_refusal_and_errors():
    refused = {**ANTHROPIC_REPLY, "stop_reason": "refusal", "content": []}
    assert ask(AnthropicEngine("claude-opus-5-5", "k", transport=claude(refused).transport())).outcome == "refused"
    denied = claude((401, {"type": "error", "error": {"type": "authentication_error", "message": "bad"}}))
    with pytest.raises(EngineError) as caught:
        ask(AnthropicEngine("claude-opus-5-5", "k", transport=denied.transport()))
    assert caught.value.fatal
    busy = claude((529, {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}))
    with pytest.raises(EngineError) as caught:
        ask(AnthropicEngine("claude-opus-5-5", "k", transport=busy.transport()))
    assert caught.value.retryable and not caught.value.fatal


def test_anthropic_older_models_use_the_basic_tool():
    tool = AnthropicEngine("claude-haiku-4-5", "k").tool(None)
    assert tool["type"] == "web_search_20250305" and "allowed_callers" not in tool


OPENAI_REPLY = {
    "model": "gpt-6.3-astra",
    "status": "completed",
    "output": [
        {
            "type": "web_search_call",
            "status": "completed",
            "action": {"type": "search", "queries": ["best crm"], "sources": [{"type": "url", "url": "https://acme.example/"}]},
        },
        {
            "type": "message",
            "content": [
                {
                    "type": "output_text",
                    "text": "Try Globex or Acme.",
                    "annotations": [{"type": "url_citation", "url": "https://globex.example/", "title": "Globex", "start_index": 0, "end_index": 5}],
                }
            ],
        },
    ],
    "tool_usage": {"web_search": {"num_requests": 1}},
    "usage": {"input_tokens": 900, "output_tokens": 120, "total_tokens": 1020},
}


def test_openai_answer():
    recorder = Recorder(OPENAI_REPLY)
    answer = ask(OpenAIEngine("gpt-6.3-astra", "sk-test", transport=recorder.transport()))
    assert answer.text == "Try Globex or Acme." and answer.outcome == "answered"
    assert [c["domain"] for c in answer.citations] == ["globex.example"]
    assert [s["domain"] for s in answer.sources] == ["acme.example"]
    assert answer.usage == {"input_tokens": 900, "output_tokens": 120, "searches": 1}
    sent = recorder.body()
    assert sent["tools"] == [{"type": "web_search", "user_location": {"type": "approximate"}}]
    assert sent["include"] == ["web_search_call.action.sources"] and sent["store"] is False
    assert recorder.requests[0].headers["authorization"] == "Bearer sk-test"


@pytest.mark.parametrize(
    ("response", "fatal", "retryable"),
    [
        (httpx.Response(401, json={"error": {"message": "Incorrect API key"}}), True, False),
        (httpx.Response(429, json={"error": {"code": "insufficient_quota", "message": "quota"}}), True, False),
        (httpx.Response(429, json={"error": {"message": "slow down"}}, headers={"retry-after": "7"}), False, True),
        (httpx.Response(503, text="down"), False, True),
        (httpx.Response(400, json={"error": {"message": "model not found"}}), True, False),
    ],
)
def test_openai_errors(response, fatal, retryable):
    with pytest.raises(EngineError) as caught:
        ask(OpenAIEngine("gpt-6.3-astra", "sk-test", transport=Recorder(response).transport()))
    assert (caught.value.fatal, caught.value.retryable) == (fatal, retryable)
    assert "sk-test" not in caught.value.message
    if response.headers.get("retry-after"):
        assert caught.value.retry_after == 7


def test_openai_refusal_and_truncation():
    refusal = {**OPENAI_REPLY, "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "I can't help."}]}]}
    assert ask(OpenAIEngine("m", "k", transport=Recorder(refusal).transport())).outcome == "refused"
    cut = {**OPENAI_REPLY, "status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}
    assert ask(OpenAIEngine("m", "k", transport=Recorder(cut).transport())).outcome == "truncated"


def test_gemini_answer():
    reply = {
        "model": "gemini-helium",
        "status": "completed",
        "steps": [
            {"type": "thought", "signature": "..."},
            {"type": "google_search_call", "arguments": {"queries": ["best crm india", "crm reviews"]}},
            {"type": "google_search_result", "call_id": "1", "result": [{"search_suggestions": "<div/>"}]},
            {
                "type": "model_output",
                "content": [
                    {
                        "type": "text",
                        "text": "Acme CRM is a common pick.",
                        "annotations": [
                            {
                                "type": "url_citation",
                                "url": "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc",
                                "title": "acme.example",
                                "start_index": 0,
                                "end_index": 8,
                            }
                        ],
                    }
                ],
            },
        ],
        "usage": {"total_input_tokens": 50, "total_output_tokens": 70, "total_tokens": 120},
    }
    recorder = Recorder(reply)
    answer = ask(GeminiEngine("gemini-helium", "g-key", transport=recorder.transport()))
    assert answer.text == "Acme CRM is a common pick."
    assert answer.citations[0]["domain"] == "acme.example"  # the redirect host is replaced by the titled site
    assert answer.queries == ["best crm india", "crm reviews"]
    assert answer.usage == {"input_tokens": 50, "output_tokens": 70, "searches": 2}
    request = recorder.requests[0]
    assert request.headers["x-goog-api-key"] == "g-key" and request.headers["api-revision"] == "2026-05-20"
    assert recorder.body()["tools"] == [{"type": "google_search"}]


def test_openrouter_answer_and_reported_cost():
    reply = {
        "model": "perplexity/sonar",
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": "Acme and Globex.",
                    "annotations": [
                        {"type": "url_citation", "url_citation": {"url": "https://acme.example/a", "title": "A", "content": "..."}},
                        {"type": "url_citation", "url": "https://globex.example/", "title": "G"},
                    ],
                },
            }
        ],
        "citations": ["https://news.example/x"],
        "usage": {"prompt_tokens": 400, "completion_tokens": 80, "cost": 0.0061},
    }
    recorder = Recorder(reply)
    answer = ask(OpenRouterEngine("perplexity/sonar", "or-key", transport=recorder.transport()))
    assert [c["domain"] for c in answer.citations] == ["acme.example", "globex.example"]
    assert "news.example" in [s["domain"] for s in answer.sources]
    assert answer.usage["reported_cost_usd"] == 0.0061
    assert recorder.body()["plugins"] == [{"id": "web", "engine": "native"}]
    assert OpenRouterEngine("meta-llama/llama-3.3-70b-instruct", "k").body("q")["plugins"] == [{"id": "web"}]
    no_credit = Recorder(httpx.Response(402, json={"error": {"message": "Insufficient credits"}}))
    with pytest.raises(EngineError) as caught:
        ask(OpenRouterEngine("perplexity/sonar", "or-key", transport=no_credit.transport()))
    assert caught.value.fatal


def test_ollama_answer_has_no_search():
    recorder = Recorder({"model": "llama3.2", "message": {"role": "assistant", "content": "Acme, maybe."}, "prompt_eval_count": 10, "eval_count": 5})
    answer = ask(OllamaEngine("llama3.2", None, transport=recorder.transport()))
    assert answer.text == "Acme, maybe." and answer.citations == [] and answer.usage["searches"] == 0
    assert recorder.body()["stream"] is False
    missing = Recorder(httpx.Response(404, json={"error": "model not found"}))
    with pytest.raises(EngineError, match="ollama pull") as caught:
        ask(OllamaEngine("nope", None, transport=missing.transport()))
    assert caught.value.fatal


def test_missing_keys_are_fatal():
    for engine in (OpenAIEngine("m", None), GeminiEngine("m", None), OpenRouterEngine("m", None)):
        with pytest.raises(EngineError) as caught:
            ask(engine)
        assert caught.value.fatal


def test_link_and_backoff():
    assert link("") is None
    assert link("https://www.acme.example/x", "  T ")["domain"] == "acme.example"
    assert backoff(1, retry_after=3) == 3
    assert 2 <= backoff(1) <= 3 and 8 <= backoff(3) <= 9 and backoff(10) <= 31


# -- analysis -----------------------------------------------------------------------


def sample(text: str, *, engine="openrouter:perplexity/sonar", intent="best", language="en", branded=False, citations=(), sources=(), outcome="answered", **extra):
    return {
        "engine": engine,
        "intent": intent,
        "language": language,
        "prompt": f"prompt {intent}",
        "branded": branded,
        "outcome": outcome,
        "text": text,
        "citations": [link(u) for u in citations],
        "sources": [link(u) for u in sources],
        "cost_usd": 0.01,
        **extra,
    }


def test_analyse_one_answer():
    found = analysis.analyse(
        sample("Globex is good. Acme CRM is cheaper; Acme wins.", citations=["https://blog.acme.example/x"], sources=["https://globex.example"]),
        profile(),
    )
    assert found["mentioned"] and found["mentions"] == 2  # "Acme CRM" counts once, then "Acme"
    assert found["position"] == 2  # Globex was named first
    assert found["cited"] and not found["in_sources"]
    assert found["competitors"] == {"Globex": {"mentioned": True, "cited": False}, "Initech": {"mentioned": False, "cited": False}}
    assert analysis.analyse(sample("Nothing relevant."), profile())["position"] is None


def test_report_separates_branded_prompts_and_counts_with_intervals():
    run = {
        "id": "20261220-100000-abcdef",
        "created_at": "now",
        "status": "complete",
        "samples_per_prompt": 2,
        "engines": [{"id": "openrouter:perplexity/sonar", "label": "Perplexity Sonar (via OpenRouter)", "web_search": True}],
        "pack": {"name": "Test", "version": "1"},
        "estimate": {"total_usd": 0.05},
    }
    samples = [
        sample("Acme is great.", citations=["https://acme.example/"]),
        sample("Globex is great.", citations=["https://globex.example/", "https://review.example/"]),
        sample("Acme bhi accha hai.", language="hi-Latn"),
        sample("Acme is a CRM.", intent="what-is", branded=True),
        sample("", outcome="error", error="HTTP 503"),
    ]
    built = analysis.build_report(run, samples, profile(official_descriptions=["Acme is a CRM for agencies."]))
    assert built["totals"]["answered"] == 4 and built["totals"]["unbranded_answers"] == 3
    mentioned = built["overall"]["mentioned"]
    assert (mentioned["k"], mentioned["n"]) == (2, 3) and mentioned["low"] < 2 / 3 < mentioned["high"]
    assert built["branded"]["mentioned"]["k"] == 1
    assert built["overall"]["competitors"]["Globex"]["mentioned"]["k"] == 1
    assert [lang["language"] for lang in built["by_language"]] == ["en", "hi-Latn"]
    domains = {d["domain"]: d for d in built["top_cited_domains"]}
    assert domains["acme.example"]["tracked"] == "Acme" and domains["globex.example"]["tracked"] == "Globex"
    assert any(item["text"] == "Acme is great." for item in built["representation"])
    assert built["errors"][0]["error"] == "HTTP 503"
    assert built["cost"]["spent_usd"] == pytest.approx(0.05)

    markdown = report.to_markdown(built)
    for heading in ("# AI visibility: Acme", "## By engine", "## By language", "## Competitors", "## Most cited sites", "## How answers describe the brand", "## Errors", "## Cost"):
        assert heading in markdown
    assert "provider APIs" in markdown  # the API-versus-app disclaimer is always shown
    assert "(names the brand)" in markdown


# -- runs ---------------------------------------------------------------------------


class FakeEngine(Engine):
    provider = "openrouter"

    def __init__(self, script):
        super().__init__("fake", "k")
        self.script = script
        self.calls: list[str] = []

    async def ask(self, prompt, location=None):
        self.calls.append(prompt)
        result = self.script(prompt, len(self.calls))
        if isinstance(result, Exception):
            raise result
        return result


def answer(text="Acme is a fine choice.", cost=0.01):
    return Answer(text, "answered", [link("https://acme.example/")], [], [], {"input_tokens": 10, "output_tokens": 5, "searches": 1, "reported_cost_usd": cost}, "fake")


SONAR = runner.parse_engine("openrouter:perplexity/sonar")


def plan(samples=2, prompts=("Best CRM?", "What is {brand}?"), engines=(SONAR,)):
    return runner.make_plan(profile(), inline_pack(list(prompts)), list(engines), samples=samples)


def execute(p, engines, budget=None, **kw):
    run = runner.new_run(p, None, budget)

    async def no_sleep(_):
        return None

    return asyncio.run(runner.execute(p, run, engines, sleep=no_sleep, **kw))


def test_run_stores_every_answer_interleaved():
    p = plan()
    fake = FakeEngine(lambda prompt, n: answer())
    run = execute(p, {SONAR.id: fake}, concurrency=1)
    assert run["status"] == "complete" and run["done"] == run["planned"] == 4
    assert fake.calls == ["Best CRM?", "What is Acme?", "Best CRM?", "What is Acme?"]
    samples = store.load_samples(run["id"])
    assert [(s["sample"], s["branded"]) for s in samples] == [(1, False), (1, True), (2, False), (2, True)]
    assert run["spent_usd"] == pytest.approx(0.04)
    history = store.usage_history()[("openrouter", "perplexity/sonar")]
    assert len(history) == 4 and history[0]["operation"] == "visibility.answer" and history[0]["cost_reported"]
    assert store.load_run(run["id"])["status"] == "complete"


def test_retries_then_records_the_error():
    attempts = {"n": 0}

    def script(prompt, n):
        attempts["n"] += 1
        if prompt == "Best CRM?" and n <= 2:
            return EngineError("busy", retryable=True)
        if prompt == "What is Acme?":
            return EngineError("still busy", retryable=True)
        return answer()

    run = execute(plan(samples=1), {SONAR.id: FakeEngine(script)}, concurrency=1)
    samples = store.load_samples(run["id"])
    assert samples[0]["outcome"] == "answered" and samples[0]["attempts"] == 3
    assert samples[1]["outcome"] == "error" and samples[1]["attempts"] == runner.MAX_ATTEMPTS and samples[1]["error"] == "still busy"
    assert run["status"] == "complete" and run["errors"] == 1


def test_fatal_error_stops_only_that_engine():
    other = runner.parse_engine("anthropic:claude-opus-5-5")
    p = plan(samples=2, engines=(SONAR, other))
    bad = FakeEngine(lambda prompt, n: EngineError("no credit", fatal=True))
    good = FakeEngine(lambda prompt, n: answer())
    run = execute(p, {SONAR.id: bad, other.id: good}, concurrency=1)
    assert len(bad.calls) == 1 and len(good.calls) == 4
    assert run["engine_errors"] == {SONAR.id: "no credit"} and run["skipped"] == 3
    assert run["status"] == "complete"


def test_every_engine_failing_fails_the_run():
    run = execute(plan(samples=1), {SONAR.id: FakeEngine(lambda p, n: EngineError("bad key", fatal=True))})
    assert run["status"] == "failed"


def test_budget_stops_new_questions():
    fake = FakeEngine(lambda prompt, n: answer(cost=0.5))
    run = execute(plan(samples=5), {SONAR.id: fake}, budget=1.0, concurrency=1)
    assert run["status"] == "stopped" and run["stop_reason"] == "budget"
    assert len(fake.calls) == 2 and run["spent_usd"] == pytest.approx(1.0)


def test_cancel_stops_the_run():
    cancel = asyncio.Event()

    def script(prompt, n):
        cancel.set()
        return answer()

    fake = FakeEngine(script)
    run = execute(plan(samples=5), {SONAR.id: fake}, cancel=cancel, concurrency=1)
    assert run["status"] == "stopped" and run["stop_reason"] == "cancelled" and len(fake.calls) == 1


def test_unexpected_exceptions_become_errors():
    run = execute(plan(samples=1, prompts=("Best CRM?",)), {SONAR.id: FakeEngine(lambda p, n: KeyError("x"))})
    assert store.load_samples(run["id"])[0]["error"] == "unexpected reply (KeyError)"


def test_plan_validation():
    with pytest.raises(runner.VisibilityError, match="no AI engines"):
        runner.make_plan(profile(), inline_pack(["Best CRM?"]), [])
    with pytest.raises(runner.VisibilityError, match="samples"):
        runner.make_plan(profile(), inline_pack(["Best CRM?"]), [SONAR], samples=11)
    with pytest.raises(runner.VisibilityError, match="twice"):
        runner.make_plan(profile(), inline_pack(["Best CRM?"]), [SONAR, SONAR])
    with pytest.raises(runner.VisibilityError, match="no fr prompts"):
        runner.make_plan(profile(), inline_pack(["Best CRM?"]), [SONAR], languages=["fr"])
    with pytest.raises(runner.VisibilityError, match="unknown engine"):
        runner.parse_engine("chatgpt-app")
    with pytest.raises(runner.VisibilityError, match="name a model"):
        runner.parse_engine("ollama")
    assert runner.parse_engine("anthropic").model == "claude-opus-5-5"
    assert runner.parse_engine("openrouter:perplexity/sonar").label == "Perplexity Sonar (via OpenRouter)"


def test_connected_engines_and_checks(monkeypatch):
    assert runner.connected_engines() == []
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key")
    assert [e.id for e in runner.connected_engines()] == ["openrouter:perplexity/sonar"]
    p = plan(engines=(SONAR, runner.parse_engine("gemini")))
    assert runner.check_engines(p) == ["Gemini · gemini-helium: gemini isn't connected (run `indexa connect gemini`)"]


def test_run_ids_cannot_name_other_paths():
    for bad in ("../../etc", "20261220-100000-ABCDEF", "x"):
        with pytest.raises(store.RunNotFound):
            store.load_run(bad)


def test_store_lists_runs_and_marks_interrupted_ones():
    p = plan(samples=1)
    run = runner.new_run(p, None, None)
    store.save_run(run)
    store.append_sample(run["id"], {"engine": SONAR.id})
    (store.run_dir(run["id"]) / "samples.jsonl").open("a", encoding="utf-8").write('{"cut short')
    assert len(store.load_samples(run["id"])) == 1
    # Its record changed just now, so another process may still be running it: left alone, shown as live.
    store.mark_interrupted()
    assert store.load_run(run["id"])["status"] == "running" and store.running_elsewhere(run["id"])
    # Twenty minutes without a change: whoever ran it is gone.
    old = time.time() - 20 * 60
    os.utime(store.run_dir(run["id"]) / "run.json", (old, old))
    assert not store.running_elsewhere(run["id"])
    store.mark_interrupted()
    listed = store.list_runs()
    assert listed[0]["id"] == run["id"] and listed[0]["status"] == "stopped"
    assert store.load_run(run["id"])["stop_reason"] == "interrupted"


# -- command line -------------------------------------------------------------------


def test_cli_packs_and_estimate(capsys):
    assert main(["visibility", "packs"]) == 0
    assert "india-local-services" in capsys.readouterr().out
    assert main(["visibility", "packs", "india-local-services"]) == 0
    assert "[Hindi]" in capsys.readouterr().out
    code = main(["visibility", "run", "--site", "acme.example", "--pack", "global-saas", "--var", "category=CRM", "--var", "audience=agencies", "--engine", "anthropic", "--estimate"])
    err = capsys.readouterr().err
    assert code == 0
    assert 'Using "acme" as the brand name' in err and "8 prompts × 3 samples = 24 answers" in err
    assert "Before running: Claude · claude-opus-5-5: anthropic isn't connected" in err


def test_cli_refuses_to_spend_without_confirmation(capsys, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key")
    code = main(["visibility", "run", "--brand-name", "Acme", "--prompt", "Best CRM?"])
    assert code == 2 and "--yes" in capsys.readouterr().err
    code = main(["visibility", "run", "--brand-name", "Acme", "--prompt", "Which CRM?", "--engine", "gemini", "--yes"])
    assert code == 2 and "gemini isn't connected" in capsys.readouterr().err
    assert main(["visibility", "run", "--brand-name", "Acme"]) == 2
    assert main(["visibility", "run", "--prompt", "Which CRM?"]) == 2  # no brand


def test_cli_run_report_and_runs(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key")
    monkeypatch.setattr(runner, "build_engine", lambda spec, transport=None: FakeEngine(lambda p, n: answer()))
    code = main(
        ["visibility", "run", "--brand-name", "Acme", "--site", "acme.example", "--prompt", "Best CRM?", "--samples", "2", "--yes", "--competitor", "Globex=globex.example"]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "[1/2] Perplexity Sonar (via OpenRouter) · prompt-1 (en) #1: mentioned, site cited" in captured.err
    assert "Mentioned:   100% (2/2" in captured.out
    run_id = store.list_runs()[0]["id"]
    assert main(["visibility", "runs"]) == 0 and run_id in capsys.readouterr().out
    out = tmp_path / "r.md"
    assert main(["visibility", "report", run_id, "-o", str(out)]) == 0
    assert "# AI visibility: Acme" in out.read_text(encoding="utf-8")
    assert main(["visibility", "report", run_id, "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["totals"]["answered"] == 2
    assert main(["visibility", "report", "20990101-000000-000000"]) == 2


# -- the app ------------------------------------------------------------------------


def openrouter_transport(cost=0.002):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != "openrouter.ai":  # e.g. looking for Ollama
            raise httpx.ConnectError("nothing there", request=request)
        return httpx.Response(
            200,
            json={
                "model": "perplexity/sonar",
                "choices": [{"finish_reason": "stop", "message": {"content": "Acme is good.", "annotations": []}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": cost},
            },
        )

    return httpx.MockTransport(handler)


BODY = {
    "brand": {"brand_name": "Acme", "website": "acme.example", "competitors": [{"name": "Globex"}]},
    "pack": "global-local-services",
    "variables": {"category": "dentist", "city": "Pune"},
    "engines": ["openrouter:perplexity/sonar"],
    "samples": 1,
}


def app_client(**kw) -> TestClient:
    app = create_app(ServerSettings(static_dir=None), visibility_transport=openrouter_transport(), **kw)
    return TestClient(app, base_url="http://localhost:8484", headers={"X-Indexa": "1"})


def test_app_lists_packs_and_engines():
    with app_client() as client:
        packs = client.get("/api/visibility/packs").json()
        assert any(p["id"] == "india-d2c" and p["prompts"] for p in packs)
        engines = {e["provider"]: e for e in client.get("/api/visibility/engines").json()}
        assert engines["anthropic"]["connected"] is False and engines["ollama"]["installed"] == []
        assert engines["openrouter"]["default_model"] == "perplexity/sonar"


def test_app_estimate_and_validation():
    with app_client() as client:
        estimate = client.post("/api/visibility/estimate", json=BODY).json()
        assert estimate["answers"] == 6 and estimate["problems"]  # OpenRouter isn't connected
        assert estimate["prompts_preview"][0]["text"] == "Who is the best dentist in Pune?"
        assert client.post("/api/visibility/estimate", json={**BODY, "pack": "../secret.yaml"}).status_code == 400
        assert client.post("/api/visibility/estimate", json={**BODY, "variables": {}}).status_code == 400
        assert client.post("/api/visibility/estimate", json={**BODY, "engines": []}).status_code == 422
        no_header = TestClient(client.app, base_url="http://localhost:8484")
        assert no_header.post("/api/visibility/runs", json={**BODY, "accept_estimate_usd": 1}).status_code == 403


def test_app_run_needs_the_accepted_estimate_and_finishes(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-key")
    with app_client() as client:
        refused = client.post("/api/visibility/runs", json={**BODY, "accept_estimate_usd": 0})
        assert refused.status_code == 409 and "more than the one you accepted" in refused.json()["detail"]
        estimate = client.post("/api/visibility/estimate", json=BODY).json()
        started = client.post("/api/visibility/runs", json={**BODY, "accept_estimate_usd": estimate["total_usd"], "budget_usd": 5})
        assert started.status_code == 200
        run_id = started.json()["id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            state = client.get(f"/api/visibility/runs/{run_id}").json()
            if not state["running"] and state["status"] != "running":
                break
            time.sleep(0.05)
        assert state["status"] == "complete" and state["progress"]["done"] == 6
        assert state["report"]["overall"]["mentioned"]["k"] == 5  # the branded prompt is reported separately
        assert state["report"]["cost"]["spent_usd"] == pytest.approx(0.012)
        answers = client.get(f"/api/visibility/runs/{run_id}/answers").json()
        assert len(answers) == 6 and answers[0]["text"] == "Acme is good."
        md = client.get(f"/api/visibility/runs/{run_id}/report.md")
        assert md.status_code == 200 and "attachment" in md.headers["content-disposition"]
        assert client.post(f"/api/visibility/runs/{run_id}/cancel").status_code == 409
        assert client.get("/api/visibility/runs").json()["runs"][0]["id"] == run_id
        assert client.get("/api/visibility/runs/nope").status_code == 404


# -- MCP ----------------------------------------------------------------------------


def mcp_call(name, **arguments):
    from mcp.server.mcpserver.exceptions import ToolError

    try:
        result = asyncio.run(create_server().call_tool(name, arguments))
    except ToolError as exc:
        return True, str(exc)
    return result.is_error, "".join(block.text for block in result.content)


def test_mcp_reads_saved_runs():
    error, text = mcp_call("list_visibility_runs")
    assert not error and "No AI visibility runs yet" in text
    run = execute(plan(samples=1, prompts=("Best CRM?",)), {SONAR.id: FakeEngine(lambda p, n: answer())})
    error, text = mcp_call("list_visibility_runs")
    assert run["id"] in text
    error, text = mcp_call("visibility_report", run_id=run["id"])
    assert not error and text.startswith("# AI visibility: Acme")
    error, text = mcp_call("visibility_report", run_id="20990101-000000-000000")
    assert error and "No saved run" in text


# -- report safety ------------------------------------------------------------------


def test_markdown_report_neutralises_markup_in_answers():
    run = {
        "id": "20261220-100000-abcdef",
        "created_at": "now",
        "status": "complete",
        "samples_per_prompt": 1,
        "engines": [{"id": "openrouter:perplexity/sonar", "label": "Sonar", "web_search": True}],
        "pack": {"name": "Test", "version": "1"},
    }
    hostile = "Acme is great ![x](https://tracker.example/p.png) <img src=https://tracker.example/q> [click](https://evil.example)."
    built = analysis.build_report(run, [sample(hostile), sample("", outcome="error", error="bad <script>alert(1)</script> | x")], profile())
    markdown = report.to_markdown(built)
    assert "![x](" not in markdown and "<img" not in markdown and "[click](" not in markdown and "<script>" not in markdown
    assert "!\\[x\\](https://tracker.example/p.png)" in markdown and "\\[click\\](https://evil.example)" in markdown
    assert "&lt;img" in markdown
    assert "\\| x" in markdown


# -- comparing runs -----------------------------------------------------------------


def test_difference_interval():
    up = __import__("indexa.visibility.compare", fromlist=["difference"]).difference
    clear = up(2, 10, 9, 10)
    assert clear["verdict"] == "up" and clear["low"] > 0 and clear["change"] == pytest.approx(0.7)
    small = up(5, 10, 6, 10)
    assert small["verdict"] == "unclear" and small["low"] < 0.1 < small["high"]
    assert up(8, 10, 1, 10)["verdict"] == "down"
    assert up(0, 0, 1, 2) is None


def saved_run(prompts, script, samples=2, brand=None, created_at=None):
    p = runner.make_plan(brand or profile(), inline_pack(list(prompts)), [SONAR], samples=samples)
    run = execute(p, {SONAR.id: FakeEngine(script)}, concurrency=1)
    if created_at:
        run["created_at"] = created_at
        store.save_run(run)
    return run


def test_compare_uses_only_shared_questions():
    from indexa.visibility import compare

    before = saved_run(
        ["Best CRM?", "Cheapest CRM?", "What is {brand}?"],
        lambda prompt, n: answer("Globex only.") if prompt == "Best CRM?" else answer(),
        samples=5,
        created_at="2026-12-01T00:00:00+00:00",
    )
    after = saved_run(["Best CRM?", "CRM for agencies?", "What is {brand}?"], lambda prompt, n: answer(), samples=5, created_at="2026-12-20T00:00:00+00:00")
    result = compare.compare_saved(after["id"], before["id"])  # order is fixed by date
    assert result["before"]["id"] == before["id"]
    assert result["questions_compared"] == 1 and result["only_before"] == 1 and result["only_after"] == 1
    mentioned = result["overall"]["mentioned"]
    assert (mentioned["before"]["k"], mentioned["after"]["k"], mentioned["after"]["n"]) == (0, 5, 5)
    assert mentioned["change"]["verdict"] == "up"
    assert result["overall"]["competitors"]["Globex"]["before"]["k"] == 5
    assert result["by_engine"][0]["label"] == "Perplexity Sonar (via OpenRouter)"
    text = report.compare_text(result)
    assert "+100 pts" in text and "up" in text
    markdown = report.compare_to_markdown(result)
    assert "# AI visibility change: Acme" in markdown and "| Best CRM? (en) |" in markdown


def test_compare_with_nothing_shared():
    from indexa.visibility import compare

    a = saved_run(["Best CRM?"], lambda p, n: answer(), samples=1)
    b = saved_run(["Other CRM question?"], lambda p, n: answer(), samples=1)
    result = compare.compare_saved(a["id"], b["id"])
    assert result["questions_compared"] == 0 and result["overall"]["mentioned"]["change"] is None
    assert "nothing to compare" in report.compare_to_markdown(result)


def test_trend_lists_a_brands_runs_in_order():
    from indexa.visibility import compare

    saved_run(["Best CRM?"], lambda p, n: answer(), samples=2, created_at="2026-12-20T00:00:00+00:00")
    saved_run(["Best CRM?"], lambda p, n: answer("Globex."), samples=2, created_at="2026-12-01T00:00:00+00:00")
    saved_run(["Best CRM?"], lambda p, n: answer(), samples=1, brand=parse_profile({"brand_name": "Other"}))
    result = compare.trend("acme")
    assert [p["created_at"][:10] for p in result["runs"]] == ["2026-12-01", "2026-12-20"]
    assert [p["mentioned"]["k"] for p in result["runs"]] == [0, 2]
    assert "2 runs, oldest first" in report.trend_text(result)


def test_compare_and_trend_everywhere(capsys):
    before = saved_run(["Best CRM?"], lambda p, n: answer("Globex."), samples=3, created_at="2026-12-01T00:00:00+00:00")
    after = saved_run(["Best CRM?"], lambda p, n: answer(), samples=3, created_at="2026-12-20T00:00:00+00:00")
    assert main(["visibility", "compare", before["id"], after["id"]]) == 0
    assert "Mentioned:" in capsys.readouterr().out
    assert main(["visibility", "compare", before["id"], after["id"], "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["questions_compared"] == 1
    assert main(["visibility", "compare", before["id"], "20990101-000000-000000"]) == 2
    assert main(["visibility", "trend", "Acme"]) == 0 and after["id"] in capsys.readouterr().out

    with app_client() as client:
        result = client.get("/api/visibility/compare", params={"before": before["id"], "after": after["id"]}).json()
        assert result["overall"]["mentioned"]["after"]["k"] == 3
        assert client.get("/api/visibility/compare", params={"before": "x", "after": after["id"]}).status_code == 404
        assert len(client.get("/api/visibility/trend", params={"brand": "Acme"}).json()["runs"]) == 2

    error, text = mcp_call("compare_visibility_runs", before=before["id"], after=after["id"])
    assert not error and text.startswith("# AI visibility change: Acme")
