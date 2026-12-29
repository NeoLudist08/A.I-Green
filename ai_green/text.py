import re

STOP = set("a an and are as at be but by can could did do does for from get go had has have i if in into is it its just me my need of on or our out "
           "please should so some that the their them then there these they this to up us want was we were what when where which who why will with "
           "would you your how about also make look let".split())


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9'+.-]*[a-z0-9]|[a-z0-9]", text.lower())


def keys(text: str) -> set[str]:
    """The words that carry meaning, with simple endings trimmed so 'prices' matches 'price'."""
    out = set()
    for w in words(text):
        if w in STOP:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def norm(text: str) -> str:
    return " ".join(words(text))


# ---- is this the same question? ----
_ASKS = (("how many", r"\bhow many\b|\bwhat number\b"), ("how much", r"\bhow much\b"), ("how long", r"\bhow long\b|\bwhat(?:'s| is) the length\b"),
         ("when", r"\bwhen\b|\b(?:what|which) (?:date|day|time)\b"), ("where", r"\bwhere\b|\bwhat(?:'s| is) the location\b"),
         ("who", r"\bwho\b|\bwhose\b|\bwho's\b"), ("why", r"\bwhy\b"), ("how", r"\bhow\b"), ("what", r"\bwhat\b|\bwhich\b|\bwhat's\b"))
_EMPTY = set("a an the is are was were be been being am do does did has have had will would can could should to of for on in at by it its that this "
             "there we our us you your they their i me my please and what which when where who whose why how what's who's many much long date number".split())
_YES_NO = re.compile(r"\s*(?:is|are|was|were|do|does|did|has|have|had|will|would|can|could|should|may)\b", re.I)
_PAST = re.compile(r"\b(?:did|was|were|had|last|\w{3,}ed)\b", re.I)
_FUTURE = re.compile(r"\b(?:will|going to|next|upcoming)\b", re.I)


def _asks(text: str) -> str:
    kind = next((name for name, p in _ASKS if re.search(p, text, re.I)), "")
    return kind or ("yes or no" if _YES_NO.match(text) else "what")  # a plain label like "holiday hours" answers "what are the holiday hours?"


def _root(w: str) -> str:
    w = w.removesuffix("'s")
    for end in ("ing", "ed", "es", "s", "e"):
        if w.endswith(end) and len(w) - len(end) >= 3 and not w.endswith("ss"):
            return w[: -len(end)]
    return w


def _order(text: str) -> list[str]:
    return [_root(w) for w in words(text) if w not in _EMPTY]


def same_question(a: str, b: str) -> bool:
    """Strict on purpose. A missed reuse costs one model call; a wrong reuse gives a person a wrong answer."""
    if norm(a) == norm(b):
        return True
    if _asks(a) != _asks(b):  # when is not where
        return False
    if (_PAST.search(a) and _FUTURE.search(b)) or (_FUTURE.search(a) and _PAST.search(b)):  # did is not will
        return False
    if bool(re.search(r"\bfrom\b", a, re.I)) != bool(re.search(r"\bfrom\b", b, re.I)):  # a note from someone is not a note to them
        return False
    x, y = _order(a), _order(b)
    return bool(x) and x == y  # same words in the same order, so "Ann pays Bo" is not "Bo pays Ann"
