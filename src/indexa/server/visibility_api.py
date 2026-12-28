"""The app's AI visibility endpoints (``/api/visibility/*``).

A run spends the user's money, so starting one requires the estimate the
user was shown (``accept_estimate_usd``); if the cost has gone up since, the
run is refused and the user sees the new estimate. The browser can only
choose built-in packs or type its own prompts; it can't name files.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from indexa.ai import credentials
from indexa.visibility import analysis, compare, costs, manual, report, runner, store
from indexa.visibility.brand import BrandError, parse_profile
from indexa.visibility.engines import ENGINES, Location, ollama_models
from indexa.visibility.packs import PackError, builtin_packs, inline_pack

ESTIMATE_SLACK = 1.25  # a run may cost this much more than the accepted estimate before it's re-confirmed


class CompetitorBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    website: str = Field(default="", max_length=2048)


class BrandBody(BaseModel):
    brand_name: str = Field(min_length=1, max_length=200)
    website: str = Field(default="", max_length=2048)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    competitors: list[CompetitorBody] = Field(default_factory=list, max_length=20)
    official_descriptions: list[str] = Field(default_factory=list, max_length=5)


class PlanBody(BaseModel):
    brand: BrandBody
    pack: str | None = Field(default=None, max_length=100)
    prompts: list[str] | None = Field(default=None, max_length=50)
    variables: dict[str, str] = Field(default_factory=dict, max_length=30)
    languages: list[str] | None = Field(default=None, max_length=10)
    engines: list[str] = Field(min_length=1, max_length=8)
    samples: int = Field(default=3, ge=1, le=runner.MAX_SAMPLES)
    country: str | None = Field(default=None, pattern="^[A-Za-z]{2}$")
    city: str | None = Field(default=None, max_length=100)


class PasteBody(BaseModel):
    brand: BrandBody
    pack: str | None = Field(default=None, max_length=100)
    prompts: list[str] | None = Field(default=None, max_length=50)
    variables: dict[str, str] = Field(default_factory=dict, max_length=30)
    languages: list[str] | None = Field(default=None, max_length=10)
    apps: list[str] = Field(min_length=1, max_length=8)
    samples: int = Field(default=1, ge=1, le=runner.MAX_SAMPLES)


class AnswerBody(BaseModel):
    key: str = Field(min_length=1, max_length=50)
    # Generous limits here; manual.save_answer gives the readable message for anything over its own.
    text: str = Field(default="", max_length=manual.MAX_ANSWER_CHARS * 2)
    sources: str = Field(default="", max_length=manual.MAX_SOURCES_CHARS * 2)


class RunBody(PlanBody):
    accept_estimate_usd: float = Field(ge=0)
    budget_usd: float | None = Field(default=None, gt=0, le=10000)


def _pack(body: PlanBody | PasteBody):
    if body.prompts:
        return inline_pack([p for p in body.prompts if p.strip()])
    if body.pack:
        pack = next((p for p in builtin_packs() if p.id == body.pack), None)
        if pack is None:
            raise HTTPException(400, detail=f"No built-in prompt pack {body.pack!r}.")
        return pack
    raise HTTPException(400, detail="Choose a prompt pack or write your own prompts.")


def _plan(body: PlanBody) -> runner.Plan:
    try:
        brand = body.brand.model_dump()
        profile = parse_profile(brand)
        pack = _pack(body)
        engines = [runner.parse_engine(spec) for spec in body.engines]
        location = Location(country=body.country or "", city=body.city or "") if (body.country or body.city) else None
        return runner.make_plan(
            profile, pack, engines, samples=body.samples, variables=body.variables, languages=body.languages, location=location
        )
    except (BrandError, PackError, runner.VisibilityError) as exc:
        raise HTTPException(400, detail=str(exc)) from exc


def _load(run_id: str) -> dict[str, Any]:
    try:
        return store.load_run(run_id)
    except store.RunNotFound:
        raise HTTPException(404, detail="No such run.") from None


def register(app: FastAPI, *, transport=None, pricing_transport=None) -> runner.RunManager:
    manager = runner.RunManager()
    store.mark_interrupted()

    @app.get("/api/visibility/packs")
    async def packs():
        return [
            {**pack.summary(), "prompts": [{"intent": p.intent, "language": p.language, "text": p.text} for p in pack.prompts]}
            for pack in builtin_packs()
        ]

    @app.get("/api/visibility/engines")
    async def engines():
        out = []
        for provider in ENGINES:
            info = costs.provider_info(provider)
            entry: dict[str, Any] = {
                "provider": provider,
                "label": info["label"],
                "web_search": info["web_search"],
                "default_model": info["default_model"],
                "models": [
                    {"id": model, "label": price.get("label"), "input": price["input"], "output": price["output"], "search": price.get("search", info["search"])}
                    for model, price in info["models"].items()
                ],
            }
            if provider == "ollama":
                installed = await ollama_models(transport=transport)
                entry.update(connected=bool(installed), installed=installed or [])
            else:
                entry["connected"] = credentials.get(provider).connected
            out.append(entry)
        return out

    @app.post("/api/visibility/estimate")
    async def estimate(body: PlanBody):
        plan = _plan(body)
        result = await runner.estimate(plan, transport=pricing_transport)
        return {
            **result,
            "problems": runner.check_engines(plan),
            "suggested_budget_usd": round(result["total_usd"] * 2, 2) if result["total_usd"] > 0 else None,
            "prompts_preview": [{"intent": p.intent, "language": p.language, "text": p.text} for p in plan.prompts],
        }

    @app.post("/api/visibility/runs")
    async def start(body: RunBody):
        plan = _plan(body)
        problems = runner.check_engines(plan)
        if problems:
            raise HTTPException(400, detail=" ".join(problems))
        result = await runner.estimate(plan, transport=pricing_transport)
        if result["total_usd"] > body.accept_estimate_usd * ESTIMATE_SLACK + 0.01:
            raise HTTPException(
                409, detail=f"The estimate is now ${result['total_usd']:.2f}, more than the one you accepted. Review it and start again."
            )
        run = runner.new_run(plan, result, body.budget_usd)
        built = {spec.id: runner.build_engine(spec, transport=transport) for spec in plan.engines}
        try:
            manager.start(plan, run, built)
        except runner.VisibilityError as exc:
            raise HTTPException(409, detail=str(exc)) from exc
        return {"id": run["id"]}

    @app.get("/api/visibility/runs")
    async def runs():
        return {"runs": store.list_runs(), "active": manager.active()}

    @app.get("/api/visibility/runs/{run_id}")
    async def run_status(run_id: str):
        run = _load(run_id)
        samples = store.load_samples(run_id)
        built = analysis.build_report(run, samples, parse_profile(run["brand"]))
        progress = {k: run.get(k) for k in ("planned", "done", "answered", "errors", "skipped", "spent_usd", "engine_errors")}
        return {"running": manager.running(run_id), "status": run["status"], "progress": progress, "report": built}

    @app.get("/api/visibility/runs/{run_id}/answers")
    async def answers(run_id: str):
        _load(run_id)
        keep = ("id", "engine", "intent", "language", "prompt", "sample", "outcome", "error", "text", "citations", "cost_usd")
        return [{k: s.get(k) for k in keep} for s in store.load_samples(run_id)]

    @app.get("/api/visibility/runs/{run_id}/report.md", response_class=PlainTextResponse)
    async def report_markdown(run_id: str):
        run = _load(run_id)
        built = analysis.build_report(run, store.load_samples(run_id), parse_profile(run["brand"]))
        return PlainTextResponse(
            report.to_markdown(built),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="indexa-visibility-{run_id}.md"'},
        )

    @app.get("/api/visibility/compare")
    async def compare_runs(before: str, after: str):
        try:
            return compare.compare_saved(before, after)
        except store.RunNotFound:
            raise HTTPException(404, detail="No such run.") from None

    @app.get("/api/visibility/trend")
    async def brand_trend(brand: str):
        if not brand.strip() or len(brand) > 200:
            raise HTTPException(400, detail="Give a brand name.")
        return compare.trend(brand)

    # -- paste mode: answers copied by hand from the AI apps ----------------------------

    def _paste_run(run_id: str) -> dict[str, Any]:
        _load(run_id)
        try:
            return manual.load(run_id)
        except manual.ManualError as exc:
            raise HTTPException(400, detail=str(exc)) from None

    def _slots_view(run: dict[str, Any]) -> dict[str, Any]:
        slots = manual.slots(run)
        return {"id": run["id"], "status": run["status"], "planned": run["planned"], "answered": sum(1 for s in slots if s["answer"]), "slots": slots}

    @app.get("/api/visibility/apps")
    async def apps():
        return {"apps": [{"id": k, **v} for k, v in manual.APPS.items()], "tips": manual.TIPS}

    @app.post("/api/visibility/paste")
    async def start_paste(body: PasteBody):
        try:
            profile = parse_profile(body.brand.model_dump())
            run = manual.new_run(profile, _pack(body), body.apps, samples=body.samples, variables=body.variables, languages=body.languages)
        except (BrandError, PackError, runner.VisibilityError) as exc:
            raise HTTPException(400, detail=str(exc)) from exc
        return {"id": run["id"]}

    @app.get("/api/visibility/runs/{run_id}/slots")
    async def paste_slots(run_id: str):
        return _slots_view(_paste_run(run_id))

    @app.post("/api/visibility/runs/{run_id}/paste")
    async def paste_answer(run_id: str, body: AnswerBody):
        _paste_run(run_id)
        try:
            manual.save_answer(run_id, body.key, body.text, body.sources)
        except manual.ManualError as exc:
            raise HTTPException(400, detail=str(exc)) from None
        view = _slots_view(manual.load(run_id))
        return {"slot": next(s for s in view["slots"] if s["key"] == body.key), "answered": view["answered"], "planned": view["planned"]}

    @app.post("/api/visibility/runs/{run_id}/finish")
    async def finish_paste(run_id: str):
        _paste_run(run_id)
        return {"status": manual.finish(run_id)["status"]}

    @app.post("/api/visibility/runs/{run_id}/reopen")
    async def reopen_paste(run_id: str):
        _paste_run(run_id)
        return {"status": manual.reopen(run_id)["status"]}

    @app.get("/api/visibility/runs/{run_id}/answers-file.md", response_class=PlainTextResponse)
    async def paste_file(run_id: str):
        run = _paste_run(run_id)
        return PlainTextResponse(
            manual.to_file(run),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="indexa-answers-{run_id}.md"'},
        )

    @app.post("/api/visibility/runs/{run_id}/cancel")
    async def cancel(run_id: str):
        _load(run_id)
        if not manager.cancel(run_id):
            raise HTTPException(409, detail="That run isn't in progress.")
        return {"cancelling": True}

    return manager
