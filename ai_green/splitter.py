"""Smart Double Dutch: turns one fast message into separate work items. Rules only, no model call."""
import re

from .models import Intent, WorkItem

VERBS = ("add build call change check clean compare connect cook create cut delete design draft email explain figure file find finish fix "
         "get give go help keep launch list look make move open order organize pay plan post price print publish pull push put refund remind remove "
         "rename research review run save scan schedule search sell send set setup share show start stop summarize switch talk tell test text "
         "transfer turn update upload wire write").split()
_VERB = "|".join(VERBS)
_LEAD = r"(?:please |can you |could you |i need (?:you )?to |i want (?:you )?to |we need to |let's |go ahead and )?"
# Words people use when they jump to the next thought.
_JUMP = re.compile(
    r"\s*(?:,|;|-|\.)?\s*\b(?:oh,? and|oh yeah,?|and also|also|by the way|btw|another thing(?: is)?|one more thing|on another note|"
    r"next thing|plus|anyway|anyways|meanwhile)\b[\s,:]*", re.I)
_AND = re.compile(rf"\s*,?\s+\band (?={_LEAD}(?:{_VERB})\b)", re.I)
_THEN = re.compile(rf"\s*[,;.]?\s*\b(?:and )?(?:then|after that|once that's done|once that is done)\b[\s,]*(?={_LEAD}\w)", re.I)
_SENT = re.compile(r"(?<=[.!?])(?<![ap]\.m\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSt\.)(?<!\bMrs\.)\s+(?=[A-Z0-9\"'])|\n+")
_BULLET = re.compile(r"^\s*(?:[-*\u2022]|\d+[.)])\s+")
_FILLER = re.compile(r"^(?:so|okay|ok|um+|uh+|well|like|yeah|and|but|right)\b[\s,]+", re.I)
_MONEY = re.compile(r"\b(?:pay|refund|transfer|wire|charge|invoice|venmo|zelle|send)\b[^.?!]{0,60}(?:\$\s?\d|\b\d+(?:\.\d+)? ?(?:dollars|bucks|usd)\b|\bmoney\b)|\b(?:refund|wire)\b", re.I)
_IDEA = re.compile(r"\b(?:what if|idea|maybe we (?:could|should)|wouldn't it be|imagine|someday|down the road|eventually)\b", re.I)
_ASK = re.compile(r"\?\s*$|^(?:what|when|where|who|why|how|is|are|do|does|did|can|could|should|which|will|has|have)\b", re.I)
_DO = re.compile(rf"^{_LEAD}(?:{_VERB})\b", re.I)


def _clean(s: str) -> str:
    s = _BULLET.sub("", s).strip(" ,;-\u2014\t").rstrip(".")
    while True:
        t = _FILLER.sub("", s)
        if t == s or not t:
            return s
        s = t


def intent_of(text: str) -> Intent:
    if _MONEY.search(text) and not re.match(r"(?:what|when|how|did|who|why)\b", text, re.I):
        return Intent.money
    if _IDEA.search(text):
        return Intent.idea
    if re.match(r"(?:can|could|will|would) you\b", text, re.I) and re.search(rf"\byou (?:please )?(?:{_VERB})\b", text, re.I):
        return Intent.task
    if _ASK.search(text):
        return Intent.question
    return Intent.task if _DO.search(text) else Intent.note


def priority_of(text: str) -> int:
    if re.search(r"\b(?:urgent|asap|right now|right away|today|emergency|first thing|immediately)\b", text, re.I):
        return 1
    return 3 if re.search(r"\b(?:later|someday|eventually|no rush|whenever|down the road|low priority)\b", text, re.I) else 2


def split(message: str) -> list[WorkItem]:
    items: list[WorkItem] = []
    for sentence in _SENT.split(message.strip()):
        for part in _JUMP.split(sentence):
            for n, chunk in enumerate(_THEN.split(part)):
                for k, piece in enumerate(_AND.split(chunk)):
                    text = _clean(piece)
                    if not re.search(r"\w", text):
                        continue
                    # A scrap like "the blue one" belongs to the thought before it.
                    if items and len(text.split()) < 3 and not _ASK.search(text) and not _DO.search(text):
                        items[-1].text += ", " + text
                        continue
                    item = WorkItem(text=text, intent=intent_of(text), priority=priority_of(text))
                    if n and not k and items:
                        item.depends_on = [items[-1].id]
                    items.append(item)
    return items
