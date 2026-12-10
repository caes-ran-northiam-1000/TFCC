"""Tabbed workspace shell, composer, and shell-command integration."""
from __future__ import annotations

import base64
import json
import mimetypes
import os
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu,
                               QMessageBox, QPlainTextEdit, QPushButton, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from .bridge import _open_external
from .page import RichPage
from .shell import ShellSession

# ======================================================================================================
# Workspace shell: tabs + composer + commands
# ======================================================================================================
def _qss(dark: bool) -> str:
    bg, fg, card, border, accent = (("#141417", "#ececf2", "#1d1d22", "#33333b", "#8097ff") if dark
                                    else ("#ffffff", "#1c1c21", "#f6f6f9", "#e0e0e7", "#4c6ef5"))
    return (f"QWidget{{background:{bg};color:{fg};}}"
            f"QPlainTextEdit,QLineEdit{{background:{card};border:1px solid {border};border-radius:10px;padding:6px 8px;selection-background-color:{accent};}}"
            f"QPushButton,QToolButton{{background:{card};border:1px solid {border};border-radius:10px;padding:6px 12px;}}"
            f"QPushButton:hover,QToolButton:hover{{border-color:{accent};}}QPushButton:disabled{{color:#888;}}"
            f"QToolButton::menu-indicator{{image:none;}}QTabWidget::pane{{border:0;}}"
            f"QTabBar::tab{{background:{card};border:1px solid {border};border-bottom:0;border-top-left-radius:8px;border-top-right-radius:8px;padding:6px 14px;margin-right:2px;}}"
            f"QTabBar::tab:selected{{background:{bg};color:{accent};}}"
            f"QMenu{{background:{card};border:1px solid {border};}}QMenu::item{{padding:6px 18px;}}QMenu::item:selected{{background:{accent};color:#fff;}}"
            f"QLabel#status{{color:#888;}}")


class _Composer(QPlainTextEdit):
    submitted = Signal()
    files_dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setPlaceholderText("Message\u2026  Enter = send \u00b7 Shift+Enter = newline \u00b7 /help \u00b7 !shell command \u00b7 drop files to attach")
        self.setFixedHeight(56)
        self.textChanged.connect(self._fit)

    def _fit(self) -> None:
        self.setFixedHeight(max(56, min(160, int(self.document().size().height()) + 14)))

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submitted.emit()
            return
        super().keyPressEvent(e)

    def dragEnterEvent(self, e) -> None:
        e.acceptProposedAction() if e.mimeData().hasUrls() else super().dragEnterEvent(e)

    def dragMoveEvent(self, e) -> None:
        e.acceptProposedAction() if e.mimeData().hasUrls() else super().dragMoveEvent(e)

    def dropEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            self.files_dropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()
        else:
            super().dropEvent(e)


class RichWorkspace(QWidget):
    """Tabbed chat/workspace shell around RichPage.

    responder(page, text, attachments) -> iterable[str]   (runs on a worker thread; stream tokens)
    """
    prompted = Signal(object, str, list)            # (page, text, attachments)
    eventEmitted = Signal(object, str, object)      # (page, name, payload) for every page event

    def __init__(self, parent=None, *, root: Optional[str] = None, assets_dir: Optional[str] = None,
                 responder: Optional[Callable] = None, theme: str = "auto"):
        super().__init__(parent)
        self.setWindowTitle("Rich workspace")
        self.resize(1040, 860)
        self.root, self.assets_dir, self.responder = root or os.getcwd(), assets_dir, responder
        self._theme = theme
        self._handlers: dict[str, tuple[Callable, bool]] = {}
        self._last: dict[RichPage, tuple[str, list]] = {}
        self._shells: dict[RichPage, ShellSession] = {}
        self._atts: list[dict] = []
        self._zoom = 1.0
        self._reveal_cfg: dict = {}          # streaming-reveal settings applied to every page (present and future)
        self._virt = True
        self.commands: dict[str, tuple[Callable, str]] = {}

        # toolbar
        bar = QHBoxLayout()
        new_b = QPushButton("+ Tab")
        new_b.clicked.connect(lambda: self.new_page())
        theme_b = QPushButton("Theme")
        theme_b.clicked.connect(self._cycle_theme)
        exp = QToolButton()
        exp.setText("Export \u25be")
        exp.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        m = QMenu(exp)
        m.addAction("Markdown\u2026", lambda: self.current_page().export_markdown())
        m.addAction("HTML\u2026", lambda: self.current_page().export_html())
        m.addAction("PDF\u2026", lambda: self.current_page().export_pdf())
        m.addSeparator()
        m.addAction("Save workspace\u2026", self._save_dialog)
        m.addAction("Load workspace\u2026", self._load_dialog)
        exp.setMenu(m)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find in page (Ctrl+F)")
        self.search.setMaximumWidth(240)
        self.search.textChanged.connect(lambda t: self.current_page().find(t))
        self.search.returnPressed.connect(lambda: self.current_page().find(self.search.text()))
        for w in (new_b, theme_b, exp):
            bar.addWidget(w)
        bar.addStretch(1)
        bar.addWidget(self.search)

        # tabs
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.tabBarDoubleClicked.connect(self._rename_tab)
        self.tabs.currentChanged.connect(lambda _: self._refresh_busy())

        # composer
        self.composer = _Composer()
        self.composer.submitted.connect(self._submit_from_composer)
        self.composer.files_dropped.connect(self.attach_files)
        self.send_b, self.stop_b = QPushButton("Send"), QPushButton("Stop")
        attach_b = QPushButton("\U0001F4CE")
        attach_b.setToolTip("Attach files")
        attach_b.clicked.connect(self._pick_files)
        self.send_b.clicked.connect(self._submit_from_composer)
        self.stop_b.clicked.connect(self._stop)
        self.stop_b.setEnabled(False)
        side = QVBoxLayout()
        side.addWidget(self.send_b)
        side.addWidget(self.stop_b)
        row = QHBoxLayout()
        row.addWidget(attach_b, 0, Qt.AlignmentFlag.AlignTop)
        row.addWidget(self.composer, 1)
        row.addLayout(side)
        self.att_label = QLabel()
        self.att_label.setObjectName("status")
        self.att_label.hide()
        self.status = QLabel()
        self.status.setObjectName("status")

        lay = QVBoxLayout(self)
        lay.addLayout(bar)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.att_label)
        lay.addLayout(row)
        lay.addWidget(self.status)

        for seq, fn in (("F3", lambda: self.current_page().find(self.search.text())),
                        ("Shift+F3", lambda: self.current_page().find(self.search.text(), backwards=True)),
                        ("Ctrl+T", lambda: self.new_page()), ("Ctrl+W", lambda: self.close_tab(self.tabs.currentIndex())),
                        ("Ctrl+F", lambda: (self.search.setFocus(), self.search.selectAll())), ("Ctrl+L", lambda: self.current_page().clear()),
                        ("Ctrl+=", lambda: self.set_zoom(self._zoom + .1)), ("Ctrl+-", lambda: self.set_zoom(self._zoom - .1)),
                        ("Ctrl+0", lambda: self.set_zoom(1.0))):
            QShortcut(QKeySequence(seq), self).activated.connect(fn)

        self._register_builtin_commands()
        self._apply_qt_theme()
        self.new_page("Chat")

    # ---- pages
    def current_page(self) -> RichPage:
        return self.tabs.currentWidget()

    def pages(self) -> list:
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def new_page(self, title: str = "Chat") -> RichPage:
        page = RichPage(self, assets_dir=self.assets_dir, theme=self._theme)
        page.setZoomFactor(self._zoom)
        if self._reveal_cfg:
            page.set_reveal(**self._reveal_cfg)
        if not self._virt:
            page.set_virtualization(False)
        for name, (fn, w) in self._handlers.items():
            page.register(name, fn, widget=w)
        page.event.connect(lambda n, d, p=page: self._on_event(p, n, d))
        page.streaming.connect(lambda _s: self._refresh_busy())
        self.tabs.setCurrentIndex(self.tabs.addTab(page, title))
        return page

    def close_tab(self, i: int) -> None:
        page = self.tabs.widget(i)
        if page is None:
            return
        page.stop_stream()
        sh = self._shells.pop(page, None)
        if sh:
            sh.kill()
        self.tabs.removeTab(i)
        page.deleteLater()
        if self.tabs.count() == 0:
            self.new_page()

    def _rename_tab(self, i: int) -> None:
        if i < 0:
            return
        name, ok = QInputDialog.getText(self, "Rename tab", "Title:", text=self.tabs.tabText(i))
        if ok and name.strip():
            self.tabs.setTabText(i, name.strip())

    def register(self, name: str, fn: Callable, *, widget: bool = False) -> None:
        """Expose a Python handler to every page (present and future). widget=True lets sandboxed widgets call it."""
        self._handlers[name] = (fn, widget)
        for p in self.pages():
            p.register(name, fn, widget=widget)

    def command(self, name: str, help: str = ""):
        """Decorator: @ws.command('echo', 'repeat text') def _(ws, page, args): ..."""
        def deco(fn):
            self.commands[name.lower()] = (fn, help)
            return fn
        return deco

    # ---- theme / zoom
    def set_theme(self, mode: str) -> None:
        self._theme = mode
        for p in self.pages():
            p.set_theme(mode)
        self._apply_qt_theme()

    def _apply_qt_theme(self) -> None:
        dark = self._theme == "dark" or (self._theme == "auto" and QApplication.palette().window().color().lightness() < 128)
        self.setStyleSheet(_qss(dark))

    def _cycle_theme(self) -> None:
        order = ["auto", "light", "dark"]
        self.set_theme(order[(order.index(self._theme) + 1) % 3])
        self.current_page().add_message(f"Theme: **{self._theme}**", role="system")

    # ---- streaming feel (see RichPage.set_reveal / set_virtualization / prefetch_libs)
    def set_reveal(self, *, min_cps: Optional[int] = None, tau_ms: Optional[int] = None,
                   word_snap: Optional[bool] = None, fade: Optional[bool] = None) -> None:
        cfg = {k: v for k, v in dict(min_cps=min_cps, tau_ms=tau_ms, word_snap=word_snap, fade=fade).items() if v is not None}
        self._reveal_cfg.update(cfg)
        for p in self.pages():
            p.set_reveal(**cfg)

    def set_virtualization(self, on: bool) -> None:
        self._virt = bool(on)
        for p in self.pages():
            p.set_virtualization(self._virt)

    def prefetch_libs(self, *names: str) -> None:
        for p in self.pages():
            p.prefetch_libs(*names)

    def _cmd_reveal(self, page: RichPage, arg: str) -> None:
        nums = [x for x in arg.replace(",", " ").split() if x.replace(".", "", 1).isdigit()]
        if not nums:
            page.add_message(f"Reveal: {self._reveal_cfg or 'defaults'}\n\nUsage: `/reveal <min_chars_per_sec> [tau_ms]` (e.g. `/reveal 150 100`).", role="system")
            return
        self.set_reveal(min_cps=int(float(nums[0])), tau_ms=int(float(nums[1])) if len(nums) > 1 else None)
        page.add_message(f"Reveal set: {self._reveal_cfg}", role="system")

    @staticmethod
    def _flag(arg: str, default: bool) -> bool:
        a = arg.strip().lower()
        return True if a in ("on", "1", "true", "yes") else False if a in ("off", "0", "false", "no") else default

    def set_zoom(self, z: float) -> None:
        self._zoom = max(0.5, min(2.5, z))
        for p in self.pages():
            p.setZoomFactor(self._zoom)

    # ---- shell
    def shell_for(self, page: RichPage) -> ShellSession:
        sh = self._shells.get(page)
        if sh is None:
            sh = ShellSession(cwd=self.root, parent=self)
            page.attach_shell(sh)
            sh.started.connect(lambda _l: self._refresh_busy())
            sh.finished.connect(lambda *_: self._refresh_busy())
            self._shells[page] = sh
        return sh

    def run_shell(self, page: RichPage, command: str) -> None:
        sh = self.shell_for(page)
        if sh.running:
            page.add_message("A command is already running (Stop to cancel).", role="system")
        elif command:
            sh.run(command)

    def _run_code(self, page: RichPage, data: dict) -> None:
        lang, code = str(data.get("lang", "")), str(data.get("code", ""))
        box = QMessageBox(self)
        box.setWindowTitle("Run code?")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"Run this {lang} snippet on your machine?\nWorking directory: {self.shell_for(page).cwd}")
        box.setDetailedText(code)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        if box.exec() != QMessageBox.StandardButton.Yes:
            return
        sh = self.shell_for(page)
        if sh.running:
            page.add_message("A command is already running (Stop to cancel).", role="system")
        else:
            sh.run_code(lang, code)

    # ---- prompting
    def submit_text(self, page: RichPage, text: str, atts: Optional[list] = None) -> None:
        atts = atts or []
        shown = [{"name": a["name"], "mime": a.get("mime", ""), "b64": a.get("b64")} for a in atts]
        page.add_user(text, shown)
        self._dispatch(page, text, atts)

    def _dispatch(self, page: RichPage, text: str, atts: list, msg_id: Optional[str] = None) -> None:
        self._last[page] = (text, atts)
        self.prompted.emit(page, text, atts)
        if self.responder:
            r = self.responder
            page.stream_from(lambda: r(page, text, atts), msg_id=msg_id)

    def _submit_from_composer(self) -> None:
        page, text = self.current_page(), self.composer.toPlainText().strip()
        if not text and not self._atts:
            return
        self.composer.clear()
        if text.startswith("!"):
            self.run_shell(page, text[1:].strip())
            return
        if text.startswith("/"):
            name, _, rest = text[1:].partition(" ")
            cmd = self.commands.get(name.lower())
            if cmd:
                cmd[0](self, page, rest.strip())
                return
        atts, self._atts = self._atts, []
        self._update_att_label()
        self.submit_text(page, text, atts)

    def _stop(self) -> None:
        page = self.current_page()
        page.stop_stream()
        sh = self._shells.get(page)
        if sh and sh.running:
            sh.kill()

    def _refresh_busy(self) -> None:
        page = self.current_page()
        if page is None:
            return
        sh = self._shells.get(page)
        busy = page.is_streaming or bool(sh and sh.running)
        self.stop_b.setEnabled(busy)
        self.status.setText(("\u25cf working\u2026   " if busy else "") + f"cwd: {sh.cwd if sh else self.root}")

    # ---- page events -> actions
    def _on_event(self, page: RichPage, name: str, data: Any) -> None:
        data = data if isinstance(data, dict) else {}
        if name == "choice":
            self.submit_text(page, str(data.get("label") or data.get("value") or ""))
        elif name == "form_submit":
            self.submit_text(page, "Form submitted:\n```json\n" + json.dumps(data.get("values", {}), indent=2, ensure_ascii=False) + "\n```")
        elif name == "prompt" and data.get("text"):
            self.submit_text(page, str(data["text"]))
        elif name == "code_run":
            self._run_code(page, data)
        elif name == "regenerate":
            last = self._last.get(page)
            if last:
                self._dispatch(page, last[0], last[1], msg_id=data.get("id"))
        elif name == "open_url" and data.get("url"):
            _open_external(QUrl(str(data["url"])))
        self.eventEmitted.emit(page, name, data)

    # ---- attachments
    def _pick_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Attach files")
        if files:
            self.attach_files(files)

    def attach_files(self, paths: list) -> None:
        for p in paths:
            try:
                size = os.path.getsize(p)
                mime = mimetypes.guess_type(p)[0] or "application/octet-stream"
                att = {"name": os.path.basename(p), "mime": mime, "path": p, "size": size}
                if mime.startswith("image/") and size <= 6_000_000:
                    att["b64"] = base64.b64encode(Path(p).read_bytes()).decode()
                elif size <= 200_000:
                    try:
                        att["text"] = Path(p).read_text(encoding="utf-8")
                    except (UnicodeDecodeError, OSError):
                        pass
                self._atts.append(att)
            except OSError:
                continue
        self._update_att_label()

    def _update_att_label(self) -> None:
        self.att_label.setVisible(bool(self._atts))
        self.att_label.setText("\U0001F4CE " + ", ".join(a["name"] for a in self._atts) + "   (/detach to clear)")

    # ---- save / load
    def save_workspace(self, path: str) -> None:
        pages = self.pages()
        if not pages:
            Path(path).write_text(json.dumps({"version": 1, "tabs": []}), encoding="utf-8")
            return
        out: list = [None] * len(pages)
        left = [len(pages)]

        def make(i):
            def cb(msgs):
                out[i] = {"title": self.tabs.tabText(self.tabs.indexOf(pages[i])), "messages": msgs or []}
                left[0] -= 1
                if left[0] == 0:
                    Path(path).write_text(json.dumps({"version": 1, "tabs": out}, indent=2, ensure_ascii=False), encoding="utf-8")
                    self.status.setText(f"saved {path}")
            return cb
        for i, p in enumerate(pages):
            p.get_messages(make(i))

    def load_workspace(self, path: str) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for i in reversed(range(self.tabs.count())):
            page = self.tabs.widget(i)
            page.stop_stream()
            self.tabs.removeTab(i)
            page.deleteLater()
        for t in data.get("tabs", []) or [{"title": "Chat", "messages": []}]:
            self.new_page(t.get("title", "Chat")).load_messages(t.get("messages", []))

    def _save_dialog(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save workspace", os.path.expanduser("~/workspace.json"), "JSON (*.json)")
        if path:
            self.save_workspace(path)

    def _load_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load workspace", os.path.expanduser("~"), "JSON (*.json)")
        if path:
            self.load_workspace(path)

    # ---- built-in slash commands
    def _register_builtin_commands(self) -> None:
        c = self.command
        c("help", "list commands")(lambda ws, p, a: p.add_message(
            "**Commands**\n\n" + "\n".join(f"- `/{n}` \u2014 {h}" for n, (_, h) in sorted(ws.commands.items()))
            + "\n- `!<cmd>` \u2014 run a shell command and stream its output", role="system"))
        c("clear", "clear this tab")(lambda ws, p, a: p.clear())
        c("new", "new tab: /new [title]")(lambda ws, p, a: ws.new_page(a or "Chat"))
        c("close", "close this tab")(lambda ws, p, a: ws.close_tab(ws.tabs.currentIndex()))
        c("theme", "auto | light | dark")(lambda ws, p, a: ws.set_theme(a if a in ("auto", "light", "dark") else ws._theme))
        c("zoom", "set zoom, e.g. /zoom 1.2")(lambda ws, p, a: ws.set_zoom(float(a) if a.replace(".", "", 1).isdigit() else 1.0))
        c("speed", "instant | smooth streaming")(lambda ws, p, a: [pg.set_stream_mode(a == "instant") for pg in ws.pages()])
        c("reveal", "streaming speed: /reveal <min_cps> [tau_ms]")(lambda ws, p, a: ws._cmd_reveal(p, a))
        c("words", "word-boundary reveal: on | off")(lambda ws, p, a: ws.set_reveal(word_snap=ws._flag(a, True)))
        c("fade", "fade-in of new blocks: on | off")(lambda ws, p, a: ws.set_reveal(fade=ws._flag(a, True)))
        c("virt", "unmount far off-screen messages: on | off")(lambda ws, p, a: ws.set_virtualization(ws._flag(a, True)))
        c("prefetch", "preload libs: /prefetch katex mermaid chart hljs")(lambda ws, p, a: ws.prefetch_libs(*(a.split() or ["katex", "mermaid", "chart", "hljs"])))
        c("sh", "run a shell command: /sh ls -la")(lambda ws, p, a: ws.run_shell(p, a))
        c("detach", "clear pending attachments")(lambda ws, p, a: (ws._atts.clear(), ws._update_att_label()))
        c("export", "md | html | pdf")(lambda ws, p, a: {"html": p.export_html, "pdf": p.export_pdf}.get(a, p.export_markdown)())
        c("save", "save workspace: /save [file.json]")(lambda ws, p, a: ws.save_workspace(a) if a else ws._save_dialog())
        c("load", "load workspace: /load [file.json]")(lambda ws, p, a: ws.load_workspace(a) if a else ws._load_dialog())

        def cd(ws, p, a):
            sh = ws.shell_for(p)
            target = Path(a).expanduser() if a else Path.home()
            target = target if target.is_absolute() else Path(sh.cwd) / target
            if target.is_dir():
                sh.cwd = str(target.resolve())
                p.add_message(f"cwd \u2192 `{sh.cwd}`", role="system")
                ws._refresh_busy()
            else:
                p.add_message(f"Not a directory: `{target}`", role="system")
        c("cd", "change shell directory")(cd)

    def closeEvent(self, e) -> None:
        for p in self.pages():
            p.stop_stream()
        for sh in self._shells.values():
            sh.kill()
        super().closeEvent(e)