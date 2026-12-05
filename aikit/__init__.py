"""AIKit: reusable, local-first AI infrastructure for PySide6 desktop applications."""
from .kit import AIKit
from .core.agent import AgentRunner, RunResult
from .core.doc_tools import DocumentTools, StringDocument
from .core.providers import Provider
from .core.tools import CompositeToolSet, ToolRegistry
from .core.types import CancelToken, ProviderError, ToolError, ToolSpec, Turn

__version__ = "1.0.0"

__all__ = [
    "AIKit", "AgentRunner", "RunResult", "DocumentTools", "StringDocument", "Provider",
    "ToolRegistry", "CompositeToolSet", "CancelToken", "ProviderError", "ToolError",
    "ToolSpec", "Turn", "__version__",
]
