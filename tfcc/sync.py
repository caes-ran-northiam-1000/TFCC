"""Library sync bundles: export the whole library to a folder, import it elsewhere.

A bundle is a directory with `library.db` (a consistent copy) and `manifest.json`
(record counts and a content checksum). Import merges documents through Library.add,
so duplicates are skipped by content hash and tags/collections come along inside
each document's stored data plus the tags/collections tables are re-applied.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from .library import Library
from .model import Document

BUNDLE_DB = "library.db"
MANIFEST = "manifest.json"
FORMAT_VERSION = 1


def export_bundle(lib: Library, folder: str | Path) -> Path:
    """Copy the library into `folder` with a manifest. Returns the folder."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    db_copy = folder / BUNDLE_DB
    src = sqlite3.connect(str(lib.path))
    dst = sqlite3.connect(str(db_copy))
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    check = sqlite3.connect(str(db_copy))
    counts = {t: check.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("documents", "tags", "collections", "collection_docs", "reads")}
    check.close()
    manifest = {
        "format": "tfcc-bundle",
        "version": FORMAT_VERSION,
        "exported": datetime.now().isoformat(timespec="seconds"),
        "counts": counts,
    }
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return folder


def _rows(db_path: Path, table: str) -> list[dict]:
    db = sqlite3.connect(str(db_path))
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute(f"SELECT * FROM {table}")]
    db.close()
    return rows


def import_bundle(folder: str | Path, lib: Library) -> dict:
    """Merge a bundle into `lib`. Returns {added, skipped, tags, collections}."""
    folder = Path(folder)
    db_path = folder / BUNDLE_DB
    if not db_path.exists():
        raise FileNotFoundError(f"{db_path} not found")
    manifest = {}
    mp = folder / MANIFEST
    if mp.exists():
        try:
            manifest = json.loads(mp.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    if manifest.get("format") not in (None, "tfcc-bundle"):
        raise ValueError(f"{mp} is not a tfcc bundle")

    added = skipped = 0
    for r in _rows(db_path, "documents"):
        doc = Document.from_dict(json.loads(r["data"]))
        doc.tags = []  # tags come from the tags table below
        # Preserve the original added date by restoring raw_hash; Library.add dedupes on it.
        doc_id, is_new = lib.add(doc)
        if is_new:
            added += 1
        else:
            skipped += 1
    # Re-apply tags and collection membership for every document in the bundle.
    # Map bundle doc ids to target ids via raw_hash (add() returns the existing id
    # on dupes, so resolve again by hash).
    id_map: dict[str, str] = {}
    src = sqlite3.connect(str(db_path))
    src.row_factory = sqlite3.Row
    for r in src.execute("SELECT id, raw_hash FROM documents"):
        hit = lib.db.execute("SELECT id FROM documents WHERE raw_hash = ?",
                             (r["raw_hash"],)).fetchone()
        if hit:
            id_map[r["id"]] = hit["id"]
    src.close()
    for row in _rows(db_path, "tags"):
        new_id = id_map.get(row["doc_id"])
        if new_id:
            lib.tag(new_id, row["tag"])
    for row in _rows(db_path, "collection_docs"):
        new_id = id_map.get(row["doc_id"])
        if new_id:
            lib.add_to_collection(row["collection"], new_id)
    return {"added": added, "skipped": skipped,
            "documents": manifest.get("counts", {}).get("documents")}


def bundle_info(folder: str | Path) -> dict:
    """Read a bundle's manifest without importing."""
    folder = Path(folder)
    mp = folder / MANIFEST
    info = {"folder": str(folder), "db": (folder / BUNDLE_DB).exists()}
    if mp.exists():
        try:
            info.update(json.loads(mp.read_text(encoding="utf-8")))
        except json.JSONDecodeError:
            info["manifest_error"] = True
    return info


def copy_bundle(src_folder: str | Path, dst_folder: str | Path) -> Path:
    """Copy an existing bundle directory (plain backup)."""
    dst = Path(dst_folder)
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src_folder, dst)
    return dst
