import json

import pytest
from fastapi.testclient import TestClient

from ai_green.api import make_app
from ai_green.assistant import Assistant
from ai_green.engine import Engine
from ai_green.models import GreenError
from ai_green.store import Store
from ai_green.training import Training, private
from tests.test_assistant import ChatModel, say


def setup(name="ollama/tiny"):
    m = ChatModel()
    m.name = name
    g = Assistant(Engine(Store(":memory:"), model=m, wait=0))
    return g, Training(g)


def test_write_download_and_delete():
    g, t = setup()
    g.store.add_project("Bakery")
    ids = [t.add(f"Question number {n}?", f"Answer {n}", "Everyday")["id"] for n in range(60)]
    t.add("Other project?", "Yes", "Bakery")
    train, test = (t.file("Everyday", p).splitlines() for p in ("train", "test"))
    assert len(train) + len(test) == 60 and len(train) > len(test) > 0 and not set(train) & set(test)
    assert [m["role"] for m in json.loads(train[0])["messages"]] == ["user", "assistant"]
    t.delete(ids[0])
    assert len(t.all("Everyday")) == 59
    for q, a in (("", "x"), ("x", " "), ("question NUMBER 5?", "again"), ("x", "y" * 4001)):
        with pytest.raises(GreenError):
            t.add(q, a, "Everyday")
    with pytest.raises(GreenError):
        t.delete("nope")


def test_only_checked_local_answers_are_used():
    for name, kept in (("ollama/tiny", True), ("paid/big", False)):
        g, t = setup(name)
        c = g.new_chat()["id"]
        first = say(g, c, "How do I clean a wood cutting board?")
        say(g, c, "What temperature is good for bread?")
        g.confirm(say(g, c, "Is it safe?")["id"], "asked")
        assert t.all("Everyday") == []
        g.confirm(first["id"], "tried it")
        [x] = t.all("Everyday")
        assert (x["left_out"] == "") is kept
        g.delete_chat(c)
        assert t.all("Everyday") == []


@pytest.mark.parametrize("text", ["The alarm code is on the fridge", "wifi password is oak", "Mail pat@example.com", "Call 202-555-0100", "Call (202) 555 0100", "We live at 12 Oak Tree Lane"])
def test_private_details_stay_out_of_the_file(text):
    g, t = setup()
    assert t.add("What should I know?", text, "Everyday")["left_out"]
    for part in ("train", "test"):
        with pytest.raises(GreenError):
            t.file("Everyday", part)


def test_ordinary_answers_are_not_flagged():
    for text in ("Trash goes out Tuesday night at 8.", "Bake at 350 for 45 minutes.", "Turn left, then take 2 steps down.", "Quiet time is 9 p.m. to 7 a.m."):
        assert private(text) == ""


def test_web():
    c = TestClient(make_app(Engine(Store(":memory:"))))
    for n in range(40):
        assert c.post("/examples", json={"question": f"Q{n} please?", "answer": "A", "project": "Everyday"}).status_code == 200
    r = c.get("/examples/train.jsonl", params={"project": "Everyday"})
    assert "train.jsonl" in r.headers["content-disposition"] and json.loads(r.text.splitlines()[0])
    assert c.get("/examples/other.jsonl", params={"project": "Everyday"}).status_code == 422
