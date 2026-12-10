"""Automation backend: watched folders and serve-hook listing.

State lives in the library's `state` table, so watches travel
with the library (and through sync bundles is NOT included — state stays local).
"""

from __future__ import annotations

import json
from pathlib import Path

from .config import load as load_config
from .library import Library

WATCH_PREFIX = "watch:"


# -- watched folders ----------------------------------------------------------

def list_watches(lib: Library) -> list[dict]:
    out = []
    for key, raw in lib.kv_all(WATCH_PREFIX).items():
        try:
            cfg = json.loads(raw)
        except json.JSONDecodeError:
            continue
        cfg["folder"] = key[len(WATCH_PREFIX):]
        out.append(cfg)
    return out


def add_watch(lib: Library, folder: str, *, preset: str = "default",
              tag: str | None = None, recursive: bool = True) -> None:
    lib.kv_set(WATCH_PREFIX + folder, json.dumps(
        {"preset": preset, "tag": tag, "recursive": recursive}))


def remove_watch(lib: Library, folder: str) -> None:
    lib.kv_delete(WATCH_PREFIX + folder)


def run_watch(lib: Library, folder: str) -> dict:
    """One scan of a registered watch folder."""
    from . import watch as _watch
    cfg = {}
    raw = lib.kv_get(WATCH_PREFIX + folder)
    if raw:
        try:
            cfg = json.loads(raw)
        except json.JSONDecodeError:
            pass
    return _watch.scan_once(folder, lib, preset=cfg.get("preset", "default"),
                            recursive=cfg.get("recursive", True), tag=cfg.get("tag"))


# -- hooks ---------------------------------------------------------------------

def list_hooks(config_path: str | Path | None = None) -> list[dict]:
    return list(load_config(config_path).get("hooks") or [])
