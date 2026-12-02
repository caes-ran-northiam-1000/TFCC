"""Command line: fetch, clean, cite, export, batch, and library commands.

Every command works without the GUI. Output goes to stdout unless --out is given.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import citations, corpus, render
from .library import Library
from .model import Document
from .pipeline import PRESETS, clean_document
from .polish import NullModel, PolishRejected, polish_document
from .sources import article, files, web, youtube
from .web_access import HttpCache, PermanentError, Robots, TransientError

DEFAULT_LIBRARY = Path.home() / ".tfcc" / "library.db"
YOUTUBE_RE = re.compile(r"(?:youtube\.com/|youtu\.be/)|^[\w-]{11}$")


def load_source(source: str, cache_dir: Path | None = None, *, opener=None) -> Document:
    """A YouTube link or ID, a web URL, or a local file. Returns a raw Document."""
    if YOUTUBE_RE.search(source):
        video_id = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", source)
        vid = video_id.group(1) if video_id else source.strip()
        return youtube.fetch(vid)
    if source.startswith(("http://", "https://")):
        cache = HttpCache(cache_dir or Path.home() / ".tfcc" / "http", **({"opener": opener} if opener else {}))
        if not Robots(**({"opener": opener} if opener else {})).allowed(source):
            raise PermanentError("blocked by robots.txt")
        body, _ = cache.get(source)
        return article.extract_article(body.decode("utf-8", "replace"), url=source)
    return files.load_file(source)


def _open_library(path: str | None) -> Library:
    return Library(path or DEFAULT_LIBRARY)


def _emit(text: str, out: str | None) -> None:
    if not text.endswith("\n"):
        text += "\n"
    if out:
        Path(out).write_text(text, encoding="utf-8")
        print(f"wrote {out}")
    else:
        sys.stdout.write(text)


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


def cmd_clean(args) -> int:
    try:
        doc = files.load_file(args.file)
    except (OSError, files.UnsupportedFormat, ValueError) as exc:
        return _fail(str(exc))
    clean_document(doc, preset=args.preset)
    text = (render.render_markdown(doc, citation_style=None) if args.format == "md"
            else render.render_text(doc, citation_style=None, width=args.width))
    _emit(text, args.out)
    return 0


def cmd_fetch(args) -> int:
    try:
        doc = load_source(args.source)
    except (TransientError, PermanentError, files.UnsupportedFormat,
            web.ExtractionError, OSError, ValueError) as exc:
        return _fail(str(exc))
    preset = args.preset or ("youtube-auto" if doc.source_type == "youtube" else "default")
    clean_document(doc, preset=preset)
    if args.polish:
        try:
            doc = polish_document(doc, NullModel(), threshold=args.polish_threshold)
        except PolishRejected as exc:
            print(f"polish rejected: {exc}", file=sys.stderr)
            return 1
    text = (render.render_markdown(doc, citation_style=args.style) if args.format == "md"
            else render.render_text(doc, citation_style=args.style, width=args.width))
    if args.library:
        lib = _open_library(args.library)
        doc_id, new = lib.add(doc)
        if args.tag:
            lib.tag(doc_id, *args.tag)
        print(f"{'saved' if new else 'already in library'}: {doc_id}", file=sys.stderr)
        lib.close()
    _emit(text, args.out)
    return 0


def cmd_cite(args) -> int:
    lib = _open_library(args.library)
    try:
        doc = lib.get(args.id)
    except KeyError:
        print(f"no document with id {args.id}", file=sys.stderr)
        lib.close()
        return 1
    if args.style in citations.EXPORTS:
        out = citations.export(doc, args.style)
        _emit(out if isinstance(out, str) else json.dumps(out, indent=2, ensure_ascii=False) + "\n", None)
    else:
        text, missing = citations.format_citation(doc, args.style)
        print(text)
        if missing:
            print(f"[missing: {', '.join(missing)}]", file=sys.stderr)
    lib.close()
    return 0


def cmd_export(args) -> int:
    inputs = corpus.plan_inputs(args.source)
    manifest = corpus.Manifest(Path(args.out) / "manifest.json")
    lib = _open_library(args.library) if args.library else None
    report = corpus.run_batch(
        inputs, manifest=manifest, out_dir=args.out,
        fetcher=lambda item: load_source(item, Path(args.out) / ".http-cache"),
        processor=lambda d: (clean_document(d, preset=args.preset), d)[1],
        library=lib, fmt=args.format, citation_style=args.style,
        workers=args.workers, interval=args.interval, retries=args.retries,
        force=args.force,
    )
    if lib:
        lib.close()
    print(f"done {report.done}, failed {report.failed}, skipped {report.skipped}, "
          f"already in library {report.duplicates}")
    for item, reason in report.failures:
        print(f"  failed: {item}: {reason}")
    if args.zip:
        z = corpus.export_zip(args.out, args.zip)
        print(f"zip: {z}")
    return 0 if report.failed == 0 else 2


def cmd_library(args) -> int:
    lib = _open_library(args.library)
    try:
        if args.action == "add":
            doc = clean_document(files.load_file(args.file), preset=args.preset)
            doc_id, new = lib.add(doc)
            print(f"{'added' if new else 'already in library'}: {doc_id}")
        elif args.action == "list":
            for row in lib.list(tag=args.tag, collection=args.collection):
                print(f"{row['id']}  {row['published'] or row['retrieved'] or '':10}  {row['title']}")
        elif args.action == "search":
            for hit in lib.search(args.query):
                print(f"{hit['id']}  {hit['title']}\n    {hit['snippet']}")
        elif args.action == "tag":
            lib.tag(args.id, *args.tags)
            print(f"tagged {args.id}: {', '.join(lib.tags_of(args.id))}")
        elif args.action == "collect":
            lib.add_to_collection(args.name, args.id)
            print(f"added {args.id} to {args.name}")
        elif args.action == "collections":
            for name in lib.collections():
                print(name)
        elif args.action == "import-legacy":
            print(json.dumps(lib.import_legacy(args.file)))
    finally:
        lib.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tfcc", description="TFCC Studio: fetch, clean, cite and collect text.")
    sub = p.add_subparsers(dest="command", required=True)

    c = sub.add_parser("clean", help="clean a local transcript or document")
    c.add_argument("file")
    c.add_argument("--preset", choices=sorted(PRESETS), default="default")
    c.add_argument("--format", choices=["md", "txt"], default="md")
    c.add_argument("--width", type=int, default=0, help="hard-wrap plain text at this width")
    c.add_argument("--out")
    c.set_defaults(func=cmd_clean)

    f = sub.add_parser("fetch", help="fetch a YouTube link, web page, or local file")
    f.add_argument("source")
    f.add_argument("--preset", choices=sorted(PRESETS))
    f.add_argument("--format", choices=["md", "txt"], default="md")
    f.add_argument("--style", choices=citations.STYLES, default="apa")
    f.add_argument("--width", type=int, default=0)
    f.add_argument("--library", help="save to this library database")
    f.add_argument("--tag", action="append", default=[])
    f.add_argument("--polish", action="store_true", help="run the polish step (no model bundled: identity)")
    f.add_argument("--polish-threshold", type=float, default=0.02)
    f.add_argument("--out")
    f.set_defaults(func=cmd_fetch)

    ci = sub.add_parser("cite", help="cite a library document")
    ci.add_argument("id")
    ci.add_argument("--style", choices=list(citations.STYLES) + list(citations.EXPORTS), default="apa")
    ci.add_argument("--library")
    ci.set_defaults(func=cmd_cite)

    ex = sub.add_parser("export", help="batch: URL list, sitemap, or folder to a corpus")
    ex.add_argument("source")
    ex.add_argument("--out", required=True)
    ex.add_argument("--format", choices=["md", "txt"], default="md")
    ex.add_argument("--style", choices=citations.STYLES, default="apa")
    ex.add_argument("--preset", choices=sorted(PRESETS), default="default")
    ex.add_argument("--library")
    ex.add_argument("--workers", type=int, default=4)
    ex.add_argument("--interval", type=float, default=1.0, help="seconds between requests to one site")
    ex.add_argument("--retries", type=int, default=3)
    ex.add_argument("--force", action="store_true", help="redo items already done")
    ex.add_argument("--zip", help="also write this zip file")
    ex.set_defaults(func=cmd_export)

    lb = sub.add_parser("library", help="manage the library")
    lb.add_argument("--library", help="database path")
    lsub = lb.add_subparsers(dest="action", required=True)
    a = lsub.add_parser("add"); a.add_argument("file"); a.add_argument("--preset", choices=sorted(PRESETS), default="default")
    li = lsub.add_parser("list"); li.add_argument("--tag"); li.add_argument("--collection")
    s = lsub.add_parser("search"); s.add_argument("query")
    t = lsub.add_parser("tag"); t.add_argument("id"); t.add_argument("tags", nargs="+")
    co = lsub.add_parser("collect"); co.add_argument("name"); co.add_argument("id")
    lsub.add_parser("collections")
    il = lsub.add_parser("import-legacy"); il.add_argument("file")
    lb.set_defaults(func=cmd_library)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
