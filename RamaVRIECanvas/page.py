"""Rich WebEngine page and page-level messaging APIs."""
from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import QFile, QIODevice, QTimer, QUrl, Signal
from PySide6.QtGui import QColor
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineScript, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog, QMenu

from .bridge import _Bridge, _Page, _on_download, _dumps, _open_external, _fence_safe, _FENCE
from .context_menu import _add_viewer_core_actions, _add_viewer_selection_actions
from .html import _build_html
from .shell import ShellSession
from .stream import StreamWorker

_DL_CONNECTED = False

class RichPage(QWebEngineView):
    ready = Signal()                  # page loaded
    bridge_ready = Signal()           # QWebChannel connected (JS -> Python events flow)
    event = Signal(str, object)       # (name, payload) from the page / widgets
    actionRequested = Signal(str, str)
    streaming = Signal(bool)
    theme_changed = Signal(str)

    def __init__(self, parent=None, *, assets_dir: Optional[str] = None, theme: str = "auto"):
        super().__init__(parent)
        global _DL_CONNECTED
        self._p = _Page(self)
        self._p.owner = self
        self.setPage(self._p)
        st = self.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        if not _DL_CONNECTED:
            self._p.profile().downloadRequested.connect(_on_download)
            _DL_CONNECTED = True

        self._assets_dir = assets_dir
        self._handlers: dict[str, tuple[Callable, bool]] = {"__lib": (self._serve_lib, False)}   # page-only: lazy library source
        self._queue: list[Callable] = []
        self._buf: list[str] = []
        self._ready = False
        self._streaming = False
        self._worker: Optional[StreamWorker] = None
        self.shell: Optional[ShellSession] = None
        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(16)
        self._flush_timer.timeout.connect(self._flush)

        self._bridge = _Bridge(self)
        self._bridge.message.connect(self._on_message)
        self._channel = QWebChannel(self)
        self._channel.registerObject("bridge", self._bridge)
        self._p.setWebChannel(self._channel)
        self._inject_webchannel_js()

        self.loadFinished.connect(self._loaded)
        html = _build_html(assets_dir)
        if len(html.encode("utf-8")) > 1_800_000:          # setHtml is capped at 2 MB; inlined offline libs can exceed it
            self._tmpdir = tempfile.mkdtemp(prefix="rich_page_")
            path = os.path.join(self._tmpdir, "index.html")
            Path(path).write_text(html, encoding="utf-8")
            self.load(QUrl.fromLocalFile(path))
        else:
            self.setHtml(html, QUrl("https://rich.local/"))   # https origin: CDN scripts + clipboard work
        self.set_theme(theme)

    def contextMenuEvent(self, event):  # noqa: N802
        if not self.property("_viewer_native_text_services"):
            super().contextMenuEvent(event)
            return
        self._create_viewer_context_menu().exec(event.globalPos())

    def _create_viewer_context_menu(self) -> QMenu:
        selected_text = self.selectedText()
        menu = QMenu(self)
        _add_viewer_core_actions(menu, self.page())
        services_menu = _add_viewer_selection_actions(menu, selected_text)
        if services_menu is not None:
            services_menu.setParent(menu)
        return menu

    # ---- plumbing
    def _inject_webchannel_js(self) -> None:
        f = QFile(":/qtwebchannel/qwebchannel.js")
        if not f.open(QIODevice.OpenModeFlag.ReadOnly):
            return
        src = bytes(f.readAll()).decode("utf-8")
        f.close()
        s = QWebEngineScript()
        s.setName("qwebchannel")
        s.setSourceCode(src)
        s.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        s.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        s.setRunsOnSubFrames(False)
        self._p.scripts().insert(s)

    def _loaded(self, ok: bool) -> None:
        self._ready = ok
        for fn in self._queue:
            fn()
        self._queue.clear()
        if ok:
            self.ready.emit()

    def _run(self, js: str, cb: Optional[Callable] = None) -> None:
        def go():
            self._p.runJavaScript(js, cb) if cb else self._p.runJavaScript(js)
        go() if self._ready else self._queue.append(go)

    def _js(self, fn: str, *args, cb: Optional[Callable] = None) -> None:
        self._run(f"window.rich.{fn}({','.join(_dumps(a) for a in args)})", cb)

    def _call(self, fn: str, *args) -> None:               # preserves ordering with buffered stream chunks
        self._flush()
        self._js(fn, *args)

    def _flush(self) -> None:
        if self._buf:
            chunk, self._buf = "".join(self._buf), []
            self._js("push", chunk)

    def _set_streaming(self, on: bool) -> None:
        if on != self._streaming:
            self._streaming = on
            self.streaming.emit(on)

    @property
    def is_streaming(self) -> bool:
        return self._streaming

    def _on_message(self, msg: dict) -> None:
        t = msg.get("type")
        if t == "ready":
            self.bridge_ready.emit()
        elif t == "event":
            name, data = str(msg.get("name", "")), msg.get("data")
            if name == "theme":
                mode = (data or {}).get("mode", "light")
                self._p.setBackgroundColor(QColor("#141417" if mode == "dark" else "#ffffff"))
                self.theme_changed.emit(mode)
            else:
                self.event.emit(name, data)
        elif t == "call":
            self._handle_call(msg)

    def _handle_call(self, msg: dict) -> None:
        cid, name, origin = msg.get("id"), str(msg.get("name", "")), msg.get("origin", "page")
        try:
            entry = self._handlers.get(name)
            if not entry:
                raise LookupError(f"unknown handler '{name}'")
            fn, widget_ok = entry
            if origin == "widget" and not widget_ok:
                raise PermissionError(f"'{name}' is not available to widgets")
            self._js("resolve", cid, True, fn(msg.get("args")))
        except Exception as e:
            self._js("resolve", cid, False, f"{type(e).__name__}: {e}")

    def _serve_lib(self, args: Any) -> str:
        """Source of a lazily loaded front-end library from ``assets_dir`` (offline mode). Whitelisted names only."""
        from .html import CSS_LIBS, LIBS
        args = args if isinstance(args, dict) else {}
        name, kind = str(args.get("name", "")), str(args.get("kind") or "js")
        table = CSS_LIBS if kind == "css" else LIBS
        if name not in table or not self._assets_dir:
            raise LookupError(f"no local copy of '{name}'")
        path = Path(self._assets_dir) / table[name][1]
        if not path.is_file():
            raise FileNotFoundError(table[name][1])
        return path.read_text(encoding="utf-8", errors="replace")

    # ---- handlers (Python callable from the page)
    def register(self, name: str, fn: Optional[Callable] = None, *, widget: bool = False):
        def deco(f):
            self._handlers[name] = (f, widget)
            return f
        return deco(fn) if fn else deco

    # ---- messages & streaming
    def add_user(self, text: str, attachments: Optional[list] = None) -> str:
        mid = "u" + uuid.uuid4().hex[:8]
        self._call("user", text, attachments or [], mid)
        return mid

    def add_message(self, markdown: str, role: str = "assistant") -> str:
        mid = "m" + uuid.uuid4().hex[:8]
        self._call("add", markdown, role, mid)
        return mid

    def begin(self, msg_id: Optional[str] = None) -> str:
        msg_id = msg_id or "m" + uuid.uuid4().hex[:8]
        self._call("begin", msg_id)
        self._set_streaming(True)
        return msg_id

    def stream(self, chunk: str) -> None:
        if chunk:
            self._buf.append(chunk)
            if not self._flush_timer.isActive():
                self._flush_timer.start()

    def resume(self, msg_id: str) -> None:
        """Re-open a finished assistant message so more chunks can be appended to it (no clear, no flicker)."""
        self._call("resume", msg_id)
        self._set_streaming(True)

    def end(self) -> None:
        self._call("end")
        self._set_streaming(False)

    def stream_from(self, source, *, msg_id: Optional[str] = None) -> StreamWorker:
        """source: iterable of str, or a zero-arg callable returning one (runs on a worker thread)."""
        self.stop_stream()
        self.begin(msg_id)
        w = StreamWorker(source, self)
        w.chunk.connect(self.stream)
        w.failed.connect(lambda m: self.stream(f"\n\n> [!DANGER]\n> {m}\n"))
        w.finished.connect(lambda w=w: self._worker_done(w))
        self._worker = w
        w.start()
        return w

    def _worker_done(self, w: StreamWorker) -> None:
        if self._worker is w:
            self._worker = None
            self.end()
        w.deleteLater()

    def stop_stream(self) -> None:
        w, self._worker = self._worker, None
        if w:
            w.stop()
            try:
                w.chunk.disconnect(self.stream)
            except (TypeError, RuntimeError):
                pass
            self.end()

    def replace(self, msg_id: str, markdown: str) -> None: self._call("replace", msg_id, markdown)
    def remove(self, msg_id: str) -> None: self._call("remove", msg_id)
    def clear(self) -> None: self._call("clear")
    def scroll_to_bottom(self) -> None: self._call("scrollBottom")
    def set_stream_mode(self, instant: bool) -> None: self._call("speed", bool(instant))

    def set_reveal(self, *, min_cps: Optional[int] = None, tau_ms: Optional[int] = None,
                   word_snap: Optional[bool] = None, fade: Optional[bool] = None) -> None:
        """Tune the streaming reveal. ``min_cps``: floor speed (chars/s); ``tau_ms``: backlog catch-up time constant
        (smaller = snappier); ``word_snap``: reveal on word boundaries; ``fade``: fade-in of new blocks."""
        cfg = {"minCps": min_cps, "tau": tau_ms, "word": word_snap, "fade": fade}
        self._call("reveal", {k: v for k, v in cfg.items() if v is not None})

    def set_virtualization(self, on: bool) -> None:
        """Unmount far off-screen finished messages (default on). Turned off automatically while searching/exporting."""
        self._call("virtualize", bool(on))

    def prefetch_libs(self, *names: str) -> None:
        """Warm lazily loaded libraries ('katex', 'mermaid', 'chart', 'hljs', 'worker') ahead of first use."""
        self._call("prefetch", list(names))
    def set_theme(self, mode: str) -> None: self._call("theme", mode)       # "auto" | "light" | "dark"
    def push_to_widgets(self, name: str, data: Any = None) -> None: self._call("dispatch", name, data)

    # ---- state
    def get_messages(self, callback: Callable[[list], None]) -> None:
        self._flush()
        self._js("state", cb=callback)

    def load_messages(self, items: list) -> None:
        self._call("load", items)

    # ---- shell integration
    def attach_shell(self, shell: ShellSession) -> ShellSession:
        """Streams a shell's output into this page as a live ``terminal`` block."""
        self.shell = shell
        shell.started.connect(lambda label: (self.begin(), self.stream(f"{_FENCE}terminal\n$ {_fence_safe(label.splitlines()[0] if label else '')}\n")))
        shell.output.connect(lambda text: self.stream(_fence_safe(text)))
        shell.finished.connect(lambda code, state: (self.stream(f"\n[{'exit ' + str(code) if state == 'ok' else state}]\n{_FENCE}\n"), self.end()))
        return shell

    # ---- search / exports
    def find(self, text: str, backwards: bool = False) -> None:
        self.set_virtualization(not text)            # every message must be in the DOM to be searchable
        if not text:
            self._p.findText("")
        elif backwards:
            self._p.findText(text, QWebEnginePage.FindFlag.FindBackward)
        else:
            self._p.findText(text)

    def export_markdown(self) -> None:
        self._flush()
        self._run("window.rich.markdown()", lambda t: self._save_text(t, "conversation.md", "Markdown (*.md)"))

    def export_html(self) -> None:
        self._flush()
        self._js("virtualize", False)
        def go():
            self._run("window.rich.staticHtml()", lambda t: (self.set_virtualization(True), self._save_text(t, "conversation.html", "HTML (*.html)")))
        QTimer.singleShot(450, go)                   # let remounted messages (and diagrams) finish rendering

    def export_pdf(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export PDF", os.path.expanduser("~/conversation.pdf"), "PDF (*.pdf)")
        if path:
            self._flush()
            self._js("virtualize", False)
            def go():
                self._p.printToPdf(path)
                QTimer.singleShot(1500, lambda: self.set_virtualization(True))
            QTimer.singleShot(600, go)

    def _save_text(self, text: Optional[str], name: str, flt: str) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save", os.path.join(os.path.expanduser("~"), name), flt)
        if path and text is not None:
            Path(path).write_text(text, encoding="utf-8")
