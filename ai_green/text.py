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


def same(a: str, b: str) -> float:
    x, y = keys(a), keys(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def norm(text: str) -> str:
    return " ".join(words(text))
