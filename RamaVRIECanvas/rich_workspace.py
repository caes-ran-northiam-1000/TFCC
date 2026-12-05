"""Compatibility facade for the modular rich workspace implementation."""
from __future__ import annotations

from .bridge import _Bridge, _Catcher, _Page, _dumps, _fence_safe, _open_external, _on_download
from .context_menu import _add_viewer_core_actions, _add_viewer_selection_actions
from .demo import SAMPLE, SECTIONS, fake_llm, main
from .html import CSS_LIBS, LIBS, TEMPLATE, _build_html
from .page import RichPage
from .shell import ShellSession
from .stream import StreamWorker
from .workspace import RichWorkspace, _Composer, _qss

__all__ = ["RichPage", "RichWorkspace", "ShellSession", "StreamWorker"]

if __name__ == "__main__":
    main()
