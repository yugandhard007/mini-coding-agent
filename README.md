# minicoder: a small, inspectable coding agent

![CI](https://github.com/yugandhard007/mini-coding-agent/actions/workflows/ci.yml/badge.svg)

**minicoder** reads a bug report, explores a Python repository with tools,
reproduces the failure, edits the code and re-runs the tests until they pass.
It ships with a **20-task bug-fix benchmark** with hidden tests, so its pass
rate is measured instead of claimed.

**Demo** (live run of the three hardest benchmark tasks, all solved; recorded with Claude): [full video with captions](assets/demo.mp4)

![Demo](assets/demo.gif)

The whole agent is under 1,000 lines with no agent framework, so every
decision (the loop, the tools, the guards) is visible and easy to change.

## Why

Coding agents fail in a few predictable ways: they edit the tests instead of
the code, overfit to the one failing test, wander outside the project, or loop
forever. This project is a compact reference for handling each of those
explicitly, and for measuring the result.

## Architecture

```mermaid
flowchart LR
    U[Bug report] --> A
    subgraph Agent loop
        A[Claude<br/>adaptive thinking] -- tool calls --> G{Guards}
        G -- validated --> T[Tools]
        T -- results, truncated --> A
    end
    T --> W[(Sandboxed workspace)]
    G -. step / token budget,<br/>human approval .- G
    A -- final summary + diff --> R[Run result<br/>trajectory JSON]
    R --> B[Benchmark grader<br/>visible + hidden tests]
```

| Part | File | What it does |
|---|---|---|
| Agent loop | `src/minicoder/agent.py` | Sends the task, runs every tool call of a turn, returns all results in one message, stops on finish, step limit, token limit, refusal or truncation. Logs a full trajectory. |
| Tools | `src/minicoder/tools.py` | `list_files`, `read_file` (line numbers), `search` (regex), `edit_file` (exact unique match), `write_file`, `run_tests` (pytest with timeout). Inputs are validated; errors go back to the model as error results, never crash the run. |
| Sandbox | `src/minicoder/workspace.py` | Every path is resolved inside the project root. Blocks `../`, absolute paths, symlinks out of the root, `.git`, `.env` and key files. Protected globs (tests) are read-only. Tracks a diff of all changes. |
| Model adapter | `src/minicoder/llm.py` | Claude via the Anthropic Messages API: streaming, strict tool schemas, adaptive thinking with an explicit effort level, prompt caching, server-side refusal fallback, cost tracking. A `ScriptedSession` replays turns offline for tests. Other providers plug into the same small interface. |
| Benchmark | `src/minicoder/bench.py`, `bench/tasks/` | 20 small repos with real bugs, issue-style reports, visible and hidden tests, and a reference fix. |

### Design decisions

- **Edit by exact string replacement, not by line numbers or whole-file rewrites.** Line numbers drift after the first edit; rewrites invite accidental deletions. A non-unique or missing `old_str` is rejected with a hint, which makes the model re-read the file.
- **Tests are read-only for the agent**, and the grader checks a hash of every test file. Editing tests to make them pass scores as a failure.
- **Hidden tests at grading time** catch fixes that only satisfy the visible test (for example hard-coding the expected value).
- **The model's JSON is untrusted.** Tool inputs are checked against the schema before anything runs, and a turn cut off by `max_tokens` or ended by a refusal never runs its tools.
- **Secrets stay out.** `.env` and key files are invisible to the agent, and API keys are removed from the environment of test subprocesses.
- **Human in the loop by default.** In `fix` mode every edit is shown and needs a `y`; `--auto-approve` turns that off.

## Benchmark

20 tasks, each a tiny repository with one bug:

| Difficulty | Tasks | Examples |
|---|---|---|
| easy | 8 | off-by-one pagination, mutable default argument, wrong sign in a unit conversion |
| medium | 9 | half-up money rounding with `Decimal`, quoted CSV fields, numeric version comparison, deep config merge |
| hard | 3 | LRU cache recency, sliding-window rate limiter edge, a multi-file bug where the caller (not the callee) is wrong |

A task is **solved** only if the test files are untouched and both the visible and the hidden tests pass.

The harness is checked with two baselines on every CI run:

| Solver | Solved |
|---|---|
| No change | 0/20 (every bug reproduces) |
| Reference fix | 20/20 (every task is solvable and the grader accepts a correct fix) |

### Results with Claude

| Model | Effort | Solved | Hidden tests pass | Mean tool calls | Mean cost per task |
|---|---|---|---|---|---|
| claude-opus-5-5 | high | _pending first run_ | | | |

Reproduce with `minicoder bench` (below). Each run writes `results/<timestamp>_<model>_<effort>/` with `summary.md`, `results.json` and one trajectory per task.

## Quick start

```bash
git clone https://github.com/yugandhard007/mini-coding-agent
cd mini-coding-agent
python -m venv .venv && source .venv/bin/activate
pip install -e .

ant auth login          # or: export ANTHROPIC_API_KEY=...

# Fix a bug in your own project (asks before each edit)
minicoder fix ./path/to/project "Page 1 of the results skips the first 10 items" --protect "tests/*"

# Check API access first (one tiny request, a few seconds)
minicoder ping

# Run the benchmark (20 agent runs). Progress prints live, one line per tool
# call and per finished task; each task stops after 15 minutes (--max-minutes).
# Each task runs in its own process: a crash or hang costs one task, and the
# stacks of all threads are written to results/<run>/logs/<task>.log.
minicoder bench --tasks 06 --workers 1    # one easy task first
minicoder bench --workers 4
minicoder bench --tasks 11 16 19          # only the hard tasks
minicoder bench --effort medium           # compare effort levels

# Offline checks, no API key needed
python -m pytest -q
minicoder bench --solver oracle
```

## Adding a task

Create `bench/tasks/<id>/` with `task.toml` (`id`, `title`, `category`, `difficulty`, `issue`),
`repo/` (buggy code, `tests/`, `pytest.ini`), `hidden/` (extra tests) and `fix/`
(the corrected files). `minicoder bench --solver noop` must fail it and
`--solver oracle` must pass it.

## Limits and next steps

- Python and pytest only; the benchmark bugs are small and single-cause.
- No shell tool on purpose (smaller attack surface); a sandboxed container would allow one.
- Next: a harder tier from real open-source bug fixes, a comparison across models and effort levels, and a run-in-Docker mode.

## Stack

Python 3.11+, Anthropic Python SDK, pytest, GitHub Actions.

## License

MIT
