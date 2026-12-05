"""Application-wide tool registry for extending AIKit beyond document editing."""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Any, Callable

from .types import ToolError, ToolSpec


@dataclass(frozen=True)
class RegisteredTool:
    spec: ToolSpec
    handler: Callable[..., Any]


class ToolRegistry:
    """Thread-safe registry of named callable tools.

    Handlers should be short, deterministic application operations. Any UI access must
    be marshalled to the GUI thread by the host integration.
    """

    def __init__(self):
        self._tools: dict[str, RegisteredTool] = {}
        self._lock = threading.RLock()

    def register(self, name: str, description: str, parameters: dict,
                 handler: Callable[..., Any], *, replace: bool = False) -> None:
        clean = name.strip()
        if not clean or not clean.replace("_", "").isalnum():
            raise ValueError("Tool names must contain only letters, numbers and underscores.")
        if not callable(handler):
            raise TypeError("handler must be callable")
        spec = ToolSpec(clean, description.strip(), parameters or {"type": "object", "properties": {}})
        with self._lock:
            if clean in self._tools and not replace:
                raise ValueError(f"Tool already registered: {clean}")
            self._tools[clean] = RegisteredTool(spec, handler)

    def unregister(self, name: str) -> bool:
        with self._lock:
            return self._tools.pop(name, None) is not None

    def specs(self) -> list[ToolSpec]:
        with self._lock:
            return [item.spec for item in self._tools.values()]

    def execute(self, name: str, args: dict | None = None) -> str:
        with self._lock:
            item = self._tools.get(name)
        if item is None:
            return json.dumps({"ok": False, "error": f"Unknown tool: {name}"})
        try:
            result = item.handler(**(args or {}))
            if isinstance(result, str):
                try:
                    json.loads(result)
                    return result
                except ValueError:
                    return json.dumps({"ok": True, "result": result}, ensure_ascii=False)
            return json.dumps({"ok": True, "result": result}, ensure_ascii=False, default=str)
        except ToolError as exc:
            return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
        except TypeError as exc:
            return json.dumps({"ok": False, "error": f"Bad arguments for {name}: {exc}"}, ensure_ascii=False)
        except Exception as exc:
            return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False)


class CompositeToolSet:
    """Combine multiple compatible tool providers into one model-facing tool set."""

    def __init__(self, *toolsets):
        self.toolsets = [t for t in toolsets if t is not None]
        names: set[str] = set()
        for toolset in self.toolsets:
            for spec in toolset.specs():
                if spec.name in names:
                    raise ValueError(f"Duplicate tool name in composite registry: {spec.name}")
                names.add(spec.name)

    def specs(self) -> list[ToolSpec]:
        return [spec for toolset in self.toolsets for spec in toolset.specs()]

    def execute(self, name: str, args: dict | None = None) -> str:
        for toolset in self.toolsets:
            names = {spec.name for spec in toolset.specs()}
            if name in names:
                return toolset.execute(name, args)
        return json.dumps({"ok": False, "error": f"Unknown tool: {name}"})
