"""Examples for training your own model. Each one is a question and the answer you'd want your model to give."""
import json
import re
from uuid import uuid4

from .assistant import Assistant, Turn, stands_alone
from .models import GreenError, now

# A trained model can repeat anything it was trained on, so these never go in the file. It's a safety net, not a promise: read your examples too.
_PRIVATE = (("a password or code", r"\b(?:password|passcode|passphrase|pin (?:number|code)|(?:alarm|door|gate|garage|lock|security|wi-?fi) (?:code|key|pin))\b"),
            ("an email address", r"[\w.+-]+@[\w-]+\.\w+"),
            ("a phone, card or ID number", r"(?:\d[ ().-]{0,2}){7,}"),
            ("a street address", r"\b\d{1,5} (?:[NSEW]\.? )?(?:\w+ ){1,3}(?:street|st|avenue|ave|road|rd|drive|dr|lane|ln|court|ct|place|pl|boulevard|blvd|way|terrace)\b"))


def private(text: str) -> str:
    """What looks private in this text, in plain words, or nothing."""
    return next((name for name, p in _PRIVATE if re.search(p, text, re.I)), "")


class Training:
    def __init__(self, green: Assistant):
        self.green, self.store = green, green.store

    def add(self, question: str, answer: str, project: str) -> dict:
        question, answer, name = question.strip(), answer.strip(), self.store.project(project)["name"]
        if not question or not answer:
            raise GreenError("An example needs both a question and the answer you'd want.")
        if len(question) + len(answer) > 4000:
            raise GreenError("Keep each example under 4,000 characters. Shorter ones teach better.")
        if self.store.one("SELECT 1 x FROM examples WHERE project=? AND lower(question)=lower(?)", name, question):
            raise GreenError("You already have an example for that question. Delete it first, or ask it another way.")
        eid = uuid4().hex[:12]
        self.store.run("INSERT INTO examples VALUES (?,?,?,?,?)", eid, name, question, answer, now())
        return next(x for x in self.all(name) if x["id"] == eid)

    def delete(self, example_id: str) -> None:
        if not self.store.run("DELETE FROM examples WHERE id=?", example_id):
            raise GreenError("That example isn't here. If it came from a chat, delete the chat to remove it.")

    def all(self, project: str) -> list[dict]:
        """Ones you wrote, then chat answers you checked. left_out says why one won't be in the file."""
        name = self.store.project(project)["name"]
        out = [{"id": r["id"], "question": r["question"], "answer": r["answer"], "from": "you wrote it", "left_out": ""}
               for r in self.store.all("SELECT * FROM examples WHERE project=? ORDER BY rowid DESC", name)]
        have = {x["question"].lower() for x in out}
        rows = self.store.all("SELECT t.body FROM turns t JOIN chats c ON c.id=t.chat_id WHERE c.project=? ORDER BY t.chat_id, t.rowid", name)
        turns = [Turn.model_validate_json(r["body"]) for r in rows]
        for q, a in zip(turns, turns[1:]):
            if q.chat_id != a.chat_id or q.who != "you" or a.rung != "model" or not a.checked or q.files or not stands_alone(q.text) or q.text.lower() in have:
                continue
            have.add(q.text.lower())
            # Many paid providers don't allow their answers to be used to train another model.
            paid = "" if (a.model or "").startswith("ollama/") else "it came from a paid model. Check that provider's rules, then write your own version"
            out.append({"id": a.id, "question": q.text, "answer": a.text, "from": "a chat answer you checked", "left_out": paid})
        for x in out:
            if found := private(x["question"] + "\n" + x["answer"]):
                x["left_out"] = f"it looks like it has {found}"
            x["part"] = "test" if int(x["id"], 16) % 5 == 0 else "train"
        return out

    def file(self, project: str, part: str) -> str:
        """One example per line, in the chat format training tools read. About 1 in 5 is held back as a test the model never trains on."""
        rows = [x for x in self.all(project) if not x["left_out"] and x["part"] == part]
        if not rows:
            raise GreenError("There's nothing to put in that file yet. Add more examples first.")
        return "".join(json.dumps({"messages": [{"role": "user", "content": x["question"]}, {"role": "assistant", "content": x["answer"]}]}, ensure_ascii=False) + "\n" for x in rows)
