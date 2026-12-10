"""The agent loop: plan, act with tools, check with tests, stop.

The loop itself is deliberately small and explicit (no framework), so every
guard is visible: a step budget, a token budget, an optional human approval
gate before edits, and a full trajectory log for replay and evaluation.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .llm import ChatSession, ToolResult, Usage, cost_usd
from .tools import Tool, call_tool
from .workspace import Workspace

SYSTEM_PROMPT = """You are a careful software engineer working inside one repository.
You fix the problem the user describes with the smallest correct change.

How to work:
1. Explore first: list files, read the code involved and the related tests.
2. Reproduce: run the tests to see the failure before you change anything.
3. Fix the root cause in the source code. Do not change test files; they are read-only.
4. Verify: run the tests again. If they still fail, read the output and iterate.
5. Finish with a short summary: the cause, the change, and the test result.

Rules: edit with edit_file using text copied exactly from read_file output
(without the line-number prefix). Keep changes minimal and in the existing style.
If the task is impossible or unclear, say so instead of guessing."""


@dataclass
class Step:
    index: int
    text: str
    tool: str | None = None
    args: dict | None = None
    output: str | None = None
    is_error: bool = False


@dataclass
class RunResult:
    status: str  # finished | step_limit | token_limit | time_limit | refused | truncated | error
    summary: str
    steps: list[Step] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    model: str = ""
    seconds: float = 0.0
    diff: str = ""

    @property
    def tool_calls(self) -> int:
        return sum(1 for s in self.steps if s.tool)

    @property
    def cost(self) -> float | None:
        return cost_usd(self.model, self.usage)

    def to_json(self) -> dict:
        d = asdict(self)
        d["tool_calls"] = self.tool_calls
        d["cost_usd"] = self.cost
        return d


Approver = Callable[[str, dict], bool]


class Agent:
    def __init__(self, session: ChatSession, tools: dict[str, Tool], workspace: Workspace,
                 max_steps: int = 30, max_total_tokens: int = 1_500_000,
                 max_seconds: float | None = 900,
                 approve: Approver | None = None, on_step: Callable[[Step], None] | None = None):
        self.session = session
        self.tools = tools
        self.ws = workspace
        self.max_steps = max_steps
        self.max_total_tokens = max_total_tokens
        self.max_seconds = max_seconds
        self.approve = approve
        self.on_step = on_step or (lambda s: None)

    def run(self, task: str) -> RunResult:
        start = time.monotonic()
        result = RunResult(status="error", summary="", model=self.session.model)
        n = 0

        def log(step: Step) -> None:
            result.steps.append(step)
            self.on_step(step)

        try:
            turn = self.session.send_user(task)
            while True:
                result.usage.add(turn.usage)
                if turn.stop_reason == "refusal":
                    result.status, result.summary = "refused", turn.text
                    break
                if turn.stop_reason == "max_tokens":
                    result.status, result.summary = "truncated", turn.text
                    break
                if not turn.tool_calls:
                    if turn.text:
                        log(Step(n, turn.text))
                    result.status, result.summary = "finished", turn.text
                    break
                n += 1
                if n > self.max_steps:
                    result.status, result.summary = "step_limit", turn.text
                    break
                total = result.usage.input_tokens + result.usage.output_tokens + result.usage.cache_read_tokens
                if total > self.max_total_tokens:
                    result.status, result.summary = "token_limit", turn.text
                    break
                if self.max_seconds and time.monotonic() - start > self.max_seconds:
                    result.status, result.summary = "time_limit", turn.text
                    break

                outputs: list[ToolResult] = []
                for call in turn.tool_calls:
                    tool = self.tools.get(call.name)
                    if tool and tool.mutates and self.approve and not self.approve(call.name, call.args):
                        out, err = "the user declined this change; propose a different approach", True
                    else:
                        out, err = call_tool(self.tools, call.name, call.args)
                    outputs.append(ToolResult(call.id, out, err))
                    args = call.args if isinstance(call.args, dict) else {"raw": str(call.args)}
                    log(Step(n, turn.text if call is turn.tool_calls[0] else "", call.name, args, out, err))
                turn = self.session.send_tool_results(outputs)
        except Exception as exc:  # network or API failure: keep the partial trajectory
            result.status, result.summary = "error", f"{type(exc).__name__}: {exc}"

        result.seconds = round(time.monotonic() - start, 2)
        result.diff = self.ws.diff()
        return result


def save_trajectory(result: RunResult, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result.to_json(), indent=2, default=str))
