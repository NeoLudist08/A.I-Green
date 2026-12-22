from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, Field


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Status(str, Enum):
    ready = "ready"
    deferred = "deferred"
    running = "running"
    verify = "verify"
    complete = "complete"
    needs_input = "needs_input"


class Intent(str, Enum):
    question = "question"
    task = "task"
    idea = "idea"
    money = "money"
    note = "note"


class WorkItem(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex[:12])
    text: str
    project: str | None = None
    intent: Intent = Intent.note
    priority: int = 2  # 1 high, 2 normal, 3 low
    status: Status = Status.ready
    depends_on: list[str] = []
    confidence: float = 0.0
    created_at: str = Field(default_factory=now)
    note: str = ""  # plain English: why it's waiting, or what to do next


class Answer(BaseModel):
    text: str
    source: str | None = None
    rung: str  # memory, connector, reused, rules, model, blocked, none
    verified: bool = False
    model: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0


class GreenError(Exception):
    """An error a person can read: what went wrong and what to do next."""
