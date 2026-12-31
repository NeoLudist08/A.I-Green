"""Everything is kept in one SQLite file. Every read that touches project content asks for the project by name."""
import json
import sqlite3
import threading

from .models import GreenError, WorkItem, now

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (name TEXT PRIMARY KEY, aliases TEXT NOT NULL DEFAULT '[]', keywords TEXT NOT NULL DEFAULT '[]', connectors TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS items (id TEXT PRIMARY KEY, project TEXT, status TEXT NOT NULL, priority INTEGER NOT NULL, same_key TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS learned (word TEXT NOT NULL, project TEXT NOT NULL, weight REAL NOT NULL, PRIMARY KEY (word, project));
CREATE TABLE IF NOT EXISTS corrections (id INTEGER PRIMARY KEY AUTOINCREMENT, item_id TEXT, from_project TEXT, to_project TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memory (id TEXT PRIMARY KEY, layer TEXT NOT NULL, project TEXT, topic TEXT NOT NULL, text TEXT NOT NULL, source TEXT, confidence REAL NOT NULL, access TEXT NOT NULL, expires_at TEXT, revisions TEXT NOT NULL DEFAULT '[]', updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS answers (project TEXT NOT NULL, q TEXT NOT NULL, body TEXT NOT NULL, memory_id TEXT, at TEXT NOT NULL, PRIMARY KEY (project, q));
CREATE TABLE IF NOT EXISTS meter (id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT, item_id TEXT, rung TEXT NOT NULL, avoided INTEGER NOT NULL, model TEXT, tokens_in INTEGER NOT NULL, tokens_out INTEGER NOT NULL, cost_usd REAL, saved_estimate INTEGER NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, title TEXT NOT NULL, project TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS turns (id TEXT PRIMARY KEY, chat_id TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS examples (id TEXT PRIMARY KEY, project TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, action TEXT NOT NULL, item_id TEXT, project TEXT, detail TEXT, at TEXT NOT NULL);
"""


class Store:
    def __init__(self, path: str = "ai_green.db"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.executescript(SCHEMA)

    def run(self, sql: str, *args) -> int:
        with self.lock, self.db:
            return self.db.execute(sql, args).rowcount

    def all(self, sql: str, *args) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql: str, *args) -> dict | None:
        rows = self.all(sql, *args)
        return rows[0] if rows else None

    # projects
    def add_project(self, name: str, aliases=(), keywords=(), connectors=()) -> None:
        name = name.strip()
        if not name:
            raise GreenError("A project needs a name. Type one and try again.")
        if self.one("SELECT 1 x FROM projects WHERE lower(name)=lower(?)", name):
            raise GreenError(f"There's already a project called {name}. Pick another name, or use that one.")
        self.run("INSERT INTO projects VALUES (?,?,?,?,?)", name, json.dumps(list(aliases)), json.dumps(list(keywords)), json.dumps(list(connectors)), now())

    def projects(self) -> list[dict]:
        return [{**p, **{k: json.loads(p[k]) for k in ("aliases", "keywords", "connectors")}} for p in self.all("SELECT * FROM projects ORDER BY name")]

    def project(self, name: str) -> dict:
        for p in self.projects():
            if name.lower() in (p["name"].lower(), *(a.lower() for a in p["aliases"])):
                return p
        raise GreenError(f"There's no project called {name}. Check the name, or add it first.")

    # work items
    def save(self, item: WorkItem, same_key: str) -> None:
        self.run("INSERT INTO items VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET project=excluded.project, status=excluded.status, priority=excluded.priority, body=excluded.body",
                 item.id, item.project, item.status.value, item.priority, same_key, item.model_dump_json(), item.created_at)

    def item(self, item_id: str) -> WorkItem:
        row = self.one("SELECT body FROM items WHERE id=?", item_id)
        if not row:
            raise GreenError("That work item isn't here. Use the list to find its id.")
        return WorkItem.model_validate_json(row["body"])

    def items(self, project: str | None = None, open_only: bool = True) -> list[WorkItem]:
        sql = "SELECT body FROM items WHERE 1=1" + (" AND status!='complete'" if open_only else "") + (" AND project=?" if project else "") + " ORDER BY priority, created_at, rowid"
        return [WorkItem.model_validate_json(r["body"]) for r in self.all(sql, *([project] if project else []))]

    def audit(self, action: str, item: WorkItem | None, detail: str = "") -> None:
        self.run("INSERT INTO audit (action,item_id,project,detail,at) VALUES (?,?,?,?,?)", action, item.id if item else None, item.project if item else None, detail[:500], now())
