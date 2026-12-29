import threading

import pytest
from fastapi.testclient import TestClient

from ai_green.__main__ import handle
from ai_green.api import make_app
from ai_green.engine import Engine
from ai_green.llm import Reply
from ai_green.models import GreenError, Intent, Status
from ai_green.plugins import Blocked, Plugin
from ai_green.splitter import split
from ai_green.store import Store


class FakeModel:
    name = "fake/small"

    def __init__(self, fail=0, text="Try 350 degrees."):
        self.calls, self.fail, self.text, self.prompts = 0, fail, text, []

    def ask(self, prompt):
        self.calls += 1
        self.prompts.append(prompt)
        if self.calls <= self.fail:
            raise TimeoutError
        return Reply(self.text, 40, 10, 0.001)


def engine(**kw):
    e = Engine(Store(":memory:"), wait=0, **kw)
    e.store.add_project("Bakery", keywords=["cake", "oven", "frosting"], connectors=["notes"])
    e.store.add_project("Website", aliases=["the site"], keywords=["homepage", "logo", "font"])
    return e


def one(e, text, project="Bakery"):
    return e.take(text, project)[0]


def test_three_ideas_split():
    got = split("Order more frosting, and also change the logo on the homepage. What if we sold candles someday?")
    assert [i.text for i in got] == ["Order more frosting", "change the logo on the homepage", "What if we sold candles someday?"]
    assert [i.intent for i in got] == [Intent.task, Intent.task, Intent.idea]


def test_ordinary_and_does_not_split():
    assert len(split("Order salt and pepper for the kitchen")) == 1
    assert len(split("Fix the oven and order more flour")) == 2


def test_then_means_wait_for_the_first():
    a, b = split("Fix the oven, then bake the test cake")
    assert b.depends_on == [a.id] and a.depends_on == []


def test_short_forms_do_not_split():
    assert len(split("The oven man comes at 5 p.m. Tuesday with Dr. Lee")) == 1


def test_empty_and_odd_messages():
    assert split("...") == []
    with pytest.raises(GreenError):
        engine().take("   ")


def test_each_piece_goes_to_its_project():
    a, b = engine().take("Order more frosting, and also change the logo on the homepage right away")
    assert (a.project, b.project) == ("Bakery", "Website")
    assert a.status is Status.ready and b.priority == 1


def test_off_topic_idea_is_saved_and_comes_back():
    e = engine()
    items = e.take("Fix the oven. Also change the homepage font", "Bakery")
    assert items[1].project == "Website" and items[1].status is Status.deferred
    assert [i.text for i in e.resume("the site")["deferred"]] == ["change the homepage font"]


def test_asks_when_unsure():
    e = engine()
    i = e.take("Call the plumber")[0]
    assert i.project is None and i.status is Status.needs_input and "Which project" in i.note
    assert e.take("Put the cake on the homepage")[0].project is None
    assert "new project" in e.take("Start a new project for candles")[0].note


def test_wrong_guess_is_corrected_counted_and_learned():
    e = engine()
    i = e.take("Order sprinkles for the cake")[0]
    assert i.project == "Bakery"
    e.correct(i.id, "Website")
    assert e.store.item(i.id).project == "Website" and e.cost()["corrections"] == 1
    j = e.take("Call the plumber")[0]
    e.correct(j.id, "Bakery")
    assert e.store.item(j.id).status is Status.ready
    assert e.take("Email the plumber")[0].project is None or e.matcher.scores("plumber")["Bakery"] > 0


def test_no_cross_project_information():
    m = FakeModel()
    e = engine(model=m)
    e.memory.save("supplier phone number", "555-0100", "Bakery", source="receipt")
    a = e.run(one(e, "What is the supplier phone number?", "Website").id)
    assert a.rung == "model" and "555-0100" not in m.prompts[0]
    assert e.run(one(e, "What is the supplier phone number?", "Bakery").id).text == "555-0100"


def test_same_question_twice_uses_no_second_call():
    m = FakeModel()
    e = engine(model=m)
    first = e.run(one(e, "How hot should the oven be?").id)
    assert first.rung == "model" and not first.verified
    i = e.store.items("Bakery")[0]
    e.confirm(i.id, "tested it")
    again = e.run(one(e, "how hot should the oven be").id)
    assert again.text == first.text and again.verified and m.calls == 1
    c = e.cost()
    assert (c["model_calls"], c["calls_avoided"], c["tokens_in"], c["tokens_saved_estimate"]) == (1, 1, 40, 50)


def test_unsourced_answer_waits_to_be_checked():
    e = engine(model=FakeModel())
    i = one(e, "How hot should the oven be?")
    e.run(i.id)
    assert e.store.item(i.id).status is Status.verify
    e.memory.save("best flour brand", "Acme", "Bakery")  # no source: never trusted as an answer
    assert e.run(one(e, "What is the best flour brand?").id).rung == "model"


def test_model_failure_retries_then_says_so():
    e = engine(model=FakeModel(fail=1))
    assert e.run(one(e, "How hot should the oven be?").id).rung == "model"
    e = engine(model=FakeModel(fail=99))
    i = one(e, "How hot should the oven be?")
    a = e.run(i.id)
    assert "Try again" in a.text and e.model.calls == 3
    assert e.store.item(i.id).status is Status.needs_input
    assert e.cost()["model_calls"] == 0


def test_works_with_no_model():
    e = engine()
    assert e.run(one(e, "The oven runs ten degrees hot").id).verified
    assert e.run(one(e, "Order more frosting").id).rung == "none"
    a = e.run(one(e, "What tasks are left?").id)
    assert a.verified and "Order more frosting" in a.text
    assert e.run(one(e, "What time do we open the oven next?").id).rung == "none"


@pytest.mark.parametrize("text", ["Pay the oven repair $400", "Send $50 to the frosting supplier", "Refund the cake customer", "Can you wire 500 dollars to the cake supplier"])
def test_money_needs_a_person(text):
    e = engine(model=FakeModel())
    i = one(e, text)
    assert i.intent is Intent.money and i.status is Status.needs_input
    assert e.run(i.id).rung == "blocked" and e.model.calls == 0
    e.run(i.id, approved_by="Pat")
    assert e.store.item(i.id).status is Status.verify
    assert [a["action"] for a in e.store.all("SELECT action FROM audit")] == ["money_blocked", "money_approved"]


def test_connector_permission_and_failure():
    seen = []

    def notes(q, project):
        seen.append(project)
        return "Tuesday"

    e = engine(connectors={"notes": notes})
    assert e.run(one(e, "When does the oven tech come?").id).source == "notes"
    e.run(one(e, "When does the logo designer come?", "Website").id)
    assert seen == ["Bakery"]  # Website was never given that connection

    def down(q, project):
        raise ConnectionError

    e = engine(connectors={"notes": down})
    i = one(e, "When does the oven tech come?")
    assert "try again" in e.run(i.id).text
    assert e.store.all("SELECT 1 FROM audit WHERE action='connector_failed'")
    e.connectors["notes"] = notes
    assert e.run(i.id).text == "Tuesday"


def test_deleted_memory_is_gone_everywhere():
    e = engine(model=FakeModel(text="Acme"))
    i = one(e, "Which flour is best?")
    e.run(i.id)
    e.confirm(i.id, "asked the baker")
    mid = e.store.one("SELECT id FROM memory")["id"]
    e.memory.save("Which flour is best?", "Zenith", "Bakery", "knowledge", "new test")
    e.memory.delete(mid)
    for t in ("memory", "answers"):
        assert e.store.all(f"SELECT * FROM {t}") == []
    assert e.run(one(e, "Which flour is best?").id).rung == "model"


def test_expired_memory_is_not_used():
    e = engine()
    e.memory.save("holiday hours", "9 to 5", "Bakery", source="sign", expires_at="2020-01-01T00:00:00+00:00")
    assert e.memory.find("What are the holiday hours?", "Bakery") is None


def test_changed_memory_keeps_its_history():
    e = engine()
    a = e.memory.save("holiday hours", "9 to 5", "Bakery", source="sign")
    assert e.memory.save("holiday hours", "9 to 3", "Bakery", source="new sign") == a
    assert "9 to 5" in e.store.one("SELECT revisions FROM memory")["revisions"]


def test_same_task_is_kept_and_run_once():
    m = FakeModel()
    e = engine(model=m)
    a, b = one(e, "Order more frosting"), one(e, "order more frosting!")
    assert a.id == b.id and len(e.store.items()) == 1
    results = []

    def go():
        try:
            results.append(e.run(a.id))
        except GreenError:
            results.append(None)

    ts = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert m.calls == 1


def test_second_step_waits():
    e = engine()
    a, b = e.take("The oven is fixed, then order more frosting", "Bakery")
    with pytest.raises(GreenError, match="finish first"):
        e.run(b.id)
    e.run(a.id)
    e.run(b.id)


def test_plugin_can_block_and_clean():
    class P(Plugin):
        def before_request(self, ctx, message):
            if "secret" in message:
                raise Blocked("Not allowed.")

        def on_model_call(self, ctx, model, payload):
            return payload.replace("555-0100", "[removed]")

    m = FakeModel()
    e = engine(model=m, plugins=[P()])
    with pytest.raises(Blocked):
        e.take("secret plan")
    e.run(one(e, "Who has the number 555-0100?").id)
    assert "555-0100" not in m.prompts[0] and "[removed]" in m.prompts[0]


def test_work_survives_a_restart(tmp_path):
    path = str(tmp_path / "x.db")
    e = Engine(Store(path))
    e.store.add_project("Bakery", keywords=["oven"])
    e.take("Fix the oven")
    assert Engine(Store(path)).store.items()[0].text == "Fix the oven"


def test_web_service():
    c = TestClient(make_app(Engine(Store(":memory:"))))
    assert c.post("/projects", json={"name": "Bakery", "keywords": ["oven"]}).json() == {"ok": True}
    item = c.post("/message", json={"message": "Fix the oven"}).json()[0]
    assert item["project"] == "Bakery"
    assert c.post(f"/items/{item['id']}/run", json={}).json()["rung"] == "none"
    r = c.get("/resume/Nope")
    assert r.status_code == 400 and "no project called Nope" in r.json()["error"]
    assert c.get("/cost").json()["model_calls"] == 0


def test_command_line(capsys):
    e = Engine(Store(":memory:"))
    assert handle(e, "project Bakery: oven", None) == "Bakery"
    handle(e, "Fix the oven and order more flour", "Bakery")
    handle(e, "list", "Bakery")
    assert "order more flour" in capsys.readouterr().out


@pytest.mark.parametrize("saved,asked", [
    ("Where is the workshop being held?", "When is the workshop being held?"),
    ("Did Ann pay Bo?", "Did Bo pay Ann?"),
    ("When did Bo sign?", "When will Bo sign?"),
    ("What email did we get from Bo?", "What email did we send to Bo?"),
    ("What did Bo agree?", "Did Bo agree?"),
    ("How many cakes does Bo need?", "How many cakes does Bo have today?"),
])
def test_a_lookalike_question_never_reuses_the_answer(saved, asked):
    e = engine()
    e.memory.save(saved, "WRONG", "Bakery", source="note")
    assert e.memory.find(saved, "Bakery") and e.memory.find(asked, "Bakery") is None


def test_small_wording_changes_still_reuse_the_answer():
    e = engine()
    e.memory.save("Who is presenting to Bo on Thursday?", "Lee", "Bakery", source="note")
    assert e.memory.find("Who presents to Bo on Thursday?", "Bakery")["text"] == "Lee"
