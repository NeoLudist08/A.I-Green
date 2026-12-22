"""Five layers of memory. A project can only ever load its own records, plus records marked for everyone."""
import json
from uuid import uuid4

from .models import GreenError, now
from .store import Store
from .text import norm, same

LAYERS = ("working", "session", "project", "knowledge", "learning")


class Memory:
    def __init__(self, store: Store):
        self.store = store

    def save(self, topic: str, text: str, project: str | None = None, layer: str = "project", source: str | None = None, confidence: float = 1.0,
             access: str = "project", expires_at: str | None = None) -> str:
        if layer not in LAYERS:
            raise GreenError(f"Memory has five layers: {', '.join(LAYERS)}. Pick one of those.")
        if access == "project" and not project:
            raise GreenError("Say which project this memory belongs to, or mark it for everyone.")
        old = self.store.one("SELECT * FROM memory WHERE layer=? AND project IS ? AND topic=?", layer, project, norm(topic))
        if old:
            rev = json.loads(old["revisions"]) + [{"text": old["text"], "source": old["source"], "until": now()}]
            self.store.run("UPDATE memory SET text=?, source=?, confidence=?, access=?, expires_at=?, revisions=?, updated_at=? WHERE id=?", text, source, confidence, access, expires_at, json.dumps(rev), now(), old["id"])
            self.store.run("DELETE FROM answers WHERE memory_id=?", old["id"])
            return old["id"]
        mid = uuid4().hex[:12]
        self.store.run("INSERT INTO memory VALUES (?,?,?,?,?,?,?,?,?,'[]',?)", mid, layer, project, norm(topic), text, source, confidence, access, expires_at, now())
        return mid

    def load(self, project: str | None) -> list[dict]:
        return self.store.all("SELECT * FROM memory WHERE (project IS ? OR access='everyone') AND (expires_at IS NULL OR expires_at>?) ORDER BY updated_at DESC", project, now())

    def find(self, question: str, project: str | None) -> dict | None:
        """Only a close match counts, and only a record that says where it came from."""
        best = max(((same(question, m["topic"]), m) for m in self.load(project) if m["source"] and m["confidence"] >= 0.7), key=lambda x: x[0], default=(0, None))
        return best[1] if best[0] >= 0.75 else None

    def delete(self, memory_id: str) -> None:
        m = self.store.one("SELECT * FROM memory WHERE id=?", memory_id)
        if not m:
            raise GreenError("That memory isn't here. It may already be deleted.")
        # Gone from every layer, with its old versions and any answer that used it.
        for x in self.store.all("SELECT id FROM memory WHERE project IS ? AND topic=?", m["project"], m["topic"]):
            self.store.run("DELETE FROM memory WHERE id=?", x["id"])
            self.store.run("DELETE FROM answers WHERE memory_id=?", x["id"])
