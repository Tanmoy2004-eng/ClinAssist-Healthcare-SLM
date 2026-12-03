"""Optional local-LLM English polish via Ollama on loopback. Output is ALWAYS validated; fallback = template."""
import json
import urllib.request
from urllib.parse import urlparse

from . import config

PROMPT = ("Rewrite the sentence below in plain, friendly English for a patient. Keep EVERY number, unit, drug name, "
          "frequency, route and duration exactly. Add nothing. Remove nothing. Output one sentence only.\n\nSentence: {s}")


def _loopback_ok():
    return urlparse(config.OLLAMA_URL).hostname in ("127.0.0.1", "localhost", "::1")


def available() -> bool:
    if not (config.LLM_ENABLED and _loopback_ok()):
        return False
    try:
        urllib.request.urlopen(config.OLLAMA_URL + "/api/tags", timeout=1).read()
        return True
    except Exception:
        return False


def polish(sentence: str):
    """Return candidate text or None. Caller must validate before use."""
    if not _loopback_ok():
        return None
    body = json.dumps({"model": config.OLLAMA_MODEL, "prompt": PROMPT.format(s=sentence), "stream": False,
                       "options": {"temperature": 0}}).encode()
    try:
        req = urllib.request.Request(config.OLLAMA_URL + "/api/generate", body, {"Content-Type": "application/json"})
        txt = json.loads(urllib.request.urlopen(req, timeout=60).read())["response"].strip()
        return txt if txt and "\n" not in txt else None
    except Exception:
        return None
