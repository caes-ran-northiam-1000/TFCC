"""Background fetch, clean, batch, and channel workers."""
from . import common as _common
from .common import *  # noqa: F403

class _FetchWorker(QThread):
    """Fetch a source off the UI thread. Cleaning happens on the UI thread
    afterwards (it is local CPU work and fast for one document)."""

    done = Signal(object)   # raw Document
    failed = Signal(str)

    def __init__(self, source: str, preset: str = "youtube-auto", citation_style: str = "apa"):
        super().__init__()
        self.source = source
        self.preset = preset
        self.citation_style = citation_style

    def run(self) -> None:
        try:
            self.done.emit(session.fetch_document(self.source))
        except Exception as exc:  # noqa: BLE001 - surface any failure to the UI
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _PolishWorker(QThread):
    """Run tfcc.polish against a library document with a local Ollama model."""

    done = Signal(object)   # polished Document
    failed = Signal(str)

    def __init__(self, doc: Document, cfg: dict):
        super().__init__()
        self.doc = doc
        self.cfg = cfg

    def run(self) -> None:
        try:
            from tfcc.models import OllamaModel
            from tfcc.polish import polish_document
            model = OllamaModel(self.cfg["ollama_model"], self.cfg["ollama_url"],
                                allow_remote=self.cfg["allow_remote_models"])
            polished = polish_document(self.doc, model,
                                       threshold=self.cfg["polish_threshold"])
            self.done.emit(polished)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _ChannelWorker(QThread):
    """Resolve a channel/playlist/video-list into video URLs, then run the
    corpus batch one item at a time (fetch -> clean -> collect -> batch save)."""

    started = Signal(int)
    resolved = Signal(object)
    progressed = Signal(int, int, str)
    item_saved = Signal(str, str)
    item_failed = Signal(str, str)
    item_stage = Signal(str, str)
    logline = Signal(str)
    finished = Signal(object, object)         # RunReport, list[Document]
    failed = Signal(str)

    def __init__(self, shell: "StudioWindow", source: str, out_dir: str,
                 preset: str, style: str, fmt: str, interval: float,
                 retries: int, collection: str, library_path: str,
                 workers: int = 1, force: bool = False,
                 source_override: list[str] | None = None):
        super().__init__(shell)
        self.shell = shell
        self.source = source
        self.out_dir = out_dir
        self.preset = preset
        self.style = style
        self.fmt = fmt
        self.interval = interval
        self.retries = retries
        self.collection = collection
        self.library_path = library_path
        self.workers = workers
        self.force = force
        self.source_override = list(source_override or [])
        self._cancelled = False

    @staticmethod
    def _current_item_for(doc: Document) -> str:
        return doc.source_url or ""

    def run(self) -> None:
        if self.source_override:
            inputs = list(self.source_override)
            resolved_items = [{"url": item, "title": item, "duration": None,
                               "thumbnail": ""} for item in inputs]
        else:
            try:
                resolved_items, self._resolve_how = channels.resolve_source_details(
                    self.source)
                inputs = [item["url"] for item in resolved_items]
            except Exception as exc:  # noqa: BLE001
                self.failed.emit(f"could not resolve source: {exc}")
                return
        if not inputs:
            # not a channel/video list — treat as a generic batch source
            # (URL, URL-list file, feed, sitemap or folder)
            try:
                inputs = list(corpus.plan_inputs(self.source))
            except Exception as exc:  # noqa: BLE001
                self.failed.emit(f"could not resolve source: {exc}")
                return
        if not inputs:
            self.failed.emit(
                "no inputs found — paste a channel/playlist URL, video "
                "URLs/IDs, a URL list, feed, sitemap or folder")
            return
        if not resolved_items:
            resolved_items = [{"url": item, "title": item, "duration": None,
                           "thumbnail": ""} for item in inputs]
        metadata_by_url = {str(item.get("url") or ""): item
                           for item in resolved_items}
        self.resolved.emit(resolved_items)
        total = len(inputs)
        self.logline.emit(
            f"resolved {total} item(s) via "
            f"{getattr(self, '_resolve_how', 'source')}")
        self.started.emit(total)
        collected: list[Document] = []
        attempted = [0]
        fetch_calls: dict[str, int] = {}
        saved_details: dict[str, str] = {}

        def storer(doc: Document):
            collected.append(doc)
            item = self._current_item_for(doc)
            t0 = doc.extra.pop("tfcc_fetch_t0", None)
            elapsed = f", {time.monotonic() - t0:.1f}s" if t0 else ""
            try:
                fname = corpus.stable_filename(
                    doc, "txt" if self.fmt == "txt" else "md")
            except Exception:  # noqa: BLE001
                fname = ""
            words = len((doc.text or "").split())
            self.item_stage.emit(item, "cleaned — writing file")
            detail = (
                f"{doc.title or doc.id}  ·  {fname}  ·  "
                f"{len(doc.blocks)} blocks, {words} words{elapsed}")
            saved_details[item] = detail
            fetch_input = str(doc.extra.get("tfcc_fetch_input") or "")
            if fetch_input:
                saved_details[fetch_input] = detail
            return doc.id, True

        def on_saved(item: str, _doc: Document) -> None:
            detail = (saved_details.get(item)
                      or saved_details.get(str(_doc.extra.get("tfcc_fetch_input") or ""))
                      or saved_details.get(self._current_item_for(_doc), "")
                      or f"{_doc.title or _doc.id}")
            self.item_saved.emit(item, detail)

        def fetch(item: str) -> Document:
            n = fetch_calls[item] = fetch_calls.get(item, 0) + 1
            attempted[0] += 1
            self.progressed.emit(attempted[0], total, item)
            if n > 1:
                self.item_stage.emit(item, f"retry attempt {n}…")
            else:
                self.item_stage.emit(item, "fetching transcript…")
            try:
                doc = session.fetch_document(
                    item, cache_dir=Path(self.out_dir) / ".http-cache")
            except Exception as exc:  # noqa: BLE001
                self.item_failed.emit(item, f"{type(exc).__name__}: {exc}")
                raise
            doc.extra["tfcc_fetch_input"] = item
            metadata = metadata_by_url.get(item, {})
            if metadata.get("channel"):
                doc.extra["channel"] = metadata["channel"]
            if metadata.get("playlist"):
                doc.extra["playlist"] = metadata["playlist"]
            doc.extra["tfcc_fetch_t0"] = time.monotonic()
            self.item_stage.emit(
                item, f"fetched — {len(doc.blocks)} blocks, "
                      f"{len((doc.text or '').split())} words, "
                      f"{doc.source_type}")
            return doc

        lib = None
        try:
            lib = session.open_library(self.library_path)
            manifest = corpus.Manifest(Path(self.out_dir) / "channel-manifest.json")
            manifest.ensure(inputs)
            already = sum(
                1 for i in inputs
                if not self.force and manifest.entries[i].status == "done")
            if already:
                self.logline.emit(
                    f"{already} item(s) already done in manifest — "
                    "skipping (Re-run done redoes them)")
            report = corpus.run_batch(
                inputs, manifest=manifest, out_dir=self.out_dir,
                fetcher=fetch,
                processor=session.clean_processor(self.preset),
                storer=storer, fmt=self.fmt, citation_style=self.style,
                workers=self.workers, interval=self.interval,
                retries=self.retries, force=self.force,
                cancel=lambda: self._cancelled,
                on_saved=on_saved,
            )
            # batch save: everything lands in the library at the end
            saved = dup = 0
            for doc in collected:
                doc_id, is_new = lib.add(doc)
                if self.collection:
                    lib.add_to_collection(self.collection, doc_id)
                playlist = str(doc.extra.get("playlist") or "")
                lib.tag(doc_id, *channels.automatic_tags(
                    source_name=doc.source_name, playlist=playlist,
                    collection=self.collection))
                saved += 1 if is_new else 0
                dup += 0 if is_new else 1
            # combined citations file
            cite_path = Path(self.out_dir) / f"citations-{self.style}.txt"
            try:
                citation_docs: dict[str, Document] = {}
                for entry in manifest.entries.values():
                    if entry.status != "done" or not entry.doc_id:
                        continue
                    try:
                        citation_docs[entry.doc_id] = lib.get(entry.doc_id)
                    except KeyError:
                        self.logline.emit(
                            f"citation skipped for missing library document {entry.doc_id}")
                lines = [session.citation(doc, self.style)[0]
                         for doc in citation_docs.values()]
                cite_path.write_text(
                    "\n\n".join(lines), encoding="utf-8")
                self.logline.emit(f"citations ({self.style}) → {cite_path}")
            except Exception as exc:  # noqa: BLE001
                self.logline.emit(f"citations file failed: {exc}")
            self.logline.emit(
                f"library ← {saved} new, {dup} duplicate(s) "
                f"({self.library_path})"
                + (f"  ·  collection '{self.collection}'"
                   if self.collection else ""))
            self.logline.emit(f"index → {Path(self.out_dir) / 'index.md'}")
            self.finished.emit(report, collected)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if lib is not None:
                lib.close()


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------


__all__ = list(_common.__all__) + [name for name, value in globals().items() if name.startswith("_") and name not in _common.__all__ and getattr(value, "__module__", None) == __name__] + [name for name, value in globals().items() if not name.startswith("_") and getattr(value, "__module__", None) == __name__]
