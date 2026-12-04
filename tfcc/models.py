"""Local language-model adapters for the polish step.

Both adapters are callables `model(prompt, text) -> str`, as tfcc.polish expects.
By default they refuse any host other than localhost, so transcripts stay on your
machine. Set allow_remote=True only if you have decided otherwise.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from .web_access import TransientError

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class RemoteModelRefused(Exception):
    pass


def _check_host(url: str, allow_remote: bool) -> None:
    host = urllib.parse.urlsplit(url).hostname or ""
    if not allow_remote and host not in LOCAL_HOSTS:
        raise RemoteModelRefused(
            f"{host} is not localhost. Transcripts would leave this machine. "
            "Set allow_remote_models = true in config if that is intended.")


def _post_json(url: str, payload: dict, timeout: float) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError) as exc:
        raise TransientError(f"model server not reachable: {exc}") from exc


class OllamaModel:
    """Ollama's /api/generate endpoint. Run `ollama serve` and pull a model first."""

    def __init__(self, model: str, url: str = "http://localhost:11434", *,
                 allow_remote: bool = False, timeout: float = 120.0, post=None):
        _check_host(url, allow_remote)
        self.name = f"ollama:{model}"
        self.model = model
        self.url = url.rstrip("/") + "/api/generate"
        self.timeout = timeout
        self._post = post or _post_json

    def __call__(self, prompt: str, text: str) -> str:
        payload = {
            "model": self.model,
            "prompt": f"{prompt}\n\n{text}",
            "stream": False,
            "options": {"temperature": 0},
        }
        data = self._post(self.url, payload, self.timeout)
        if "response" not in data:
            raise TransientError(f"unexpected reply from model server: {str(data)[:120]}")
        return str(data["response"]).strip()


class OllamaEmbedder:
    """Ollama's embedding endpoint (/api/embed). Same localhost-only rule as OllamaModel."""

    def __init__(self, model: str, url: str = "http://localhost:11434", *,
                 allow_remote: bool = False, timeout: float = 60.0, post=None):
        _check_host(url, allow_remote)
        self.name = f"ollama-embed:{model}"
        self.model = model
        self.url = url.rstrip("/") + "/api/embed"
        self.timeout = timeout
        self._post = post or _post_json

    def __call__(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts. Returns one vector per input."""
        payload = {"model": self.model, "input": texts}
        data = self._post(self.url, payload, self.timeout)
        vectors = data.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise TransientError(f"unexpected reply from embed endpoint: {str(data)[:120]}")
        return [list(map(float, v)) for v in vectors]
