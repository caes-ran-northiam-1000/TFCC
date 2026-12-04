"""HTTP JSON API over the library, for scripts, other tools and automations.

Stdlib only: `python -m tfcc serve --port 8080`. Endpoints:

    GET  /health                      -> {"ok": true}
    GET  /docs                        -> [doc summaries]
    GET  /docs?tag=X&collection=Y     -> filtered summaries
    GET  /search?q=words              -> FTS5 hits with snippets
    GET  /doc/<id>                    -> full document JSON
    GET  /cite/<id>?style=apa         -> {"citation": ..., "missing": [...]}
    GET  /topics                      -> {term: [doc_id, ...]} across the library
    GET  /review?days=30              -> documents not opened recently
    POST /fetch  {"source": ...}      -> fetch, clean, store; runs configured hooks
    POST /webhook {"source": ...}     -> same as /fetch (for external triggers)

Hooks live in ~/.tfcc/config.toml:

    [[hooks]]
    tag = "needs-polish"        # runs when a stored doc carries this tag
    command = "tfcc polish {id} --diff"

{ id }, { title } and { source } are substituted into the command.
"""

from __future__ import annotations

import json
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import citations, config, topics
from .cli import load_source
from .corpus_tools import to_jsonl  # noqa: F401  (kept for API symmetry)
from .library import Library
from .model import Document
from .pipeline import clean_document
from .session import store_document
from .web_access import PermanentError, TransientError


def _summary(row: dict) -> dict:
    return {k: row.get(k) for k in
            ("id", "title", "source_type", "source_url", "published", "retrieved", "added")}


def _run_hooks(lib: Library, doc_id: str, tags: list[str], settings: dict) -> list[str]:
    """Run configured hook commands for tags present on the document."""
    ran = []
    try:
        doc = lib.get(doc_id)
    except KeyError:
        return ran
    for hook in settings.get("hooks") or []:
        tag = hook.get("tag")
        command = hook.get("command")
        if not tag or not command or tag not in (tags or doc.tags):
            continue
        cmd = (command.replace("{id}", doc_id).replace("{title}", doc.title or "")
               .replace("{source}", doc.source_url or ""))
        try:
            subprocess.run(cmd, shell=True, timeout=300, check=False,
                           capture_output=True, text=True)
            ran.append(cmd)
        except (OSError, subprocess.TimeoutExpired):
            continue
    return ran


def _ingest(lib: Library, payload: dict, settings: dict) -> tuple[int, dict]:
    """Shared POST handler: fetch source, clean, store, run hooks."""
    source = (payload.get("source") or "").strip()
    if not source:
        return 400, {"error": "missing 'source'"}
    try:
        doc = load_source(source)
    except (TransientError, PermanentError, OSError, ValueError) as exc:
        return 502, {"error": f"fetch failed: {exc}"}
    preset = payload.get("preset") or ("youtube-auto" if doc.source_type == "youtube" else "default")
    clean_document(doc, preset=preset)
    tags = payload.get("tags") or []
    doc_id, added, flags = store_document(doc, lib, tags=tags)
    hooks = _run_hooks(lib, doc_id, tags, settings)
    return 200, {"id": doc_id, "added": added, "flags": flags, "hooks": hooks}


def make_handler(lib: Library, settings: dict | None = None):
    settings = settings or config.load()

    class Handler(BaseHTTPRequestHandler):
        server_version = "tfcc/2.0"

        def _send(self, code: int, obj) -> None:
            body = json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > 1_000_000:
                return {}
            try:
                return json.loads(self.rfile.read(length).decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                return {}

        def _doc_id(self, path: str, prefix: str) -> str | None:
            if path.startswith(prefix):
                return path[len(prefix):].strip("/") or None
            return None

        def do_GET(self) -> None:  # noqa: N802 - stdlib hook name
            url = urlsplit(self.path)
            qs = parse_qs(url.query)
            try:
                if url.path == "/health":
                    return self._send(200, {"ok": True})
                if url.path == "/docs":
                    rows = lib.list(tag=(qs.get("tag") or [None])[0],
                                    collection=(qs.get("collection") or [None])[0])
                    return self._send(200, [_summary(r) for r in rows])
                if url.path == "/search":
                    q = (qs.get("q") or [""])[0]
                    return self._send(200, lib.search(q, limit=int((qs.get("limit") or ["20"])[0])))
                if url.path == "/topics":
                    docs = [lib.get(r["id"]) for r in lib.list()]
                    return self._send(200, topics.index_topics(docs))
                if url.path == "/review":
                    days = int((qs.get("days") or ["30"])[0])
                    return self._send(200, lib.review_queue(days=days))
                doc_id = self._doc_id(url.path, "/doc/")
                if doc_id:
                    try:
                        doc = lib.get(doc_id)
                        lib.record_read(doc_id)
                        return self._send(200, doc.to_dict())
                    except KeyError:
                        return self._send(404, {"error": f"no document {doc_id}"})
                cite_id = self._doc_id(url.path, "/cite/")
                if cite_id:
                    try:
                        doc = lib.get(cite_id)
                    except KeyError:
                        return self._send(404, {"error": f"no document {cite_id}"})
                    style = (qs.get("style") or ["apa"])[0]
                    try:
                        text, missing = citations.format_citation(doc, style)
                    except ValueError as exc:
                        return self._send(400, {"error": str(exc)})
                    return self._send(200, {"citation": text, "missing": missing})
                return self._send(404, {"error": "unknown endpoint"})
            except Exception as exc:  # noqa: BLE001 - API boundary
                return self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

        def do_POST(self) -> None:  # noqa: N802 - stdlib hook name
            url = urlsplit(self.path)
            try:
                if url.path in ("/fetch", "/webhook"):
                    code, obj = _ingest(lib, self._read_json(), settings)
                    return self._send(code, obj)
                return self._send(404, {"error": "unknown endpoint"})
            except Exception as exc:  # noqa: BLE001 - API boundary
                return self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

        def log_message(self, fmt, *args) -> None:  # quieter default logging
            pass

    return Handler


def serve(library_path: str | Path, host: str = "127.0.0.1", port: int = 8080,
          settings: dict | None = None) -> None:
    lib = Library(library_path)
    server = ThreadingHTTPServer((host, port), make_handler(lib, settings))
    print(f"tfcc serve: http://{host}:{port}  (library: {library_path})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        lib.close()
