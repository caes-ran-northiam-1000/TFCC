"""Provider clients. Each turns the kit's normalized messages into the provider's wire format,
streams the answer, and returns a `Turn` (text + any tool calls).

Normalized messages (plain dicts):
  {"role": "user", "content": str}
  {"role": "assistant", "content": str, "tool_calls": [ToolCall, ...], "raw": <echo data>}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}
"""
from __future__ import annotations

import json
import re
import uuid
from urllib.parse import urlencode
from typing import Callable

from .http import get_json, iter_lines, iter_sse, open_request
from .types import CancelToken, ProviderError, ToolCall, ToolSpec, ToolsUnsupported, Turn

OnDelta = Callable[[str], None]

_TOOLS_UNSUPPORTED = re.compile(
    r"(does not|doesn'?t|not)\s+support\s+(tools?|function)|tools?\s+(is|are)\s+not\s+supported|unsupported.*\btools?\b",
    re.I,
)


def _usage(prompt, completion) -> dict:
    return {"prompt_tokens": int(prompt or 0), "completion_tokens": int(completion or 0)}


def _parse_args(raw: str) -> dict:
    if not raw or not raw.strip():
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {"value": value}
    except ValueError:
        return {"_unparsed_arguments": raw}


class Provider:
    id = ""
    needs_key = True

    def __init__(self, base_url: str, api_key: str, gen: dict):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.temperature = gen.get("temperature", 0.4)
        self.max_tokens = int(gen.get("max_tokens", 4096))
        self.timeout = float(gen.get("timeout_s", 120))

    @property
    def configured(self) -> bool:
        return bool(self.api_key) or not self.needs_key

    def list_models(self, token: CancelToken | None = None) -> list[str]:
        raise NotImplementedError

    def stream_turn(self, model: str, system: str, messages: list[dict], tools: list[ToolSpec] | None,
                    on_delta: OnDelta, token: CancelToken | None = None) -> Turn:
        raise NotImplementedError

    def _open_retrying(self, url, headers, body, token, droppable=("temperature",)):
        """POST; if the server rejects an optional parameter (400), drop it and retry once each."""
        for _ in range(len(droppable) + 1):
            try:
                return open_request(url, headers, body, self.timeout, token)
            except ProviderError as exc:
                if exc.status == 400:
                    message = str(exc).lower()
                    hit = next((key for key in droppable if key in body and key in message), None)
                    if hit:
                        body.pop(hit)
                        continue
                raise
        raise ProviderError("Request failed.")


# --------------------------------------------------------------------------- OpenAI
class OpenAIProvider(Provider):
    id = "openai"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    @property
    def _is_openai_proper(self) -> bool:
        return "api.openai.com" in self.base_url

    def list_models(self, token=None):
        data = get_json(f"{self.base_url}/models", self._headers(), 20, token)
        ids = [m.get("id") for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
        if self._is_openai_proper:
            skip = re.compile(r"embed|tts|whisper|dall|moderation|sora|realtime|transcribe|audio|image|video|search|instruct")
            ids = [i for i in ids if re.match(r"^(gpt|o\d|chatgpt)", i) and not skip.search(i)]
        return sorted(set(ids))

    def _convert(self, system, messages):
        out = [{"role": "system", "content": system}] if system else []
        for m in messages:
            role = m["role"]
            if role == "user":
                content = m.get("content", "")
                images = m.get("images", [])
                if images:
                    # Multimodal content array
                    msg_content = [{"type": "text", "text": content}]
                    for img in images:
                        msg_content.append({
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{img}"}
                        })
                    out.append({"role": "user", "content": msg_content})
                else:
                    out.append({"role": "user", "content": content})
            elif role == "assistant":
                entry = {"role": "assistant", "content": m.get("content") or None}
                if m.get("tool_calls"):
                    entry["tool_calls"] = [
                        {"id": c.id, "type": "function",
                         "function": {"name": c.name, "arguments": json.dumps(c.args)}}
                        for c in m["tool_calls"]
                    ]
                else:
                    entry["content"] = m.get("content", "")
                out.append(entry)
            elif role == "tool":
                out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        return out

    def stream_turn(self, model, system, messages, tools, on_delta, token=None):
        body: dict = {
            "model": model,
            "messages": self._convert(system, messages),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        reasoning_model = self._is_openai_proper and re.match(r"^(o\d|gpt-[5-9])", model)
        if not reasoning_model:
            body["temperature"] = self.temperature
        body["max_completion_tokens" if self._is_openai_proper else "max_tokens"] = self.max_tokens
        if tools:
            body["tools"] = [{"type": "function", "function": {
                "name": t.name, "description": t.description, "parameters": t.parameters}} for t in tools]
        try:
            response = self._open_retrying(f"{self.base_url}/chat/completions", self._headers(), body, token,
                                           droppable=("temperature", "stream_options"))
        except ProviderError as exc:
            if exc.status == 400 and tools and _TOOLS_UNSUPPORTED.search(str(exc)):
                raise ToolsUnsupported(str(exc), 400) from None
            raise

        text: list[str] = []
        calls: dict[int, dict] = {}
        usage: dict = {}
        finish = ""
        for _event, data in iter_sse(iter_lines(response, token)):
            if data.strip() == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if chunk.get("error"):
                err = chunk["error"]
                raise ProviderError(err.get("message", str(err)) if isinstance(err, dict) else str(err))
            if chunk.get("usage"):
                u = chunk["usage"]
                usage = _usage(u.get("prompt_tokens"), u.get("completion_tokens"))
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    text.append(delta["content"])
                    on_delta(delta["content"])
                for tc in delta.get("tool_calls") or []:
                    slot = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "args": ""})
                    if tc.get("id"):
                        slot["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name") and not slot["name"]:
                        slot["name"] = fn["name"]
                    if fn.get("arguments"):
                        slot["args"] += fn["arguments"]
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
        tool_calls = [ToolCall(s["id"] or f"call_{uuid.uuid4().hex[:12]}", s["name"], _parse_args(s["args"]))
                      for _, s in sorted(calls.items()) if s["name"]]
        return Turn("".join(text), tool_calls, usage, finish)


# --------------------------------------------------------------------------- Anthropic
class AnthropicProvider(Provider):
    id = "anthropic"

    def _headers(self) -> dict:
        return {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}

    def list_models(self, token=None):
        models: set[str] = set()
        after_id = ""
        # Anthropic's model catalogue is cursor-paginated (up to 1000 per page).
        for _page in range(20):
            params = {"limit": 1000, "lifecycle": "active"}
            if after_id:
                params["after_id"] = after_id
            data = get_json(f"{self.base_url}/models?{urlencode(params)}", self._headers(), 20, token)
            for model in data.get("data", []):
                if isinstance(model, dict) and "claude" in model.get("id", ""):
                    models.add(model["id"])
            if not data.get("has_more") or not data.get("last_id"):
                break
            after_id = str(data["last_id"])
        return sorted(models)

    def _convert(self, messages):
        out: list[dict] = []
        for m in messages:
            role = m["role"]
            if role == "user":
                content = m.get("content", "")
                images = m.get("images", [])
                if images:
                    # Multimodal content with images
                    blocks: list[dict] = [{"type": "text", "text": content}]
                    for img in images:
                        blocks.append({
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": img
                            }
                        })
                    out.append({"role": "user", "content": blocks})
                else:
                    out.append({"role": "user", "content": content})
            elif role == "assistant":
                blocks: list[dict] = []
                if m.get("content"):
                    blocks.append({"type": "text", "text": m["content"]})
                for c in m.get("tool_calls") or []:
                    blocks.append({"type": "tool_use", "id": c.id, "name": c.name, "input": c.args})
                out.append({"role": "assistant", "content": blocks or [{"type": "text", "text": ""}]})
            elif role == "tool":
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
                prev = out[-1] if out else None
                if prev and prev["role"] == "user" and isinstance(prev["content"], list) \
                        and prev["content"] and prev["content"][0].get("type") == "tool_result":
                    prev["content"].append(block)  # all results for one assistant turn share a message
                else:
                    out.append({"role": "user", "content": [block]})
        return out

    def stream_turn(self, model, system, messages, tools, on_delta, token=None):
        body: dict = {
            "model": model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "stream": True,
            "messages": self._convert(messages),
        }
        if system:
            body["system"] = system
        if tools:
            body["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.parameters}
                             for t in tools]
        response = self._open_retrying(f"{self.base_url}/messages", self._headers(), body, token)

        text: list[str] = []
        blocks: dict[int, dict] = {}
        in_tokens = out_tokens = 0
        stop = ""
        for event, data in iter_sse(iter_lines(response, token)):
            try:
                evt = json.loads(data)
            except ValueError:
                continue
            kind = evt.get("type", event)
            if kind == "message_start":
                in_tokens = (evt.get("message", {}).get("usage") or {}).get("input_tokens", 0)
            elif kind == "content_block_start":
                block = evt.get("content_block") or {}
                if block.get("type") == "tool_use":
                    blocks[evt.get("index", 0)] = {"id": block.get("id", ""), "name": block.get("name", ""), "json": ""}
            elif kind == "content_block_delta":
                delta = evt.get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    text.append(delta["text"])
                    on_delta(delta["text"])
                elif delta.get("type") == "input_json_delta":
                    slot = blocks.get(evt.get("index", 0))
                    if slot is not None:
                        slot["json"] += delta.get("partial_json", "")
            elif kind == "message_delta":
                stop = (evt.get("delta") or {}).get("stop_reason") or stop
                out_tokens = (evt.get("usage") or {}).get("output_tokens", out_tokens)
            elif kind == "error":
                err = evt.get("error") or {}
                raise ProviderError(err.get("message", "Anthropic stream error."))
        tool_calls = [ToolCall(b["id"], b["name"], _parse_args(b["json"])) for _, b in sorted(blocks.items())]
        return Turn("".join(text), tool_calls, _usage(in_tokens, out_tokens), stop)


# --------------------------------------------------------------------------- Gemini
_GEMINI_KEYS = {"type", "description", "properties", "required", "items", "enum"}


def _gemini_schema(schema):
    if isinstance(schema, list):
        return [_gemini_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {}
    for key, value in schema.items():
        if key == "properties" and isinstance(value, dict):
            out[key] = {name: _gemini_schema(sub) for name, sub in value.items()}
        elif key in _GEMINI_KEYS:
            out[key] = value.upper() if key == "type" and isinstance(value, str) else _gemini_schema(value)
    return out


class GeminiProvider(Provider):
    id = "gemini"

    def _headers(self) -> dict:
        return {"x-goog-api-key": self.api_key}

    def list_models(self, token=None):
        names: set[str] = set()
        page_token = ""
        for _page in range(20):
            params = {"pageSize": 1000}
            if page_token:
                params["pageToken"] = page_token
            data = get_json(f"{self.base_url}/models?{urlencode(params)}", self._headers(), 20, token)
            for model in data.get("models", []):
                if "generateContent" in (model.get("supportedGenerationMethods") or []):
                    names.add(str(model.get("name", "")).replace("models/", ""))
            page_token = str(data.get("nextPageToken") or "")
            if not page_token:
                break
        skip = re.compile(r"tts|image|audio|transcribe|lyria|robotics|computer-use|deep-research|embedding|aqa|omni")
        return sorted(n for n in names if n and not skip.search(n))

    def _convert(self, messages):
        out: list[dict] = []
        for m in messages:
            role = m["role"]
            if role == "user":
                content = m.get("content", "")
                images = m.get("images", [])
                parts: list[dict] = [{"text": content}]
                for img in images:
                    parts.append({
                        "inline_data": {
                            "mime_type": "image/png",
                            "data": img
                        }
                    })
                out.append({"role": "user", "parts": parts})
            elif role == "assistant":
                parts = m.get("raw") if isinstance(m.get("raw"), list) else None
                if parts is None:
                    parts = ([{"text": m["content"]}] if m.get("content") else []) + [
                        {"functionCall": {"name": c.name, "args": c.args}} for c in m.get("tool_calls") or []]
                out.append({"role": "model", "parts": parts or [{"text": ""}]})
            elif role == "tool":
                part = {"functionResponse": {"name": m["name"], "response": {"result": m["content"]}}}
                prev = out[-1] if out else None
                if prev and prev["role"] == "user" and prev["parts"] and "functionResponse" in prev["parts"][0]:
                    prev["parts"].append(part)
                else:
                    out.append({"role": "user", "parts": [part]})
        return out

    def stream_turn(self, model, system, messages, tools, on_delta, token=None):
        model_id = model.replace("models/", "")
        body: dict = {
            "contents": self._convert(messages),
            "generationConfig": {"temperature": self.temperature, "maxOutputTokens": self.max_tokens},
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if tools:
            body["tools"] = [{"functionDeclarations": [
                {"name": t.name, "description": t.description, "parameters": _gemini_schema(t.parameters)}
                for t in tools]}]
        url = f"{self.base_url}/models/{model_id}:streamGenerateContent?alt=sse"
        response = open_request(url, self._headers(), body, self.timeout, token)

        text: list[str] = []
        raw_parts: list[dict] = []
        calls: list[ToolCall] = []
        usage: dict = {}
        finish = ""
        for _event, data in iter_sse(iter_lines(response, token)):
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if chunk.get("error"):
                err = chunk["error"]
                raise ProviderError(err.get("message", str(err)) if isinstance(err, dict) else str(err))
            block = (chunk.get("promptFeedback") or {}).get("blockReason")
            if block:
                raise ProviderError(f"Gemini blocked the request ({block}).")
            meta = chunk.get("usageMetadata")
            if meta:
                usage = _usage(meta.get("promptTokenCount"), meta.get("candidatesTokenCount"))
            for cand in chunk.get("candidates") or []:
                finish = cand.get("finishReason") or finish
                for part in (cand.get("content") or {}).get("parts") or []:
                    if part.get("thought"):
                        continue  # thought summaries are not part of the answer
                    if part.get("text"):
                        text.append(part["text"])
                        on_delta(part["text"])
                        if raw_parts and set(raw_parts[-1]) == {"text"} and set(part) == {"text"}:
                            raw_parts[-1]["text"] += part["text"]
                        else:
                            raw_parts.append(dict(part))
                    elif part.get("functionCall"):
                        fc = part["functionCall"]
                        calls.append(ToolCall(f"call_{uuid.uuid4().hex[:12]}", fc.get("name", ""),
                                              dict(fc.get("args") or {})))
                        raw_parts.append(dict(part))  # keeps thoughtSignature, which Gemini needs echoed back
        return Turn("".join(text), calls, usage, finish, raw=raw_parts or None)


# --------------------------------------------------------------------------- Ollama
class OllamaProvider(Provider):
    id = "ollama"
    needs_key = False

    def list_models(self, token=None):
        data = get_json(f"{self.base_url}/api/tags", {}, 5, token)
        return sorted(m.get("name") for m in data.get("models", []) if m.get("name"))

    def _convert(self, system, messages):
        out = [{"role": "system", "content": system}] if system else []
        for m in messages:
            role = m["role"]
            if role == "user":
                content = m.get("content", "")
                images = m.get("images", [])
                if images:
                    # Ollama multimodal format
                    msg_content = {"role": "user", "content": content, "images": images}
                    out.append(msg_content)
                else:
                    out.append({"role": "user", "content": content})
            elif role == "assistant":
                entry = {"role": "assistant", "content": m.get("content", "")}
                if m.get("tool_calls"):
                    entry["tool_calls"] = [{"function": {"name": c.name, "arguments": c.args}}
                                           for c in m["tool_calls"]]
                out.append(entry)
            elif role == "tool":
                out.append({"role": "tool", "tool_name": m["name"], "content": m["content"]})
        return out

    def stream_turn(self, model, system, messages, tools, on_delta, token=None):
        body: dict = {
            "model": model,
            "stream": True,
            "messages": self._convert(system, messages),
            "options": {"temperature": self.temperature, "num_predict": self.max_tokens},
        }
        if tools:
            body["tools"] = [{"type": "function", "function": {
                "name": t.name, "description": t.description, "parameters": t.parameters}} for t in tools]
        try:
            response = open_request(f"{self.base_url}/api/chat", {}, body, self.timeout, token)
        except ProviderError as exc:
            if tools and exc.status == 400 and _TOOLS_UNSUPPORTED.search(str(exc)):
                raise ToolsUnsupported(str(exc), 400) from None
            raise

        text: list[str] = []
        calls: list[ToolCall] = []
        usage: dict = {}
        for line in iter_lines(response, token):
            line = line.strip()
            if not line:
                continue
            try:
                chunk = json.loads(line)
            except ValueError:
                continue
            if chunk.get("error"):
                raise ProviderError(str(chunk["error"]))
            message = chunk.get("message") or {}
            if message.get("content"):
                text.append(message["content"])
                on_delta(message["content"])
            for tc in message.get("tool_calls") or []:
                fn = tc.get("function") or {}
                args = fn.get("arguments")
                if isinstance(args, str):
                    args = _parse_args(args)
                calls.append(ToolCall(f"call_{uuid.uuid4().hex[:12]}", fn.get("name", ""), dict(args or {})))
            if chunk.get("done"):
                usage = _usage(chunk.get("prompt_eval_count"), chunk.get("eval_count"))
        return Turn("".join(text), calls, usage, "")


PROVIDER_CLASSES = {
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "ollama": OllamaProvider,
}


def register_provider(provider_id: str, provider_class: type[Provider], *, replace: bool = False) -> None:
    """Register a custom provider adapter for host applications.

    The adapter must implement the Provider interface and accept
    ``(base_url, api_key, generation_settings)`` in its constructor.
    """
    key = provider_id.strip().lower()
    if not key or not key.replace("_", "").replace("-", "").isalnum():
        raise ValueError("Provider IDs may contain letters, numbers, underscores and hyphens.")
    if not isinstance(provider_class, type) or not issubclass(provider_class, Provider):
        raise TypeError("provider_class must be a Provider subclass")
    if key in PROVIDER_CLASSES and not replace:
        raise ValueError(f"Provider already registered: {key}")
    PROVIDER_CLASSES[key] = provider_class


def make_provider(provider_id: str, base_url: str, api_key: str, gen: dict) -> Provider:
    try:
        cls = PROVIDER_CLASSES[provider_id]
    except KeyError:
        raise ProviderError(f"Unsupported AI provider: {provider_id}") from None
    return cls(base_url, api_key, gen)
