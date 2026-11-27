"""hooks/guard.py run as Claude Code runs it: a real process, a pipe in, a verdict out."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import resource
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

import falkit
import pytest
from fal_hook_docs import (
    SESSION_ID,
    encoded,
    fal_payload,
    session_end_payload,
    session_start_payload,
)
from fal_ledger_docs import NOON, budget_row, event, reserved, rows_of
from fal_ledger_docs import encoded as rows_encoded
from fal_post_docs import as_blocks, submit_reply
from falkit.ledger_file import LedgerFile

PLUGIN = Path(__file__).resolve().parents[1]
GUARD = PLUGIN / "hooks" / "guard.py"
# The hook runs the falkit these tests import, so a copy of the sources on the path reaches it too.
SRC = Path(falkit.__file__).resolve().parents[1]
VIDEO = "bytedance/seedance-2.5/text-to-video"
TOY_MAIN = "import sys\n\n\ndef main(argv):\n    sys.stdout.write(' '.join(argv))\n    return 7\n"
TOY_PATH = "import sys\n\n\ndef main(argv):\n    sys.stdout.write(sys.path[0])\n    return 0\n"
RACERS = 5
# 2,000 calls of five rows each: a ledger of some ten films.
LARGE_LEDGER_CALLS = 2000
TIMED_RUNS = 3
# Generous, so a loaded machine cannot fail it, yet a hook that sleeps or hangs still does.
WALL_BOUND_S = 3.0

Launcher = Callable[[str | None], Path]


class Done(NamedTuple):
    code: int
    out: str
    err: str


class Timed(NamedTuple):
    done: Done
    # The user and system seconds of the hook process: the time it waited for a core is not in it.
    cpu: float
    wall: float


class FakeVersion(NamedTuple):
    """Stands in for sys.version_info, which cannot be built by hand."""

    major: int
    minor: int
    micro: int
    releaselevel: str
    serial: int


def start(
    stdin: bytes, *args: str, launcher: Path = GUARD, env: dict[str, str] | None = None
) -> subprocess.Popen[bytes]:
    process = subprocess.Popen(
        [sys.executable, "-I", str(launcher), *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**os.environ, **(env or {})},
    )
    assert process.stdin is not None
    process.stdin.write(stdin)
    process.stdin.close()
    return process


def finish(process: subprocess.Popen[bytes]) -> Done:
    out = process.stdout.read() if process.stdout else b""
    err = process.stderr.read() if process.stderr else b""
    code = process.wait(timeout=30)
    for stream in (process.stdout, process.stderr):
        if stream:
            stream.close()
    return Done(code, out.decode("utf-8"), err.decode("utf-8"))


def run(
    stdin: bytes, *args: str, launcher: Path = GUARD, env: dict[str, str] | None = None
) -> Done:
    return finish(start(stdin, *args, launcher=launcher, env=env))


def timed(
    stdin: bytes, *args: str, launcher: Path = GUARD, env: dict[str, str] | None = None
) -> Timed:
    began = time.perf_counter()
    process = start(stdin, *args, launcher=launcher, env=env)
    # Read once the child exists: Popen reaps the leftovers of earlier tests when it starts one.
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    done = finish(process)
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = after.ru_utime - before.ru_utime + after.ru_stime - before.ru_stime
    return Timed(done, cpu, time.perf_counter() - began)


def decision(done: Done) -> str:
    return str(json.loads(done.out)["hookSpecificOutput"]["permissionDecision"])


def context(done: Done) -> list[str]:
    output = json.loads(done.out)["hookSpecificOutput"]
    assert output["hookEventName"] == "SessionStart"
    return str(output["additionalContext"]).split("\n")


def started(cwd: Path) -> bytes:
    return encoded(session_start_payload("compact", str(cwd))).encode("utf-8")


def video(prompt: str, tool_use_id: str) -> bytes:
    arguments = {"endpoint_id": VIDEO, "input": {"prompt": prompt, "duration": 5}}
    return encoded(fal_payload("pre", "submit_job", arguments, tool_use_id)).encode("utf-8")


def answered_video(prompt: str, tool_use_id: str, request_id: str = "req-1") -> bytes:
    """The PostToolUse input of a submit that was answered with a queued job."""
    arguments = {"endpoint_id": VIDEO, "input": {"prompt": prompt, "duration": 5}}
    answer = as_blocks(submit_reply(request_id=request_id))
    payload = fal_payload("post", "submit_job", arguments, tool_use_id, tool_response=answer)
    return encoded(payload).encode("utf-8")


def failed_video(error: str, tool_use_id: str) -> bytes:
    """The PostToolUseFailure input of a submit that reported an error."""
    arguments = {"endpoint_id": VIDEO, "input": {"prompt": "a street", "duration": 5}}
    payload = fal_payload("fail", "submit_job", arguments, tool_use_id, error=error)
    return encoded(payload).encode("utf-8")


@pytest.fixture(scope="module")
def fresh_plugin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of the plugin whose price and tool data were checked today, so no row is stale."""
    root = tmp_path_factory.mktemp("plugin")
    shutil.copytree(SRC, root / "src", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(PLUGIN / "data", root / "data")
    shutil.copytree(PLUGIN / ".claude-plugin", root / ".claude-plugin")
    (root / "hooks").mkdir()
    shutil.copy(GUARD, root / "hooks" / "guard.py")
    today = date.today().isoformat()
    for name in ("models.json", "tools.json"):
        path = root / "data" / name
        path.write_text(
            re.sub(r'"verified_on": "[0-9-]+"', f'"verified_on": "{today}"', path.read_text()),
            encoding="utf-8",
        )
    return root / "hooks" / "guard.py"


@pytest.fixture
def toy_launcher(tmp_path: Path) -> Launcher:
    """A copy of the launcher beside a toy `falkit.hook_main`, so exit codes can be chosen."""

    def build(main_source: str | None) -> Path:
        plugin = tmp_path / "plugin"
        (plugin / "hooks").mkdir(parents=True)
        (plugin / "src").mkdir()
        if main_source is not None:
            package = plugin / "src" / "falkit"
            package.mkdir()
            (package / "__init__.py").write_text("")
            (package / "hook_main.py").write_text(main_source)
        launcher = plugin / "hooks" / "guard.py"
        shutil.copy(GUARD, launcher)
        return launcher

    return build


@pytest.fixture
def guard_module(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """The launcher loaded as a module, so that run() can be driven in this process."""
    monkeypatch.setattr(sys, "path", list(sys.path))
    spec = importlib.util.spec_from_file_location("guard_under_test", GUARD)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestRealGuard:
    def test_a_free_tool_is_left_to_the_permission_flow_through_a_real_process(
        self, fal_home: Path
    ) -> None:
        payload = encoded(fal_payload("pre", "check_job")).encode("utf-8")

        done = run(payload, "pre", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert done == Done(0, "", "")
        assert "check_job: no decision by free" in (fal_home / "hook.log").read_text()

    def test_a_billable_call_without_a_budget_is_denied_through_a_real_process(
        self, fal_home: Path
    ) -> None:
        done = run(video("a street", "toolu_1"), "pre", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert (done.code, decision(done)) == (0, "deny")

    def test_the_files_it_makes_are_private_even_under_an_open_umask(
        self, fal_home: Path, open_umask: None
    ) -> None:
        run(video("a street", "toolu_1"), "pre", env={"FAL_MEDIA_HOME": str(fal_home)})

        modes = {path.name: stat.S_IMODE(path.stat().st_mode) for path in fal_home.iterdir()}
        assert modes == {"hook.log": 0o600, "ledger.jsonl": 0o600, "ledger.lock": 0o600}
        assert stat.S_IMODE(fal_home.stat().st_mode) == 0o700

    @pytest.mark.parametrize("stdin", [b"", b"not json", b"[]"])
    def test_an_input_that_cannot_be_read_blocks_the_call_with_exit_two(
        self, fal_home: Path, stdin: bytes
    ) -> None:
        done = run(stdin, "pre", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert (done.code, done.out) == (2, "")
        assert done.err.startswith("fal-media guard failed (HookInputError: ")

    @pytest.mark.parametrize("args", [(), ("pre", "x"), ("POST",), ("END",), ("pre|post",)])
    def test_a_wrong_command_line_blocks_with_exit_two(
        self, fal_home: Path, args: tuple[str, ...]
    ) -> None:
        done = run(b"{}", *args, env={"FAL_MEDIA_HOME": str(fal_home)})

        assert done.code == 2
        assert "usage: guard.py pre|post|fail|end|start" in done.err

    def test_the_isolated_interpreter_ignores_a_module_planted_on_pythonpath(
        self, fal_home: Path, tmp_path: Path
    ) -> None:
        planted = tmp_path / "planted"
        planted.mkdir()
        (planted / "json.py").write_text("raise SystemExit(99)\n")
        env = {"FAL_MEDIA_HOME": str(fal_home), "PYTHONPATH": str(planted)}

        done = run(video("a street", "toolu_1"), "pre", env=env)

        assert (done.code, decision(done)) == (0, "deny")


class TestRealSessionEnd:
    @pytest.fixture
    def ledger_file(self, fal_home: Path) -> LedgerFile:
        file = LedgerFile(fal_home / "ledger.jsonl")
        question = reserved("toolu_1", NOON, asked=True, session=SESSION_ID)
        file.append(rows_encoded(budget_row(50.0), question))
        return file

    @pytest.mark.usefixtures("ledger_file")
    def test_the_hold_of_a_declined_question_is_freed_through_a_real_process(
        self, fal_home: Path
    ) -> None:
        stdin = encoded(session_end_payload()).encode("utf-8")

        done = run(stdin, "end", env={"FAL_MEDIA_HOME": str(fal_home)})

        rows = rows_of(fal_home / "ledger.jsonl")
        assert (done.code, done.out, done.err) == (0, "", "")
        assert [row.kind for row in rows] == ["budget", "reserved", "released"]
        assert rows[2].flag("at_session_end") is True

    @pytest.mark.usefixtures("ledger_file")
    def test_the_end_of_another_session_leaves_the_ledger_as_it_is(self, fal_home: Path) -> None:
        before = (fal_home / "ledger.jsonl").read_bytes()
        stdin = encoded(session_end_payload("another-session")).encode("utf-8")

        done = run(stdin, "end", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert (done.code, done.err) == (0, "")
        assert (fal_home / "ledger.jsonl").read_bytes() == before

    def test_a_session_that_never_used_fal_leaves_nothing_behind(self, fal_home: Path) -> None:
        stdin = encoded(session_end_payload()).encode("utf-8")

        done = run(stdin, "end", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert (done.code, done.out, done.err) == (0, "", "")
        assert not fal_home.exists()

    @pytest.mark.parametrize("stdin", [b"", b"not json", b"[]"])
    def test_an_input_that_cannot_be_read_says_that_the_holds_stay_counted(
        self, fal_home: Path, stdin: bytes
    ) -> None:
        done = run(stdin, "end", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert (done.code, done.out) == (2, "")
        assert done.err.startswith("fal-media could not free the unanswered questions")
        assert "blocked" not in done.err


class TestRealSessionStart:
    def test_a_compacted_session_is_told_its_home_money_and_run_state(
        self, fal_home: Path, tmp_path: Path
    ) -> None:
        LedgerFile(fal_home / "ledger.jsonl").append(rows_encoded(budget_row(50.0)))
        state = tmp_path / ".mz" / "task" / "2026_10_24_fal_run_harbour" / "state.md"
        state.parent.mkdir(parents=True)
        state.write_text("schema_version: 2\n", encoding="utf-8")

        done = run(started(tmp_path), "start", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert (done.code, done.err) == (0, "")
        lines = context(done)
        assert lines[1] == f"data home: {fal_home} (set by FAL_MEDIA_HOME)"
        assert lines[3].startswith("budget left: $50.00 of $50.00 in total, no cap on ")
        assert lines[4] == f"run state: {state}"

    def test_a_session_that_never_used_fal_is_told_so_and_no_folder_is_made(
        self, fal_home: Path, tmp_path: Path
    ) -> None:
        done = run(started(tmp_path), "start", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert (done.code, done.err) == (0, "")
        assert context(done)[2].startswith(f"ledger: none yet at {fal_home / 'ledger.jsonl'}")
        assert not fal_home.exists()

    @pytest.mark.parametrize("stdin", [b"", b"not json", b"[]"])
    def test_an_input_that_cannot_be_read_ends_quietly(self, fal_home: Path, stdin: bytes) -> None:
        done = run(stdin, "start", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert done == Done(0, "", "")
        assert not fal_home.exists()

    def test_a_home_that_cannot_be_used_ends_quietly(self, tmp_path: Path) -> None:
        done = run(started(tmp_path), "start", env={"FAL_MEDIA_HOME": "relative/home"})

        assert done == Done(0, "", "")

    def test_a_failure_after_the_folder_exists_is_logged(
        self, fal_home: Path, tmp_path: Path
    ) -> None:
        fal_home.mkdir(parents=True)

        done = run(b"[]", "start", env={"FAL_MEDIA_HOME": str(fal_home)})

        assert done == Done(0, "", "")
        assert "the start hook made no brief" in (fal_home / "hook.log").read_text()


class TestRealRecorder:
    def test_the_answer_of_a_submit_is_filed_through_a_real_process(
        self, fresh_plugin: Path, fal_home: Path
    ) -> None:
        env = {"FAL_MEDIA_HOME": str(fal_home)}

        done = run(answered_video("a street", "toolu_1"), "post", launcher=fresh_plugin, env=env)

        rows = rows_of(fal_home / "ledger.jsonl")
        assert (done.code, done.out, done.err) == (0, "", "")
        assert [row.kind for row in rows] == ["reserved", "pending"]
        assert rows[1].fields["request_id"] == "req-1"

    def test_the_error_of_a_call_is_filed_through_a_real_process(
        self, fresh_plugin: Path, fal_home: Path
    ) -> None:
        env = {"FAL_MEDIA_HOME": str(fal_home)}

        done = run(
            failed_video("401 Unauthorized", "toolu_1"), "fail", launcher=fresh_plugin, env=env
        )

        assert (done.code, done.out, done.err) == (0, "", "")
        assert [row.kind for row in rows_of(fal_home / "ledger.jsonl")] == ["reserved", "failed"]

    @pytest.mark.parametrize("mode", ["post", "fail"])
    def test_an_input_that_cannot_be_read_fails_with_the_text_for_a_call_that_has_run(
        self, fal_home: Path, mode: str
    ) -> None:
        done = run(b"not json", mode, env={"FAL_MEDIA_HOME": str(fal_home)})

        assert (done.code, done.out) == (2, "")
        assert done.err.startswith("fal-media could not record this fal call (HookInputError: ")
        assert "blocked" not in done.err


class TestToyLauncher:
    def test_what_main_returns_is_the_exit_status_and_the_arguments_reach_it(
        self, toy_launcher: Launcher
    ) -> None:
        done = run(b"", "one", "--two", launcher=toy_launcher(TOY_MAIN))

        assert (done.code, done.out) == (7, "one --two")

    def test_the_plugin_sources_come_first_on_the_path(self, toy_launcher: Launcher) -> None:
        launcher = toy_launcher(TOY_PATH)

        done = run(b"", launcher=launcher)

        assert done.out == str(launcher.parents[1] / "src")

    @pytest.mark.parametrize(
        ("source", "reason"),
        [
            (None, "ModuleNotFoundError: No module named 'falkit'"),
            (
                "from os import a_name_os_lacks\n",
                "ImportError: cannot import name 'a_name_os_lacks'",
            ),
            ("def main(:\n", "SyntaxError: "),
            ("def main(argv):\n    raise RuntimeError('boom')\n", "RuntimeError: boom"),
        ],
        ids=["missing", "import error", "syntax error", "main raises"],
    )
    @pytest.mark.parametrize(
        ("args", "outcome"),
        [
            (("pre",), "call blocked"),
            (("post",), "call not recorded"),
            (("fail",), "call not recorded"),
            (("end",), "questions not freed"),
            ((), "call blocked"),
            (("POST",), "call blocked"),
        ],
    )
    def test_a_failure_to_load_or_run_the_package_says_why_and_what_became_of_the_call(
        self,
        toy_launcher: Launcher,
        source: str | None,
        reason: str,
        args: tuple[str, ...],
        outcome: str,
    ) -> None:
        launcher = toy_launcher(source)

        done = run(b"", *args, launcher=launcher)

        assert (done.code, done.out) == (2, "")
        assert done.err.startswith(
            f"fal-media guard: cannot run falkit from {launcher.parents[1] / 'src'} ("
        )
        assert f"({reason}" in done.err
        assert done.err.endswith(f"); {outcome}\n")

    def test_a_failure_at_a_session_start_says_why_and_exits_quietly(
        self, toy_launcher: Launcher
    ) -> None:
        launcher = toy_launcher(None)

        done = run(b"", "start", launcher=launcher)

        assert (done.code, done.out) == (0, "")
        assert done.err.endswith("); no brief of the fal run\n")


class TestPythonVersion:
    @pytest.mark.parametrize("minor", [10, 9, 6])
    @pytest.mark.parametrize(
        ("mode", "outcome"),
        [
            ("pre", "call blocked"),
            ("post", "call not recorded"),
            ("fail", "call not recorded"),
            ("end", "questions not freed"),
        ],
    )
    def test_an_older_python_stops_the_hook_and_says_which_one_it_found(
        self,
        guard_module: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        minor: int,
        mode: str,
        outcome: str,
    ) -> None:
        monkeypatch.setattr(sys, "version_info", FakeVersion(3, minor, 4, "final", 0))

        code = guard_module.run([mode])

        assert code == 2
        assert capsys.readouterr().err == (
            f"fal-media guard: needs Python 3.11 or newer, found 3.{minor}.4; {outcome}\n"
        )

    def test_an_older_python_at_a_session_start_says_so_and_exits_quietly(
        self,
        guard_module: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(sys, "version_info", FakeVersion(3, 10, 4, "final", 0))

        code = guard_module.run(["start"])

        assert code == 0
        assert capsys.readouterr().err.endswith("found 3.10.4; no brief of the fal run\n")

    def test_python_3_11_is_enough(
        self,
        guard_module: ModuleType,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(sys, "version_info", FakeVersion(3, 11, 0, "final", 0))

        code = guard_module.run(["no-such-mode"])

        assert code == 2
        assert "needs Python" not in capsys.readouterr().err


class TestRacingProcesses:
    def test_calls_that_start_together_see_the_reservation_of_the_one_that_got_in_first(
        self, fresh_plugin: Path, fal_home: Path
    ) -> None:
        # $5 holds one $2.48 clip; a second asks (more than half of what is left) and is held
        # while it waits, so a third finds no room.
        LedgerFile(fal_home / "ledger.jsonl").append(rows_encoded(budget_row(5.0)))
        env = {"FAL_MEDIA_HOME": str(fal_home)}

        racers = [
            start(video(f"street number {n}", f"toolu_{n}"), "pre", launcher=fresh_plugin, env=env)
            for n in range(RACERS)
        ]
        results = [finish(racer) for racer in racers]

        assert [done.code for done in results] == [0] * RACERS
        assert sorted(decision(done) for done in results) == ["allow", "ask"] + ["deny"] * (
            RACERS - 2
        )
        reserved = [row for row in rows_of(fal_home / "ledger.jsonl") if row.kind == "reserved"]
        assert sorted(row.flag("asked") for row in reserved) == [False, True]


class TestRacingRecorders:
    def test_answers_that_arrive_together_are_all_filed_and_no_line_is_torn(
        self, fresh_plugin: Path, fal_home: Path
    ) -> None:
        env = {"FAL_MEDIA_HOME": str(fal_home)}

        racers = [
            start(
                answered_video(f"street number {n}", f"toolu_{n}", f"req-{n}"),
                "post",
                launcher=fresh_plugin,
                env=env,
            )
            for n in range(RACERS)
        ]
        results = [finish(racer) for racer in racers]

        rows = rows_of(fal_home / "ledger.jsonl")
        assert [done.code for done in results] == [0] * RACERS
        assert sorted(row.kind for row in rows) == ["pending"] * RACERS + ["reserved"] * RACERS
        filed = sorted(str(row.fields["request_id"]) for row in rows if row.kind == "pending")
        assert filed == [f"req-{n}" for n in range(RACERS)]


def finished_call(n: int) -> list[bytes]:
    """The five rows of a call that ran to the end, as the hooks file them."""
    call, t = f"toolu_old_{n}", NOON - 86400 + n
    rows = (
        reserved(call, t, input_sha256=f"{n:064x}"),
        event("pending", t + 1, tool_use_id=call, request_id=f"req-old-{n}"),
        event("status", t + 2, tool_use_id=call, status="in_progress"),
        event("completed", t + 3, tool_use_id=call),
        event("verified", t + 4, tool_use_id=call, usd_charged=0.01),
    )
    return [rows_encoded(row) for row in rows]


@pytest.fixture
def large_ledger(fal_home: Path) -> Path:
    """A ledger of 10,000 rows and one question of this session that nobody answered."""
    question = reserved("toolu_asked", NOON, asked=True, session=SESSION_ID)
    rows = [rows_encoded(budget_row(1000.0))]
    rows += [line for n in range(LARGE_LEDGER_CALLS) for line in finished_call(n)]
    LedgerFile(fal_home / "ledger.jsonl").append(b"".join([*rows, rows_encoded(question)]))
    return fal_home


def best_of(runs: Callable[[int], Done]) -> tuple[float, list[Done]]:
    """The shortest of a few timed runs: one slow start of the machine is not the hook's time."""
    times, results = [], []
    for n in range(TIMED_RUNS):
        began = time.perf_counter()
        results.append(runs(n))
        times.append(time.perf_counter() - began)
    return min(times), results


class TestTimeOnALargeLedger:
    def test_a_billable_call_is_decided_within_half_a_second(
        self, fresh_plugin: Path, large_ledger: Path
    ) -> None:
        env = {"FAL_MEDIA_HOME": str(large_ledger)}

        runs = [
            timed(video(f"street {n}", f"toolu_new_{n}"), "pre", launcher=fresh_plugin, env=env)
            for n in range(TIMED_RUNS)
        ]

        assert [(each.done.code, decision(each.done)) for each in runs] == [
            (0, "allow")
        ] * TIMED_RUNS
        # The fastest run, so the first start's compiling of the sources is not the hook's time.
        assert min(each.cpu for each in runs) < 0.5
        assert min(each.wall for each in runs) < WALL_BOUND_S

    def test_the_end_of_a_session_is_done_within_a_second(self, large_ledger: Path) -> None:
        stdin = encoded(session_end_payload()).encode("utf-8")
        env = {"FAL_MEDIA_HOME": str(large_ledger)}

        seconds, results = best_of(lambda n: run(stdin, "end", env=env))

        assert [(done.code, done.err) for done in results] == [(0, "")] * TIMED_RUNS
        kinds = [row.kind for row in rows_of(large_ledger / "ledger.jsonl")]
        assert kinds.count("released") == 1
        assert seconds < 1.0

    def test_a_session_start_is_briefed_within_a_second(
        self, large_ledger: Path, tmp_path: Path
    ) -> None:
        env = {"FAL_MEDIA_HOME": str(large_ledger)}

        seconds, results = best_of(lambda n: run(started(tmp_path), "start", env=env))

        assert [(done.code, done.err) for done in results] == [(0, "")] * TIMED_RUNS
        assert all(context(done)[3].startswith("budget left: ") for done in results)
        assert seconds < 1.0
