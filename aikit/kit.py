"""The public facade: create one ``AIKit`` per host application."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from .core.agent import AgentRunner, RunResult
from .core.config import FALLBACK_MODELS, PROVIDER_LABELS, PROVIDER_ORDER, ConfigStore
from .core.conversations import ConversationStore
from .core.paths import resolve_data_dir
from .core.prompts import CHAT_SUFFIX, build_style
from .core.providers import Provider, make_provider, register_provider
from .core.secrets import SecretStore
from .core.tools import ToolRegistry
from .core.types import CancelToken, ProviderError


class AIKit:
    """Reusable local-first AI infrastructure for a PySide6 desktop application.

    Typical setup::

        ai = AIKit("MyNotes", portable=True)
        settings = ai.settings_widget()
        chat = ai.chat_page()
        notes_ai = ai.editor_panel(my_text_edit, title_getter=lambda: note_title)

    The core engine is Qt-free and can also be used from scripts and tests. Qt widgets
    are imported lazily, so importing :mod:`aikit` does not require PySide6.
    """

    def __init__(self, app_name: str = "Application", data_dir: str | Path | None = None,
                 portable: bool | None = None, use_keyring: bool = True):
        self.app_name = app_name.strip() or "Application"
        self.data_dir, self.is_portable = resolve_data_dir(self.app_name, data_dir, portable)
        self.config = ConfigStore(self.data_dir / "config.json")
        self.secrets = SecretStore(f"{self.app_name}-ai-kit", self.data_dir, use_keyring=use_keyring)
        self.conversations = ConversationStore(self.data_dir / "conversations")
        self.tools = ToolRegistry()
        self._bridge = None
        self._chat_pages: list = []

    # ---------------------------------------------------------------- providers
    def gen_settings(self) -> dict:
        return dict(self.config.get("generation", {}))

    def available_providers(self) -> list[tuple[str, str]]:
        from .core.providers import PROVIDER_CLASSES
        return [(pid, PROVIDER_LABELS.get(pid, pid.replace("_", " ").title()))
                for pid in PROVIDER_CLASSES]

    def register_provider(self, provider_id: str, provider_class: type[Provider], *,
                          label: str | None = None, base_url: str = "", replace: bool = False) -> None:
        register_provider(provider_id, provider_class, replace=replace)
        if label:
            PROVIDER_LABELS[provider_id] = label
        if base_url and not self.config.get(f"providers.{provider_id}.base_url"):
            self.config.set(f"providers.{provider_id}.base_url", base_url)

    def provider(self, provider_id: str) -> Provider:
        base_url = self.config.get(f"providers.{provider_id}.base_url", "")
        return make_provider(provider_id, base_url, self.secrets.get(provider_id), self.gen_settings())

    def is_configured(self, provider_id: str) -> bool:
        try:
            return self.provider(provider_id).configured
        except ProviderError:
            return False

    def configured_providers(self) -> list[str]:
        result = []
        for provider_id, _label in self.available_providers():
            if provider_id == "ollama":
                if self.config.get("providers.ollama.models") or self.config.get("engine.provider") == "ollama":
                    result.append(provider_id)
            elif self.is_configured(provider_id):
                result.append(provider_id)
        return result

    def models_for(self, provider_id: str) -> list[str]:
        cached = self.config.get(f"providers.{provider_id}.models") or []
        return list(cached) or list(FALLBACK_MODELS.get(provider_id, []))

    def refresh_models(self, provider_id: str, token: CancelToken | None = None) -> list[str]:
        """Fetch provider models and cache the returned model IDs."""
        models = self.provider(provider_id).list_models(token)
        if models:
            self.config.set(f"providers.{provider_id}.models", models)
            preferred = self.config.get(f"providers.{provider_id}.default_model", "")
            if not preferred or preferred not in models:
                self.config.set(f"providers.{provider_id}.default_model", models[0])
        return models

    def check_provider(self, provider_id: str) -> tuple[bool, str]:
        provider = self.provider(provider_id)
        if not provider.configured:
            return False, "No API key is set for this provider."
        try:
            models = self.refresh_models(provider_id)
        except ProviderError as exc:
            return False, str(exc)
        return True, f"Connected — {len(models)} models available."

    def apply_provider(self, provider_id: str, *, api_key: str | None = None,
                       base_url: str | None = None, model: str | None = None,
                       activate: bool = True) -> str:
        """Persist provider settings and optionally make the selected model active.

        Returns the credential storage backend (``keychain``, ``file`` or ``environment``).
        An empty ``api_key`` means leave the existing credential unchanged; call
        :meth:`remove_provider_key` to remove it.
        """
        source = self.secrets.source(provider_id)
        if api_key is not None and api_key.strip():
            source = self.secrets.set(provider_id, api_key)
        if base_url is not None:
            self.config.set(f"providers.{provider_id}.base_url", base_url.strip().rstrip("/"))
        if model is not None:
            self.config.set(f"providers.{provider_id}.default_model", model.strip())
        selected_model = model or self.config.get(f"providers.{provider_id}.default_model", "")
        if activate:
            if not selected_model:
                models = self.models_for(provider_id)
                selected_model = models[0] if models else ""
            self.set_engine(provider_id, selected_model)
        return source

    def remove_provider_key(self, provider_id: str) -> None:
        self.secrets.delete(provider_id)

    # ---------------------------------------------------------------- engine choice
    def current_engine(self) -> tuple[str, str]:
        """Return the active ``(provider_id, model_id)`` or empty strings."""
        provider_id = self.config.get("engine.provider", "")
        usable = self.configured_providers()
        if provider_id == "ollama" and provider_id not in usable:
            usable.append("ollama")
        if provider_id not in usable:
            provider_id = usable[0] if usable else ""
        if not provider_id:
            return "", ""
        model = self.config.get("engine.model", "")
        if not model or self.config.get("engine.provider") != provider_id:
            model = self.config.get(f"providers.{provider_id}.default_model") or (self.models_for(provider_id) or [""])[0]
        return provider_id, model

    def set_engine(self, provider_id: str, model: str) -> None:
        if not provider_id:
            raise ValueError("provider_id is required")
        self.config.update({"engine.provider": provider_id, "engine.model": model,
                            f"providers.{provider_id}.default_model": model})

    # ---------------------------------------------------------------- tools
    def register_tool(self, name: str, description: str, parameters: dict, handler: Callable, *,
                      replace: bool = False) -> None:
        self.tools.register(name, description, parameters, handler, replace=replace)

    def unregister_tool(self, name: str) -> bool:
        return self.tools.unregister(name)

    # ---------------------------------------------------------------- headless chat
    def chat_once(self, prompt: str, system: str | None = None, provider_id: str | None = None,
                  model: str | None = None, on_text: Callable[[str], None] | None = None,
                  history: list[dict] | None = None, tools=None, executor=None,
                  token: CancelToken | None = None, images: list[str] | None = None) -> RunResult:
        """Blocking single request, with optional tools/history; intended for scripts/tests."""
        active_provider, active_model = self.current_engine()
        pid = provider_id or active_provider
        if not pid:
            raise ProviderError("No AI provider is configured. Add one in the application's AI settings.")
        default_model = active_model if pid == active_provider else (
            self.config.get(f"providers.{pid}.default_model") or (self.models_for(pid) or [""])[0]
        )
        provider = self.provider(pid)
        if not provider.configured:
            raise ProviderError(f"Provider '{pid}' is not configured.")
        runner = AgentRunner(provider, model or default_model, token=token,
                             max_steps=int(self.config.get("generation.max_tool_steps", 12)))
        sys_prompt = system or (build_style(self.config.get("style", ""), self.app_name) + CHAT_SUFFIX)
        return runner.run(sys_prompt, history or [], prompt, tools=tools, executor=executor, on_text=on_text, images=images)

    # ---------------------------------------------------------------- Qt factories (lazy imports)
    @property
    def bridge(self):
        if self._bridge is None:
            from .qt.bridge import KitBridge
            self._bridge = KitBridge(self)
        return self._bridge

    def settings_widget(self, parent=None):
        from .qt.settings_page import AISettingsWidget
        return AISettingsWidget(self, parent)

    def settings_dialog(self, parent=None):
        from .qt.settings_page import AISettingsDialog
        return AISettingsDialog(self, parent)

    def chat_page(self, parent=None):
        from .qt.chat_page import AIChatPage
        page = AIChatPage(self, parent)
        self._chat_pages.append(page)
        return page

    def editor_panel(self, editor, title_getter: Callable[[], str] | None = None,
                     parent=None, document_id_getter: Callable[[], str] | None = None):
        from .qt.editor_panel import EditorAIPanel
        panel = EditorAIPanel(self, editor, title_getter, parent, document_id_getter)
        for page in self._chat_pages:
            page.bind_editor(panel.adapter)
        return panel

    def wrap_editor(self, editor, title_getter: Callable[[], str] | None = None,
                    parent=None, document_id_getter: Callable[[], str] | None = None):
        from PySide6.QtWidgets import QVBoxLayout, QWidget
        holder = QWidget(parent)
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(editor, 1)
        panel = self.editor_panel(editor, title_getter, holder, document_id_getter)
        layout.addWidget(panel)
        holder.ai_panel = panel  # type: ignore[attr-defined]
        return holder
