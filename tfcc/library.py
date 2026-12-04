"""SQLite library: documents, full-text search, tags, collections, legacy import.

Each document is stored as JSON, which keeps every field exactly. Indexed columns
and a block-level FTS5 table support lookup and search. Dedupe is by content hash.
"""

from __future__ import annotations

import functools
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from .model import Block, Document, content_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    raw_hash TEXT UNIQUE NOT NULL,
    title TEXT, source_type TEXT, source_url TEXT, published TEXT, retrieved TEXT,
    added TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tags (doc_id TEXT NOT NULL, tag TEXT NOT NULL,
    PRIMARY KEY (doc_id, tag));
CREATE TABLE IF NOT EXISTS collections (name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS collection_docs (collection TEXT NOT NULL, doc_id TEXT NOT NULL,
    PRIMARY KEY (collection, doc_id));
CREATE TABLE IF NOT EXISTS reads (doc_id TEXT NOT NULL, ts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS reads_doc ON reads (doc_id, ts);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revisions (doc_id TEXT NOT NULL, ts TEXT NOT NULL, data TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS blocks_fts USING fts5(text, doc_id UNINDEXED, idx UNINDEXED);
"""


def _locked(fn):
    """Serialise access. Batch workers share one connection, and SQLite connections are not thread-safe."""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return fn(self, *args, **kwargs)
    return wrapper


class Library:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        if str(path) != ":memory:":
            self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    @_locked
    def close(self) -> None:
        self.db.close()

    # -- documents -----------------------------------------------------------
    @_locked
    def add(self, doc: Document) -> tuple[str, bool]:
        """Store a document. Returns (id, added). A duplicate returns the existing id and False."""
        if not doc.raw_hash:
            doc.raw_hash = content_hash(doc.text)
        row = self.db.execute("SELECT id FROM documents WHERE raw_hash = ?", (doc.raw_hash,)).fetchone()
        if row:
            return row["id"], False
        with self.db:
            self.db.execute(
                "INSERT INTO documents (id, raw_hash, title, source_type, source_url, published, "
                "retrieved, added, data) VALUES (?,?,?,?,?,?,?,?,?)",
                (doc.id, doc.raw_hash, doc.title, doc.source_type, doc.source_url, doc.published,
                 doc.retrieved, datetime.now().isoformat(timespec="seconds"),
                 json.dumps(doc.to_dict(), ensure_ascii=False)),
            )
            self._index(doc)
        return doc.id, True

    def _index(self, doc: Document) -> None:
        self.db.execute("DELETE FROM blocks_fts WHERE doc_id = ?", (doc.id,))
        self.db.executemany(
            "INSERT INTO blocks_fts (text, doc_id, idx) VALUES (?,?,?)",
            [(b.text, doc.id, i) for i, b in enumerate(doc.blocks)],
        )

    @_locked
    def get(self, doc_id: str) -> Document:
        row = self.db.execute("SELECT data FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            raise KeyError(doc_id)
        doc = Document.from_dict(json.loads(row["data"]))
        doc.tags = self.tags_of(doc_id)
        return doc

    @_locked
    def update(self, doc: Document) -> None:
        """Replace a stored document (for example after re-cleaning). Keeps its id.
        The previous version is kept in the revisions table."""
        row = self.db.execute("SELECT data FROM documents WHERE id = ?", (doc.id,)).fetchone()
        if row:
            self.db.execute("INSERT INTO revisions (doc_id, ts, data) VALUES (?,?,?)",
                            (doc.id, datetime.now().isoformat(timespec="seconds"), row["data"]))
        with self.db:
            self.db.execute("UPDATE documents SET title=?, data=? WHERE id=?",
                            (doc.title, json.dumps(doc.to_dict(), ensure_ascii=False), doc.id))
            self._index(doc)

    @_locked
    def delete(self, doc_id: str) -> bool:
        with self.db:
            cur = self.db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            self.db.execute("DELETE FROM tags WHERE doc_id = ?", (doc_id,))
            self.db.execute("DELETE FROM collection_docs WHERE doc_id = ?", (doc_id,))
            self.db.execute("DELETE FROM blocks_fts WHERE doc_id = ?", (doc_id,))
        return cur.rowcount > 0

    @_locked
    def list(self, *, tag: str | None = None, collection: str | None = None,
             source_type: str | None = None) -> list[dict]:
        sql = "SELECT d.id, d.title, d.source_type, d.source_url, d.published, d.retrieved, d.added FROM documents d"
        clauses, args = [], []
        if tag:
            sql += " JOIN tags t ON t.doc_id = d.id"
            clauses.append("t.tag = ?")
            args.append(tag)
        if collection:
            sql += " JOIN collection_docs c ON c.doc_id = d.id"
            clauses.append("c.collection = ?")
            args.append(collection)
        if source_type:
            clauses.append("d.source_type = ?")
            args.append(source_type)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY d.added DESC"
        return [dict(r) for r in self.db.execute(sql, args)]

    # -- search --------------------------------------------------------------
    @_locked
    def search(self, query: str, limit: int = 20) -> list[dict]:
        """Full-text search over block text. Every word must match. Returns title and a snippet."""
        terms = [t.replace('"', "") for t in query.split() if t.strip()]
        if not terms:
            return []
        match = " AND ".join(f'"{t}"' for t in terms)
        # Fetch generously, then collapse to documents and apply the limit after,
        # so one document with many matching blocks can't crowd out the rest.
        rows = self.db.execute(
            "SELECT f.doc_id, f.idx, snippet(blocks_fts, 0, '[', ']', '…', 12) AS snip, "
            "d.title FROM blocks_fts f JOIN documents d ON d.id = f.doc_id "
            "WHERE blocks_fts MATCH ? ORDER BY rank LIMIT ?",
            (match, limit * 10),
        ).fetchall()
        seen: dict[str, dict] = {}
        for r in rows:
            if r["doc_id"] in seen or len(seen) >= limit:
                continue
            seen[r["doc_id"]] = {"id": r["doc_id"], "title": r["title"], "snippet": r["snip"]}
        return list(seen.values())

    # -- tags and collections ----------------------------------------------------
    @_locked
    def tags_of(self, doc_id: str) -> list[str]:
        return [r["tag"] for r in self.db.execute(
            "SELECT tag FROM tags WHERE doc_id = ? ORDER BY tag", (doc_id,))]

    @_locked
    def tag(self, doc_id: str, *tags: str) -> None:
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO tags (doc_id, tag) VALUES (?,?)",
                                [(doc_id, t.strip()) for t in tags if t.strip()])

    @_locked
    def untag(self, doc_id: str, tag: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM tags WHERE doc_id = ? AND tag = ?", (doc_id, tag))

    @_locked
    def create_collection(self, name: str) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO collections (name) VALUES (?)", (name,))

    @_locked
    def add_to_collection(self, name: str, doc_id: str) -> None:
        self.create_collection(name)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO collection_docs (collection, doc_id) VALUES (?,?)",
                            (name, doc_id))

    @_locked
    def collections(self) -> list[str]:
        return [r["name"] for r in self.db.execute("SELECT name FROM collections ORDER BY name")]

    # -- reading history -------------------------------------------------------
    @_locked
    def record_read(self, doc_id: str) -> None:
        """Note that a document was opened. Powers the review queue."""
        with self.db:
            self.db.execute("INSERT INTO reads (doc_id, ts) VALUES (?,?)",
                            (doc_id, datetime.now().isoformat(timespec="seconds")))

    @_locked
    def last_read(self, doc_id: str) -> str | None:
        row = self.db.execute(
            "SELECT MAX(ts) AS ts FROM reads WHERE doc_id = ?", (doc_id,)).fetchone()
        return row["ts"] if row else None

    @_locked
    def recently_read(self, limit: int = 40) -> list[dict]:
        """Documents most recently opened, newest first — powers VRIE recents."""
        return [dict(r) for r in self.db.execute(
            "SELECT d.id, d.title, d.source_type, MAX(r.ts) AS last_read "
            "FROM documents d JOIN reads r ON r.doc_id = d.id "
            "GROUP BY d.id ORDER BY last_read DESC LIMIT ?",
            (limit,)).fetchall()]

    @_locked
    def review_queue(self, days: int = 30, limit: int = 50) -> list[dict]:
        """Documents not opened in `days` days (or never), newest additions first."""
        cutoff = (datetime.now().timestamp() - days * 86400)
        cutoff_iso = datetime.fromtimestamp(cutoff).isoformat(timespec="seconds")
        return [dict(r) for r in self.db.execute(
            "SELECT d.id, d.title, d.source_type, d.added, "
            "(SELECT MAX(ts) FROM reads r WHERE r.doc_id = d.id) AS last_read "
            "FROM documents d WHERE d.added < ? AND COALESCE("
            "  (SELECT MAX(ts) FROM reads r WHERE r.doc_id = d.id), '') < ? "
            "ORDER BY d.added DESC LIMIT ?",
            (cutoff_iso, cutoff_iso, limit)).fetchall()]

    @_locked
    def revisions_of(self, doc_id: str) -> list[dict]:
        rows = self.db.execute(
            "SELECT ts, data FROM revisions WHERE doc_id = ? ORDER BY ts DESC",
            (doc_id,)).fetchall()
        return [{"ts": r["ts"], "data": json.loads(r["data"])} for r in rows]

    # -- key-value state (watch folders, batch templates, misc) ------------------
    @_locked
    def kv_set(self, key: str, value: str) -> None:
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO state (key, value) VALUES (?,?)",
                            (key, value))

    @_locked
    def kv_get(self, key: str, default: str | None = None) -> str | None:
        row = self.db.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    @_locked
    def kv_delete(self, key: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM state WHERE key = ?", (key,))

    @_locked
    def kv_all(self, prefix: str = "") -> dict[str, str]:
        rows = self.db.execute(
            "SELECT key, value FROM state WHERE key LIKE ? ORDER BY key",
            (prefix + "%",)).fetchall()
        return {r["key"]: r["value"] for r in rows}

    # -- legacy import ---------------------------------------------------------------
    @_locked
    def import_legacy(self, history_path: str | Path) -> dict:
        """Import notes from the old history.json. Idempotent: duplicates are skipped."""
        data = json.loads(Path(history_path).read_text(encoding="utf-8"))
        added = skipped = 0
        for folder, notes in data.get("folders", {}).items():
            for note in notes:
                original = str(note.get("original", ""))
                if not original.strip():
                    skipped += 1
                    continue
                url = str(note.get("url", ""))
                polished = str(note.get("polished", ""))
                blocks = []
                for chunk in polished.split("\n\n"):
                    chunk = chunk.strip()
                    if not chunk:
                        continue
                    if chunk.startswith("## "):
                        blocks.append(Block(kind="heading", level=2, text=chunk[3:].strip()))
                    else:
                        blocks.append(Block(kind="paragraph", text=chunk))
                doc = Document(
                    title=str(note.get("title", "")),
                    source_url=url,
                    source_type="youtube" if "youtube" in url or "youtu.be" in url else "text",
                    retrieved=str(note.get("created", ""))[:10],
                    blocks=blocks,
                    raw_hash=content_hash(original),
                    history=[{"stage": "legacy-import", "folder": folder}],
                    extra={"citation": str(note.get("citation", ""))},
                )
                doc_id, is_new = self.add(doc)
                if is_new:
                    added += 1
                    if folder:
                        self.tag(doc_id, folder)
                else:
                    skipped += 1
        return {"added": added, "skipped": skipped}
