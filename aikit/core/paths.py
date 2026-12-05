"""Where the kit keeps its files.

Resolution order:
  1. explicit ``data_dir`` argument
  2. ``AIKIT_HOME`` environment variable
  3. portable mode  -> ``<app folder>/aikit_data``
       (forced with ``portable=True``, by env ``AIKIT_PORTABLE=1``,
        or by an empty file named ``aikit_portable.flag`` next to your app/package)
  4. the normal per-user config folder for the platform
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

PORTABLE_FLAG = "aikit_portable.flag"
PORTABLE_DIRNAME = "aikit_data"


def app_root() -> Path:
    """Folder that holds the running script (or the frozen executable)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    main = sys.modules.get("__main__")
    main_file = getattr(main, "__file__", None)
    if main_file:
        return Path(main_file).resolve().parent
    return Path.cwd()


def _flag_folder() -> Path | None:
    package_parent = Path(__file__).resolve().parents[2]
    for folder in (app_root(), package_parent, Path.cwd()):
        if (folder / PORTABLE_FLAG).exists():
            return folder
    return None


def _platform_dir(app_name: str) -> Path:
    safe = "".join(c for c in app_name if c.isalnum() or c in " -_").strip() or "App"
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return base / safe / "ai"


def resolve_data_dir(app_name: str, data_dir: str | os.PathLike | None = None,
                     portable: bool | None = None) -> tuple[Path, bool]:
    """Return ``(directory, is_portable)``; the directory is created."""
    if data_dir:
        path, is_portable = Path(data_dir).expanduser(), False
    elif os.environ.get("AIKIT_HOME"):
        path, is_portable = Path(os.environ["AIKIT_HOME"]).expanduser(), False
    else:
        flag_folder = _flag_folder()
        env_portable = os.environ.get("AIKIT_PORTABLE", "").lower() in ("1", "true", "yes")
        want_portable = portable if portable is not None else (env_portable or flag_folder is not None)
        if want_portable:
            path = (flag_folder or app_root()) / PORTABLE_DIRNAME
            is_portable = True
        else:
            path, is_portable = _platform_dir(app_name), False
    path.mkdir(parents=True, exist_ok=True)
    return path, is_portable
