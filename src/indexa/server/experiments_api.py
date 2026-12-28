"""The app's experiment endpoints (``/api/experiments/*``): the same model and analysis as the CLI."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from indexa.experiments import analysis, model


class CreateBody(BaseModel):
    id: str = Field(max_length=64)
    name: str = Field(max_length=2000)
    site: str = Field(max_length=2000)
    treatment: list[str] = Field(min_length=1, max_length=model.MAX_PAGES)
    control: list[str] = Field(min_length=1, max_length=model.MAX_PAGES)
    hypothesis: str = Field(default="", max_length=2000)
    metric: Literal["cited", "in_sources"] = "cited"


class ChangeBody(BaseModel):
    description: str = Field(max_length=2000)
    date: str | None = Field(default=None, max_length=10)
    pages: list[str] | None = Field(default=None, max_length=model.MAX_PAGES)


class ObservationBody(BaseModel):
    run: str | None = Field(default=None, max_length=40)
    page: str | None = Field(default=None, max_length=2000)
    k: int | None = Field(default=None, ge=0)
    n: int | None = Field(default=None, ge=1)
    date: str | None = Field(default=None, max_length=10)
    note: str = Field(default="", max_length=2000)


def register(app: FastAPI) -> None:
    def problem(exc: Exception) -> HTTPException:
        text = str(exc)
        return HTTPException(400, detail=text[:1].upper() + text[1:])

    def load(experiment_id: str) -> dict[str, Any]:
        try:
            return model.load(experiment_id)
        except LookupError:
            raise HTTPException(404, detail="No such experiment.") from None

    def shown(experiment: dict[str, Any]) -> dict[str, Any]:
        return {"experiment": experiment, "analysis": analysis.analyse(experiment)}

    @app.get("/api/experiments")
    async def experiments():
        return {"experiments": model.list_all()}

    @app.post("/api/experiments")
    async def create(body: CreateBody):
        try:
            experiment = model.new(
                body.id, name=body.name, site=body.site, treatment=body.treatment, control=body.control, hypothesis=body.hypothesis, metric=body.metric
            )
            model.save(experiment, created=True)
        except model.ExperimentError as exc:
            raise problem(exc) from None
        return shown(experiment)

    @app.get("/api/experiments/{experiment_id}")
    async def get(experiment_id: str):
        return shown(load(experiment_id))

    @app.get("/api/experiments/{experiment_id}/report.md", response_class=PlainTextResponse)
    async def report(experiment_id: str):
        return PlainTextResponse(
            analysis.to_markdown(analysis.analyse(load(experiment_id))),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="indexa-experiment-{experiment_id}.md"'},
        )

    @app.post("/api/experiments/{experiment_id}/changes")
    async def change(experiment_id: str, body: ChangeBody):
        experiment = load(experiment_id)
        try:
            model.add_change(experiment, description=body.description, when=body.date, pages=body.pages)
            model.save(experiment)
        except model.ExperimentError as exc:
            raise problem(exc) from None
        return shown(experiment)

    @app.post("/api/experiments/{experiment_id}/observations")
    async def observe(experiment_id: str, body: ObservationBody):
        experiment = load(experiment_id)
        try:
            if body.run:
                model.observe_run(experiment, body.run, when=body.date)
            elif body.page and body.k is not None and body.n is not None:
                model.add_observation(experiment, page=body.page, k=body.k, n=body.n, when=body.date, note=body.note)
            else:
                raise model.ExperimentError("choose a saved AI visibility run, or give a page with its hits and answers")
            model.save(experiment)
        except model.ExperimentError as exc:
            raise problem(exc) from None
        return shown(experiment)

    @app.delete("/api/experiments/{experiment_id}/observations/{observation_id}")
    async def forget(experiment_id: str, observation_id: str):
        experiment = load(experiment_id)
        try:
            model.remove_observation(experiment, observation_id)
            model.save(experiment)
        except model.ExperimentError as exc:
            raise problem(exc) from None
        return shown(experiment)

    @app.delete("/api/experiments/{experiment_id}")
    async def remove(experiment_id: str):
        load(experiment_id)
        model.delete(experiment_id)
        return {"deleted": experiment_id}
