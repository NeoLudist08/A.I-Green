"""python -m ai_green"""
import argparse
import os
import sys

from .engine import Engine
from .llm import Ollama, from_env, local_models, ollama_host
from .models import GreenError
from .store import Store

HELP = """Type a message and AI GREEN sorts it. Or use:
  project NAME: word, word      add a project and the words that point to it
  use NAME                      work in that project
  run ID                        do an item        approve ID YOUR-NAME   approve a money item
  move ID to NAME               fix the project   confirm ID HOW-YOU-CHECKED
  resume NAME   list   cost   help   quit"""


def show(items) -> None:
    for i in items:
        print(f"  {i.id}  [{i.status.value.replace('_', ' ')}]  {i.project or '?'}: {i.text}" + (f"\n      {i.note}" if i.note else ""))
    if not items:
        print("  Nothing here.")


def handle(e: Engine, line: str, current: str | None) -> str | None:
    cmd, _, rest = line.partition(" ")
    cmd, rest = cmd.lower(), rest.strip()
    if cmd == "help" and not rest:
        print(HELP)
    elif cmd == "project" and rest:
        name, _, kw = rest.partition(":")
        e.store.add_project(name, keywords=[w.strip() for w in kw.split(",") if w.strip()])
        print(f"  Added {name.strip()}.")
        return name.strip()
    elif cmd == "use" and rest:
        return e.store.project(rest)["name"]
    elif cmd == "list" and not rest:
        show(e.store.items())
    elif cmd == "resume" and rest:
        r = e.resume(rest)
        show(r["open"])
        return r["project"]
    elif cmd == "cost" and not rest:
        for k, v in e.cost().items():
            print(f"  {k.replace('_', ' ')}: {v}")
    elif cmd == "run" and len(rest.split()) == 1:
        a = e.run(rest)
        print(f"  {a.text}\n  (from: {a.source or a.model or a.rung}{'' if a.verified or a.rung in ('none', 'blocked') else ', not checked yet'})")
    elif cmd == "approve" and len(rest.split(None, 1)) == 2:
        print("  " + e.run(*rest.split(None, 1)).text)
    elif cmd == "move" and " to " in rest:
        item, _, name = rest.partition(" to ")
        show([e.correct(item.strip(), name.strip())])
    elif cmd == "confirm" and len(rest.split(None, 1)) == 2:
        show([e.confirm(*rest.split(None, 1))])
    else:
        show(e.take(line, current))
    return current


def main() -> None:
    p = argparse.ArgumentParser(prog="ai_green", description="Sorts your messages into work and calls an AI model only when it has to.")
    p.add_argument("--db", default=os.environ.get("AI_GREEN_DB", "ai_green.db"))
    p.add_argument("--chat", action="store_true", help="open the assistant in your browser")
    p.add_argument("--serve", action="store_true", help="start the local web service")
    p.add_argument("--port", type=int, default=8420)
    a = p.parse_args()
    e = Engine(Store(a.db), model=from_env())
    if a.serve or a.chat:
        import threading
        import webbrowser

        import uvicorn

        from .api import make_app
        if not e.model and (found := local_models()):  # already on this computer and free, so use it without being asked
            e.model = Ollama(found[0].split("/", 1)[1], ollama_host())
        print(f"AI GREEN is at http://127.0.0.1:{a.port}  (model: {e.model.name if e.model else 'none connected'})")
        if a.chat:
            threading.Timer(1.5, webbrowser.open, [f"http://127.0.0.1:{a.port}"]).start()
        uvicorn.run(make_app(e), host="127.0.0.1", port=a.port)
        return
    print("AI GREEN. Type help to see what it can do.\n" + ("" if e.model else "No AI model is set up. Sorting, memory and lists still work."))
    current = None
    while True:
        try:
            line = input(f"{current or 'ai green'}> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if line.lower() in ("quit", "exit"):
            return
        if line:
            try:
                current = handle(e, line, current)
            except GreenError as err:
                print(f"  {err}", file=sys.stderr)


if __name__ == "__main__":
    main()
