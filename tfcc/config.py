"""User configuration in ~/.tfcc/config.toml (TOML, read with the standard library)."""

from __future__ import annotations

import tomllib
from pathlib import Path

CONFIG_DIR = Path.home() / ".tfcc"
CONFIG_PATH = CONFIG_DIR / "config.toml"

DEFAULTS: dict = {
    "library_path": str(CONFIG_DIR / "library.db"),
    "default_preset": "default",
    "citation_style": "apa",
    "output_format": "md",
    "workers": 4,
    "interval": 1.0,
    "retries": 3,
    "extractors": ["trafilatura", "stdlib", "readability"],
    "polish_threshold": 0.02,
    "ollama_url": "http://localhost:11434",
    "ollama_model": "llama3.2",
    "allow_remote_models": False,
    "whisper_model": "base",
    "embed_model": "nomic-embed-text",
    "hooks": [],
}


class ConfigError(Exception):
    pass


def load(path: str | Path | None = None) -> dict:
    """Defaults, overridden by the file if it exists. Unknown keys are reported, not ignored silently."""
    p = Path(path) if path else CONFIG_PATH
    merged = dict(DEFAULTS)
    if not p.exists():
        return merged
    try:
        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{p}: {exc}") from exc
    unknown = sorted(set(data) - set(DEFAULTS))
    if unknown:
        raise ConfigError(f"{p}: unknown settings: {', '.join(unknown)}")
    merged.update(data)
    return merged


def example() -> str:
    lines = ["# TFCC Studio settings. Delete any line to use its default.", ""]
    for key, value in DEFAULTS.items():
        if key == "hooks":
            lines += [
                "# Commands run by `tfcc serve` when a stored document carries the tag.",
                "# {id}, {title} and {source} are substituted.",
                "# [[hooks]]",
                '# tag = "needs-polish"',
                '# command = "tfcc polish {id} --diff"',
                "",
            ]
            continue
        if isinstance(value, bool):
            rendered = "true" if value else "false"
        elif isinstance(value, str):
            rendered = f'"{value}"'
        elif isinstance(value, list):
            rendered = "[" + ", ".join(f'"{v}"' for v in value) + "]"
        else:
            rendered = str(value)
        lines.append(f"{key} = {rendered}")
    return "\n".join(lines) + "\n"
