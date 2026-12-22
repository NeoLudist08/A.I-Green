"""A small web service for your own computer. It has no sign-in, so it only listens to this machine."""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .engine import Engine
from .models import GreenError


class Say(BaseModel):
    message: str
    project: str | None = None


class NewProject(BaseModel):
    name: str
    aliases: list[str] = []
    keywords: list[str] = []


class Move(BaseModel):
    project: str


class Run(BaseModel):
    approved_by: str | None = None


class Checked(BaseModel):
    source: str


def make_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="AI GREEN")

    @app.exception_handler(GreenError)
    def plain(_: Request, e: GreenError):
        return JSONResponse({"error": str(e)}, 400)

    @app.post("/message")
    def message(b: Say): return engine.take(b.message, b.project)

    @app.get("/items")
    def items(project: str | None = None): return engine.store.items(engine.store.project(project)["name"] if project else None)

    @app.post("/items/{item_id}/run")
    def run(item_id: str, b: Run): return engine.run(item_id, b.approved_by)

    @app.post("/items/{item_id}/move")
    def move(item_id: str, b: Move): return engine.correct(item_id, b.project)

    @app.post("/items/{item_id}/confirm")
    def confirm(item_id: str, b: Checked): return engine.confirm(item_id, b.source)

    @app.get("/projects")
    def projects(): return engine.store.projects()

    @app.post("/projects")
    def add(b: NewProject):
        engine.store.add_project(b.name, b.aliases, b.keywords)
        return {"ok": True}

    @app.get("/resume/{project}")
    def resume(project: str): return engine.resume(project)

    @app.get("/cost")
    def cost(project: str | None = None): return engine.cost(project)

    @app.delete("/memory/{memory_id}")
    def forget(memory_id: str):
        engine.memory.delete(memory_id)
        return {"ok": True}

    return app
