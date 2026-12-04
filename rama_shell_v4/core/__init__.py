"""Layer 1: no widgets, no style. Importing this package registers the built-in themes."""

from __future__ import annotations

from .builtin_themes import register_builtin_themes

register_builtin_themes()
