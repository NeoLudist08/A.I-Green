# Does it reuse the right answer?

Run `python benchmarks/reuse_test.py`. It uses made-up meeting questions and calls no AI model, so it measures whether reuse is correct, not tokens or cost.

The first set exposed the flaw. The new set was written before the fix was coded.

| 20 of each | First set, before | First set, after | New set, before | New set, after |
|---|---|---|---|---|
| Exact repeat reused | 20 | 20 | 20 | 20 |
| Reworded reused | 5 | 7 | 8 | 7 |
| Lookalike refused | 18 | 20 | 13 | 20 |
