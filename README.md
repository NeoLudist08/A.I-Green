# AI GREEN

Talk or type the way you think. AI GREEN splits a messy message into separate pieces of work, files each one under the right project, and answers from what it already knows before it spends money on an AI model.

It runs on your own computer, keeps everything in one file, and works with no AI account at all.

## Start

You need Python 3.11 or newer.

```bash
git clone https://github.com/NeoLudist08/A.I-Green.git
cd A.I-Green
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
python -m ai_green
```

Then try:

```
project Bakery: cake, oven, frosting
project Website: homepage, logo, font
Order more frosting, and also change the logo on the homepage. What if we sold candles someday?
list
```

Type `help` for every command. For the web service, run `python -m ai_green --serve` and open http://127.0.0.1:8420/docs. It has no sign-in, so it only answers your own computer. Don't put it on the internet.

## How it saves money

For each item, AI GREEN tries the cheapest source first and stops at the first good answer:

1. Memory you've trusted, with its source
2. A connected app, if that project is allowed to use it
3. An answer it already has
4. Simple rules, with no AI
5. An AI model, only if nothing else worked

An answer from a model is marked **not checked yet** until you confirm it. `cost` shows the calls made, the calls avoided, and the tokens used. Saved tokens are an estimate based on what your own model calls have used so far.

## Rules it keeps

- **It asks when it isn't sure.** Below 60% confidence, or when two projects are close, it asks which one you mean. When you correct it, it counts that and uses it next time.
- **It reuses an answer only for the same question.** "When" isn't "where", and "Ann pays Bo" isn't "Bo pays Ann". It misses many reworded questions on purpose, because asking again is cheaper than being wrong. See `benchmarks/`.
- **Projects don't mix.** One project never sees another's memory or answers unless you mark that memory for everyone.
- **It never moves money.** Those items stop until a person approves, and then the person does it. Every try is written down.
- **Nothing gets lost.** Off-topic ideas are saved for later. `resume NAME` brings a project back.
- **Deleted means deleted.** Removing a memory also removes its old versions and any answer that used it.

## Using an AI model

Copy the settings you want from `.env.example` into your environment. `AI_GREEN_MODEL=ollama/llama3.2` uses a free model on your own computer. For a paid model, run `pip install -e ".[models]"` and set that provider's key yourself.

## What's done

| Phase | What | Status |
|---|---|---|
| 1 | Splitting, projects, queue, cheapest-first answers, cost meter, command line, local web service | Working, with tests |
| 2 | Memory: five layers, sources, expiry, history, delete | Storage and rules working. Summaries are NOT IMPLEMENTED |
| 3 | Chat and dashboard screens | NOT IMPLEMENTED |
| 4 | Security add-on (separate product) | Hooks only, in `ai_green/plugins.py` |
| 5 | Hosted version | NOT IMPLEMENTED |

No ready-made app connections ship yet. A connector is a Python function you pass in: `Engine(connectors={"notes": my_function})`. Splitting uses plain rules in English, so it will sometimes cut a sentence in the wrong place.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

MIT License. Made by Business Data Gurus.
