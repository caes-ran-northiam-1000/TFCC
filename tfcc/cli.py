"""Command line: fetch, clean, cite, export, batch, and library commands.

Every command works without the GUI. Output goes to stdout unless --out is given.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import urllib.parse

from . import citations, corpus, registry, render
from .library import Library
from .model import Document
from .pipeline import PRESETS, clean_document
from .polish import NullModel, PolishRejected, polish_document
from .sources import article, files, web, youtube
from .web_access import HttpCache, PermanentError, Robots, TransientError

DEFAULT_LIBRARY = Path.home() / ".tfcc" / "library.db"
YOUTUBE_RE = re.compile(r"(?:youtube\.com/|youtu\.be/)|^[\w-]{11}$")
VIDEO_HOSTS = {"vimeo.com", "dailymotion.com", "bilibili.com", "www.bilibili.com", "twitch.tv"}


def _is_youtube(text: str) -> bool:
    return bool(YOUTUBE_RE.search(text))


def _is_video_host(text: str) -> bool:
    host = urllib.parse.urlsplit(text).hostname or ""
    return text.startswith(("http://", "https://")) and host in VIDEO_HOSTS


def _is_web(text: str) -> bool:
    return text.startswith(("http://", "https://"))


def _is_file(text: str) -> bool:
    return Path(text).exists()


def _load_youtube(text: str, opener=None) -> Document:
    video_id = re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", text)
    return youtube.fetch(video_id.group(1) if video_id else text.strip())


def _load_video_host(text: str, opener=None) -> Document:
    from .sources import ytdlp

    return ytdlp.fetch(text)


def _load_web(text: str, opener=None, cache_dir: Path | None = None) -> Document:
    cache = HttpCache(cache_dir or Path.home() / ".tfcc" / "http", **({"opener": opener} if opener else {}))
    if not Robots(**({"opener": opener} if opener else {})).allowed(text):
        raise PermanentError("blocked by robots.txt")
    body, _ = cache.get(text)
    return article.extract_article(body.decode("utf-8", "replace"), url=text)


def _load_file(text: str, opener=None) -> Document:
    return files.load_file(text)


def _register_builtins() -> None:
    registry.reset()
    registry.register("youtube", _is_youtube, _load_youtube, first=True)
    registry.register("video-host", _is_video_host, _load_video_host)
    registry.register("web", _is_web, _load_web)
    registry.register("file", _is_file, _load_file)


_register_builtins()


def load_source(source: str, cache_dir: Path | None = None, *, opener=None) -> Document:
    """Route the input to the first registered source that accepts it. Returns a raw Document."""
    src = registry.resolve(source)
    if src is None:
        raise files.UnsupportedFormat(f"don't know how to read {source!r}")
    if src.name == "web":
        return _load_web(source, opener=opener, cache_dir=cache_dir)
    if src.name == "youtube":
        return _load_youtube(source, opener=opener)
    return src.load(source)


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



# ---------------------------------------------------------------------------
# Additional commands
# ---------------------------------------------------------------------------
from . import config as cfg_mod, corpus_tools, diffview, exporters, quality, similarity, validate  # noqa: E402
from .models import OllamaModel  # noqa: E402
from .polish import polish_document as _polish  # noqa: E402


def _lib_docs(lib: Library, tag: str | None = None) -> list[Document]:
    return [lib.get(row["id"]) for row in lib.list(tag=tag)]


def cmd_config(args) -> int:
    if args.action == "example":
        sys.stdout.write(cfg_mod.example())
        return 0
    try:
        settings = cfg_mod.load(args.file)
    except cfg_mod.ConfigError as exc:
        return _fail(str(exc))
    for key in sorted(settings):
        print(f"{key} = {settings[key]!r}")
    return 0


def cmd_stats(args) -> int:
    lib = _open_library(args.library)
    stats = corpus_tools.corpus_stats(_lib_docs(lib, args.tag))
    lib.close()
    for k, v in stats.items():
        print(f"{k}: {v}")
    return 0


def cmd_terms(args) -> int:
    lib = _open_library(args.library)
    for term, count in corpus_tools.term_frequencies(_lib_docs(lib, args.tag), top=args.top):
        print(f"{count:6d}  {term}")
    lib.close()
    return 0


def cmd_kwic(args) -> int:
    lib = _open_library(args.library)
    rows = corpus_tools.kwic(_lib_docs(lib, args.tag), args.term, width=args.width)
    lib.close()
    for r in rows:
        print(f"{r['title'][:24]:24}  …{r['left']:>{args.width}}  [{r['match']}]  {r['right']}…")
    print(f"{len(rows)} occurrence(s)", file=sys.stderr)
    return 0


def cmd_dupes(args) -> int:
    lib = _open_library(args.library)
    docs = _lib_docs(lib)
    titles = {d.id: d.title or d.id for d in docs}
    lib.close()
    pairs = similarity.near_duplicates(docs, threshold=args.threshold, k=args.shingle)
    if not pairs:
        print("no near-duplicates above the threshold")
    for a, b, score in pairs:
        print(f"{score:.3f}  {a}  {titles[a][:40]}  <->  {b}  {titles[b][:40]}")
    return 0


def cmd_diff(args) -> int:
    doc = files.load_file(args.file)
    raw = doc.text
    clean_document(doc, preset=args.preset)
    cleaned = doc.text
    if args.html:
        Path(args.html).write_text(diffview.to_html(raw, cleaned), encoding="utf-8")
        print(f"wrote {args.html}")
    else:
        sys.stdout.write(diffview.to_text(raw, cleaned))
    print(json.dumps(diffview.summary(raw, cleaned)), file=sys.stderr)
    return 0


def cmd_quality(args) -> int:
    if args.file:
        doc = files.load_file(args.file)
        clean_document(doc, preset=args.preset)
    else:
        lib = _open_library(args.library)
        try:
            doc = lib.get(args.id)
        except KeyError:
            lib.close()
            return _fail(f"no document with id {args.id}")
        lib.close()
    sys.stdout.write(quality.to_text(quality.assess(doc)))
    return 0


def cmd_convert(args) -> int:
    lib = _open_library(args.library)
    try:
        doc = lib.get(args.id)
    except KeyError:
        lib.close()
        return _fail(f"no document with id {args.id}")
    lib.close()
    if args.format in ("epub", "docx"):
        if not args.out:
            return _fail("epub and docx need --out FILE")
        (exporters.to_epub if args.format == "epub" else exporters.to_docx)(doc, args.out)
        print(f"wrote {args.out}")
        return 0
    if args.format == "jsonl":
        _emit(corpus_tools.to_jsonl([doc]), args.out)
        return 0
    text = render.render_markdown(doc, citation_style=args.style) if args.format == "md" \
        else render.render_text(doc, citation_style=args.style)
    _emit(text, args.out)
    return 0


def cmd_polish(args) -> int:
    settings = cfg_mod.load(args.config)
    lib = _open_library(args.library)
    try:
        doc = lib.get(args.id)
    except KeyError:
        lib.close()
        return _fail(f"no document with id {args.id}")
    try:
        model = OllamaModel(args.model or settings["ollama_model"], settings["ollama_url"],
                            allow_remote=settings["allow_remote_models"])
    except Exception as exc:  # RemoteModelRefused and similar
        lib.close()
        return _fail(str(exc))
    try:
        polished = _polish(doc, model, threshold=args.threshold or settings["polish_threshold"])
    except PolishRejected as exc:
        lib.close()
        return _fail(f"polish rejected: {exc}")
    except Exception as exc:  # network or model errors
        lib.close()
        return _fail(f"polish failed: {exc}")
    lib.update(polished)
    lib.close()
    print(f"polished {args.id} with {model.name}")
    return 0


def cmd_validate(args) -> int:
    problems = validate.check_markdown(Path(args.file).read_text(encoding="utf-8"))
    if not problems:
        print("ok")
        return 0
    for p in problems:
        print(f"! {p}")
    return 2


def cmd_audio(args) -> int:
    from .sources import audio

    try:
        doc = audio.transcribe(args.file, model_size=args.model, language=args.language)
    except ImportError:
        return _fail("audio needs: pip install faster-whisper")
    clean_document(doc, preset=args.preset)
    lib = _open_library(args.library)
    doc_id, new = lib.add(doc)
    lib.close()
    print(f"{'saved' if new else 'already in library'}: {doc_id}")
    return 0


def add_extra_parsers(sub) -> None:
    c = sub.add_parser("config", help="show settings or print an example config file")
    c.add_argument("action", choices=["show", "example"], nargs="?", default="show")
    c.add_argument("--file")
    c.set_defaults(func=cmd_config)

    st = sub.add_parser("stats", help="corpus statistics for the library")
    st.add_argument("--library"); st.add_argument("--tag")
    st.set_defaults(func=cmd_stats)

    tm = sub.add_parser("terms", help="most frequent non-stopwords")
    tm.add_argument("--library"); tm.add_argument("--tag"); tm.add_argument("--top", type=int, default=30)
    tm.set_defaults(func=cmd_terms)

    k = sub.add_parser("kwic", help="keyword in context across the library")
    k.add_argument("term"); k.add_argument("--library"); k.add_argument("--tag")
    k.add_argument("--width", type=int, default=40)
    k.set_defaults(func=cmd_kwic)

    d = sub.add_parser("dupes", help="near-duplicate documents in the library")
    d.add_argument("--library"); d.add_argument("--threshold", type=float, default=0.6)
    d.add_argument("--shingle", type=int, default=5)
    d.set_defaults(func=cmd_dupes)

    df = sub.add_parser("diff", help="show what cleaning removed from a file")
    df.add_argument("file"); df.add_argument("--preset", choices=sorted(PRESETS), default="default")
    df.add_argument("--html", help="write an HTML diff to this path")
    df.set_defaults(func=cmd_diff)

    q = sub.add_parser("quality", help="quality report for a file or library document")
    q.add_argument("file", nargs="?"); q.add_argument("--id"); q.add_argument("--library")
    q.add_argument("--preset", choices=sorted(PRESETS), default="default")
    q.set_defaults(func=cmd_quality)

    cv = sub.add_parser("convert", help="export a library document as md, txt, jsonl, epub or docx")
    cv.add_argument("id"); cv.add_argument("--format", choices=["md", "txt", "jsonl", "epub", "docx"], default="md")
    cv.add_argument("--style", choices=citations.STYLES, default="apa")
    cv.add_argument("--out"); cv.add_argument("--library")
    cv.set_defaults(func=cmd_convert)

    pl = sub.add_parser("polish", help="polish a library document with a local model (Ollama)")
    pl.add_argument("id"); pl.add_argument("--library"); pl.add_argument("--model")
    pl.add_argument("--threshold", type=float); pl.add_argument("--config")
    pl.set_defaults(func=cmd_polish)

    vd = sub.add_parser("validate", help="check a Markdown file for broken footnotes, headings and links")
    vd.add_argument("file")
    vd.set_defaults(func=cmd_validate)

    au = sub.add_parser("audio", help="transcribe an audio or video file (needs faster-whisper)")
    au.add_argument("file"); au.add_argument("--model", default="base"); au.add_argument("--language")
    au.add_argument("--preset", choices=sorted(PRESETS), default="default"); au.add_argument("--library")
    au.set_defaults(func=cmd_audio)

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
    add_extra_parsers(sub)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
