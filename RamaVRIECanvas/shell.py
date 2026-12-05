"""Shell process session used by rich workspace pages."""
from __future__ import annotations

import codecs
import os
import sys
import tempfile
from typing import Optional
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

class ShellSession(QObject):
    """Runs one command at a time; merged stdout/stderr is streamed as text (ANSI preserved)."""
    started = Signal(str)             # label (command line)
    output = Signal(str)
    finished = Signal(int, str)       # exit code, "ok" | "crashed" | "failed" | "timeout"

    def __init__(self, cwd: Optional[str] = None, parent=None, env: Optional[dict] = None, timeout: Optional[int] = None):
        super().__init__(parent)
        self.cwd, self.env, self.timeout = cwd or os.getcwd(), env or {}, timeout
        self._proc: Optional[QProcess] = None
        self._dec = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._timed_out = False
        self._tmp: Optional[str] = None

    @property
    def running(self) -> bool:
        return self._proc is not None

    def run(self, command: str) -> None:
        if os.name == "nt":
            self._start(os.environ.get("COMSPEC", "cmd.exe"), ["/d", "/s", "/c", command], command)
        else:
            self._start(os.environ.get("SHELL") or "/bin/sh", ["-c", command], command)

    def run_code(self, lang: str, code: str) -> None:
        lang = lang.lower()
        if lang in ("python", "py"):
            fd, path = tempfile.mkstemp(suffix=".py", prefix="rich_snippet_")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(code)
            self._tmp = path
            self._start(sys.executable, ["-u", path], f"python snippet ({len(code.splitlines())} lines)")
        elif lang == "powershell":
            self._start("powershell", ["-NoProfile", "-Command", code], "powershell snippet")
        else:
            self.run(code)

    def run_argv(self, program: str, args: list, label: Optional[str] = None) -> None:
        self._start(program, list(args), label or " ".join([program, *args]))

    def kill(self) -> None:
        if self._proc:
            self._proc.kill()

    def _start(self, program: str, args: list, label: str) -> None:
        if self._proc:
            raise RuntimeError("a command is already running")
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        p.setWorkingDirectory(self.cwd)
        env = QProcessEnvironment.systemEnvironment()
        for k, v in {"FORCE_COLOR": "1", "CLICOLOR_FORCE": "1", "PYTHONUNBUFFERED": "1", "TERM": "xterm-256color", **self.env}.items():
            env.insert(k, v)
        p.setProcessEnvironment(env)
        p.readyReadStandardOutput.connect(self._read)
        p.finished.connect(self._done)
        p.errorOccurred.connect(self._error)
        self._dec = codecs.getincrementaldecoder("utf-8")("replace")
        self._proc, self._timed_out = p, False
        self.started.emit(label)
        p.start(program, args)
        if self.timeout:
            self._timer.start(self.timeout * 1000)

    def _read(self) -> None:
        if self._proc:
            text = self._dec.decode(bytes(self._proc.readAllStandardOutput()))
            if text:
                self.output.emit(text)

    def _cleanup(self) -> None:
        self._timer.stop()
        if self._proc:
            self._proc.deleteLater()
        self._proc = None
        if self._tmp:
            try:
                os.unlink(self._tmp)
            except OSError:
                pass
            self._tmp = None

    def _done(self, code: int, status) -> None:
        self._read()
        tail = self._dec.decode(b"", final=True)
        if tail:
            self.output.emit(tail)
        crashed = status == QProcess.ExitStatus.CrashExit
        state = "timeout" if self._timed_out else "crashed" if crashed else "ok"
        self._cleanup()
        self.finished.emit(code, state)

    def _error(self, err) -> None:
        if err == QProcess.ProcessError.FailedToStart:
            self.output.emit("failed to start process\n")
            self._cleanup()
            self.finished.emit(-1, "failed")

    def _on_timeout(self) -> None:
        self._timed_out = True
        self.output.emit(f"\n[timed out after {self.timeout}s]\n")
        self.kill()
