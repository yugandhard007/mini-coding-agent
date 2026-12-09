"""Model back-ends.

The agent loop talks to a small `ChatSession` interface instead of a vendor SDK,
so a different provider (or the offline `ScriptedSession` used in tests) can be
dropped in. Each session keeps its own provider-native message history, which
matters for Claude: assistant turns, thinking blocks included, must be sent
back unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from .tools import Tool


@dataclass
class ToolCall:
    id: str
    name: str
    args: Any


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens


@dataclass
class Turn:
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    usage: Usage = field(default_factory=Usage)


@dataclass
class ToolResult:
    call_id: str
    output: str
    is_error: bool = False


class ChatSession(Protocol):
    model: str

    def send_user(self, text: str) -> Turn: ...
    def send_tool_results(self, results: list[ToolResult]) -> Turn: ...


# --------------------------------------------------------------------------
# Claude (Anthropic Messages API)
# --------------------------------------------------------------------------

# USD per million tokens: input, output, cache read, cache write (5 min).
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20, 5.00),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
}


def cost_usd(model: str, u: Usage) -> float | None:
    p = PRICES.get(model)
    if p is None:
        return None
    return (u.input_tokens * p[0] + u.output_tokens * p[1]
            + u.cache_read_tokens * p[2] + u.cache_write_tokens * p[3]) / 1e6


class AnthropicSession:
    """One conversation with Claude, with client-side tools.

    Uses streaming (tool inputs such as whole files can be long), adaptive
    thinking with an explicit effort level, automatic prompt caching of the
    growing prefix, and server-side refusal fallbacks.
    """

    def __init__(self, system: str, tools: dict[str, Tool], model: str = "claude-opus-5-5",
                 effort: str = "high", max_tokens: int = 32_000, client: Any = None,
                 read_timeout: float = 300.0):
        import anthropic  # imported lazily so the offline path needs no SDK

        # The SDK default allows 10 minutes of silence per read and retries twice,
        # so one stuck request could block a task for ~30 minutes. Fail faster.
        self.client = client or anthropic.Anthropic(
            timeout=anthropic.Timeout(read_timeout, connect=10.0), max_retries=2)
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.system = system
        self.tools = [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.schema,
                "strict": True,
                "eager_input_streaming": True,
            }
            for t in tools.values()
        ]
        self.messages: list[dict[str, Any]] = []

    def _call(self) -> Turn:
        with self.client.beta.messages.stream(
            model=self.model,
            max_tokens=self.max_tokens,
            system=self.system,
            tools=self.tools,
            messages=self.messages,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            cache_control={"type": "ephemeral"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            msg = stream.get_final_message()

        # Keep the assistant turn exactly as returned (thinking blocks included).
        self.messages.append({"role": "assistant", "content": msg.content})

        text_parts, calls = [], []
        for block in msg.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                calls.append(ToolCall(block.id, block.name, block.input))
        u = msg.usage
        usage = Usage(
            input_tokens=u.input_tokens or 0,
            output_tokens=u.output_tokens or 0,
            cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
        )
        stop = msg.stop_reason or "end_turn"
        if stop in ("max_tokens", "refusal"):
            calls = []  # a truncated or refused turn must not run tools
        return Turn("\n".join(text_parts), calls, stop, usage)

    def send_user(self, text: str) -> Turn:
        self.messages.append({"role": "user", "content": text})
        return self._call()

    def send_tool_results(self, results: list[ToolResult]) -> Turn:
        # All results for one assistant turn go back in a single user message.
        self.messages.append({
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": r.call_id,
                 "content": r.output, "is_error": r.is_error}
                for r in results
            ],
        })
        return self._call()


def ping(model: str, timeout: float = 60.0) -> str:
    """One tiny request, to check credentials, network and model access quickly."""
    import time

    import anthropic

    client = anthropic.Anthropic(timeout=timeout, max_retries=0)
    t0 = time.monotonic()
    msg = client.messages.create(
        model=model, max_tokens=1024,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": "Reply with the single word: ok"}],
    )
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    return f"{model} answered {text!r} in {time.monotonic() - t0:.1f}s"


# --------------------------------------------------------------------------
# Offline replay, for tests and for checking the benchmark harness
# --------------------------------------------------------------------------

class ScriptedSession:
    """Replays a fixed list of turns. No network, deterministic."""

    model = "scripted"

    def __init__(self, turns: list[Turn]):
        self._turns = list(turns)
        self.received: list[Any] = []

    def _next(self) -> Turn:
        if not self._turns:
            return Turn("(script exhausted)", [], "end_turn")
        return self._turns.pop(0)

    def send_user(self, text: str) -> Turn:
        self.received.append(text)
        return self._next()

    def send_tool_results(self, results: list[ToolResult]) -> Turn:
        self.received.append(results)
        return self._next()
