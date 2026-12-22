"""Matches a work item to a project you already have. When it isn't sure, it asks instead of guessing."""
import re

from .store import Store
from .text import keys, words

THRESHOLD = 0.6
_NEW = re.compile(r"\bnew (?:project|app|business|product|site|website)\b", re.I)


class Matcher:
    def __init__(self, store: Store, threshold: float = THRESHOLD):
        self.store, self.threshold = store, threshold

    def scores(self, text: str) -> dict[str, float]:
        spoken, k, out = " " + " ".join(words(text)) + " ", keys(text), {}
        for p in self.store.projects():
            if any(f" {' '.join(words(n))} " in spoken for n in (p["name"], *p["aliases"]) if words(n)):
                out[p["name"]] = 0.97
                continue
            hit = len(k & {x for w in p["keywords"] for x in keys(w)})
            score = 0.0 if not hit else min(0.9, 0.5 + 0.2 * hit)
            taught = sum(r["weight"] for r in self.store.all("SELECT word, weight FROM learned WHERE project=?", p["name"]) if r["word"] in k)
            out[p["name"]] = max(0.0, min(0.95, score + taught))
        return out

    def match(self, text: str, current: str | None = None) -> tuple[str | None, float, str]:
        """Returns (project, confidence, why). project is None when a person needs to pick."""
        s = sorted(self.scores(text).items(), key=lambda x: -x[1])
        top, second = (s[0] if s else (None, 0.0)), (s[1][1] if len(s) > 1 else 0.0)
        if top[1] >= self.threshold and top[1] - second >= 0.15:
            return top[0], round(top[1], 2), "matched"
        if top[1] >= self.threshold:
            close = " or ".join(n for n, v in s if top[1] - v < 0.15)
            return None, round(top[1], 2), f"This could be {close}. Which one is it for?"
        if _NEW.search(text):
            return None, 0.0, "new_project_candidate"
        if current and top[1] < 0.3:
            return current, 0.65, "same project as before"
        return None, round(top[1], 2), "Which project is this for?" if s else "Add a project first, then file this under it."

    def learn(self, text: str, wrong: str | None, right: str) -> None:
        for w in keys(text):
            self.store.run("INSERT INTO learned VALUES (?,?,0.35) ON CONFLICT(word,project) DO UPDATE SET weight=min(0.9, weight+0.2)", w, right)
            if wrong:
                self.store.run("INSERT INTO learned VALUES (?,?,-0.35) ON CONFLICT(word,project) DO UPDATE SET weight=max(-0.9, weight-0.2)", w, wrong)
