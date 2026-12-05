"""Shared, Qt-free types used by every layer of the kit."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ToolSpec:
    """A tool the model may call. `parameters` is a JSON-Schema object."""
    name: str
    description: str
    parameters: dict


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class Turn:
    """One model response (a single request/response round trip)."""
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    stop_reason: str = ""
    raw: Any = None  # provider-specific data that must be echoed back (e.g. Gemini parts)


class ProviderError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class ToolsUnsupported(ProviderError):
    """The selected model/server rejected native tool calling."""


class ToolError(Exception):
    """A tool call failed in a way the model should be told about."""


class Cancelled(Exception):
    """The user stopped the request."""


class CancelToken:
    """Thread-safe cancel flag that can also close an in-flight HTTP stream."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._closers: list[Callable[[], None]] = []

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            closers = list(self._closers)
        for close in closers:
            try:
                close()
            except Exception:
                pass

    def register(self, closer: Callable[[], None]) -> None:
        with self._lock:
            self._closers.append(closer)

    def unregister(self, closer: Callable[[], None]) -> None:
        with self._lock:
            if closer in self._closers:
                self._closers.remove(closer)

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise Cancelled()
