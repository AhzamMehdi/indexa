"""The app's AI skill endpoints (``/api/skills/*``).

The same two steps as the CLI: ``prepare`` gathers the inputs (crawling costs
nothing but time) and prices them; only then can a job be started, and it
sends exactly what was prepared, within the limit the person set. The browser
chooses skills by ID; it can't name files or folders.
"""

from __future__ import annotations

import asyncio
import secrets
import time
from dataclasses import dataclass
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from indexa.ai import credentials
from indexa.net.safety import SafetyPolicy
from indexa.skills import inputs as fetchers
from indexa.skills import render, runner
from indexa.skills.spec import MAX_SKILLS_PER_REQUEST, all_skills, user_skills
from indexa.visibility.engines import ollama_models
from indexa.visibility.runner import EngineSpec

PREPARED_SECONDS = 1800  # a prepared request can be started for this long
MAX_PREPARED = 10


class PrepareBody(BaseModel):
    skills: list[str] = Field(min_length=1, max_length=MAX_SKILLS_PER_REQUEST)
    site: str | None = Field(default=None, max_length=2000)
    run: str | None = Field(default=None, max_length=40)
    page: str | None = Field(default=None, max_length=2000)
    fields: dict[str, str] = Field(default_factory=dict)
    engine: str | None = Field(default=None, max_length=200)
    max_pages: int = Field(default=25, ge=1, le=200)


class JobBody(BaseModel):
    prepared_id: str = Field(max_length=64)
    budget_usd: float = Field(ge=0, le=1000)


class SiteBody(BaseModel):
    site: str = Field(max_length=2000)
    max_pages: int = Field(default=25, ge=1, le=200)


@dataclass
class _Prepared:
    request: runner.Request
    prepared: list[runner.Prepared]
    spec: EngineSpec
    estimate: dict[str, Any]
    at: float


def register(
    app: FastAPI,
    *,
    target: Callable[[str], str],
    policy: SafetyPolicy,
    transport=None,
    engine_transport=None,
) -> dict[str, Any]:
    pending: dict[str, _Prepared] = {}
    jobs: dict[str, asyncio.Task] = {}
    state: dict[str, Any] = {"pending": pending, "jobs": jobs}
    runner.mark_interrupted()

    def by_id(ids: list[str]):
        known = {s.id: s for s in all_skills()}
        missing = [i for i in ids if i not in known]
        if missing:
            raise HTTPException(400, detail=f"Unknown skill {missing[0]!r}.")
        return [known[i] for i in ids]

    def active() -> str | None:
        return next((job_id for job_id, task in jobs.items() if not task.done()), None)

    @app.get("/api/skills")
    async def catalogue():
        _mine, problems = user_skills()
        engines = []
        for provider in runner.PROVIDER_ORDER:
            if provider == "ollama":
                installed = await ollama_models(transport=engine_transport) or []
                engines += [{"id": f"ollama:{m}", "label": f"Ollama: {m}", "provider": "ollama", "model": m, "free": True} for m in installed]
            elif credentials.get(provider).connected:
                spec = EngineSpec(provider, runner.default_model(provider))
                engines.append({"id": spec.id, "label": spec.label, "provider": provider, "model": spec.model, "free": False})
        return {"skills": [s.describe() for s in all_skills()], "problems": problems, "engines": engines, "max_skills": MAX_SKILLS_PER_REQUEST}

    @app.post("/api/skills/prepare")
    async def prepare(body: PrepareBody):
        skills = by_id(body.skills)
        request = runner.Request(
            skills,
            site=target(body.site) if body.site and any(s.needs_site for s in skills) else None,
            run_id=body.run or None,
            page=body.page or None,
            fields={k: v for k, v in body.fields.items() if v.strip()},
            max_pages=body.max_pages,
        )
        try:
            spec = runner.choose_engine(body.engine)
            prepared = await runner.prepare(request, policy=policy, transport=transport)
        except runner.RunError as exc:
            raise HTTPException(400, detail=str(exc)[:1].upper() + str(exc)[1:]) from None
        est = runner.estimate(prepared, spec)
        now = time.monotonic()
        for key in [k for k, v in pending.items() if now - v.at > PREPARED_SECONDS]:
            del pending[key]
        while len(pending) >= MAX_PREPARED:
            del pending[min(pending, key=lambda k: pending[k].at)]
        prepared_id = secrets.token_urlsafe(16)
        pending[prepared_id] = _Prepared(request, prepared, spec, est, now)
        return {"id": prepared_id, "estimate": est, "suggested_budget_usd": runner.suggested_budget(est)}

    def get_prepared(prepared_id: str) -> _Prepared:
        found = pending.get(prepared_id)
        if not found or time.monotonic() - found.at > PREPARED_SECONDS:
            raise HTTPException(404, detail="That preparation has expired. Prepare it again.")
        return found

    @app.get("/api/skills/prepared/{prepared_id}/input", response_class=PlainTextResponse)
    async def prepared_input(prepared_id: str):
        """Exactly what would be sent, for the person to read."""
        found = get_prepared(prepared_id)
        parts = []
        for p in found.prepared:
            parts.append(f"===== {p.skill.name} ({p.skill.id} v{p.skill.version}) =====")
            if p.problem:
                parts.append(f"Not sent: {p.problem}")
                continue
            parts += ["--- system instruction ---", p.system, "--- message ---", p.prompt]
        return "\n".join(parts) + "\n"

    @app.post("/api/skills/jobs")
    async def start(body: JobBody):
        found = get_prepared(body.prepared_id)
        if not found.estimate["runnable"]:
            raise HTTPException(400, detail="None of these skills can run.")
        if active():
            raise HTTPException(409, detail="Skills are already running; wait for them or stop them.")
        if found.spec.provider != "ollama" and not credentials.get(found.spec.provider).connected:
            raise HTTPException(400, detail=f"{found.spec.label} is no longer connected.")
        job = runner.new_job(found.request, found.prepared, found.spec, found.estimate, body.budget_usd)
        runner.save_job(job)
        pending.pop(body.prepared_id, None)  # each preparation is sent at most once

        async def work():
            try:
                await runner.run(job, found.prepared, found.spec, transport=engine_transport)
            except asyncio.CancelledError:
                pass

        jobs[job["id"]] = asyncio.create_task(work())
        return {"id": job["id"]}

    @app.get("/api/skills/jobs")
    async def list_jobs():
        return {"jobs": runner.list_jobs(), "active": active()}

    def load(job_id: str) -> dict[str, Any]:
        try:
            return runner.load_job(job_id)
        except LookupError:
            raise HTTPException(404, detail="No such skill run.") from None

    @app.get("/api/skills/jobs/{job_id}")
    async def job(job_id: str):
        shown = render.job_view(load(job_id))
        task = jobs.get(job_id)
        return {**shown, "running": bool(task and not task.done())}

    @app.post("/api/skills/jobs/{job_id}/stop")
    async def stop(job_id: str):
        load(job_id)
        task = jobs.get(job_id)
        if task and not task.done():
            task.cancel()
            try:
                await asyncio.wait_for(asyncio.shield(task), 5)
            except (asyncio.CancelledError, asyncio.TimeoutError):
                pass
        return {"stopped": True}

    @app.get("/api/skills/jobs/{job_id}/markdown", response_class=PlainTextResponse)
    async def job_markdown(job_id: str):
        return PlainTextResponse(
            render.markdown(load(job_id)),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="indexa-skills-{job_id}.md"'},
        )

    @app.post("/api/skills/recommendations")
    async def recommendations(body: SiteBody):
        """The audit's own recommendations, grouped: what to fix without an AI provider."""
        from indexa.crawler.crawler import CrawlError

        try:
            data = await fetchers.fetch_site(target(body.site), max_pages=body.max_pages, policy=policy, transport=transport)
        except CrawlError as exc:
            raise HTTPException(422, detail=str(exc)) from exc
        return {"site": data.report["site"], "recommendations": render.recommendations(data.report)}

    return state
