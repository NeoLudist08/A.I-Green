"""Talking to AI models. AI GREEN works with none of these installed; it just asks you instead."""
import json
import os
import urllib.request
from dataclasses import dataclass


@dataclass
class Reply:
    text: str
    tokens_in: int
    tokens_out: int
    cost_usd: float | None = None


class Ollama:
    """A model running on your own computer."""

    def __init__(self, name: str, host: str = "http://127.0.0.1:11434", timeout: float = 60):
        self.name, self.host, self.timeout = f"ollama/{name}", host, timeout

    def ask(self, prompt: str) -> Reply:
        body = json.dumps({"model": self.name.split("/", 1)[1], "prompt": prompt, "stream": False}).encode()
        req = urllib.request.Request(self.host + "/api/generate", body, {"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            d = json.load(r)
        return Reply(d["response"], d.get("prompt_eval_count", 0), d.get("eval_count", 0), 0.0)


class LiteLLM:
    """Any paid provider. Needs the extra install: pip install -e ".[models]" and that provider's key in your environment."""

    def __init__(self, name: str, timeout: float = 60):
        self.name, self.timeout = name, timeout

    def ask(self, prompt: str) -> Reply:
        import litellm
        r = litellm.completion(model=self.name, messages=[{"role": "user", "content": prompt}], timeout=self.timeout)
        try:
            cost = float(litellm.completion_cost(r))
        except Exception:
            cost = None  # unknown price: say so rather than guess
        return Reply(r.choices[0].message.content or "", r.usage.prompt_tokens, r.usage.completion_tokens, cost)


def from_env():
    """AI_GREEN_MODEL=ollama/llama3.2 for a local model, or any LiteLLM name. Empty means no model."""
    name = os.environ.get("AI_GREEN_MODEL", "").strip()
    if not name:
        return None
    return Ollama(name.split("/", 1)[1], os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")) if name.startswith("ollama/") else LiteLLM(name)
