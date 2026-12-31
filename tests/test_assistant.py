import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from ai_green.api import make_app
from ai_green.assistant import Assistant, File
from ai_green.engine import Engine
from ai_green.llm import Ollama, Reply, local_models
from ai_green.models import GreenError, Status
from ai_green.plugins import Plugin
from ai_green.store import Store


class ChatModel:
    name = "fake/chat"

    def __init__(self, bits=("Try ", "350."), fail=0, break_after=None):
        self.bits, self.fail, self.break_after, self.calls = bits, fail, break_after, []

    def chat(self, messages):
        self.calls.append(messages)
        if len(self.calls) <= self.fail:
            raise TimeoutError
        for n, b in enumerate(self.bits):
            if n == self.break_after:
                raise ConnectionError
            yield b
        yield Reply("", 40, 10, 0.001)


def green(model=None, **kw):
    e = Engine(Store(":memory:"), model=model, wait=0, **kw)
    e.store.add_project("Bakery", keywords=["oven"])
    e.store.add_project("Website", keywords=["logo"])
    return Assistant(e)


def say(a, cid, text, files=None):
    events = list(a.send(cid, text, files))
    return events[-1].get("turn") or events[-1]


def test_streams_saves_and_counts():
    a = green(m := ChatModel())
    c = a.new_chat("Bakery")
    events = list(a.send(c["id"], "How hot should the oven be?"))
    assert [x["text"] for x in events[:-1]] == ["Try ", "350."]
    t = events[-1]["turn"]
    assert (t["text"], t["rung"], t["checked"], t["tokens_in"]) == ("Try 350.", "model", False, 40)
    assert [x.who for x in a.turns(c["id"])] == ["you", "green"]
    assert a.chat(c["id"])["title"] == "How hot should the oven be?"
    assert a.e.cost()["model_calls"] == 1 and a.e.cost()["cost_usd"] == 0.001
    say(a, c["id"], "And for bread?")
    assert [x["role"] for x in m.calls[1]] == ["system", "user", "assistant", "user"]


def test_what_you_save_is_answered_without_a_model():
    a = green(m := ChatModel())
    c = a.new_chat()["id"]
    assert say(a, c, "Remember that the wifi name is Oak Street")["text"] == "Saved in Everyday."
    t = say(a, c, "What is the wifi name?")
    assert t["rung"] == "memory" and "Oak Street" in t["text"] and m.calls == []
    assert "used to say" in say(a, c, "remember the wifi name is Elm Street")["text"]
    assert "Elm Street" in say(a, c, "What do you remember?")["text"] and m.calls == []


def test_two_facts_about_one_person_are_both_kept():
    a = green()
    c = a.new_chat()["id"]
    say(a, c, "Remember that Ann is a baker")
    say(a, c, "Remember that Ann is on leave until May")
    assert len(a.facts("Everyday")) == 2


def test_projects_stay_apart_unless_you_say_everywhere():
    a = green(m := ChatModel())
    b, w = a.new_chat("Bakery")["id"], a.new_chat("Website")["id"]
    say(a, b, "Remember that the supplier phone is 555-0100")
    say(a, b, "Remember everywhere that my name is Pat")
    say(a, w, "Write a short hello")
    sent = json.dumps(m.calls[0])
    assert "555-0100" not in sent and "my name is Pat" in sent


def test_tasks_go_on_the_list():
    a = green(ChatModel())
    c = a.new_chat("Bakery")["id"]
    t = say(a, c, "Remind me to order flour")
    assert t["items"][0]["text"] == "order flour" and "don't send alarms" in t["text"]
    assert say(a, c, "add clean the oven to my list")["items"][0]["text"] == "clean the oven"
    assert "order flour" in say(a, c, "What tasks are left?")["text"]
    i = a.store.items("Bakery")[0]
    a.e.finish(i.id)
    assert i.id not in [x.id for x in a.store.items()]


def test_money_stops_and_needs_a_person():
    a = green(m := ChatModel())
    c = a.new_chat("Bakery")["id"]
    t = say(a, c, "Please pay the oven repair $400")
    i = t["items"][0]
    assert t["rung"] == "blocked" and m.calls == []
    with pytest.raises(GreenError, match="approve"):
        a.e.finish(i["id"])
    a.e.run(i["id"], "Pat")
    assert a.e.finish(i["id"]).status is Status.complete
    # Asking about money, or for help writing about it, is only talk.
    assert say(a, c, "Should I pay $400 for an oven repair?")["rung"] == "model"
    assert say(a, c, "Write a note asking a customer to pay their $300 bill")["rung"] == "model"


def test_checked_answers_are_reused_only_when_the_question_stands_alone():
    a = green(m := ChatModel())
    c = a.new_chat("Bakery")["id"]
    t = say(a, c, "How hot should the oven be?")
    with pytest.raises(GreenError):
        a.confirm(t["id"], " ")
    a.confirm(t["id"], "tested it")
    again = say(a, c, "how hot should the oven be")
    assert again["rung"] == "memory" and again["source"] == "tested it" and len(m.calls) == 1
    a.confirm(say(a, c, "Is it safe?")["id"], "asked")
    assert say(a, c, "Is it safe?")["rung"] == "model"


def test_a_failed_model_gives_the_message_back():
    a = green(ChatModel(fail=99))
    c = a.new_chat()["id"]
    assert "check that Ollama is open" in say(a, c, "Hello there friend")["error"]
    assert a.turns(c) == [] and a.chat(c)["title"] == "New chat" and a.e.cost()["model_calls"] == 0
    a = green(ChatModel(fail=1))
    assert say(a, a.new_chat()["id"], "Hello there friend")["text"] == "Try 350."


def test_cut_off_and_stopped_replies_are_marked():
    a = green(ChatModel(break_after=1))
    c = a.new_chat()["id"]
    t = say(a, c, "Hello there friend")
    assert t["text"] == "Try " and t["stopped"]
    with pytest.raises(GreenError, match="cut off"):
        a.confirm(t["id"], "looked")
    a = green(ChatModel())
    c = a.new_chat()["id"]
    s = a.send(c, "Hello there friend")
    next(s)
    s.close()
    assert a.turns(c)[1].stopped and a.e.cost()["calls_with_unknown_cost"] == 1


def test_no_model_says_so_and_stays_out_of_history():
    a = green()
    c = a.new_chat()["id"]
    assert say(a, c, "Tell me a joke")["rung"] == "none"
    a.e.model = m = ChatModel()
    say(a, c, "Tell me another joke")
    assert len(m.calls[0]) == 2


def test_files_limits_and_long_chats():
    a = green(m := ChatModel())
    c = a.new_chat()["id"]
    say(a, c, "Sum this up", [File(name="notes.txt", text="Flour is late.")])
    assert "Flour is late." in m.calls[0][-1]["content"]
    for bad in ("", "x" * 20_001):
        with pytest.raises(GreenError):
            a.send(c, bad)
    with pytest.raises(GreenError):
        a.send(c, "read", [File(name="big", text="x" * 30_001)])
    for n in range(5):
        say(a, c, f"Story {n} " + "word " * 900)
    assert sum(len(x["content"]) for x in m.calls[-1]) < 20_000 and "Story 4" in m.calls[-1][-1]["content"]


def test_add_on_cleans_every_part_of_what_is_sent():
    class P(Plugin):
        def on_model_call(self, ctx, model, payload):
            return payload.replace("555-0100", "[removed]")

    a = green(m := ChatModel(), plugins=[P()])
    c = a.new_chat()["id"]
    say(a, c, "Remember that the bank phone is 555-0100")
    say(a, c, "Write a line with 555-0100 in it")
    say(a, c, "Now shorter")
    assert "555-0100" not in json.dumps(m.calls)


@pytest.fixture
def ollama(monkeypatch):
    seen = {"bodies": [], "closed": False}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_): pass

        def do_GET(self):
            self.send_response(200); self.end_headers()
            self.wfile.write(json.dumps({"models": [{"name": "llama3.2:latest"}, {"name": "tiny:1b"}]}).encode())

        def do_POST(self):
            b = json.loads(self.rfile.read(int(self.headers["content-length"])))
            seen["bodies"].append(b)
            self.send_response(200); self.end_headers()
            slow = "slow" in b["messages"][-1]["content"]
            try:
                for w in ["Hi", " there"] + [" more"] * (200 if slow else 0):
                    self.wfile.write(json.dumps({"message": {"content": w}, "done": False}).encode() + b"\n"); self.wfile.flush()
                    time.sleep(0.02 if slow else 0)
                self.wfile.write(json.dumps({"message": {"content": ""}, "done": True, "prompt_eval_count": 7, "eval_count": 2}).encode() + b"\n")
            except OSError:
                seen["closed"] = True

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setenv("OLLAMA_HOST", f"127.0.0.1:{s.server_port}")
    yield seen
    s.shutdown()


def test_ollama_chat_and_model_list(ollama):
    assert local_models() == ["ollama/llama3.2:latest", "ollama/tiny:1b"]
    c = TestClient(make_app(Engine(Store(":memory:"))))
    assert c.get("/model").json()["name"] is None
    assert c.post("/model", json={"name": "ollama/tiny:1b"}).json()["name"] == "ollama/tiny:1b"
    assert "isn't on this computer" in c.post("/model", json={"name": "ollama/other"}).json()["error"]
    cid = c.post("/chats", json={}).json()["id"]
    events = [json.loads(x) for x in c.post(f"/chats/{cid}/send", json={"message": "Say hello please"}).text.splitlines()]
    assert events[-1]["turn"]["text"] == "Hi there" and events[-1]["turn"]["tokens_in"] == 7
    big = [{"role": "user", "content": "x" * 30_000}]
    list(Ollama("tiny:1b", f"http://{__import__('os').environ['OLLAMA_HOST']}").chat(big))
    assert ollama["bodies"][-1]["options"]["num_ctx"] > 10_000


def test_web_pages_chats_and_memory():
    c = TestClient(make_app(green().e))
    for path in ("/", "/app.js", "/style.css", "/icon.svg"):
        r = c.get(path)
        assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]
    cid = c.post("/chats", json={"project": "Bakery"}).json()["id"]
    c.post(f"/chats/{cid}/send", json={"message": "Remember that the oven tech is Lee"})
    assert len(c.get(f"/chats/{cid}").json()["turns"]) == 2 and c.get("/chats").json()[0]["id"] == cid
    m = c.get("/memory", params={"project": "Bakery"}).json()
    assert c.delete(f"/memory/{m[0]['id']}").json() == {"ok": True} and c.get("/memory", params={"project": "Bakery"}).json() == []
    assert c.post(f"/chats/{cid}/send", json={"message": " "}).status_code == 400
    c.delete(f"/chats/{cid}")
    assert c.get(f"/chats/{cid}").status_code == 400


def test_other_websites_cannot_use_it():
    c = TestClient(make_app(green().e))
    assert c.get("/chats", headers={"host": "evil.example"}).status_code == 400
    assert c.post("/chats", json={}, headers={"origin": "https://evil.example"}).status_code == 403
    assert c.post("/chats", json={}, headers={"origin": "http://testserver"}).status_code == 200


def test_first_message_on_a_new_install():
    c = TestClient(make_app(Engine(Store(":memory:"))))
    assert c.post("/chats", json={"project": "Everyday"}).json()["project"] == "Everyday"
    assert c.post("/chats", json={}).json()["project"] == "Everyday"
