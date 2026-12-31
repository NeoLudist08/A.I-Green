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

    def chat(self, messages: list[dict]):
        """Yields text as it's written, then one Reply with the token counts."""
        # Ollama quietly drops the start of a prompt that's bigger than its window, so ask for a window that fits.
        need = sum(len(m["content"]) for m in messages) // 3 + 2048
        body = json.dumps({"model": self.name.split("/", 1)[1], "messages": messages, "stream": True, "options": {"num_ctx": max(4096, min(32768, need))}}).encode()
        req = urllib.request.Request(self.host + "/api/chat", body, {"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=max(self.timeout, 300)) as r:  # the first answer waits for the model to load
            for line in r:
                if not line.strip():
                    continue
                d = json.loads(line)
                if d.get("error"):
                    raise RuntimeError(d["error"])
                if bit := d.get("message", {}).get("content"):
                    yield bit
                if d.get("done"):
                    yield Reply("", d.get("prompt_eval_count", 0), d.get("eval_count", 0), 0.0)
                    return
        raise ConnectionError("the reply was cut off")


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

    def chat(self, messages: list[dict]):
        import litellm
        usage = None
        for part in litellm.completion(model=self.name, messages=messages, timeout=self.timeout, stream=True, stream_options={"include_usage": True}):
            usage = getattr(part, "usage", None) or usage
            if part.choices and (bit := part.choices[0].delta.content):
                yield bit
        if usage:
            try:
                cost = float(sum(litellm.cost_per_token(model=self.name, prompt_tokens=usage.prompt_tokens, completion_tokens=usage.completion_tokens)))
            except Exception:
                cost = None
            yield Reply("", usage.prompt_tokens, usage.completion_tokens, cost)


def ollama_host() -> str:
    host = os.environ.get("OLLAMA_HOST", "").strip() or "http://127.0.0.1:11434"
    return host if "://" in host else f"http://{host}"


def local_models() -> list[str]:
    """Models already on this computer, if Ollama is running."""
    try:
        with urllib.request.urlopen(ollama_host() + "/api/tags", timeout=2) as r:
            return [f"ollama/{m['name']}" for m in json.load(r).get("models", [])]
    except (OSError, ValueError, KeyError):
        return []


def from_env():
    """AI_GREEN_MODEL=ollama/llama3.2 for a local model, or any LiteLLM name. Empty means no model."""
    name = os.environ.get("AI_GREEN_MODEL", "").strip()
    if not name:
        return None
    return Ollama(name.split("/", 1)[1], ollama_host()) if name.startswith("ollama/") else LiteLLM(name)
