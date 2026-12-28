"""Planning, estimating and running AI visibility measurements (V0-023).

A run asks every engine every prompt ``samples`` times. Each answer is
stored as its own sample the moment it arrives, so a stopped run keeps what
it measured. Work is interleaved (all prompts once, then all again), so a
run stopped early still covers every prompt.

Safety rails:

* nothing is sent until the caller has shown the estimate (the CLI and the
  app both ask first);
* an optional budget stops new requests once the money spent reaches it
  (requests already in progress finish, so it can go slightly over);
* errors that would repeat (bad key, unknown model, no credit) stop that
  engine instead of failing every prompt; others are retried 3 times with
  exponential backoff and jitter.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from indexa import __version__
from indexa.ai import credentials
from indexa.visibility import costs, store
from indexa.visibility.brand import BrandProfile
from indexa.visibility.engines import ENGINES, Answer, Engine, EngineError, Location, backoff
from indexa.visibility.packs import Pack, RenderedPrompt, render

MAX_ATTEMPTS = 3
MAX_SAMPLES = 10
MAX_ANSWERS = 2000
CONCURRENCY = 4
PER_ENGINE = 2


class VisibilityError(ValueError):
    pass


@dataclass(frozen=True)
class EngineSpec:
    provider: str
    model: str

    @property
    def id(self) -> str:
        return f"{self.provider}:{self.model}"

    @property
    def label(self) -> str:
        info = costs.provider_info(self.provider)
        if self.provider == "openrouter":
            named = info["models"].get(self.model, {}).get("label")
            return f"{named or self.model} (via OpenRouter)"
        return f"{info['label']} · {self.model}"

    @property
    def web_search(self) -> bool:
        return bool(costs.provider_info(self.provider)["web_search"])

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "provider": self.provider, "model": self.model, "label": self.label, "web_search": self.web_search}


def parse_engine(spec: str) -> EngineSpec:
    """'anthropic', 'anthropic:claude-sonnet-5-5' or 'openrouter:perplexity/sonar'."""
    provider, _, model = spec.strip().partition(":")
    provider = provider.lower()
    if provider not in ENGINES:
        raise VisibilityError(f"unknown engine {provider!r} (choose from {', '.join(ENGINES)})")
    model = model.strip() or (costs.provider_info(provider).get("default_model") or "")
    if not model:
        raise VisibilityError(f"name a model for {provider}, e.g. {provider}:<model>")
    return EngineSpec(provider, model)


def connected_engines() -> list[EngineSpec]:
    """The default engines: every connected provider that can search the web."""
    out = []
    for provider in ENGINES:
        info = costs.provider_info(provider)
        if info["web_search"] and credentials.get(provider).connected:
            out.append(EngineSpec(provider, info["default_model"]))
    return out


@dataclass
class Plan:
    profile: BrandProfile
    pack: Pack
    prompts: list[RenderedPrompt]
    engines: list[EngineSpec]
    samples: int
    variables: dict[str, str] = field(default_factory=dict)
    location: Location | None = None

    @property
    def answers(self) -> int:
        return len(self.prompts) * len(self.engines) * self.samples

    def jobs(self) -> list[tuple[int, RenderedPrompt, EngineSpec]]:
        return [(n, p, e) for n in range(1, self.samples + 1) for p in self.prompts for e in self.engines]


def render_prompts(
    profile: BrandProfile, pack: Pack, variables: dict[str, str] | None = None, languages: list[str] | None = None
) -> list[RenderedPrompt]:
    """The pack's prompts with every variable filled in, optionally in some languages only."""
    prompts = render(pack, {**(variables or {}), "brand": profile.name})
    if languages:
        unknown = sorted(set(languages) - {p.language for p in prompts})
        if unknown:
            raise VisibilityError(f"the pack has no {', '.join(unknown)} prompts")
        prompts = [p for p in prompts if p.language in languages]
    return prompts


def make_plan(
    profile: BrandProfile,
    pack: Pack,
    engines: list[EngineSpec],
    *,
    samples: int = 3,
    variables: dict[str, str] | None = None,
    languages: list[str] | None = None,
    location: Location | None = None,
) -> Plan:
    if not engines:
        raise VisibilityError("no AI engines to ask: connect one with `indexa connect` (or in Settings)")
    if len({e.id for e in engines}) != len(engines):
        raise VisibilityError("the same engine is listed twice")
    if not 1 <= samples <= MAX_SAMPLES:
        raise VisibilityError(f"samples must be between 1 and {MAX_SAMPLES}")
    prompts = render_prompts(profile, pack, variables, languages)
    plan = Plan(profile, pack, prompts, engines, samples, {k: v for k, v in (variables or {}).items()}, location)
    if plan.answers > MAX_ANSWERS:
        raise VisibilityError(f"that's {plan.answers} answers; the limit is {MAX_ANSWERS} per run")
    return plan


def check_engines(plan: Plan) -> list[str]:
    """Problems that would stop engines before they start (not connected)."""
    problems = []
    for spec in plan.engines:
        provider = credentials.get(spec.provider) if spec.provider != "ollama" else None
        if provider is not None and not provider.connected:
            problems.append(f"{spec.label}: {spec.provider} isn't connected (run `indexa connect {spec.provider}`)")
    return problems


async def estimate(plan: Plan, *, transport=None) -> dict[str, Any]:
    if any(e.provider == "openrouter" for e in plan.engines):
        await costs.refresh_openrouter_rates(transport=transport)
    per_engine = len(plan.prompts) * plan.samples
    result = costs.estimate([(e.provider, e.model) for e in plan.engines], per_engine, store.usage_history())
    for row, spec in zip(result["engines"], plan.engines):
        row["engine"] = spec.id
        row["label"] = spec.label
    result.update(prompts=len(plan.prompts), samples=plan.samples, answers=plan.answers)
    return result


def build_engine(spec: EngineSpec, *, transport=None) -> Engine:
    key = credentials.get(spec.provider).key if spec.provider != "ollama" else None
    return ENGINES[spec.provider](spec.model, key, transport=transport)


def new_run(plan: Plan, estimate_result: dict[str, Any] | None, budget_usd: float | None) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "id": store.new_run_id(),
        "created_at": store.now(),
        "finished_at": None,
        "status": "running",
        "stop_reason": None,
        "indexa_version": __version__,
        "brand": plan.profile.to_dict(),
        "pack": plan.pack.summary(),
        "variables": plan.variables,
        "prompts": [{"intent": p.intent, "language": p.language, "text": p.text, "branded": "{brand}" in p.template} for p in plan.prompts],
        "engines": [e.describe() for e in plan.engines],
        "samples_per_prompt": plan.samples,
        "location": plan.location.fields() if plan.location else None,
        "estimate": estimate_result,
        "budget_usd": budget_usd,
        "planned": plan.answers,
        "done": 0,
        "answered": 0,
        "errors": 0,
        "skipped": 0,
        "spent_usd": 0.0,
        "engine_errors": {},
    }


async def execute(
    plan: Plan,
    run: dict[str, Any],
    engines: dict[str, Engine],
    *,
    cancel: asyncio.Event | None = None,
    on_sample: Callable[[dict[str, Any], dict[str, Any]], None] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    concurrency: int = CONCURRENCY,
) -> dict[str, Any]:
    """Ask every job, store every answer, and return the finished run record."""
    cancel = cancel or asyncio.Event()
    queue = deque(plan.jobs())
    per_engine = {e.id: asyncio.Semaphore(PER_ENGINE) for e in plan.engines}
    estimate_rows = {row.get("engine"): row for row in (run.get("estimate") or {}).get("engines", [])}
    dead: dict[str, str] = run["engine_errors"]
    stop: dict[str, str] = {}
    budget = run.get("budget_usd")
    counter = {"n": 0}
    store.save_run(run)

    async def ask(spec: EngineSpec, prompt: RenderedPrompt) -> tuple[Answer | None, str, int]:
        engine = engines[spec.id]
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return await engine.ask(prompt.text, plan.location), "", attempt
            except EngineError as exc:
                if exc.fatal:
                    dead.setdefault(spec.id, exc.message)
                    return None, exc.message, attempt
                if not exc.retryable or attempt == MAX_ATTEMPTS or cancel.is_set():
                    return None, exc.message, attempt
                await sleep(backoff(attempt, exc.retry_after))
            except Exception as exc:  # an unexpected reply must not end the whole run
                return None, f"unexpected reply ({type(exc).__name__})", attempt
        return None, "no answer", MAX_ATTEMPTS  # pragma: no cover

    async def worker() -> None:
        while queue:
            if not cancel.is_set() and store.stop_requested(run["id"]):
                cancel.set()  # Stop pressed in the app while another process (the background check) runs this
            if cancel.is_set():
                stop.setdefault("reason", "cancelled")
                return
            if budget is not None and run["spent_usd"] >= budget:
                stop.setdefault("reason", "budget")
                return
            sample_no, prompt, spec = queue.popleft()
            if spec.id in dead:
                run["skipped"] += 1
                continue
            async with per_engine[spec.id]:
                if spec.id in dead:
                    run["skipped"] += 1
                    continue
                started = time.monotonic()
                answer, error, attempts = await ask(spec, prompt)
            counter["n"] += 1
            sample: dict[str, Any] = {
                "id": counter["n"],
                "engine": spec.id,
                "provider": spec.provider,
                "model": spec.model,
                "intent": prompt.intent,
                "language": prompt.language,
                "prompt": prompt.text,
                "branded": "{brand}" in prompt.template,
                "sample": sample_no,
                "at": store.now(),
                "duration_ms": round((time.monotonic() - started) * 1000),
                "attempts": attempts,
            }
            if answer is None:
                sample.update(outcome="error", error=error, cost_usd=0.0, cost_reported=False)
                run["errors"] += 1
            else:
                cost, reported = costs.answer_cost(spec.provider, spec.model, answer.usage)
                sample.update(
                    outcome=answer.outcome,
                    text=answer.text,
                    citations=answer.citations,
                    sources=answer.sources,
                    queries=answer.queries,
                    reported_model=answer.model,
                    stop_reason=answer.stop_reason,
                    usage=answer.usage,
                    cost_usd=cost,
                    cost_reported=reported,
                )
                run["spent_usd"] += cost
                if answer.outcome in ("answered", "truncated"):
                    run["answered"] += 1
                if spec.provider != "ollama":
                    store.record_usage(
                        {
                            "operation": "visibility.answer",
                            "run_id": run["id"],
                            "provider": spec.provider,
                            "model": spec.model,
                            **answer.usage,
                            "estimated_cost_usd": (estimate_rows.get(spec.id) or {}).get("per_answer_usd"),
                            "cost_usd": cost,
                            "cost_reported": reported,
                        }
                    )
            run["done"] += 1
            store.append_sample(run["id"], sample)
            store.save_run(run)
            if on_sample:
                on_sample(run, sample)

    await asyncio.gather(*(worker() for _ in range(max(1, concurrency))))
    run["finished_at"] = store.now()
    if stop.get("reason"):
        run.update(status="stopped", stop_reason=stop["reason"])
    elif len(dead) == len(plan.engines) and run["answered"] == 0:
        run.update(status="failed", stop_reason="every engine failed")
    else:
        run["status"] = "complete"
    store.save_run(run)
    return run


class RunManager:
    """Runs in progress in the app, one at a time."""

    def __init__(self) -> None:
        self.tasks: dict[str, asyncio.Task] = {}
        self.cancels: dict[str, asyncio.Event] = {}

    def active(self) -> str | None:
        return next((run_id for run_id, task in self.tasks.items() if not task.done()), None)

    def start(self, plan: Plan, run: dict[str, Any], engines: dict[str, Engine]) -> str:
        if self.active():
            raise VisibilityError("a visibility run is already in progress; wait for it or stop it")
        cancel = asyncio.Event()
        self.cancels[run["id"]] = cancel
        self.tasks[run["id"]] = asyncio.create_task(execute(plan, run, engines, cancel=cancel))
        return run["id"]

    def cancel(self, run_id: str) -> bool:
        event = self.cancels.get(run_id)
        if event is None or self.tasks[run_id].done():
            return False
        event.set()
        return True

    def running(self, run_id: str) -> bool:
        task = self.tasks.get(run_id)
        return task is not None and not task.done()
