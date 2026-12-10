"""TFCC Studio executable entry point.

Import :class:`StudioWindow` from :mod:`studio` for the application window.
Run this file to start the desktop application.
"""
from studio import StudioWindow, main

__all__ = ["StudioWindow", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
