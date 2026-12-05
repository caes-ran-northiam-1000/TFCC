"""Tiny HTTP layer on top of urllib so the kit needs nothing but PySide6."""
from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Any, Iterator

from .types import CancelToken, Cancelled, ProviderError

USER_AGENT = "pyside-ai-kit/1.0"


def _error_message(body: bytes, status: int) -> str:
    text = body.decode("utf-8", "replace").strip()
    try:
        data = json.loads(text)
    except Exception:
        return text[:300] or f"HTTP {status}"
    if isinstance(data, dict):
        err = data.get("error", data.get("message"))
        if isinstance(err, dict):
            err = err.get("message") or json.dumps(err)
        if isinstance(err, str) and err:
            return err
    return json.dumps(data)[:300]


def open_request(url: str, headers: dict[str, str], body: Any | None, timeout: float,
                 token: CancelToken | None = None, method: str | None = None):
    """Open a request and return the (streaming) response object."""
    if token:
        token.raise_if_cancelled()
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method or ("POST" if data is not None else "GET"))
    merged = {"Content-Type": "application/json", "User-Agent": USER_AGENT, **headers}
    for key, value in merged.items():
        request.add_header(key, value)
    try:
        return urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        raise ProviderError(_error_message(exc.read(), exc.code), status=exc.code) from None
    except urllib.error.URLError as exc:
        if token and token.cancelled:
            raise Cancelled() from None
        raise ProviderError(f"Network error: {exc.reason}") from None
    except (socket.timeout, TimeoutError):
        raise ProviderError("The request timed out.") from None


def get_json(url: str, headers: dict[str, str], timeout: float, token: CancelToken | None = None) -> Any:
    response = open_request(url, headers, None, timeout, token)
    try:
        raw = response.read()
    finally:
        response.close()
    try:
        return json.loads(raw.decode("utf-8")) if raw else {}
    except ValueError:
        raise ProviderError("The server returned invalid JSON.") from None


def iter_lines(response, token: CancelToken | None = None) -> Iterator[str]:
    """Yield decoded lines from a streaming response; honours cancellation."""
    closer = response.close
    if token:
        token.register(closer)
    try:
        while True:
            try:
                line = response.readline()
            except Exception:
                if token and token.cancelled:
                    raise Cancelled() from None
                raise ProviderError("The connection was lost while streaming.") from None
            if not line:
                break
            if token and token.cancelled:
                raise Cancelled()
            yield line.decode("utf-8", "replace").rstrip("\r\n")
    finally:
        if token:
            token.unregister(closer)
        try:
            response.close()
        except Exception:
            pass


def iter_sse(lines: Iterator[str]) -> Iterator[tuple[str, str]]:
    """Parse Server-Sent Events into (event, data) pairs."""
    event, data = "", []
    for line in lines:
        if not line:
            if data:
                yield event, "\n".join(data)
            event, data = "", []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())
    if data:
        yield event, "\n".join(data)
