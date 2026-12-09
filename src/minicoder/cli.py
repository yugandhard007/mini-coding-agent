"""Command line entry point.

    minicoder fix  PATH "describe the bug"   [--model ...] [--auto-approve]
    minicoder bench [--solver claude|noop|oracle] [--tasks 01 16] [--workers 4]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .agent import SYSTEM_PROMPT, Agent, Step, save_trajectory
from .tools import build_tools
from .workspace import Workspace

DEFAULT_MODEL = "claude-opus-5-5"
REPO_ROOT = Path(__file__).resolve().parents[2]


def _print_step(step: Step) -> None:
    if step.text:
        print(f"\n\033[36m[agent]\033[0m {step.text.strip()}")
    if step.tool:
        args = ", ".join(f"{k}={str(v)[:60]!r}" for k, v in (step.args or {}).items())
        mark = "\033[31m!\033[0m" if step.is_error else "\033[32m>\033[0m"
        first = (step.output or "").splitlines()[:1]
        print(f"  {mark} {step.tool}({args}) -> {first[0][:100] if first else ''}")


def _ask(tool: str, args: dict) -> bool:
    print(f"\n  The agent wants to {tool}: {args.get('path')}")
    if tool == "edit_file":
        print("  --- old\n" + args.get("old_str", "") + "\n  +++ new\n" + args.get("new_str", ""))
    return input("  Allow? [y/N] ").strip().lower() == "y"


def cmd_fix(a: argparse.Namespace) -> int:
    from .llm import AnthropicSession

    ws = Workspace(Path(a.path), protected_globs=a.protect or [])
    tools = build_tools(ws)
    session = AnthropicSession(SYSTEM_PROMPT, tools, model=a.model, effort=a.effort)
    agent = Agent(session, tools, ws, max_steps=a.max_steps,
                  approve=None if a.auto_approve else _ask, on_step=_print_step)
    result = agent.run(a.task)
    print("\n" + "=" * 70)
    print(f"status: {result.status} | tool calls: {result.tool_calls} | "
          f"time: {result.seconds}s | cost: "
          + (f"${result.cost:.3f}" if result.cost is not None else "n/a"))
    print(result.diff or "(no changes)")
    if a.log:
        save_trajectory(result, Path(a.log))
    return 0 if result.status == "finished" else 1


def cmd_bench(a: argparse.Namespace) -> int:
    from .bench import claude_solver, load_tasks, noop_solver, oracle_solver, run_bench

    tasks = load_tasks(Path(a.task_dir), a.tasks)
    if not tasks:
        print("no tasks found", file=sys.stderr)
        return 2
    if a.solver == "noop":
        solver, label = noop_solver, "noop"
    elif a.solver == "oracle":
        solver, label = oracle_solver, "oracle"
    else:
        from .bench import progress
        from .llm import ping

        progress("checking API access ...")
        try:
            progress(ping(a.model))
        except Exception as exc:
            print(f"API check failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            print("Run `ant auth login` or set ANTHROPIC_API_KEY, then retry.", file=sys.stderr)
            return 2
        solver = claude_solver(a.model, a.effort, a.max_steps, a.max_minutes * 60)
        label = f"{a.model}_{a.effort}"
    rows, out = run_bench(tasks, solver, label, Path(a.out), workers=a.workers)
    print((out / "summary.md").read_text())
    print(f"results: {out}")
    return 0


def cmd_ping(a: argparse.Namespace) -> int:
    from .llm import ping

    try:
        print(ping(a.model))
        return 0
    except Exception as exc:
        print(f"failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="minicoder", description="A small, inspectable coding agent.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--model", default=DEFAULT_MODEL)
        sp.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
        sp.add_argument("--max-steps", type=int, default=30)

    f = sub.add_parser("fix", help="fix a bug in a local project")
    f.add_argument("path")
    f.add_argument("task")
    f.add_argument("--auto-approve", action="store_true", help="apply edits without asking")
    f.add_argument("--protect", nargs="*", help="globs the agent may read but not modify, e.g. 'tests/*'")
    f.add_argument("--log", help="write the trajectory JSON here")
    common(f)
    f.set_defaults(func=cmd_fix)

    b = sub.add_parser("bench", help="run the bug-fix benchmark")
    b.add_argument("--solver", default="claude", choices=["claude", "noop", "oracle"])
    b.add_argument("--tasks", nargs="*", help="task id prefixes, e.g. 01 16")
    b.add_argument("--task-dir", default=str(REPO_ROOT / "bench" / "tasks"))
    b.add_argument("--out", default=str(REPO_ROOT / "results"))
    b.add_argument("--workers", type=int, default=1)
    b.add_argument("--max-minutes", type=float, default=15, help="time limit per task")
    common(b)
    b.set_defaults(func=cmd_bench)

    pg = sub.add_parser("ping", help="send one tiny request to check API access")
    pg.add_argument("--model", default=DEFAULT_MODEL)
    pg.set_defaults(func=cmd_ping)

    a = p.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    raise SystemExit(main())
