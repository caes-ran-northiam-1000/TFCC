"""JSON-backed settings. Never contains API keys (see secrets.py)."""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any, Callable

PROVIDER_ORDER = ["openai", "anthropic", "gemini", "ollama"]

PROVIDER_LABELS = {
    "openai": "OpenAI (GPT)",
    "anthropic": "Anthropic (Claude)",
    "gemini": "Google (Gemini)",
    "ollama": "Ollama (local)",
}

# Used only until the live model list has been fetched ("Fetch models" in Settings).
FALLBACK_MODELS = {
    "openai": ["gpt-4.1-mini", "gpt-4o", "gpt-4o-mini"],
    "anthropic": ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"],
    "gemini": ["gemini-2.5-flash", "gemini-2.5-pro"],
    "ollama": ["llama3.1", "qwen2.5"],
}

DEFAULT_CONFIG: dict[str, Any] = {
    "version": 1,
    "engine": {"provider": "", "model": ""},
    "providers": {
        "openai": {"base_url": "https://api.openai.com/v1", "models": [], "default_model": ""},
        "anthropic": {"base_url": "https://api.anthropic.com/v1", "models": [], "default_model": ""},
        "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta", "models": [], "default_model": ""},
        "ollama": {"base_url": "http://localhost:11434", "models": [], "default_model": ""},
    },
    "generation": {"temperature": 0.4, "max_tokens": 4096, "timeout_s": 120, "max_tool_steps": 12},
    "style": "",            # empty -> prompts.DEFAULT_STYLE
    "edit_scope": "light",  # flag | light | moderate | heavy
    "editor": {
        "insert_prompt": True,      # write the user's prompt into the note
        "insert_reply": True,       # write the AI's reply into the note
        "insert_at": "end",         # end | cursor (after the caret's paragraph)
        "confirm": "destructive",   # never | destructive | always
        "context_chars": 120000,
        "append_prompt": True,
        "append_reply": True,
        "prompt_label": "**You**",
        "reply_label": "**AI**",
    },
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


class ConfigStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._listeners: list[Callable[[], None]] = []
        self.data: dict[str, Any] = self._load()

    # -- persistence ---------------------------------------------------
    def _load(self) -> dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return _merge(DEFAULT_CONFIG, raw)
        except FileNotFoundError:
            pass
        except Exception:
            try:  # keep the unreadable file around instead of silently losing it
                self.path.replace(self.path.with_suffix(".json.bak"))
            except OSError:
                pass
        return copy.deepcopy(DEFAULT_CONFIG)

    def save(self) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)
        self._notify()

    # -- access ----------------------------------------------------------
    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted: str, value: Any, save: bool = True) -> None:
        with self._lock:
            node = self.data
            parts = dotted.split(".")
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value
        if save:
            self.save()

    def update(self, values: dict[str, Any]) -> None:
        """Set many dotted keys, then save once."""
        for key, value in values.items():
            self.set(key, value, save=False)
        self.save()

    # -- observers -------------------------------------------------------
    def subscribe(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(callback)
        return lambda: self._listeners.remove(callback) if callback in self._listeners else None

    def _notify(self) -> None:
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:
                pass
