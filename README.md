# AI GREEN

Your own AI assistant. Chat with it the way you think. It checks what it already knows before it spends money on an AI model, and it can split a messy message into separate pieces of work filed under the right project.

It runs on your own computer, keeps everything in one file, and works with no AI account at all.

## Start

You need Python 3.11 or newer.

```bash
git clone https://github.com/NeoLudist08/A.I-Green.git
cd A.I-Green
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
python -m ai_green --chat
```

Your browser opens the assistant. For full conversations, connect a model. A free one on your own computer: install [Ollama](https://ollama.com), run `ollama pull llama3.2`, and start AI GREEN again. It finds the model by itself.

## What you can say

- **Anything you'd ask an assistant.** Replies come from the model you picked, and each one says which model and how many tokens.
- **"Remember that the wifi name is Oak Street."** Ask for it later and no model is called. Say "remember everywhere that..." to use it in every project.
- **"Remind me to call the printer."** It goes on your Work list. AI GREEN doesn't send alarms.
- **Everything at once.** Press **Sort into work** and it's split into separate items.

You can also attach text, CSV, code and Markdown files, up to 30,000 characters. Each chat stays in one project. In a long chat only the most recent part (about 12,000 characters) goes to the model, so save anything that matters with "remember".

Chats and memory stay in one file on your computer, `ai_green.db`, which isn't encrypted. With an Ollama model on this computer, nothing is sent out. With a paid model, your messages and up to eight saved facts, best matches first, go to that provider.

The assistant can only write. It can't browse the web, send messages or change your files.

## Train your own model

Open **Work and memory**, then **Train**. Write questions with the answers you'd want. Answers you marked as checked are added too, if they came from a model on your own computer. Download the training file and use it in a tool such as Unsloth. Each line is one example in the common chat format, and about 1 in 5 is held back in a separate test file.

Examples that look like they hold a password, a code, a phone number or an address are left out of the file. That check is simple and can miss things, so read your examples before you train.

`house-bot/` has a five-step project: build and train a bot for your own house.

## In a terminal

`python -m ai_green` gives you the sorter without the browser:

```
project Bakery: cake, oven, frosting
project Website: homepage, logo, font
Order more frosting, and also change the logo on the homepage. What if we sold candles someday?
list
```

Type `help` for every command. `python -m ai_green --serve` starts the assistant and its web service without opening a browser. It has no sign-in, so it only answers your own computer. Don't put it on the internet.

## How it saves money

For each item, AI GREEN tries the cheapest source first and stops at the first good answer:

1. Memory you've trusted, with its source
2. A connected app, if that project is allowed to use it
3. An answer it already has
4. Simple rules, with no AI
5. An AI model, only if nothing else worked

The chat uses steps 1, 4 and 5. An answer from a model is marked **not checked yet** until you confirm it. `cost` shows the calls made, the calls avoided, and the tokens used. Saved tokens are an estimate based on what your own model calls have used so far.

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
| 3 | The assistant: streaming chat, saved chats, files, model picker, and Work, Memory and Cost panels | Working, with tests |
| 4 | Training examples: write, check, download | Working, with tests. The training itself runs in another tool |
| 5 | Security add-on (separate product) | Hooks only, in `ai_green/plugins.py` |
| 6 | Hosted version | NOT IMPLEMENTED |

No ready-made app connections ship yet. A connector is a Python function you pass in: `Engine(connectors={"notes": my_function})`. Splitting uses plain rules in English, so it will sometimes cut a sentence in the wrong place.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

MIT License. Made by Business Data Gurus.
