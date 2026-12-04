"""Source registry. Built-in sources register here, and third-party packages can add more.

A source is (name, matches(text) -> bool, load(text) -> Document). The first one
whose `matches` returns True handles the input. Third-party packages add sources
through the "tfcc.sources" entry-point group in their pyproject.toml:

    [project.entry-points."tfcc.sources"]
    mysite = "mypackage.mysite:register"

where `register()` calls `tfcc.registry.register(...)`.
"""

from __future__ import annotations

import importlib.metadata
import re
from dataclasses import dataclass
from typing import Callable

from .model import Document


@dataclass(frozen=True)
class Source:
    name: str
    matches: Callable[[str], bool]
    load: Callable[[str], Document]


_SOURCES: list[Source] = []
_plugins_loaded = False


def register(name: str, matches: Callable[[str], bool], load: Callable[[str], Document],
             *, first: bool = False) -> None:
    src = Source(name, matches, load)
    if first:
        _SOURCES.insert(0, src)
    else:
        _SOURCES.append(src)


def load_plugins() -> list[str]:
    """Load third-party sources once. Returns the names that were loaded. Errors are returned, not raised."""
    global _plugins_loaded
    loaded: list[str] = []
    if _plugins_loaded:
        return loaded
    _plugins_loaded = True
    try:
        eps = importlib.metadata.entry_points(group="tfcc.sources")
    except Exception:  # noqa: BLE001
        return loaded
    for ep in eps:
        try:
            ep.load()()
            loaded.append(ep.name)
        except Exception:  # noqa: BLE001 - a broken plugin must not stop the app
            continue
    return loaded


def resolve(text: str) -> Source | None:
    load_plugins()
    for src in _SOURCES:
        try:
            if src.matches(text):
                return src
        except Exception:  # noqa: BLE001
            continue
    return None


def names() -> list[str]:
    return [s.name for s in _SOURCES]


def reset() -> None:
    """For tests: forget everything registered, including built-ins."""
    global _plugins_loaded
    _plugins_loaded = False
    _SOURCES.clear()
