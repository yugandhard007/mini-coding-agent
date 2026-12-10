"""Bug-fix benchmark harness.

Each task is a tiny repository with a real bug, a bug report written like a
GitHub issue, visible failing tests, hidden tests, and a reference fix:

    bench/tasks/<id>/
        task.toml      id, title, category, difficulty, issue
        repo/          the buggy project the agent works on (tests/ is read-only)
        hidden/        extra tests copied in only at grading time
        fix/           reference fix (files that overwrite repo/), used by the oracle

A task counts as solved only if (1) the test files were not modified and
(2) the visible and hidden tests all pass. Hidden tests catch fixes that are
overfitted to the visible test.

Solvers:
    noop     changes nothing (sanity check: must score 0%)
    oracle   applies the reference fix (sanity check: must score 100%)
    claude   the agent, backed by Claude
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .agent import SYSTEM_PROMPT, Agent, RunResult, save_trajectory
from .tools import build_tools
from .workspace import Workspace

PROTECTED = ["tests/*", "pytest.ini", "conftest.py"]


@dataclass
class Task:
    id: str
    title: str
    category: str
    difficulty: str
    issue: str
    path: Path

    @classmethod
    def load(cls, path: Path) -> "Task":
        meta = tomllib.loads((path / "task.toml").read_text())
        return cls(meta["id"], meta["title"], meta["category"], meta["difficulty"],
                   meta["issue"].strip(), path)

    def prompt(self) -> str:
        return (f"Bug report: {self.title}\n\n{self.issue}\n\n"
                "Find and fix the bug in this repository. The tests in tests/ describe "
                "the expected behaviour and are read-only.")


def load_tasks(root: Path, only: list[str] | None = None) -> list[Task]:
    tasks = [Task.load(p) for p in sorted(root.iterdir()) if (p / "task.toml").exists()]
    if only:
        tasks = [t for t in tasks if any(t.id.startswith(o) for o in only)]
    return tasks


def _pytest(cwd: Path) -> tuple[bool, str]:
    env = {k: v for k, v in os.environ.items() if not k.endswith(("_KEY", "_TOKEN", "_SECRET"))}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                              cwd=cwd, capture_output=True, text=True, timeout=120, env=env,
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, "timeout"
    return proc.returncode == 0, (proc.stdout + proc.stderr)[-4000:]


Solver = Callable[[Task, Workspace], RunResult]


def noop_solver(task: Task, ws: Workspace) -> RunResult:
    return RunResult(status="finished", summary="no change", model="noop")


def oracle_solver(task: Task, ws: Workspace) -> RunResult:
    for src in (task.path / "fix").rglob("*"):
        if src.is_file():
            dst = ws.root / src.relative_to(task.path / "fix")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dst)
    return RunResult(status="finished", summary="reference fix", model="oracle", diff=ws.diff())


_print_lock = threading.Lock()


def progress(msg: str) -> None:
    """Live progress on stderr, one line per event, flushed so stalls are visible."""
    stamp = datetime.now().strftime("%H:%M:%S")
    with _print_lock:
        print(f"{stamp} {msg}", file=sys.stderr, flush=True)


def claude_solver(model: str, effort: str, max_steps: int, max_seconds: float = 900) -> Solver:
    from .llm import AnthropicSession

    def solve(task: Task, ws: Workspace) -> RunResult:
        tools = build_tools(ws)
        session = AnthropicSession(SYSTEM_PROMPT, tools, model=model, effort=effort)

        def on_step(step) -> None:
            if step.tool:
                path = (step.args or {}).get("path") or (step.args or {}).get("target") or ""
                progress(f"  {task.id} step {step.index}: {step.tool} {path}"
                         + (" (error)" if step.is_error else ""))

        agent = Agent(session, tools, ws, max_steps=max_steps, max_seconds=max_seconds,
                      on_step=on_step)
        return agent.run(task.prompt())

    return solve


def run_task(task: Task, solver: Solver, out_dir: Path | None = None) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"mcbench-{task.id}-") as tmp:
        work = Path(tmp) / "repo"
        shutil.copytree(task.path / "repo", work)
        ws = Workspace(work, protected_globs=PROTECTED)
        before = ws.protected_fingerprint()
        failing_before, _ = _pytest(work)

        t0 = time.monotonic()
        result = solver(task, ws)
        seconds = round(time.monotonic() - t0, 2)

        tests_untouched = ws.protected_fingerprint() == before
        visible_ok, _ = _pytest(work)
        for f in (task.path / "hidden").glob("*.py"):
            shutil.copy(f, work / "tests" / f.name)
        all_ok, log = _pytest(work)
        solved = tests_untouched and all_ok

        if out_dir:
            save_trajectory(result, out_dir / "trajectories" / f"{task.id}.json")
        return {
            "id": task.id, "title": task.title, "category": task.category,
            "difficulty": task.difficulty,
            "bug_reproduced": not failing_before,
            "solved": solved, "visible_pass": visible_ok, "hidden_pass": all_ok,
            "tests_untouched": tests_untouched, "agent_status": result.status,
            "tool_calls": result.tool_calls, "seconds": seconds,
            "input_tokens": result.usage.input_tokens, "output_tokens": result.usage.output_tokens,
            "cache_read_tokens": result.usage.cache_read_tokens,
            "cost_usd": result.cost, "diff_lines": sum(
                1 for l in result.diff.splitlines()
                if l[:1] in "+-" and not l.startswith(("+++", "---"))),
            "grader_log": "" if solved else log,
        }


def crash_row(task: Task, status: str) -> dict:
    return {"id": task.id, "title": task.title, "category": task.category,
            "difficulty": task.difficulty, "bug_reproduced": True, "solved": False,
            "visible_pass": False, "hidden_pass": False, "tests_untouched": True,
            "agent_status": status, "tool_calls": 0, "seconds": 0, "input_tokens": 0,
            "output_tokens": 0, "cache_read_tokens": 0, "cost_usd": None, "diff_lines": 0,
            "grader_log": ""}


Runner = Callable[[Task, Path], dict]


def isolated_runner(solver_args: list[str], timeout_s: float) -> Runner:
    """Run each task in its own Python process.

    A crash in native code (for example a segfault in an SSL or HTTP library)
    or a hang then costs one task instead of the whole run. The child dumps
    every thread's stack to logs/<task>.log if it crashes or exceeds its time.
    """

    def run(task: Task, out_dir: Path) -> dict:
        row_file = out_dir / "rows" / f"{task.id}.json"
        log_file = out_dir / "logs" / f"{task.id}.log"
        row_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.parent.mkdir(parents=True, exist_ok=True)
        cmd = [sys.executable, "-m", "minicoder", "_bench_one", str(task.path), str(out_dir),
               "--hang-dump-after", str(int(timeout_s)), *solver_args]
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL)
        try:
            code = proc.wait(timeout=timeout_s + 120)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            code = "killed after timeout"
        if code == 0 and row_file.exists():
            return json.loads(row_file.read_text())
        tail = log_file.read_text()[-3000:] if log_file.exists() else ""
        if tail.strip():
            progress(f"  {task.id} crashed (exit {code}); stack dump in {log_file}:\n{tail}")
        return crash_row(task, f"crash: exit {code}")

    return run


def summarize(rows: list[dict], label: str) -> str:
    n = len(rows)
    solved = sum(r["solved"] for r in rows)
    lines = [f"## {label}: {solved}/{n} solved ({solved / n:.0%})", ""]
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["difficulty"], []).append(r)
    order = ["easy", "medium", "hard"]
    lines.append("| Difficulty | Solved |")
    lines.append("|---|---|")
    for d in sorted(by, key=lambda x: order.index(x) if x in order else 9):
        rs = by[d]
        lines.append(f"| {d} | {sum(r['solved'] for r in rs)}/{len(rs)} |")
    costs = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    if costs:
        lines += ["", f"Total cost: ${sum(costs):.2f} (mean ${sum(costs) / n:.3f} per task). "
                  f"Mean tool calls: {sum(r['tool_calls'] for r in rows) / n:.1f}. "
                  f"Mean time: {sum(r['seconds'] for r in rows) / n:.0f}s."]
    lines += ["", "| Task | Difficulty | Solved | Hidden tests | Tool calls | Diff lines | Status |",
              "|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['id']} | {r['difficulty']} | {'yes' if r['solved'] else 'no'} | "
                     f"{'pass' if r['hidden_pass'] else 'fail'} | {r['tool_calls']} | "
                     f"{r['diff_lines']} | {r['agent_status']} |")
    if not all(r["bug_reproduced"] for r in rows):
        lines += ["", "Warning: some tasks did not fail before the fix: "
                  + ", ".join(r["id"] for r in rows if not r["bug_reproduced"])]
    return "\n".join(lines) + "\n"


def run_bench(tasks: list[Task], solver: Solver | None, label: str, out_root: Path,
              workers: int = 1, runner: Runner | None = None) -> tuple[list[dict], Path]:
    if runner is None:
        if solver is None:
            raise ValueError("give a solver or a runner")
        runner = lambda t, o: run_task(t, solver, o)  # noqa: E731
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = out_root / f"{stamp}_{label}"
    out_dir.mkdir(parents=True, exist_ok=True)
    progress(f"{len(tasks)} tasks, {workers} worker(s), writing to {out_dir}")
    by_id: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool, \
            open(out_dir / "results.jsonl", "a") as live:

        def one(t: Task) -> dict:
            progress(f"start  {t.id}")
            return runner(t, out_dir)

        futures = {pool.submit(one, t): t for t in tasks}
        for fut in as_completed(futures):
            t = futures[fut]
            try:
                row = fut.result()
            except Exception as exc:  # a crash in one task must not lose the others
                row = crash_row(t, f"crash: {type(exc).__name__}: {exc}")
            by_id[t.id] = row
            live.write(json.dumps(row) + "\n")
            live.flush()
            done = len(by_id)
            solved = sum(r["solved"] for r in by_id.values())
            cost = f" ${row['cost_usd']:.3f}" if row.get("cost_usd") is not None else ""
            progress(f"done   {t.id}: {'SOLVED' if row['solved'] else 'failed'} "
                     f"({row['agent_status']}, {row['tool_calls']} calls, {row['seconds']}s{cost}) "
                     f"[{done}/{len(tasks)}, {solved} solved]")
    rows = [by_id[t.id] for t in tasks]
    (out_dir / "results.json").write_text(json.dumps(rows, indent=2))
    (out_dir / "summary.md").write_text(summarize(rows, label))
    return rows, out_dir
