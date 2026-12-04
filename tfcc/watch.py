"""Watch a folder: new files are cleaned and filed into the library automatically.

State lives in `<folder>/.tfcc-watch.json` so reruns and restarts are idempotent.
Files are matched by content hash, so renames and re-saves do not duplicate work.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .library import Library
from .model import content_hash
from .pipeline import PRESETS, clean_document
from .session import store_document
from .sources import files

STATE_NAME = ".tfcc-watch.json"
_SKIP_DIRS = {".git", "__pycache__", ".tfcc"}


def _state_path(folder: Path) -> Path:
    return folder / STATE_NAME


def _load_state(folder: Path) -> dict:
    p = _state_path(folder)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
    return {"seen": {}}


def _save_state(folder: Path, state: dict) -> None:
    _state_path(folder).write_text(json.dumps(state, indent=1), encoding="utf-8")


def scan_once(folder: str | Path, lib: Library, *, preset: str = "default",
              recursive: bool = True, tag: str | None = None) -> dict:
    """Process every new supported file in `folder`. Returns a small report."""
    folder = Path(folder)
    state = _load_state(folder)
    seen: dict = state["seen"]
    added = skipped = failed = 0
    errors: list[str] = []
    pattern = "**/*" if recursive else "*"
    for path in sorted(folder.glob(pattern)):
        if not path.is_file() or path.name == STATE_NAME:
            continue
        if any(part in _SKIP_DIRS for part in path.relative_to(folder).parts[:-1]):
            continue
        try:
            doc = files.load_file(str(path))
        except (OSError, files.UnsupportedFormat, ValueError):
            continue  # not a supported source: ignore silently
        except Exception as exc:  # noqa: BLE001 - one bad file must not stop the scan
            failed += 1
            errors.append(f"{path.name}: {exc}")
            continue
        digest = doc.raw_hash or content_hash(doc.text)
        if digest in seen:
            skipped += 1
            continue
        try:
            clean_document(doc, preset=preset if preset in PRESETS else "default")
            doc_id, is_new, flags = store_document(doc, lib, tags=[tag] if tag else None)
        except Exception as exc:  # noqa: BLE001
            failed += 1
            errors.append(f"{path.name}: {exc}")
            continue
        seen[digest] = {"file": str(path), "doc_id": doc_id, "added": is_new,
                        "flags": flags}
        if is_new:
            added += 1
        else:
            skipped += 1
    _save_state(folder, state)
    return {"added": added, "skipped": skipped, "failed": failed, "errors": errors}


def watch(folder: str | Path, lib: Library, *, preset: str = "default",
          interval: float = 5.0, recursive: bool = True, tag: str | None = None,
          once: bool = False) -> None:
    """Poll `folder` every `interval` seconds. Ctrl+C to stop."""
    folder = Path(folder)
    while True:
        report = scan_once(folder, lib, preset=preset, recursive=recursive, tag=tag)
        if report["added"] or report["failed"]:
            print(f"watch: +{report['added']} new, {report['failed']} failed, "
                  f"{report['skipped']} seen")
            for e in report["errors"]:
                print(f"  ! {e}")
        if once:
            return
        time.sleep(interval)
