# BDG build rules — checked on every push by the Policy Bot

The Policy Bot runs on every push and pull request. It fixes wording in docs by itself,
and lists everything else in `POLICY_REPORT.md` and a GitHub issue so the coding AI can fix it.
It never rewrites code.

**Coding AI: never edit anything in `policy/` or `.github/`.** Only Clay changes the rules.

| Rule | What it checks | Bot fixes it? |
|---|---|---|
| R1 Secrets | No real keys, tokens, private keys or `.env` files in git | No — rotate the key |
| R2 Claims | No "HIPAA/PCI/SOC 2 compliant", "unhackable", "100% accurate", "guaranteed" | Yes in docs; code is flagged |
| R3 Shield leak | Public repo has no paid security-layer details and never imports the private repo | No |
| R4 Money | Any code that can move money has a human-approval check | No |
| R5 Attack tools | Security tools only inside `sandbox/` or `tests/`; no hack-back | No |
| R6 Stubs | Unfinished work is labeled `NOT IMPLEMENTED` | No (warning) |
| R7 Pinning | Every dependency pinned to an exact version | No |
| R8 License | Public repo is MIT; shield repo is proprietary | No |
| R9 Tests | Code has tests, and the tests pass | No |
| R10 Policy files | The coding AI did not change these rules or the bot | No — Clay reviews |

Wording the bot uses: "built to HIPAA controls", "built to PCI DSS controls", "built to SOC 2 controls".
