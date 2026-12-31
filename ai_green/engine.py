"""The queue and the cheapest-first ladder."""
import re
import threading
import time

from .memory import Memory
from .models import Answer, GreenError, Intent, Status, WorkItem, now
from .plugins import Blocked, Context, Plugins
from .projects import Matcher
from .splitter import split
from .store import Store
from .text import norm

_LIST = re.compile(r"^(?:what|show|list)\b.*\b(?:tasks?|to[- ]?dos?|work items?)\b|\bwhat(?:'s| is) (?:left|next|still open)\s*\??$", re.I)
RUNGS = ("memory", "connector", "reused", "rules", "model")


class Engine:
    def __init__(self, store: Store | None = None, model=None, connectors: dict | None = None, plugins=(), retries: int = 2, wait: float = 0.5):
        self.store = store or Store()
        self.memory, self.matcher = Memory(self.store), Matcher(self.store)
        self.model, self.connectors, self.plugins = model, connectors or {}, Plugins(plugins)
        self.retries, self.wait, self._claim = retries, wait, threading.Lock()

    # ---- taking in a message ----
    def take(self, message: str, current: str | None = None) -> list[WorkItem]:
        if not message.strip():
            raise GreenError("That message was empty. Type or say something and try again.")
        if current:
            current = self.store.project(current)["name"]
        self.plugins.call("before_request", Context(project=current), message)
        out, last, swap = [], current, {}
        for item in split(message):
            project, item.confidence, why = self.matcher.match(item.text, last)
            item.project = project
            item.depends_on = [swap.get(d, d) for d in item.depends_on]
            if project is None:
                item.status, item.note = Status.needs_input, "This sounds like a new project. Want to add it?" if why == "new_project_candidate" else why
            else:
                last = project
                if item.intent is Intent.money:
                    item.status, item.note = Status.needs_input, "This moves money, so a person has to approve it first."
                elif item.intent is Intent.idea or item.priority == 3 or (current and project != current and item.priority != 1):
                    item.status, item.note = Status.deferred, "Saved for later so it doesn't pull you off what you're doing."
            key = f"{item.project}|{norm(item.text)}"
            with self._claim:
                twin = self.store.one("SELECT id FROM items WHERE same_key=? AND status!='complete'", key)
                if twin:  # the same open task is only ever kept once
                    swap[item.id] = twin["id"]
                    item = self.store.item(twin["id"])
                else:
                    self.store.save(item, key)
            if item.id not in [x.id for x in out]:
                out.append(item)
        return out

    def correct(self, item_id: str, project: str) -> WorkItem:
        """You moved an item to a different project. That's counted, and used for better sorting."""
        item, right = self.store.item(item_id), self.store.project(project)["name"]
        self.store.run("INSERT INTO corrections (item_id,from_project,to_project,at) VALUES (?,?,?,?)", item.id, item.project, right, now())
        self.matcher.learn(item.text, item.project if item.project != right else None, right)
        item.project, item.confidence = right, 1.0
        if item.status is Status.needs_input and item.intent is not Intent.money:
            item.status, item.note = Status.ready, ""
        self._save(item)
        return item

    def resume(self, project: str) -> dict:
        name = self.store.project(project)["name"]
        items = self.store.items(name)
        done = self.store.all("SELECT body FROM items WHERE project=? AND status='complete' ORDER BY rowid DESC LIMIT 3", name)
        return {"project": name, "open": items, "deferred": [i for i in items if i.status is Status.deferred], "last_done": [WorkItem.model_validate_json(d["body"]) for d in done],
                "memory": [{k: m[k] for k in ("id", "topic", "text", "source")} for m in self.memory.load(name)][:10]}

    def _save(self, item: WorkItem) -> None:
        self.store.save(item, f"{item.project}|{norm(item.text)}")

    # ---- doing the work ----
    def run(self, item_id: str, approved_by: str | None = None) -> Answer:
        with self._claim:
            item = self.store.item(item_id)
            if item.status is Status.running:
                raise GreenError("That one is already running. Give it a moment.")
            if item.status is Status.complete:
                raise GreenError("That one is already done.")
            if item.project is None:
                raise GreenError(item.note or "Pick a project for this first.")
            waiting = [d for d in item.depends_on if (r := self.store.one("SELECT status FROM items WHERE id=?", d)) and r["status"] != "complete"]
            if waiting:
                raise GreenError("Another step has to finish first. Finish that one, then run this.")
            if item.intent is Intent.money:
                return self._money(item, approved_by)
            item.status = Status.running
            self._save(item)
        try:
            answer = self._climb(item)
        except Exception as e:
            item.status, item.note = Status.needs_input, str(e) if isinstance(e, GreenError) else "Something went wrong on this one. Try it again."
            self._save(item)
            self.store.audit("failed", item, type(e).__name__)
            return Answer(text=item.note, rung="blocked" if isinstance(e, Blocked) else "none")
        item.status = Status.complete if answer.verified else Status.verify if answer.rung == "model" else Status.needs_input
        item.note = "" if answer.verified else "Not checked against a source yet. Look it over before you use it." if answer.rung == "model" else answer.text
        self._save(item)
        return answer

    def _money(self, item: WorkItem, approved_by: str | None) -> Answer:
        # human_approval: AI GREEN never moves money. It only records that a person approved the request, for that person to carry out.
        if not approved_by:
            self.store.audit("money_blocked", item, "no human approval")
            return Answer(text="Blocked. This moves money, so a person has to approve it first.", rung="blocked")
        self.store.audit("money_approved", item, f"approved by {approved_by}")
        item.status, item.note = Status.verify, f"Approved by {approved_by}. AI GREEN doesn't move money, so finish this yourself."
        self._save(item)
        return Answer(text=item.note, rung="rules")

    def confirm(self, item_id: str, source: str) -> WorkItem:
        """A person checked the answer. Now it can be trusted and reused."""
        item = self.store.item(item_id)
        if item.status is not Status.verify:
            raise GreenError("Only an answer that's waiting to be checked can be confirmed.")
        if not source.strip():
            raise GreenError("Say how you checked it, so there's a record.")
        row = self.store.one("SELECT body FROM answers WHERE project=? AND q=?", item.project, norm(item.text))
        if row:
            a = Answer.model_validate_json(row["body"]); a.verified, a.source = True, source
            mid = self.memory.save(item.text, a.text, item.project, "knowledge", source)
            self.store.run("UPDATE answers SET body=?, memory_id=? WHERE project=? AND q=?", a.model_dump_json(), mid, item.project, norm(item.text))
        item.status, item.note = Status.complete, ""
        self._save(item)
        return item

    def finish(self, item_id: str) -> WorkItem:
        """A person did this one themselves."""
        item = self.store.item(item_id)
        if item.status is Status.running:
            raise GreenError("That one is running right now. Give it a moment.")
        if item.intent is Intent.money and item.status is not Status.verify:
            raise GreenError("This moves money, so a person has to approve it before it can be marked done.")
        item.status, item.note = Status.complete, ""
        self._save(item)
        self.store.audit("finished", item, "marked done by a person")
        return item

    def _climb(self, item: WorkItem) -> Answer:
        ctx = Context(project=item.project, item_id=item.id)
        if m := self.memory.find(item.text, item.project):
            return self._count(item, Answer(text=m["text"], source=m["source"], rung="memory", verified=True))
        allowed, trouble = self.store.project(item.project)["connectors"], ""
        for name, connector in self.connectors.items():
            if name not in allowed:  # permission never carries over from another project
                continue
            self.plugins.call("on_connector_call", ctx, name, "read")
            try:
                found = connector(item.text, item.project)
            except Exception as e:
                self.store.audit("connector_failed", item, f"{name}: {type(e).__name__}")
                trouble = f"{name} didn't answer. Check that connection and try again."
                continue
            self.store.audit("connector_read", item, name)
            if found:
                a = Answer(text=str(found), source=name, rung="connector", verified=True)
                self._remember(item, a)
                return self._count(item, a)
        if row := self.store.one("SELECT body FROM answers WHERE project=? AND q=?", item.project, norm(item.text)):
            a = Answer.model_validate_json(row["body"]); a.rung, a.tokens_in, a.tokens_out = "reused", 0, 0
            return self._count(item, a)
        if a := self._rules(item):
            return self._count(item, a)
        if not self.model:
            return Answer(text=trouble or "This needs an AI model, and none is set up. Set AI_GREEN_MODEL, or answer it yourself.", rung="none")
        return self._ask(item, ctx)

    def _rules(self, item: WorkItem) -> Answer | None:
        if item.intent is Intent.note:
            self.memory.save(item.text, item.text, item.project, "project", source="you said it")
            return Answer(text="Saved to this project.", source="you said it", rung="rules", verified=True)
        if _LIST.search(item.text):
            left = [i for i in self.store.items(item.project) if i.id != item.id]
            return Answer(text="\n".join(f"- {i.text} ({i.status.value.replace('_', ' ')})" for i in left) or "Nothing is open in this project.", source="your work list", rung="rules", verified=True)
        return None

    def _ask(self, item: WorkItem, ctx: Context) -> Answer:
        facts = "\n".join(f"- {m['text']} (from {m['source']})" for m in self.memory.load(item.project)[:5] if m["source"])
        prompt = self.plugins.clean_payload(ctx, self.model.name, f"Project: {item.project}\n" + (f"Known facts:\n{facts}\n" if facts else "") + f"Request: {item.text}\nAnswer briefly. Say so if you don't know.")
        for n in range(self.retries + 1):
            try:
                r = self.model.ask(prompt)
                if not r.text.strip():
                    raise ValueError("empty reply")
                break
            except Exception as e:
                self.store.audit("model_failed", item, f"{self.model.name}: {type(e).__name__}")
                if n == self.retries:
                    raise GreenError("The AI model didn't answer after a few tries. Try again in a minute, or answer this yourself.") from e
                time.sleep(self.wait * 2 ** n)
        a = Answer(text=r.text, rung="model", model=self.model.name, tokens_in=r.tokens_in, tokens_out=r.tokens_out)
        self._remember(item, a)
        self.meter(item, self.model.name, r.tokens_in, r.tokens_out, r.cost_usd)
        return a

    def meter(self, item: WorkItem, model: str, tokens_in: int, tokens_out: int, cost_usd: float | None) -> None:
        self.store.run("INSERT INTO meter (project,item_id,rung,avoided,model,tokens_in,tokens_out,cost_usd,saved_estimate,at) VALUES (?,?,'model',0,?,?,?,?,0,?)", item.project, item.id, model, tokens_in, tokens_out, cost_usd, now())

    def _remember(self, item: WorkItem, a: Answer) -> None:
        self.store.run("INSERT INTO answers VALUES (?,?,?,NULL,?) ON CONFLICT(project,q) DO UPDATE SET body=excluded.body, memory_id=NULL, at=excluded.at", item.project, norm(item.text), a.model_dump_json(), now())

    def _count(self, item: WorkItem, a: Answer) -> Answer:
        # Savings are an estimate: what a typical model call has really cost here so far. No calls yet means no claim.
        avg = self.store.one("SELECT avg(tokens_in+tokens_out) n FROM meter WHERE avoided=0")["n"] or 0
        self.store.run("INSERT INTO meter (project,item_id,rung,avoided,model,tokens_in,tokens_out,cost_usd,saved_estimate,at) VALUES (?,?,?,1,NULL,0,0,0,?,?)", item.project, item.id, a.rung, round(avg), now())
        return a

    def cost(self, project: str | None = None) -> dict:
        w, args = ("WHERE project=?", [self.store.project(project)["name"]]) if project else ("", [])
        t = self.store.one(f"SELECT count(*) answers, coalesce(sum(1-avoided),0) model_calls, coalesce(sum(avoided),0) calls_avoided, coalesce(sum(tokens_in),0) tokens_in, coalesce(sum(tokens_out),0) tokens_out, coalesce(sum(cost_usd),0) cost_usd, coalesce(sum(cost_usd IS NULL),0) calls_with_unknown_cost, coalesce(sum(saved_estimate),0) tokens_saved_estimate FROM meter {w}", *args)
        t["avoided_by"] = {r["rung"]: r["n"] for r in self.store.all(f"SELECT rung, count(*) n FROM meter {w} {'AND' if w else 'WHERE'} avoided=1 GROUP BY rung", *args)}
        t["corrections"] = self.store.one("SELECT count(*) n FROM corrections" + (" WHERE to_project=? OR from_project=?" if project else ""), *(args * 2))["n"]
        return t
