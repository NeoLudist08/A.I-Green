# Build and train your own house bot

The hands-on part of the Loud Library class. The bot runs on your own computer. You need [Ollama](https://ollama.com) and AI GREEN.

**1. Run a model.** `ollama pull llama3.2`, then `ollama run llama3.2`. Turn off the Wi-Fi and ask it something. It still answers.

**2. Give it a job.** Edit `Modelfile` in this folder, then:

```bash
ollama create house-bot -f Modelfile
ollama run house-bot
```

Facts that change, like trash day, belong in this file. You can fix them in a second.

**3. Write examples.** Start AI GREEN, open **Work and memory**, then **Train**. Write a question and the answer you'd want, in your own words. 100 is the least to train with. Training teaches how the bot talks. It's a poor place to keep facts.

**4. Train.** Download the training file and load it into [Unsloth Studio](https://unsloth.ai/docs/new/studio), which can train on your own computer. Pick a small model that has "instruct" in its name. Export it as GGUF, name the file `house-bot.gguf` and put it in this folder.

**5. Test it.** Switch the FROM line in `Modelfile`, run `ollama create house-bot -f Modelfile` again, and ask the questions in the test file. Your model never trained on those. Then pick `house-bot` under Model in AI GREEN.

**Never put these in an example:** passwords, door or alarm codes, your address, phone numbers, school names, or anything private about a person. A trained model can repeat what it learned.

Your trained model starts from someone else's open model, so keep that model's license with yours.
