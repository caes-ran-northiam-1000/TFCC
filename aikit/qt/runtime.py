"""Thread plumbing.

* `AgentController` runs the network/agent loop in a worker thread. Tool calls are marshalled
  back to the GUI thread (editors may only be touched there) and the worker waits for the result.
* `Background` runs any blocking callable in a thread and reports on the GUI thread.

Signals are always connected to bound methods of QObjects that live on the GUI thread, which is what
makes Qt deliver them as queued (thread-safe) calls.
"""
from __future__ import annotations

import json
import queue

from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal

from ..core.agent import AgentRunner, RunResult
from ..core.doc_tools import DocumentTools
from ..core.types import CancelToken, Cancelled, ProviderError

_ORPHAN_THREADS: set[QThread] = set()
_BACKGROUND_THREADS: set[QThread] = set()


def _release_orphan(thread) -> None:
    _ORPHAN_THREADS.discard(thread)
    try:
        thread.deleteLater()
    except RuntimeError:
        pass


class _RunThread(QThread):
    text_delta = Signal(str)
    tool_event = Signal(str, str, str, str)  # phase, name, args_json, result_json
    tool_request = Signal(str, str)          # name, args_json  (GUI thread must call deliver())
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, runner: AgentRunner, system: str, history: list, user_text: str,
                 tools, token: CancelToken, images: list[str] | None = None):
        super().__init__()
        self._runner, self._system, self._history, self._user_text = runner, system, history, user_text
        self._tools = tools
        self._token = token
        self._images = images or []
        self._results: "queue.Queue[str]" = queue.Queue()

    def deliver(self, result: str) -> None:
        self._results.put(result)

    def _execute(self, name: str, args: dict) -> str:
        self.tool_request.emit(name, json.dumps(args))
        while True:
            try:
                return self._results.get(timeout=0.1)
            except queue.Empty:
                self._token.raise_if_cancelled()

    def run(self) -> None:
        specs = self._tools.specs() if self._tools else None
        try:
            result = self._runner.run(
                self._system, self._history, self._user_text, tools=specs,
                executor=self._execute if self._tools else None,
                on_text=self.text_delta.emit,
                on_tool=lambda phase, name, args, res: self.tool_event.emit(phase, name, json.dumps(args), res),
                images=self._images)
        except Cancelled:
            self.done.emit(RunResult(cancelled=True))
        except ProviderError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:  # never let a worker crash the app
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.done.emit(result)


class AgentController(QObject):
    """One in-flight AI request at a time."""
    text_delta = Signal(str)
    tool_event = Signal(str, str, str, str)
    run_finished = Signal(object)  # RunResult (result.cancelled is True when stopped)
    run_failed = Signal(str)
    busy_changed = Signal(bool)

    def __init__(self, kit, parent: QObject | None = None):
        super().__init__(parent)
        self.kit = kit
        self._thread: _RunThread | None = None
        self._token: CancelToken | None = None
        self._tools: DocumentTools | None = None
        self._zombies: list[_RunThread] = []
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.shutdown)

    @property
    def busy(self) -> bool:
        return self._thread is not None

    def start(self, provider_id: str, model: str, system: str, history: list[dict], user_text: str,
              tools: DocumentTools | None = None, images: list[str] | None = None) -> None:
        if self._thread is not None:
            return
        try:
            provider = self.kit.provider(provider_id)
        except ProviderError as exc:
            self.run_failed.emit(str(exc))
            return
        if not provider.configured:
            self.run_failed.emit("No API key is set for this provider. Add one in Settings.")
            return
        self._token = CancelToken()
        max_steps = int(self.kit.config.get("generation.max_tool_steps", 12))
        runner = AgentRunner(provider, model, self._token, max_steps)
        self._tools = tools
        thread = _RunThread(runner, system, history, user_text, tools, self._token, images)
        thread.text_delta.connect(self._on_text)
        thread.tool_event.connect(self._on_tool_event)
        thread.tool_request.connect(self._on_tool_request)
        thread.done.connect(self._on_done)
        thread.failed.connect(self._on_failed)
        thread.finished.connect(self._on_thread_finished)
        self._thread = thread
        self.busy_changed.emit(True)
        thread.start()

    def cancel(self) -> None:
        if self._token is not None:
            self._token.cancel()

    def shutdown(self) -> None:
        """Cancel an active request before the Qt application exits."""
        thread = self._thread
        if thread is None:
            return
        self.cancel()
        if not thread.wait(1800):
            # Keep a strong reference if a network implementation does not stop promptly.
            _ORPHAN_THREADS.add(thread)
            thread.finished.connect(lambda t=thread: _release_orphan(t))
        else:
            try:
                thread.deleteLater()
            except RuntimeError:
                pass
        self._thread = None
        self._token = None
        self.busy_changed.emit(False)

    # -- slots (GUI thread) ----------------------------------------------
    def _on_text(self, delta: str) -> None:
        self.text_delta.emit(delta)

    def _on_tool_event(self, phase: str, name: str, args_json: str, result: str) -> None:
        self.tool_event.emit(phase, name, args_json, result)

    def _on_tool_request(self, name: str, args_json: str) -> None:
        thread = self._thread
        if thread is None:
            return
        try:
            args = json.loads(args_json)
        except ValueError:
            args = {}
        if self._tools is None:
            result = json.dumps({"ok": False, "error": "No tools are available."})
        else:
            result = self._tools.execute(name, args if isinstance(args, dict) else {})
        thread.deliver(result)

    def _finish(self) -> None:
        thread, self._thread, self._token = self._thread, None, None
        if thread is not None:
            # The queued `done`/`failed` signal can be delivered after QThread.finished.
            # In that case the finished signal has already happened and cannot release
            # a newly-added zombie reference, so delete it directly instead.
            if thread.isFinished():
                thread.deleteLater()
            else:
                self._zombies.append(thread)
        self.busy_changed.emit(False)

    def _on_done(self, result: RunResult) -> None:
        self._finish()
        self.run_finished.emit(result)

    def _on_failed(self, message: str) -> None:
        self._finish()
        self.run_failed.emit(message)

    def _on_thread_finished(self) -> None:
        sender = self.sender()
        if sender in self._zombies:
            self._zombies.remove(sender)  # type: ignore[arg-type]
            sender.deleteLater()


def _release_background(thread) -> None:
    _BACKGROUND_THREADS.discard(thread)
    try:
        thread.deleteLater()
    except RuntimeError:
        pass


class _BgThread(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            self.done.emit(self._fn())
        except Exception as exc:
            self.failed.emit(str(exc) or type(exc).__name__)


class Background(QObject):
    """Run `fn()` off the GUI thread; `on_done(result)` / `on_fail(message)` run on the GUI thread."""

    def __init__(self, parent: QObject, fn, on_done=None, on_fail=None):
        super().__init__(parent)
        self._on_done, self._on_fail = on_done, on_fail
        self._thread = _BgThread(fn)
        _BACKGROUND_THREADS.add(self._thread)
        self._thread.finished.connect(lambda t=self._thread: _release_background(t))
        self._thread.done.connect(self._done)
        self._thread.failed.connect(self._failed)

    def start(self) -> "Background":
        self._thread.start()
        return self

    def _cleanup(self) -> None:
        self._thread.wait()
        self.deleteLater()

    def _done(self, result) -> None:
        try:
            if self._on_done:
                self._on_done(result)
        finally:
            self._cleanup()

    def _failed(self, message: str) -> None:
        try:
            if self._on_fail:
                self._on_fail(message)
        finally:
            self._cleanup()
