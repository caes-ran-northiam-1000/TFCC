"""Local API-key storage with OS keychain preference and an explicit portable fallback.

The file backend is plaintext JSON protected by restrictive file permissions where the
platform supports them. It is NOT encryption. A desktop OS keychain is recommended for
normal installs; the file backend exists for self-contained portable deployments.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

try:  # optional dependency
    import keyring as _keyring  # type: ignore
except Exception:  # pragma: no cover - environment dependent
    _keyring = None

ENV_VARS = {
    "openai": ["OPENAI_API_KEY", "AI_OPENAI_API_KEY"],
    "anthropic": ["ANTHROPIC_API_KEY", "AI_ANTHROPIC_API_KEY"],
    "gemini": ["GEMINI_API_KEY", "GOOGLE_API_KEY", "AI_GEMINI_API_KEY"],
    "ollama": [],
}


class SecretStore:
    """Store provider credentials locally.

    Lookup order: OS keychain, local ``secrets.json``, environment variables.
    ``source()`` returns the active source without exposing the credential.
    """

    def __init__(self, service: str, data_dir: Path, use_keyring: bool = True):
        self.service = service
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.file = self.data_dir / "secrets.json"
        self._lock = threading.RLock()
        self._use_keyring = bool(use_keyring and _keyring is not None)

    @property
    def keychain_available(self) -> bool:
        return self._use_keyring

    @property
    def file_backend_encrypted(self) -> bool:
        return False

    def _read_file(self) -> dict[str, str]:
        try:
            raw = json.loads(self.file.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return {}
            return {str(k): str(v) for k, v in raw.items() if isinstance(v, str) and v}
        except (OSError, ValueError, TypeError):
            return {}

    def _write_file(self, values: dict[str, str]) -> None:
        clean = {str(k): str(v) for k, v in values.items() if v}
        if not clean:
            try:
                self.file.unlink()
            except FileNotFoundError:
                pass
            return
        tmp = self.file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, self.file)
        try:
            os.chmod(self.file, 0o600)
        except OSError:
            pass
        try:
            os.chmod(self.data_dir, 0o700)
        except OSError:
            pass

    def _kc_get(self, provider: str) -> str:
        if not self._use_keyring:
            return ""
        try:
            return _keyring.get_password(self.service, provider) or ""
        except Exception:
            return ""

    def _kc_set(self, provider: str, value: str) -> bool:
        if not self._use_keyring:
            return False
        try:
            if value:
                _keyring.set_password(self.service, provider, value)
                return _keyring.get_password(self.service, provider) == value
            try:
                _keyring.delete_password(self.service, provider)
            except Exception:
                pass
            return True
        except Exception:
            return False

    def _kc_delete(self, provider: str) -> None:
        if self._use_keyring:
            try:
                _keyring.delete_password(self.service, provider)
            except Exception:
                pass

    def source(self, provider: str) -> str:
        if self._kc_get(provider):
            return "keychain"
        if self._read_file().get(provider):
            return "file"
        if any(os.environ.get(v) for v in ENV_VARS.get(provider, [])):
            return "environment"
        return ""

    def get(self, provider: str) -> str:
        value = self._kc_get(provider) or self._read_file().get(provider, "")
        if value:
            return value
        for var in ENV_VARS.get(provider, []):
            if os.environ.get(var):
                return os.environ[var].strip()
        return ""

    def set(self, provider: str, value: str) -> str:
        value = value.strip()
        with self._lock:
            files = self._read_file()
            if self._kc_set(provider, value):
                files.pop(provider, None)
                self._write_file(files)
                return "keychain"
            if value:
                files[provider] = value
            else:
                files.pop(provider, None)
            self._write_file(files)
            return "file" if value else ""

    def delete(self, provider: str) -> None:
        with self._lock:
            self._kc_delete(provider)
            files = self._read_file()
            files.pop(provider, None)
            self._write_file(files)
