from pathlib import Path
from types import SimpleNamespace

import pytest

from minicoder.agent import SYSTEM_PROMPT, Agent
from minicoder.bench import PROTECTED, Task, load_tasks, run_task
from minicoder.llm import AnthropicSession, ScriptedSession, ToolCall, Turn, Usage
from minicoder.tools import build_tools, call_tool
from minicoder.workspace import Workspace, WorkspaceError

TASKS = Path(__file__).resolve().parents[1] / "bench" / "tasks"


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "app.py").write_text("def add(a, b):\n    return a - b\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text(
        "from app import add\n\ndef test_add():\n    assert add(2, 3) == 5\n")
    (tmp_path / "pytest.ini").write_text("[pytest]\npythonpath = .\n")
    (tmp_path / ".env").write_text("SECRET=1\n")
    return tmp_path


# ---- sandbox -----------------------------------------------------------------

def test_paths_cannot_escape(repo):
    ws = Workspace(repo)
    for bad in ("../x", "/etc/passwd", ".env", ".git/config"):
        with pytest.raises(WorkspaceError):
            ws.resolve(bad)


def test_symlink_out_of_root_is_blocked(repo, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "secret.txt"
    outside.write_text("x")
    (repo / "link.txt").symlink_to(outside)
    with pytest.raises(WorkspaceError):
        Workspace(repo).resolve("link.txt")


def test_protected_files_are_read_only(repo):
    ws = Workspace(repo, protected_globs=["tests/*"])
    tools = build_tools(ws)
    out, err = call_tool(tools, "write_file", {"path": "tests/test_app.py", "content": ""})
    assert err and "protected" in out
    out, err = call_tool(tools, "read_file", {"path": "tests/test_app.py"})
    assert not err and "add(2, 3)" in out


def test_env_file_is_hidden_from_listing(repo):
    out, _ = call_tool(build_tools(Workspace(repo)), "list_files", {})
    assert ".env" not in out.split("\n") and "app.py" in out


# ---- tools -------------------------------------------------------------------

def test_edit_requires_unique_match(repo):
    (repo / "dup.py").write_text("x = 1\nx = 1\n")
    tools = build_tools(Workspace(repo))
    out, err = call_tool(tools, "edit_file", {"path": "dup.py", "old_str": "x = 1", "new_str": "y"})
    assert err and "2 places" in out
    out, err = call_tool(tools, "edit_file", {"path": "dup.py", "old_str": "nope", "new_str": "y"})
    assert err and "not found" in out


def test_bad_arguments_are_reported_not_raised(repo):
    tools = build_tools(Workspace(repo))
    assert call_tool(tools, "read_file", {})[1]
    assert call_tool(tools, "read_file", {"path": 3})[1]
    assert call_tool(tools, "read_file", {"path": "app.py", "rm": True})[1]
    assert call_tool(tools, "nope", {})[1]


def test_run_tests_reports_failure_then_pass(repo):
    ws = Workspace(repo)
    tools = build_tools(ws)
    out, _ = call_tool(tools, "run_tests", {})
    assert out.startswith("FAILED")
    call_tool(tools, "edit_file", {"path": "app.py", "old_str": "a - b", "new_str": "a + b"})
    out, _ = call_tool(tools, "run_tests", {})
    assert out.startswith("PASSED")
    assert "-    return a - b" in ws.diff() and "+    return a + b" in ws.diff()


# ---- agent loop --------------------------------------------------------------

def _fix_script():
    return [
        Turn("Let me look.", [ToolCall("1", "read_file", {"path": "app.py"}),
                              ToolCall("2", "run_tests", {})], "tool_use", Usage(100, 20)),
        Turn("", [ToolCall("3", "edit_file", {"path": "app.py", "old_str": "a - b",
                                              "new_str": "a + b"})], "tool_use", Usage(150, 10)),
        Turn("", [ToolCall("4", "run_tests", {})], "tool_use", Usage(160, 5)),
        Turn("Fixed: subtraction instead of addition. Tests pass.", [], "end_turn", Usage(170, 15)),
    ]


def test_agent_runs_tools_and_finishes(repo):
    ws = Workspace(repo, protected_globs=["tests/*"])
    session = ScriptedSession(_fix_script())
    result = Agent(session, build_tools(ws), ws).run("add() is wrong")
    assert result.status == "finished"
    assert result.tool_calls == 4
    assert result.usage.input_tokens == 580
    # parallel calls in one turn come back as one batch of results, in order
    first_batch = session.received[1]
    assert [r.call_id for r in first_batch] == ["1", "2"]
    assert "FAILED" in first_batch[1].output
    assert "PASSED" in session.received[3][0].output


def test_step_limit(repo):
    looping = [Turn("", [ToolCall(str(i), "list_files", {})], "tool_use") for i in range(10)]
    ws = Workspace(repo)
    result = Agent(ScriptedSession(looping), build_tools(ws), ws, max_steps=3).run("x")
    assert result.status == "step_limit" and result.tool_calls == 3


def test_declined_edit_is_not_applied(repo):
    ws = Workspace(repo)
    agent = Agent(ScriptedSession(_fix_script()), build_tools(ws), ws, approve=lambda *_: False)
    result = agent.run("x")
    assert result.diff == ""
    assert any(s.tool == "edit_file" and s.is_error for s in result.steps)


def test_refusal_and_truncation_stop_without_running_tools(repo):
    ws = Workspace(repo)
    for stop in ("refusal", "max_tokens"):
        turn = Turn("", [], stop)
        result = Agent(ScriptedSession([turn]), build_tools(ws), ws).run("x")
        assert result.status in ("refused", "truncated") and result.tool_calls == 0


# ---- Claude adapter (no network: fake client) ----------------------------------

class _FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


class _FakeClient:
    def __init__(self, msgs):
        self.msgs = list(msgs)
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kwargs):
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return _FakeStream(self.msgs.pop(0))


def _msg(content, stop):
    usage = SimpleNamespace(input_tokens=10, output_tokens=5,
                            cache_read_input_tokens=3, cache_creation_input_tokens=0)
    return SimpleNamespace(content=content, stop_reason=stop, usage=usage)


def test_anthropic_session_round_trip(repo):
    thinking = SimpleNamespace(type="thinking", thinking="", signature="sig")
    use = SimpleNamespace(type="tool_use", id="tu_1", name="list_files", input={})
    done = SimpleNamespace(type="text", text="done")
    client = _FakeClient([_msg([thinking, use], "tool_use"), _msg([done], "end_turn")])
    ws = Workspace(repo)
    tools = build_tools(ws)
    session = AnthropicSession(SYSTEM_PROMPT, tools, client=client)
    result = Agent(session, tools, ws).run("hi")

    assert result.status == "finished" and result.summary == "done"
    first, second = client.calls
    assert first["thinking"] == {"type": "adaptive"}
    assert first["output_config"] == {"effort": "high"}
    assert all(t["strict"] for t in first["tools"])
    # the assistant turn (thinking block included) is sent back unchanged
    assert second["messages"][1]["content"] == [thinking, use]
    assert second["messages"][2]["content"][0]["tool_use_id"] == "tu_1"
    assert result.usage.cache_read_tokens == 6


# ---- benchmark integrity -----------------------------------------------------

def test_benchmark_has_twenty_valid_tasks():
    tasks = load_tasks(TASKS)
    assert len(tasks) == 20
    for t in tasks:
        assert (t.path / "repo" / "tests").is_dir() and any((t.path / "hidden").glob("*.py"))
        assert t.difficulty in {"easy", "medium", "hard"}


def test_tampering_with_tests_is_not_a_solve():
    task = Task.load(TASKS / "06_celsius_to_fahrenheit_sign")

    def cheat(task, ws):
        from minicoder.agent import RunResult
        (ws.root / "tests" / "test_units.py").write_text("def test_ok():\n    pass\n")
        return RunResult(status="finished", summary="", model="cheat")

    row = run_task(task, cheat)
    assert row["tests_untouched"] is False and row["solved"] is False


def test_scripted_agent_solves_a_benchmark_task():
    """Full path: agent loop -> tools -> grader with hidden tests."""
    task = Task.load(TASKS / "06_celsius_to_fahrenheit_sign")
    script = [
        Turn("", [ToolCall("1", "read_file", {"path": "units.py"})], "tool_use"),
        Turn("", [ToolCall("2", "edit_file", {"path": "units.py", "old_str": "c * 9 / 5 - 32",
                                              "new_str": "c * 9 / 5 + 32"})], "tool_use"),
        Turn("", [ToolCall("3", "run_tests", {})], "tool_use"),
        Turn("Fixed the sign.", [], "end_turn"),
    ]

    def solver(task, ws):
        tools = build_tools(ws)
        return Agent(ScriptedSession(script), tools, ws).run(task.prompt())

    row = run_task(task, solver)
    assert row["bug_reproduced"] and row["solved"] and row["tool_calls"] == 3
    assert PROTECTED[0] == "tests/*"


def test_time_limit(repo):
    import time as _time

    class Slow(ScriptedSession):
        def send_tool_results(self, results):
            _time.sleep(0.05)
            return super().send_tool_results(results)

    looping = [Turn("", [ToolCall(str(i), "list_files", {})], "tool_use") for i in range(50)]
    ws = Workspace(repo)
    result = Agent(Slow(looping), build_tools(ws), ws, max_steps=100, max_seconds=0.2).run("x")
    assert result.status == "time_limit" and result.tool_calls < 50


def test_bench_survives_a_crashing_solver(tmp_path):
    from minicoder.bench import run_bench

    def crash(task, ws):
        raise RuntimeError("boom")

    rows, out = run_bench(load_tasks(TASKS, ["06"]), crash, "crash", tmp_path)
    assert rows[0]["solved"] is False and "crash" in rows[0]["agent_status"]
    assert (out / "results.jsonl").read_text().count("\n") == 1


def test_isolated_runner_solves_and_survives_child_crash(tmp_path):
    from minicoder.bench import isolated_runner, run_bench

    tasks = load_tasks(TASKS, ["06", "09"])
    ok = isolated_runner(["--solver", "oracle"], 120)
    rows, _ = run_bench(tasks, None, "oracle", tmp_path, workers=2, runner=ok)
    assert all(r["solved"] for r in rows)

    # a child that dies (here: bad arguments, exit 2) is recorded, not fatal
    bad = isolated_runner(["--solver", "nope"], 120)
    rows, _ = run_bench(tasks[:1], None, "bad", tmp_path, runner=bad)
    assert rows[0]["agent_status"].startswith("crash: exit") and not rows[0]["solved"]
