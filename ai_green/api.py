"""The web service behind the assistant. It has no sign-in, so it only answers this computer."""
import json
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .assistant import Assistant, File
from .engine import Engine
from .llm import Ollama, local_models, ollama_host
from .models import GreenError
from .training import Training

WEB = Path(__file__).parent / "web"
HERE = ["127.0.0.1", "localhost", "testserver"]  # testserver is the name the tests use
SAFE = {"Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache"}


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


class NewChat(BaseModel):
    project: str | None = None


class Send(BaseModel):
    message: str
    files: list[File] = []


class Example(BaseModel):
    question: str
    answer: str
    project: str


class Pick(BaseModel):
    name: str


def make_app(engine: Engine) -> FastAPI:
    app, green = FastAPI(title="AI GREEN"), Assistant(engine)
    training = Training(green)
    started_with = engine.model  # the one from your settings, so you can always switch back to it

    @app.exception_handler(GreenError)
    def plain(_: Request, e: GreenError):
        return JSONResponse({"error": str(e)}, 400)

    @app.middleware("http")
    async def only_this_page(request: Request, call_next):
        # Another website open in your browser must not be able to use your assistant.
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"error": "AI GREEN only answers its own page."}, 403)
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=HERE)

    # ---- the page ----
    def page(name: str):
        return lambda: FileResponse(WEB / name, headers=SAFE)

    for path, name in (("/", "index.html"), ("/app.js", "app.js"), ("/style.css", "style.css"), ("/icon.svg", "icon.svg")):
        app.add_api_route(path, page(name), include_in_schema=False)

    # ---- chats ----
    @app.get("/chats")
    def chats(): return green.chats()

    @app.post("/chats")
    def new_chat(b: NewChat): return green.new_chat(b.project)

    @app.get("/chats/{chat_id}")
    def chat(chat_id: str): return {**green.chat(chat_id), "turns": green.turns(chat_id)}

    @app.delete("/chats/{chat_id}")
    def delete_chat(chat_id: str):
        green.delete_chat(chat_id)
        return {"ok": True}

    @app.post("/chats/{chat_id}/send")
    def send(chat_id: str, b: Send):
        events = green.send(chat_id, b.message, b.files)
        return StreamingResponse((json.dumps(e) + "\n" for e in events), media_type="application/x-ndjson")

    @app.post("/turns/{turn_id}/confirm")
    def confirm_turn(turn_id: str, b: Checked): return green.confirm(turn_id, b.source)

    # ---- models ----
    @app.get("/model")
    def model():
        names = local_models()
        if started_with and started_with.name not in names:
            names.insert(0, started_with.name)
        return {"name": engine.model.name if engine.model else None, "local": isinstance(engine.model, Ollama), "choices": names}

    @app.post("/model")
    def pick(b: Pick):
        if started_with and b.name == started_with.name:
            engine.model = started_with
        elif b.name in local_models():
            engine.model = Ollama(b.name.split("/", 1)[1], ollama_host())
        else:
            raise GreenError("That model isn't on this computer. Add it in Ollama first, then pick it here.")
        return model()

    # ---- work ----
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

    @app.post("/items/{item_id}/finish")
    def finish(item_id: str): return engine.finish(item_id)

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

    # ---- memory ----
    @app.get("/memory")
    def memory(project: str | None = None):
        return [{k: m[k] for k in ("id", "topic", "text", "source", "access", "project", "updated_at")} for m in engine.memory.load(engine.store.project(project)["name"] if project else None)]

    @app.delete("/memory/{memory_id}")
    def forget(memory_id: str):
        engine.memory.delete(memory_id)
        return {"ok": True}

    # ---- training examples ----
    @app.get("/examples")
    def examples(project: str): return training.all(project)

    @app.post("/examples")
    def add_example(b: Example): return training.add(b.question, b.answer, b.project)

    @app.delete("/examples/{example_id}")
    def delete_example(example_id: str):
        training.delete(example_id)
        return {"ok": True}

    @app.get("/examples/{part}.jsonl")
    def example_file(part: Literal["train", "test"], project: str):
        return Response(training.file(project, part), media_type="application/jsonl", headers={"Content-Disposition": f'attachment; filename="{part}.jsonl"'})

    return app
