"""TFCC Studio: fetch, clean, format, cite and collect text.

Headless core. The Qt app and the command line both use this package.
"""

__version__ = "2.4.0"

from .model import Block, Document, content_hash, slugify  # noqa: F401
from . import rama_schema  # noqa: F401
