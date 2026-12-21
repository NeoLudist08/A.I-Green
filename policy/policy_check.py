#!/usr/bin/env python3
"""BDG Policy Bot for the AI GREEN repos.

Checks every push against BDG's build rules (see policy/POLICY.md).
- Fixes wording mistakes in docs by itself (safe, cannot break code).
- Everything else is reported with file, line and how to fix it, so the
  coding AI can fix it. Code is never rewritten by this bot.

Env:
  REPO_TIER = public | private
  AUTOFIX   = 1 to apply wording fixes
  BASE_SHA  = commit before this push (to see which files changed)
Writes POLICY_REPORT.md. Exit code 1 when any FAIL is found.
"""
import json, os, re, subprocess, sys
from pathlib import Path

TIER = os.environ.get("REPO_TIER", "public")
AUTOFIX = os.environ.get("AUTOFIX") == "1"
ROOT = Path(".")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__", ".pytest_cache"}
POLICY_PATHS = ("policy/", ".github/")
TEXT_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".md", ".mdx", ".txt", ".html", ".json",
            ".toml", ".yml", ".yaml", ".cfg", ".ini", ".sql", ".sh", ".env", ".example", ""}
DOC_EXT = {".md", ".mdx", ".txt", ".html"}
CODE_EXT = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs"}

fails, warns, fixed = [], [], []

def files():
    for p in ROOT.rglob("*"):
        if p.is_file() and not any(part in SKIP_DIRS for part in p.parts):
            if p.suffix.lower() in TEXT_EXT and p.stat().st_size < 2_000_000:
                yield p

def is_policy(p):
    s = p.as_posix()
    return any(s.startswith(x) for x in POLICY_PATHS) or s == "POLICY_REPORT.md"

def read(p):
    try:
        return p.read_text(encoding="utf-8")
    except Exception:
        return None

def fail(rule, where, msg, fix):
    fails.append((rule, where, msg, fix))

def warn(rule, where, msg, fix):
    warns.append((rule, where, msg, fix))

# ---------------- Rules ----------------
SECRET_PATTERNS = [
    (r"sk_live_[0-9A-Za-z]{10,}", "Stripe live secret key"),
    (r"rk_live_[0-9A-Za-z]{10,}", "Stripe restricted key"),
    (r"sk-(?:proj-|ant-)?[A-Za-z0-9_\-]{20,}", "AI provider API key"),
    (r"AKIA[0-9A-Z]{16}", "AWS access key"),
    (r"gh[pousr]_[A-Za-z0-9]{30,}", "GitHub token"),
    (r"github_pat_[A-Za-z0-9_]{30,}", "GitHub token"),
    (r"xox[baprs]-[A-Za-z0-9-]{10,}", "Slack token"),
    (r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", "private key"),
    (r"eyJhbGciOi[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}", "JWT / Supabase service key"),
]

CLAIMS = [
    (r"\bHIPAA[- ]compliant\b", "built to HIPAA controls"),
    (r"\bPCI(?:[- ]DSS)?[- ]compliant\b", "built to PCI DSS controls"),
    (r"\bSOC ?2[- ]compliant\b", "built to SOC 2 controls"),
    (r"\bunhackable\b", "hardened"),
    (r"\b100% (?:accurate|secure|safe|uptime)\b", None),
    (r"\bguaranteed? (?:security|protection|accuracy|secure)\b", None),
    (r"\bnever (?:makes mistakes|be hacked)\b", None),
]

# Watch-words for the paid layer come from a repository secret so the public
# repo never lists them. One per line or comma separated.
SHIELD_TERMS = [t.strip().lower() for t in re.split(r"[,\n]", os.environ.get("SHIELD_TERMS", "")) if t.strip()]
# Built-in watch-words, stored only as one-way fingerprints.
import hashlib
TERM_HASHES = {'13f493c6832ac5d8', '30fdd0e483726653', '40f5adffd50e49ad', '42db8acd02a317ee', '5009094b3aca6ee0', '5050c15f6e82b052', '5626cbd37ab858a4', '6094afe4bce50e56', '6abd0cd645865c54', '80cdd0d1b438c77e', 'a35cb8f8da183f1c', 'c026f9c477a0582b', 'c4076f53444b5e62', 'cb5999816b366c75', 'd92e90c3f9bcee1b'}

def hashed_hits(low):
    hits = []
    for ln, line in enumerate(low.split("\n"), 1):
        words = re.findall(r"[a-z]+", line)
        for n in (1, 2):
            for i in range(len(words) - n + 1):
                for phrase in (" ".join(words[i:i + n]), "".join(words[i:i + n])):
                    if hashlib.sha256(("bdg:" + phrase).encode()).hexdigest()[:16] in TERM_HASHES:
                        hits.append((ln, phrase))
    seen, out = set(), []
    for ln, ph in hits:
        if (ln, ph.replace(" ", "")) not in seen:
            seen.add((ln, ph.replace(" ", ""))); out.append((ln, ph))
    return out
SHIELD_IMPORTS = r"(?:^|\n)\s*(?:from|import)\s+(?:ai_green_shield|greenshield\.(?!hooks)|shield\.)|require\(['\"]ai-green-shield|from ['\"]ai-green-shield"

MONEY_FUNCS = r"(?:def|function|const|async function)\s+(\w*(?:transfer|payout|refund|send_money|create_payment|charge_card|move_funds|withdraw)\w*)"
ATTACK_TOOLS = r"\b(nmap|masscan|sqlmap|hydra|metasploit|msfconsole|nikto)\b"

def check_text_rules():
    for p in files():
        if is_policy(p):
            continue
        text = read(p)
        if text is None:
            continue
        rel = p.as_posix()
        lines = text.split("\n")

        # Secrets
        for pat, name in SECRET_PATTERNS:
            for m in re.finditer(pat, text):
                ln = text.count("\n", 0, m.start()) + 1
                fail("R1 Secrets", f"{rel}:{ln}", f"Looks like a real {name} is in the code.",
                     "Delete it, rotate the key right away (it is now exposed), and load it from an environment variable.")
        if p.name == ".env" or (p.name.startswith(".env.") and not p.name.endswith(".example")):
            fail("R1 Secrets", rel, "A .env file is committed.", "Remove it from git, add it to .gitignore, keep only .env.example with fake values.")

        # Claims we cannot prove
        new = text
        for pat, repl in CLAIMS:
            for m in list(re.finditer(pat, text, re.I)):
                ln = text.count("\n", 0, m.start()) + 1
                if repl and AUTOFIX and p.suffix.lower() in DOC_EXT:
                    fixed.append(f"{rel}:{ln} '{m.group(0)}' -> '{repl}'")
                else:
                    fail("R2 Claims", f"{rel}:{ln}", f"Unprovable claim: '{m.group(0)}'.",
                         f"Change it to '{repl}'." if repl else "Remove the claim or state the measured number with its test.")
            if repl and AUTOFIX and p.suffix.lower() in DOC_EXT:
                new = re.sub(pat, repl, new, flags=re.I)
        if new != text:
            p.write_text(new, encoding="utf-8")

        low = text.lower()
        # Public repo must not leak the paid security layer
        if TIER == "public":
            for ln, phrase in hashed_hits(low):
                fail("R3 Shield leak", f"{rel}:{ln}", f"Paid security detail '{phrase}' is in the PUBLIC repo.",
                     "Move this to the private ai-green-shield repo. The public repo may only mention the plugin hooks.")
            for term in SHIELD_TERMS:
                for m in re.finditer(re.escape(term), low):
                    ln = low.count("\n", 0, m.start()) + 1
                    fail("R3 Shield leak", f"{rel}:{ln}", f"Paid security detail '{term}' is in the PUBLIC repo.",
                         "Move this to the private ai-green-shield repo. The public repo may only mention the plugin hooks.")
            if p.suffix.lower() in CODE_EXT and re.search(SHIELD_IMPORTS, text):
                fail("R3 Shield leak", rel, "Public code imports the private shield.",
                     "The core must only call the plugin hooks; it must run with the shield absent.")

        if p.suffix.lower() in CODE_EXT:
            # Money moves need a human
            for m in re.finditer(MONEY_FUNCS, text, re.I):
                if "approv" not in low:
                    ln = text.count("\n", 0, m.start()) + 1
                    fail("R4 Money", f"{rel}:{ln}", f"'{m.group(1)}' can move money but this file has no human-approval check.",
                         "Require an explicit human approval, a spending limit and an audit record before the action runs.")
            # Attack tools outside sandbox/tests (no hack-back)
            if not re.search(r"(^|/)(sandbox|tests?)(/|$)", rel):
                for m in re.finditer(ATTACK_TOOLS, low):
                    ln = low.count("\n", 0, m.start()) + 1
                    fail("R5 Attack tools", f"{rel}:{ln}", f"'{m.group(1)}' used outside the sandbox.",
                         "Security testing tools may only run inside sandbox/ against an isolated copy. Never against outside systems.")
            # Stubs must be labelled
            for i, line in enumerate(lines, 1):
                if re.search(r"\b(TODO|FIXME|XXX)\b", line) and "NOT IMPLEMENTED" not in line:
                    warn("R6 Stubs", f"{rel}:{i}", "TODO without a NOT IMPLEMENTED label.", "Label it NOT IMPLEMENTED or finish it.")
                if re.search(r"raise NotImplementedError|throw new Error\(['\"]not implemented", line, re.I):
                    ctx = "\n".join(lines[max(0, i - 4):i + 1])
                    if "NOT IMPLEMENTED" not in ctx:
                        warn("R6 Stubs", f"{rel}:{i}", "Stub without the NOT IMPLEMENTED label.", "Add the label in a comment and in the docs.")

def check_pins():
    for p in list(ROOT.glob("**/requirements*.txt")):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        for i, line in enumerate(read(p).split("\n"), 1):
            s = line.split("#")[0].strip()
            if s and not s.startswith(("-", "git+")) and "==" not in s:
                fail("R7 Pinning", f"{p.as_posix()}:{i}", f"'{s}' is not pinned.", "Pin an exact version, e.g. package==1.2.3.")
    for p in ROOT.glob("**/pyproject.toml"):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        text = read(p)
        for block in re.findall(r"(?:dependencies|dev)\s*=\s*\[(.*?)\]", text, re.S):
            for dep in re.findall(r"['\"]([^'\"]+)['\"]", block):
                if "==" not in dep and not dep.startswith(("-e", "file:")):
                    fail("R7 Pinning", p.as_posix(), f"'{dep}' is not pinned.", "Pin an exact version with ==.")
    for p in ROOT.glob("**/package.json"):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        try:
            data = json.loads(read(p))
        except Exception:
            continue
        for sect in ("dependencies", "devDependencies"):
            for name, ver in (data.get(sect) or {}).items():
                if re.match(r"^[\^~*>]|latest", str(ver)):
                    fail("R7 Pinning", p.as_posix(), f"{name}@{ver} is not pinned.", "Use an exact version (no ^ or ~).")

def check_license_and_tests():
    code = [p for p in files() if p.suffix.lower() in CODE_EXT and not is_policy(p)]
    lic = next((p for p in ROOT.glob("LICENSE*")), None)
    lic_text = (read(lic) or "") if lic else ""
    if code:
        if TIER == "public" and "MIT License" not in lic_text:
            fail("R8 License", "LICENSE", "Public repo needs the MIT license.", "Add an MIT LICENSE file, copyright Business Data Gurus.")
        if TIER == "private" and "MIT License" in lic_text:
            fail("R8 License", "LICENSE", "The paid shield repo must NOT be MIT.", "Use a proprietary 'All rights reserved, Business Data Gurus' license.")
        py = [p for p in code if p.suffix == ".py"]
        tests = [p for p in py if re.match(r"test_.*\.py$|.*_test\.py$", p.name)]
        if py and not tests:
            fail("R9 Tests", "tests/", "There is Python code but no tests.", "Add pytest tests covering the acceptance tests in the build spec.")

def check_policy_tamper():
    base = os.environ.get("BASE_SHA", "")
    if not base or set(base) == {"0"}:
        return
    try:
        log = subprocess.run(["git", "log", "--format=%x00%an", "--name-only", f"{base}..HEAD", "--", *POLICY_PATHS],
                             capture_output=True, text=True, check=True).stdout
    except Exception:
        return
    touched = set()
    for chunk in log.split("\x00")[1:]:
        lines = [l for l in chunk.split("\n") if l.strip()]
        if lines and lines[0] != "BDG Policy Bot":
            touched.update(lines[1:])
    if touched:
        fail("R10 Policy files", ", ".join(sorted(touched)),
             "Someone other than the Policy Bot changed the policy bot or workflow files.",
             "Only Clay approves changes here. Revert these files; ask Clay if a rule needs to change.")

def run_tests():
    if not Path("pyproject.toml").exists() or not list(ROOT.glob("**/test_*.py")):
        return
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "--no-header", "-x"], capture_output=True, text=True)
    if r.returncode not in (0, 5):
        tail = "\n".join(r.stdout.strip().split("\n")[-15:])
        fail("R9 Tests", "pytest", "Tests are failing.", "Fix the code until all tests pass. Output:\n```\n" + tail + "\n```")

# ---------------- Run ----------------
check_text_rules()
check_pins()
check_license_and_tests()
check_policy_tamper()
if os.environ.get("RUN_TESTS") == "1":
    run_tests()

def table(items):
    out = []
    for rule, where, msg, fix in items:
        out.append(f"- **{rule}** — `{where}`\n  - Problem: {msg}\n  - Fix: {fix}")
    return "\n".join(out)

status = "FAIL" if fails else "PASS"
report = [f"# Policy check: {status} ({TIER} repo)", ""]
if fails:
    report += [f"## Must fix before this can ship ({len(fails)})", "", table(fails), ""]
if fixed:
    report += [f"## Fixed by the policy bot ({len(fixed)})", "", *[f"- {f}" for f in fixed], ""]
if warns:
    report += [f"## Should fix ({len(warns)})", "", table(warns[:50]), ""]
if not (fails or fixed or warns):
    report += ["Everything follows BDG's build rules.", ""]
report += ["---", "Rules: see `policy/POLICY.md`. Coding AI: fix the items above, push again, and do not edit `policy/` or `.github/`."]
Path("POLICY_REPORT.md").write_text("\n".join(report) + "\n", encoding="utf-8")
print("\n".join(report))
sys.exit(1 if fails else 0)
