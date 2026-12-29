"""Does AI GREEN reuse the right saved answer? Made-up meetings, no AI model called. Run: python reuse_test.py"""
import collections
from ai_green.engine import Engine
from ai_green.llm import Reply
from ai_green.models import Intent, WorkItem
from ai_green.store import Store
from first_questions import R as FIRST
from new_questions import R as NEW


class Stub:
    name = "stub"

    def ask(self, prompt):
        return Reply("MODEL", 0, 0, 0.0)


for label, rows in (("FIRST SET", FIRST), ("NEW SET", NEW)):
    right, wrong, missed = collections.Counter(), [], []
    for saved, answer, reworded, lookalike in rows:
        for kind, asked in (("exact", saved), ("reworded", reworded), ("lookalike", lookalike)):
            e = Engine(Store(":memory:"), model=Stub())
            e.store.add_project("Notes")
            e.memory.save(saved, answer, "Notes", "knowledge", source="meeting note")
            item = WorkItem(text=asked, project="Notes", intent=Intent.question, confidence=1)
            e._save(item)
            reused = e.run(item.id).rung == "memory"
            right[kind] += reused == (kind != "lookalike")
            if kind == "lookalike" and reused:
                wrong.append((saved, asked))
            if kind == "reworded" and not reused:
                missed.append(asked)
    print(label, dict(right), "out of", len(rows), "each")
    for w in wrong:
        print("  WRONG REUSE:", *w)
    for m in missed:
        print("  missed:", m)
