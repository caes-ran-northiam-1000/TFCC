"""Chat history storage: one JSON file per conversation plus an index."""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Callable


def _now() -> float:
    return time.time()


class ConversationStore:
    NOTES_ID = "notes-editor"  # the editor composer mirrors its exchanges into this thread

    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._listeners: list[Callable[[], None]] = []

    # -- plumbing --------------------------------------------------------
    def _path(self, conv_id: str) -> Path:
        safe = "".join(c for c in conv_id if c.isalnum() or c in "-_")
        return self.dir / f"{safe}.json"

    def _write(self, conv: dict) -> None:
        path = self._path(conv["id"])
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(conv, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
            os.chmod(self.dir, 0o700)
        except OSError:
            pass

    def subscribe(self, callback: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(callback)
        return lambda: self._listeners.remove(callback) if callback in self._listeners else None

    def _notify(self) -> None:
        for callback in list(self._listeners):
            try:
                callback()
            except Exception:
                pass

    # -- API -------------------------------------------------------------
    def list(self) -> list[dict]:
        """Newest first: [{id, title, updated, count}]."""
        items = []
        with self._lock:
            for path in self.dir.glob("*.json"):
                try:
                    conv = json.loads(path.read_text(encoding="utf-8"))
                    items.append({"id": conv["id"], "title": conv.get("title") or "New chat",
                                  "updated": conv.get("updated", 0), "count": len(conv.get("messages", []))})
                except Exception:
                    continue
        return sorted(items, key=lambda c: c["updated"], reverse=True)

    def create(self, title: str = "New chat", conv_id: str | None = None) -> dict:
        conv = {"id": conv_id or uuid.uuid4().hex[:12], "title": title, "created": _now(),
                "updated": _now(), "messages": []}
        with self._lock:
            self._write(conv)
        self._notify()
        return conv

    def load(self, conv_id: str) -> dict | None:
        try:
            return json.loads(self._path(conv_id).read_text(encoding="utf-8"))
        except Exception:
            return None

    def append(self, conv_id: str, role: str, text: str, **extra) -> dict:
        with self._lock:
            conv = self.load(conv_id) or self.create(conv_id=conv_id)
            message = {"id": uuid.uuid4().hex[:10], "role": role, "text": text, "ts": _now(), **extra}
            # Handle images if provided
            if "images" in extra and extra["images"]:
                message["images"] = extra["images"]
            # Handle token usage if provided
            if "prompt_tokens" in extra or "completion_tokens" in extra:
                message["prompt_tokens"] = extra.get("prompt_tokens", 0)
                message["completion_tokens"] = extra.get("completion_tokens", 0)
                message["total_tokens"] = message["prompt_tokens"] + message["completion_tokens"]
            # Handle reasoning chain if provided (for o1/o3 models)
            if "reasoning" in extra and extra["reasoning"]:
                message["reasoning"] = extra["reasoning"]
            conv["messages"].append(message)
            conv["updated"] = _now()
            if role == "user" and conv.get("title") in (None, "", "New chat"):
                conv["title"] = " ".join(text.split())[:48] or "New chat"
            self._write(conv)
        self._notify()
        return message

    def pop_last(self, conv_id: str, role: str | None = None) -> None:
        """Remove the last message (used by 'regenerate')."""
        with self._lock:
            conv = self.load(conv_id)
            if conv and conv["messages"] and (role is None or conv["messages"][-1]["role"] == role):
                conv["messages"].pop()
                conv["updated"] = _now()
                self._write(conv)
        self._notify()

    def rename(self, conv_id: str, title: str) -> None:
        with self._lock:
            conv = self.load(conv_id)
            if conv:
                conv["title"] = title.strip() or conv["title"]
                self._write(conv)
        self._notify()

    def delete(self, conv_id: str) -> None:
        with self._lock:
            try:
                self._path(conv_id).unlink()
            except FileNotFoundError:
                pass
        self._notify()

    def history_for_model(self, conv_id: str, limit: int = 20) -> list[dict]:
        conv = self.load(conv_id) or {"messages": []}
        turns = []
        for m in conv["messages"]:
            if m["role"] in ("user", "assistant") and m.get("text"):
                msg = {"role": m["role"], "content": m["text"]}
                if m.get("images"):
                    msg["images"] = m["images"]
                turns.append(msg)
        return turns[-limit:]

    def log_note_exchange(self, note_title: str, prompt: str, reply: str, provider: str, model: str) -> None:
        """Mirror an editor exchange into the shared 'Notes editor' thread."""
        if not self.load(self.NOTES_ID):
            self.create("Notes editor", conv_id=self.NOTES_ID)
        label = f"[{note_title or 'Untitled'}] "
        self.append(self.NOTES_ID, "user", label + prompt)
        self.append(self.NOTES_ID, "assistant", reply, provider=provider, model=model)
