"""The tool-use loop: ask the model, run any tool calls it makes, feed results back, repeat."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Callable

from .prompts import text_protocol_addendum
from .providers import Provider
from .types import CancelToken, ToolCall, ToolSpec, ToolsUnsupported

Executor = Callable[[str, dict], str]
OnText = Callable[[str], None]
OnTool = Callable[[str, str, dict, str], None]  # phase ('start'|'done'), name, args, result

_TOOL_BLOCK = re.compile(r"```tool\s*\n?(.*?)```", re.S)


@dataclass
class RunResult:
    text: str = ""
    usage: dict = field(default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0})
    tool_log: list[dict] = field(default_factory=list)
    steps: int = 0
    cancelled: bool = False
    text_protocol: bool = False
    hit_step_limit: bool = False


class ToolBlockFilter:
    """Hides ```tool ...``` blocks from streamed text (text-protocol mode only)."""
    START = "```tool"

    def __init__(self) -> None:
        self.buf = ""
        self.hidden = False

    def feed(self, chunk: str) -> str:
        self.buf += chunk
        out = ""
        while True:
            if self.hidden:
                end = self.buf.find("```")
                if end < 0:
                    self.buf = self.buf[-2:]
                    return out
                self.buf = self.buf[end + 3:]
                self.hidden = False
                continue
            start = self.buf.find(self.START)
            if start >= 0:
                out += self.buf[:start]
                self.buf = self.buf[start + len(self.START):]
                self.hidden = True
                continue
            keep = 0
            for k in range(min(len(self.START) - 1, len(self.buf)), 0, -1):
                if self.buf.endswith(self.START[:k]):
                    keep = k
                    break
            out += self.buf[:len(self.buf) - keep]
            self.buf = self.buf[len(self.buf) - keep:]
            return out

    def flush(self) -> str:
        out = "" if self.hidden else self.buf
        self.buf = ""
        return out


def parse_text_tool_calls(text: str) -> list[ToolCall]:
    calls = []
    for n, block in enumerate(_TOOL_BLOCK.findall(text)):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("name"), str):
            args = data.get("arguments") or data.get("args") or {}
            calls.append(ToolCall(f"text_{n}", data["name"], args if isinstance(args, dict) else {}))
    return calls


class AgentRunner:
    def __init__(self, provider: Provider, model: str, token: CancelToken | None = None, max_steps: int = 12):
        self.provider = provider
        self.model = model
        self.token = token or CancelToken()
        self.max_steps = max(1, int(max_steps))

    def run(self, system: str, history: list[dict], user_text: str,
            tools: list[ToolSpec] | None = None, executor: Executor | None = None,
            on_text: OnText | None = None, on_tool: OnTool | None = None,
            images: list[str] | None = None) -> RunResult:
        on_text = on_text or (lambda _t: None)
        on_tool = on_tool or (lambda *_a: None)
        messages: list[dict] = []
        for m in history:
            if m.get("role") in ("user", "assistant") and m.get("content"):
                msg = {"role": m["role"], "content": m["content"]}
                if m.get("images"):
                    msg["images"] = m["images"]
                messages.append(msg)
        user_msg = {"role": "user", "content": user_text}
        if images:
            user_msg["images"] = images
        messages.append(user_msg)
        result = RunResult()
        use_tools = bool(tools and executor)
        text_protocol = False
        emitted = ""  # everything shown to the user so far

        for step in range(self.max_steps):
            self.token.raise_if_cancelled()
            result.steps = step + 1
            flt = ToolBlockFilter() if text_protocol else None
            step_state = {"started": False}

            def emit(chunk: str, flt=flt, step_state=step_state) -> None:
                nonlocal emitted
                shown = flt.feed(chunk) if flt else chunk
                if not shown:
                    return
                if not step_state["started"]:
                    step_state["started"] = True
                    if emitted and not emitted.endswith("\n") and not shown.startswith("\n"):
                        shown = "\n\n" + shown
                emitted += shown
                on_text(shown)

            system_prompt = system + ("\n\n" + text_protocol_addendum(tools) if text_protocol and tools else "")
            try:
                turn = self.provider.stream_turn(self.model, system_prompt, messages,
                                                 tools if use_tools and not text_protocol else None,
                                                 emit, self.token)
            except ToolsUnsupported:
                if text_protocol or not use_tools:
                    raise
                text_protocol = True
                result.text_protocol = True
                continue
            if flt:
                tail = flt.flush()
                if tail:
                    emitted += tail
                    on_text(tail)
            for key in ("prompt_tokens", "completion_tokens"):
                result.usage[key] += int(turn.usage.get(key, 0) or 0)

            calls = parse_text_tool_calls(turn.text) if text_protocol else list(turn.tool_calls)
            if not use_tools or not calls:
                break

            if text_protocol:
                messages.append({"role": "assistant", "content": turn.text})
            else:
                messages.append({"role": "assistant", "content": turn.text, "tool_calls": calls, "raw": turn.raw})

            outputs = []
            for call in calls:
                self.token.raise_if_cancelled()
                on_tool("start", call.name, call.args, "")
                output = executor(call.name, call.args)  # type: ignore[misc]
                on_tool("done", call.name, call.args, output)
                result.tool_log.append({"name": call.name, "args": call.args, "result": output})
                outputs.append((call, output))
            if text_protocol:
                report = "\n\n".join(f"TOOL RESULT ({c.name}):\n{o}" for c, o in outputs)
                messages.append({"role": "user", "content": report})
            else:
                for call, output in outputs:
                    messages.append({"role": "tool", "tool_call_id": call.id, "name": call.name, "content": output})
        else:
            result.hit_step_limit = True

        result.text = emitted.strip()
        return result
