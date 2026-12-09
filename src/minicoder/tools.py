"""The tools the agent can call.

Each tool is a plain Python function plus a JSON schema. Tool inputs are
validated before running (the model's JSON is untrusted), every result is
truncated to keep the context small, and failures come back to the model as
error results instead of crashing the loop.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Any, Callable

from .workspace import MAX_FILE_BYTES, Workspace, WorkspaceError

MAX_RESULT_CHARS = 12_000
TEST_TIMEOUT_S = 60


class ToolError(Exception):
    """A recoverable error that is reported back to the model."""


def _truncate(text: str, limit: int = MAX_RESULT_CHARS) -> str:
    if len(text) <= limit:
        return text
    head, tail = text[: limit // 2], text[-limit // 2 :]
    return f"{head}\n... [{len(text) - limit} characters truncated] ...\n{tail}"


@dataclass
class Tool:
    name: str
    description: str
    schema: dict[str, Any]
    fn: Callable[..., str]
    mutates: bool = False

    def validate(self, args: Any) -> dict[str, Any]:
        if not isinstance(args, dict):
            raise ToolError("tool input must be a JSON object")
        props = self.schema.get("properties", {})
        for key in self.schema.get("required", []):
            if key not in args:
                raise ToolError(f"missing required argument '{key}'")
        unknown = set(args) - set(props)
        if unknown:
            raise ToolError(f"unknown argument(s): {sorted(unknown)}")
        types = {"string": str, "integer": int, "boolean": bool}
        for key, value in args.items():
            expected = types.get(props[key].get("type", ""))
            if expected and not isinstance(value, expected):
                raise ToolError(f"argument '{key}' must be a {props[key]['type']}")
        return args


def _schema(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": required,
        "additionalProperties": False,
    }


def build_tools(ws: Workspace, test_command: list[str] | None = None) -> dict[str, Tool]:
    """Create the tool set bound to one workspace."""
    test_command = test_command or [sys.executable, "-m", "pytest", "-q", "-x", "--no-header", "-p", "no:cacheprovider"]

    def list_files(path: str = ".") -> str:
        files = [ws.rel(p) for p in ws.iter_files(path)]
        if not files:
            return "(no files)"
        return _truncate("\n".join(files))

    def read_file(path: str, start_line: int = 1, end_line: int = 0) -> str:
        p = ws.resolve(path)
        if not p.is_file():
            raise ToolError(f"'{path}' is not a file")
        if p.stat().st_size > MAX_FILE_BYTES:
            raise ToolError(f"'{path}' is too large to read")
        lines = p.read_text().splitlines()
        start = max(start_line, 1)
        end = len(lines) if end_line <= 0 else min(end_line, len(lines))
        body = "\n".join(f"{i:>4} | {lines[i - 1]}" for i in range(start, end + 1))
        return _truncate(f"{path} (lines {start}-{end} of {len(lines)})\n{body}")

    def search(pattern: str, path: str = ".") -> str:
        try:
            rx = re.compile(pattern)
        except re.error as exc:
            raise ToolError(f"invalid regex: {exc}") from None
        hits: list[str] = []
        for p in ws.iter_files(path):
            try:
                text = p.read_text()
            except (UnicodeDecodeError, OSError):
                continue
            for n, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    hits.append(f"{ws.rel(p)}:{n}: {line.strip()}")
                    if len(hits) >= 200:
                        return "\n".join(hits) + "\n... (stopped at 200 matches)"
        return "\n".join(hits) or "(no matches)"

    def edit_file(path: str, old_str: str, new_str: str) -> str:
        p = ws.resolve(path, for_write=True)
        if not p.is_file():
            raise ToolError(f"'{path}' does not exist; use write_file to create it")
        text = p.read_text()
        count = text.count(old_str) if old_str else 0
        if count == 0:
            raise ToolError("old_str was not found; read the file again and copy the exact text")
        if count > 1:
            raise ToolError(f"old_str matches {count} places; include more surrounding lines")
        p.write_text(text.replace(old_str, new_str, 1))
        return f"edited {path}"

    def write_file(path: str, content: str) -> str:
        p = ws.resolve(path, for_write=True)
        if len(content.encode()) > MAX_FILE_BYTES:
            raise ToolError("content too large")
        p.parent.mkdir(parents=True, exist_ok=True)
        existed = p.exists()
        p.write_text(content)
        return f"{'overwrote' if existed else 'created'} {path}"

    def run_tests(target: str = "") -> str:
        cmd = list(test_command)
        if target:
            ws.resolve(target.split("::")[0])  # sandbox check
            cmd.append(target)
        env = {k: v for k, v in os.environ.items() if not k.endswith(("_KEY", "_TOKEN", "_SECRET"))}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        try:
            proc = subprocess.run(
                cmd, cwd=ws.root, capture_output=True, text=True,
                timeout=TEST_TIMEOUT_S, env=env, stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            raise ToolError(f"tests timed out after {TEST_TIMEOUT_S}s (infinite loop?)") from None
        status = "PASSED" if proc.returncode == 0 else f"FAILED (exit {proc.returncode})"
        return _truncate(f"{status}\n{proc.stdout}\n{proc.stderr}".strip())

    tools = [
        Tool("list_files", "List files in the project (or under a sub-directory).",
             _schema({"path": {"type": "string", "description": "Directory relative to the project root. Default '.'"}}, []),
             list_files),
        Tool("read_file", "Read a text file with line numbers. Optionally limit to a line range.",
             _schema({
                 "path": {"type": "string"},
                 "start_line": {"type": "integer", "description": "1-based, default 1"},
                 "end_line": {"type": "integer", "description": "inclusive, 0 = end of file"},
             }, ["path"]),
             read_file),
        Tool("search", "Regex search across project files. Returns file:line: text.",
             _schema({"pattern": {"type": "string"}, "path": {"type": "string"}}, ["pattern"]),
             search),
        Tool("edit_file", "Replace one exact, unique occurrence of old_str with new_str in a file.",
             _schema({"path": {"type": "string"}, "old_str": {"type": "string"}, "new_str": {"type": "string"}},
                     ["path", "old_str", "new_str"]),
             edit_file, mutates=True),
        Tool("write_file", "Create a new file, or overwrite a file completely.",
             _schema({"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
             write_file, mutates=True),
        Tool("run_tests", "Run the test suite (pytest). Optionally pass a file or node id to run a subset.",
             _schema({"target": {"type": "string", "description": "e.g. tests/test_x.py::test_y"}}, []),
             run_tests),
    ]
    return {t.name: t for t in tools}


def call_tool(tools: dict[str, Tool], name: str, args: Any) -> tuple[str, bool]:
    """Run one tool call. Returns (output, is_error)."""
    tool = tools.get(name)
    if tool is None:
        return f"unknown tool '{name}'. Available: {', '.join(tools)}", True
    try:
        return tool.fn(**tool.validate(args)), False
    except (ToolError, WorkspaceError) as exc:
        return f"error: {exc}", True
    except Exception as exc:  # a bug in a tool must not kill the run
        return f"error: {type(exc).__name__}: {exc}", True
