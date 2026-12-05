"""Local provider, credential, model, generation and editor settings UI."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QScrollArea, QSpinBox,
    QStackedWidget, QTabWidget, QVBoxLayout, QWidget, QPlainTextEdit,
)

from ..core.config import PROVIDER_LABELS
from ..core.types import ProviderError
from .runtime import Background


class AISettingsWidget(QWidget):
    """Settings panel to configure credentials and activate an AI provider locally."""

    def __init__(self, kit, parent=None):
        super().__init__(parent)
        self.kit = kit
        self._job = None
        self.setObjectName("AIKitSettingsWidget")
        self.setStyleSheet("""
            QWidget#AIKitSettingsWidget { background: palette(window); }
            QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
                padding: 5px; border: 1px solid palette(mid); border-radius: 6px;
            }
            QPushButton { padding: 6px 12px; }
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 16, 24, 16)
        outer.setSpacing(14)

        # top header row: squircle section cards
        self.nav = QWidget()
        nav_lay = QHBoxLayout(self.nav)
        nav_lay.setContentsMargins(0, 0, 0, 0)
        nav_lay.setSpacing(8)
        self._nav_btns = []
        outer.addWidget(self.nav)

        # main pane below the header cards
        self.stack = QStackedWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self.stack)
        outer.addWidget(scroll, 1)
        self._nav_index = 0
        self._build_provider_tab()
        self._build_generation_tab()
        self.status = QLabel("Settings are stored locally for this application.")
        self.status.setWordWrap(True)
        self.status.setStyleSheet("color: palette(mid); padding-top: 4px;")
        outer.addWidget(self.status)
        self._load_provider()

    def _add_page(self, title: str, page) -> None:
        page.setSizePolicy(page.sizePolicy().horizontalPolicy(),
                           page.sizePolicy().verticalPolicy())
        page.setMinimumWidth(560)
        idx = self.stack.addWidget(page)
        btn = QPushButton(title)
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setMinimumHeight(40)
        btn.setStyleSheet("""
            QPushButton { border: none; border-radius: 12px; padding: 8px 14px;
                          background: palette(mid); color: palette(text); text-align: left; }
            QPushButton:hover { background: palette(midlight); }
            QPushButton:checked { background: palette(highlight);
                                  color: palette(highlighted-text); font-weight: 600; }
        """)
        btn.clicked.connect(lambda _=False, i=idx: self._nav_select(i))
        self._nav_btns.append(btn)
        self.nav.layout().addWidget(btn)
        if idx == 0:
            btn.setChecked(True)
        self.stack.addWidget(page) if False else None

    def _nav_select(self, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for i, b in enumerate(self._nav_btns):
            b.setChecked(i == idx)

    def _build_provider_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(10)

        group = QGroupBox("Provider connection")
        form = QFormLayout(group)
        self.provider_combo = QComboBox()
        for pid, label in self.kit.available_providers():
            self.provider_combo.addItem(label, pid)
        self.base_url = QLineEdit()
        self.base_url.setPlaceholderText("Provider API base URL")
        self.base_url.setClearButtonEnabled(True)
        self.api_key = QLineEdit()
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setPlaceholderText("Paste API key — leave blank to keep the saved key")
        self.api_key.setClearButtonEnabled(True)
        self.key_source = QLabel("No credential saved")
        self.key_source.setWordWrap(True)
        form.addRow("Provider", self.provider_combo)
        form.addRow("API base URL", self.base_url)
        form.addRow("API key", self.api_key)
        form.addRow("Credential storage", self.key_source)
        save_row = QHBoxLayout()
        self.save_button = QPushButton("Save")
        self.save_button.setToolTip(
            "Persist provider, base URL and API key, then activate the provider")
        save_row.addWidget(self.save_button)
        save_row.addStretch(1)
        form.addRow("", save_row)
        layout.addWidget(group)

        # actions right after the API box: test connection, then process models
        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        btn_row.addStretch(1)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        # processing log — full per-model results
        self.process_log = QPlainTextEdit()
        self.process_log.setReadOnly(True)
        self.process_log.setPlaceholderText(
            "Connection test, model discovery and per-model results appear here…")

        # Connected Providers — final section
        cards_group = QGroupBox("Connected Providers")
        cards_lay = QVBoxLayout(cards_group)
        cards_lay.setSpacing(10)
        self.provider_cards = cards_lay
        layout.addWidget(cards_group)

        # unified processing log at the bottom
        layout.addWidget(QLabel("Activity log:"))
        self.process_log = QPlainTextEdit()
        self.process_log.setReadOnly(True)
        self.process_log.setPlaceholderText(
            "Connection test, model discovery and per-model results appear here…")
        self.process_log.setFixedHeight(220)
        layout.addWidget(self.process_log)

        info = QLabel(
            "Provider credentials are kept on this device. AIKit uses the OS keychain when available; "
            "otherwise the portable fallback is a local secrets.json file with restricted permissions. "
            "The file fallback is not encrypted. Ollama runs against the configured local server and does not need an API key."
        )
        info.setWordWrap(True)
        info.setStyleSheet("color: palette(mid);")
        layout.addWidget(info)
        layout.addStretch(1)
        self._add_page("Providers", page)

        self.provider_combo.currentIndexChanged.connect(self._load_provider)
        self.save_button.clicked.connect(self.apply_activate)

    def _build_test_tab(self) -> None:
        """Playground: send a prompt to any provider/model and watch the reply."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(8)

        row = QHBoxLayout(); row.setSpacing(8)
        self.test_provider = QComboBox()
        for pid, label in self.kit.available_providers():
            self.test_provider.addItem(label, pid)
        row.addWidget(QLabel("Provider")); row.addWidget(self.test_provider)
        self.test_model = QComboBox()
        self.test_model.setEditable(True)
        self.test_model.setMinimumWidth(220)
        row.addWidget(QLabel("Model")); row.addWidget(self.test_model, 1)
        layout.addLayout(row)

        self.test_prompt = QPlainTextEdit()
        self.test_prompt.setPlaceholderText("Type a prompt to test the model…")
        self.test_prompt.setFixedHeight(90)
        layout.addWidget(self.test_prompt)

        btns = QHBoxLayout()
        self.test_send = QPushButton("Send")
        self.test_send.clicked.connect(self._test_send)
        self.test_clear = QPushButton("Clear")
        self.test_clear.clicked.connect(lambda: self.test_output.clear())
        btns.addWidget(self.test_send); btns.addWidget(self.test_clear)
        btns.addStretch(1)
        layout.addLayout(btns)

        self.test_output = QPlainTextEdit()
        self.test_output.setReadOnly(True)
        self.test_output.setPlaceholderText("Model response appears here…")
        layout.addWidget(self.test_output, 1)
        self._add_page("Test", page)

        self.test_provider.currentIndexChanged.connect(self._test_models)
        self._test_models()

    def _test_models(self) -> None:
        pid = self.test_provider.currentData()
        self.test_model.clear()
        if pid:
            for m in self.kit.models_for(pid):
                self.test_model.addItem(m, m)
            active_pid, active_model = self.kit.current_engine()
            if active_pid == pid and active_model:
                self.test_model.setCurrentText(active_model)
            elif self.test_model.count():
                self.test_model.setCurrentIndex(0)

    def _test_send(self) -> None:
        prompt = self.test_prompt.toPlainText().strip()
        if not prompt:
            return
        pid = self.test_provider.currentData()
        model = self.test_model.currentText().strip() or None
        if not pid:
            self.test_output.setPlainText("No provider selected.")
            return
        self.test_send.setEnabled(False)
        buf = {"text": ""}
        header = "> " + prompt + "\n\n"
        self.test_output.setPlainText(header)

        from PySide6.QtCore import QTimer
        timer = QTimer(self)
        timer.setInterval(120)
        timer.timeout.connect(
            lambda: self.test_output.setPlainText(header + buf["text"]))
        timer.start()

        def append(chunk):
            buf["text"] += chunk

        def done(_r):
            timer.stop()
            self.test_output.setPlainText(header + buf["text"])
            self.test_send.setEnabled(True)

        def fail(msg):
            timer.stop()
            buf["text"] += "\n\n[error] " + str(msg)
            self.test_output.setPlainText(header + buf["text"])
            self.test_send.setEnabled(True)

        Background(
            self,
            lambda: self.kit.chat_once(
                prompt, provider_id=pid, model=model, on_text=append),
            on_done=done, on_fail=fail).start()

    def _build_generation_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(10)
        group = QGroupBox("Generation")
        form = QFormLayout(group)
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.1)
        self.temperature.setDecimals(2)
        self.max_tokens = QSpinBox()
        self.max_tokens.setRange(64, 262144)
        self.timeout = QSpinBox()
        self.timeout.setRange(5, 3600)
        self.timeout.setSuffix(" seconds")
        self.max_steps = QSpinBox()
        self.max_steps.setRange(1, 40)
        self.edit_scope = QComboBox()
        self.edit_scope.addItem("Flag problems only", "flag")
        self.edit_scope.addItem("Light edits", "light")
        self.edit_scope.addItem("Moderate rewriting", "moderate")
        self.edit_scope.addItem("Heavy restructuring", "heavy")
        self.gen_auto = QCheckBox("Auto — provider defaults, no output cap")
        self.gen_auto.setToolTip(
            "Uses the provider's own defaults: no TFCC-side limits on "
            "tokens, temperature, timeout or tool steps.")
        self.gen_auto.toggled.connect(self._gen_auto_toggled)
        form.addRow("Mode", self.gen_auto)
        form.addRow("Temperature", self.temperature)
        form.addRow("Maximum output tokens", self.max_tokens)
        form.addRow("Request timeout", self.timeout)
        form.addRow("Maximum tool steps", self.max_steps)
        form.addRow("Default Notes edit scope", self.edit_scope)
        layout.addWidget(group)

        editor_group = QGroupBox("Notes editor integration")
        ef = QFormLayout(editor_group)
        self.insert_prompt = QCheckBox("Insert composer prompts into the note")
        self.insert_reply = QCheckBox("Insert AI replies into the note")
        self.insert_at = QComboBox()
        self.insert_at.addItem("At the end of the note", "end")
        self.insert_at.addItem("At the editor cursor", "cursor")
        self.confirm_policy = QComboBox()
        self.confirm_policy.addItem("Confirm destructive or large edits", "destructive")
        self.confirm_policy.addItem("Confirm every edit", "always")
        self.confirm_policy.addItem("Do not ask for confirmations", "never")
        self.context_chars = QSpinBox()
        self.context_chars.setRange(1000, 1000000)
        self.context_chars.setSingleStep(10000)
        self.context_chars.setSuffix(" characters")
        ef.addRow(self.insert_prompt)
        ef.addRow(self.insert_reply)
        ef.addRow("Prompt insertion position", self.insert_at)
        ef.addRow("Edit confirmation", self.confirm_policy)
        ef.addRow("Inline context limit", self.context_chars)
        layout.addWidget(editor_group)

        style_group = QGroupBox("Assistant style instructions")
        sf = QVBoxLayout(style_group)
        self.style_text = QPlainTextEdit()
        self.style_text.setPlaceholderText("Leave blank to use AIKit's default assistant instructions.")
        self.style_text.setMinimumHeight(130)
        sf.addWidget(self.style_text)
        layout.addWidget(style_group, 1)

        self.save_preferences_button = QPushButton("Save preferences")
        self.save_preferences_button.clicked.connect(self.save_preferences)
        layout.addWidget(self.save_preferences_button, 0, Qt.AlignmentFlag.AlignRight)
        self._add_page("Generation & editor", page)
        self._build_test_tab()
        self._load_preferences()

    def _provider_id(self) -> str:
        return str(self.provider_combo.currentData() or "")

    def _load_provider(self, *_args) -> None:
        pid = self._provider_id()
        if not pid:
            return
        self.base_url.setText(self.kit.config.get(f"providers.{pid}.base_url", ""))
        source = self.kit.secrets.source(pid)
        if source == "keychain":
            self.key_source.setText("Saved in the operating system keychain")
        elif source == "file":
            self.key_source.setText("Saved in local secrets.json (not encrypted)")
        elif source == "environment":
            self.key_source.setText("Provided by an environment variable")
        else:
            self.key_source.setText("No credential saved")
        is_ollama = pid == "ollama"
        self.api_key.setEnabled(not is_ollama)
        self.api_key.setPlaceholderText("Not required for Ollama" if is_ollama else "Paste API key — blank keeps the saved key")
        self.api_key.clear()
        self._refresh_provider_state()
        self._refresh_provider_cards()

    _GEN_AUTO = {"temperature": 1.0, "max_tokens": 65536,
                 "timeout_s": 600, "max_tool_steps": 12}

    def _gen_auto_toggled(self, on: bool) -> None:
        for key, val in self._GEN_AUTO.items():
            self.kit.config.set(f"generation.{key}", val)
        self.kit.config.set("generation.auto", on)
        if on:
            self.temperature.setValue(1.0)
            self.max_tokens.setValue(65536)
            self.timeout.setValue(600)
            self.max_steps.setValue(12)

    def _load_preferences(self) -> None:
        gen = self.kit.config.get("generation", {})
        auto = bool(gen.get("auto"))
        self.gen_auto.setChecked(auto)
        self.temperature.setValue(float(gen.get("temperature", 1.0 if auto else 0.4)))
        self.max_tokens.setValue(int(gen.get("max_tokens", 4096)))
        self.timeout.setValue(int(gen.get("timeout_s", 120)))
        self.max_steps.setValue(int(gen.get("max_tool_steps", 12)))
        self.edit_scope.setCurrentIndex(max(0, self.edit_scope.findData(self.kit.config.get("edit_scope", "light"))))
        editor = self.kit.config.get("editor", {})
        self.insert_prompt.setChecked(bool(editor.get("append_prompt", True)))
        self.insert_reply.setChecked(bool(editor.get("append_reply", True)))
        self.insert_at.setCurrentIndex(max(0, self.insert_at.findData(editor.get("insert_at", "end"))))
        self.confirm_policy.setCurrentIndex(max(0, self.confirm_policy.findData(editor.get("confirm", "destructive"))))
        self.context_chars.setValue(int(editor.get("context_chars", 120000)))
        self.style_text.setPlainText(self.kit.config.get("style", ""))

    def test_connection(self, pid: str | None = None) -> None:
        pid = pid or self._provider_id()
        if not pid:
            return
        self._testing_pid = pid
        if not self.kit.secrets.get(pid) and pid != "ollama":
            self._log("No saved API key — press Save first.")
            self.status.setText("Save the API key before testing.")
            return
        self._log(f"Testing connection: {PROVIDER_LABELS.get(pid, pid)}")
        self._set_busy(True, "Testing connection and loading available models…")
        self._job = Background(self, lambda: self.kit.check_provider(pid),
                               on_done=self._test_done, on_fail=self._job_failed).start()

    def _test_done(self, result) -> None:
        self._set_busy(False, "")
        ok, detail = result
        self._log(("✓ " if ok else "✗ ") + f"Connection: {detail}")
        self.key_source.setText(("Connected — " if ok else "Connection failed — ") + detail)
        if ok:
            self._log("Fetching model list and testing every model…")
            self.process_models(getattr(self, "_testing_pid", None))
        if ok:
            self._load_provider()
            QMessageBox.information(self, "Provider connection", detail)
        else:
            QMessageBox.warning(self, "Provider connection", detail)

    def _job_failed(self, message: str) -> None:
        self._set_busy(False, "")
        QMessageBox.warning(self, "Provider connection", message)

    def _cancel_process(self) -> None:
        self._cancelled = True
        self._log("Cancelled by user.")
        self._set_busy(False, "")

    def _set_busy(self, busy: bool, message: str = "") -> None:
        btn = getattr(self, "save_button", None)
        if btn is not None:
            btn.setEnabled(not busy)
        amb = getattr(self, "apply_model_button", None)
        if amb is not None:
            amb.setEnabled(not busy)
        pid = getattr(self, "_testing_pid", None)
        pair = getattr(self, "_card_busy", {}).get(pid)
        if pair:
            pair[0].setVisible(busy)
            pair[1].setVisible(busy)
        rb = getattr(self, "remove_key_button", None)
        if rb is not None:
            rb.setEnabled(not busy)
        self.provider_combo.setEnabled(not busy)
        if message:
            self.status.setText(message)
        elif not busy:
            self.status.setText("Ready")

    def _log(self, msg: str) -> None:
        import time as _t
        box = getattr(self, "process_log", None)
        if box is not None:
            box.appendPlainText(f"[{_t.strftime('%H:%M:%S')}] {msg}")
            box.verticalScrollBar().setValue(box.verticalScrollBar().maximum())

    def _save_credentials(self) -> str | None:
        pid = self._provider_id()
        if not pid:
            return None
        try:
            entered = self.api_key.text().strip()
            if entered:
                self.kit.secrets.set(pid, entered)
            self.kit.config.set(f"providers.{pid}.base_url",
                                self.base_url.text().strip().rstrip("/"))
        except Exception as exc:
            QMessageBox.warning(self, "Could not save provider settings", str(exc))
            return None
        return pid

    def process_models(self, pid: str | None = None) -> None:
        """Test every known model using the saved credentials only."""
        pid = pid or getattr(self, "_testing_pid", None) or self._provider_id()
        if not pid:
            return
        self._set_busy(True, "Fetching full model list…")
        self._process_results = {}

        def fetch():
            try:
                return self.kit.refresh_models(pid)
            except Exception:
                return self.kit.models_for(pid)

        Background(self, fetch,
                   on_done=lambda models: self._process_begin(pid, models or []),
                   on_fail=lambda msg: self._process_begin(pid, [])).start()

    def _process_begin(self, pid: str, models: list) -> None:
        if not models:
            self._set_busy(False, "")
            self.status.setText("No models returned — check the API key/base URL.")
            return
        self._process_results = {}
        self._process_queue = list(models)
        self._process_active = 0
        self._process_total = len(models)
        self._process_done = 0
        self._process_t0 = __import__("time").time()
        self._log(f"Discovered {len(models)} models — testing one at a time…")
        self._set_busy(True, f"Processing {len(models)} models…")
        self._pump_model_tests(pid)

    def _pump_model_tests(self, pid: str) -> None:
        """Keep up to 5 model probes in flight — avoids provider rate limits."""
        if getattr(self, "_cancelled", False):
            self._set_busy(False, "")
            self._log("Processing cancelled.")
            return
        while self._process_queue and self._process_active < 1:
            model = self._process_queue.pop(0)
            self._process_active += 1
            self._test_one_model(pid, model)

    def _test_one_model(self, pid: str, model: str) -> None:
        def work(m=model):
            provider = self.kit.provider(pid)
            provider.timeout = 20
            if hasattr(provider, "max_tokens"):
                provider.max_tokens = 32
            got = []
            def on_delta(t):
                got.append(t)
            try:
                turn = provider.stream_turn(
                    m, "", [{"role": "user", "content": "hi"}],
                    None, on_delta)
                return bool((turn.text if hasattr(turn, "text") else "".join(got)).strip())
            except Exception:
                return False
        Background(self, work,
                   on_done=lambda ok, m=model: self._process_got(pid, m, ok),
                   on_fail=lambda msg, m=model: self._process_got(pid, m, False)
                   ).start()

    def _process_got(self, pid: str, model: str, ok: bool) -> None:
        if getattr(self, "_cancelled", False):
            return
        self._process_results[model] = ok
        self._process_done += 1
        self._process_active = max(0, getattr(self, "_process_active", 1) - 1)
        self._log(("✓ usable   " if ok else "✗ unusable") + f" {model}")
        left = self._process_total - self._process_done
        self._pump_model_tests(pid)
        if self._process_done < self._process_total:
            self.status.setText(f"Testing models… {self._process_done}/{self._process_total} done")
        else:
            usable = sum(1 for v in self._process_results.values() if v)
            total = len(self._process_results)
            elapsed = __import__("time").time() - getattr(self, "_process_t0", 0)
            self._log(f"Done: {usable}/{total} usable "
                      f"({total - usable} failed) in {elapsed:.1f}s")
            self.kit.config.set(f"providers.{pid}.model_status",
                                dict(self._process_results))
            self._fill_model_combo(pid)
            self._set_busy(False, "")

    def _fill_model_combo(self, pid: str) -> None:
        """Refresh the card's Select Model dropdown with usable models."""
        combo = getattr(self, "_card_combos", {}).get(pid)
        results = getattr(self, "_process_results", {})
        if combo is not None:
            combo.blockSignals(True)
            combo.clear()
            for model in sorted(m for m, ok in results.items() if ok):
                combo.addItem(model, model)
            combo.blockSignals(False)
        usable = sum(1 for ok in results.values() if ok)
        self._log(f"{usable} of {len(results)} models usable — "
                  "select one and Activate.")

    def _activate_card_model(self, pid: str, combo) -> None:
        model = combo.currentData()
        if not model:
            self.status.setText("Run Test connection, then select a usable model and Activate.")
            return
        try:
            self.kit.apply_provider(pid, model=model, activate=True)
            self.kit.config.set(f"providers.{pid}.default_model", model)
            self._load_provider()
            self._refresh_provider_cards()
            self._log(f"Activated {model} for {PROVIDER_LABELS.get(pid, pid)}")
            self.status.setText(
                f"{model} is now the active model everywhere for "
                f"{PROVIDER_LABELS.get(pid, pid)}.")
            try:
                self.kit.bridge.engine_changed.emit(*self.kit.current_engine())
            except Exception:
                pass
        except Exception as exc:
            QMessageBox.warning(self, "Could not activate model", str(exc))

    def _refresh_provider_state(self) -> None:
        """Show which provider is selected and credential state."""
        pid = self._provider_id()
        label = PROVIDER_LABELS.get(pid, pid) if pid else "None"
        state = getattr(self, "provider_state", None)
        if state is not None:
            state.setText(f"● {label} selected" if pid else "No provider selected")
        if pid:
            has_key = bool(self.kit.secrets.get(pid)) or pid == "ollama"
            entered = bool(self.api_key.text().strip())
            if entered:
                self.key_source.setText("API key provided — will be saved on apply")
            elif has_key:
                self.key_source.setText("API key saved")
            else:
                self.key_source.setText("No credential saved")

    def _refresh_provider_cards(self) -> None:
        """One card per configured provider with its usable models."""
        lay = self.provider_cards
        while lay.count():
            it = lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        try:
            configured = self.kit.configured_providers()
        except Exception:
            configured = []
        active_pid, active_model = self.kit.current_engine()
        for pid in configured:
            label = PROVIDER_LABELS.get(pid, pid)
            default_model = (self.kit.config.get(f"providers.{pid}.default_model", "")
                             or (active_model if pid == active_pid else ""))
            card = QGroupBox(label + ("  — ACTIVE" if pid == active_pid else ""))
            card.setMinimumHeight(170)
            cl = QVBoxLayout(card)
            cl.setSpacing(6)
            cl.addWidget(QLabel(f"<b>{label}</b>"))
            cl.addWidget(QLabel(
                f"Default model: <b>{default_model}</b>" if default_model
                else "Default model: not set — run Process and Apply"))
            # Test connection — only for providers with a saved API key
            if self.kit.secrets.get(pid) or pid == "ollama":
                tb = QPushButton("Test connection")
                tb.setToolTip(f"Test {label} with its saved API key and process all models")
                tb.clicked.connect(lambda _=False, p=pid: self.test_connection(p))
                cl.addWidget(tb)
            # per-card busy indicator + cancel
            busy_row = QHBoxLayout(); busy_row.setSpacing(6)
            bl = QLabel("Working…")
            bl.setStyleSheet("color: palette(link);")
            bl.hide()
            cb = QPushButton("Cancel")
            cb.hide()
            cb.clicked.connect(self._cancel_process)
            busy_row.addWidget(bl)
            busy_row.addWidget(cb)
            busy_row.addStretch(1)
            cl.addLayout(busy_row)
            self._card_busy = getattr(self, "_card_busy", {})
            self._card_busy[pid] = (bl, cb)
            # per-provider model selection
            sel = QHBoxLayout(); sel.setSpacing(6)
            sel.addWidget(QLabel("Select Model"))
            combo = QComboBox()
            combo.setEditable(False)
            # all models the provider knows — no test needed to list them
            known = set(self.kit.models_for(pid) or [])
            status = self.kit.config.get(f"providers.{pid}.model_status", {}) or {}
            known.update(m for m, ok in status.items() if ok)
            def_model = self.kit.config.get(f"providers.{pid}.default_model", "")
            if def_model:
                known.add(def_model)
            for m in sorted(known):
                combo.addItem(m, m)
            if not combo.count():
                combo.addItem("No models known yet…", "")
                combo.model().item(0).setEnabled(False)
            elif def_model:
                idx = combo.findData(def_model)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            sel.addWidget(combo, 1)
            act = QPushButton("Activate")
            act.clicked.connect(lambda _=False, p=pid, c=combo: self._activate_card_model(p, c))
            sel.addWidget(act)
            cl.addLayout(sel)
            self._card_combos = getattr(self, "_card_combos", {})
            self._card_combos[pid] = combo
            rm = QPushButton("Remove saved key")
            rm.setToolTip(f"Delete the stored API key for {label}")
            rm.clicked.connect(lambda _=False, p=pid: self._remove_card_key(p))
            cl.addWidget(rm)
            lay.addWidget(card)
        if not configured:
            empty = QLabel("No providers configured yet — add an API key above.")
            empty.setStyleSheet("color: palette(mid);")
            lay.addWidget(empty)
        lay.addStretch(1)
        # quietly fetch the full model list for providers with sparse data
        for pid in configured:
            if len(self.kit.models_for(pid) or []) < 5:
                Background(self, lambda p=pid: self.kit.refresh_models(p),
                           on_done=lambda _m, p=pid: self._card_models_refreshed(p),
                           on_fail=lambda _e: None).start()

    def _card_models_refreshed(self, pid: str) -> None:
        self._refresh_provider_cards()

    def _remove_card_key(self, pid: str) -> None:
        try:
            self.kit.remove_provider_key(pid)
        except Exception as exc:
            QMessageBox.warning(self, "Could not remove key", str(exc))
            return
        self._load_provider()
        self._refresh_provider_cards()
        self._log(f"Removed saved key for {PROVIDER_LABELS.get(pid, pid)}")
        self.status.setText(f"Saved key removed for {PROVIDER_LABELS.get(pid, pid)}.")

    def apply_activate(self) -> None:
        pid = self._provider_id()
        if not pid:
            return
        try:
            source = self.kit.apply_provider(
                pid,
                api_key=self.api_key.text() if self.api_key.text().strip() else None,
                base_url=self.base_url.text(),
                activate=True,
            )
            self.api_key.clear()
            self._load_provider()
            self._log(f"Saved credentials for {PROVIDER_LABELS.get(pid, pid)} "
                      f"(source: {source or self.kit.secrets.source(pid) or 'none'})")
            self.status.setText(f"{PROVIDER_LABELS.get(pid, pid)} is active. Credential source: {source or self.kit.secrets.source(pid) or 'none'}.")
            try:
                self.kit.bridge.engine_changed.emit(*self.kit.current_engine())
            except Exception:
                pass
        except Exception as exc:
            QMessageBox.warning(self, "Could not activate provider", str(exc))

    def remove_key(self) -> None:
        pid = self._provider_id()
        if not pid or pid == "ollama":
            return
        answer = QMessageBox.question(self, "Remove API key?", f"Remove the locally saved {pid} credential?",
                                      QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                      QMessageBox.StandardButton.No)
        if answer == QMessageBox.StandardButton.Yes:
            self.kit.remove_provider_key(pid)
            self._load_provider()
            self.status.setText("Saved credential removed. Environment variables are not changed.")

    def save_preferences(self) -> None:
        self.kit.config.update({
            "generation.temperature": self.temperature.value(),
            "generation.max_tokens": self.max_tokens.value(),
            "generation.timeout_s": self.timeout.value(),
            "generation.max_tool_steps": self.max_steps.value(),
            "generation.auto": self.gen_auto.isChecked(),
            "edit_scope": self.edit_scope.currentData(),
            "editor.append_prompt": self.insert_prompt.isChecked(),
            "editor.append_reply": self.insert_reply.isChecked(),
            "editor.insert_at": self.insert_at.currentData(),
            "editor.confirm": self.confirm_policy.currentData(),
            "editor.context_chars": self.context_chars.value(),
            "style": self.style_text.toPlainText(),
        })
        self.status.setText("Preferences saved locally.")
        try:
            self.kit.bridge.settings_changed.emit()
        except Exception:
            pass


class AISettingsDialog(QDialog):
    def __init__(self, kit, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{kit.app_name} — AI settings")
        self.setMinimumSize(620, 560)
        layout = QVBoxLayout(self)
        self.settings = AISettingsWidget(kit, self)
        layout.addWidget(self.settings, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
