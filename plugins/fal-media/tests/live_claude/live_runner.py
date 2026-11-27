"""Runs one scenario: a plugin copy on the stub, a data home, a session, and the facts it left."""

from __future__ import annotations

import json
import logging
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from falkit.config import HOOK_LOG_NAME
from live_claude import scripted_model
from live_claude.claude_process import (
    ISOLATION_FLAGS,
    Driven,
    claude_argv,
    completeness_problems,
    drive,
    isolation_problems,
    key_problems,
    session_env,
)
from live_claude.plugin_copy import (
    break_guard,
    build_plugin_copy,
    mcp_config_problems,
    pre_tool_payload,
    run_guard,
    set_budget,
)
from live_claude.run_record import (
    API_LOG_NAME,
    BUDGET_TOTAL_USD,
    CONFIRM_ABOVE_USD,
    EVENTS_NAME,
    HOME_NAME,
    STUB_LOG_NAME,
    SUMMARY_NAME,
    RunRecord,
    RunSpec,
    jsonl_text,
)
from live_claude.session_events import Init
from live_claude.spend_book import MAX_RUN_USD, SpendBook, SpendLimitReached

LOG = logging.getLogger(__name__)

# The guard leaves a free call to Claude Code: it prints nothing and logs that it decided nothing.
NO_DECISION = "search_models: no decision by free"
CRASH_EXIT = 1
COMMAND_TIMEOUT_SECONDS = 60.0
API_READY_SECONDS = 15.0
API_STOP_SECONDS = 15.0
# The folders of the plugin whose uncommitted edits would make a run differ from its HEAD.
CODE_FOLDERS = ("src", "hooks", "data")


class PreflightFailed(RuntimeError):
    """The plugin copy does not work offline, so no session was started and nothing was spent."""


class SessionRejected(RuntimeError):
    """The init event was not acceptable, so the session was stopped before it did any work."""


class IsolationBreach(SessionRejected):
    """The session reported a tool, server or plugin that is not the stub's."""


@dataclass(frozen=True)
class RunnerConfig:
    plugin: Path
    runs_root: Path
    claude: Path
    ref: str | None = None
    isolation: tuple[str, ...] = ISOLATION_FLAGS


@dataclass
class StandIn:
    """The local fake Messages API of a scripted run, and the file its stderr goes to."""

    process: subprocess.Popen[str]
    url: str
    stderr: TextIO

    def stop(self) -> None:
        self.process.send_signal(signal.SIGTERM)
        try:
            self.process.wait(timeout=API_STOP_SECONDS)
        except subprocess.TimeoutExpired:
            LOG.warning("the stand-in API ignored SIGTERM, killing it")
            self.process.kill()
            self.process.wait()
        self.stderr.close()


class LiveRunner:
    """Builds a run folder per scenario, starts the session, and collects what it left behind."""

    def __init__(self, config: RunnerConfig, spend: SpendBook) -> None:
        self._config = config
        self._spend = spend

    def run(self, spec: RunSpec) -> RunRecord:
        """Runs one scenario. Nothing starts if a limit of the spend book is reached."""
        self._spend.check()
        run_dir = self._new_run_dir(spec)
        copy = build_plugin_copy(
            self._config.plugin,
            run_dir / "plugin",
            run_dir / STUB_LOG_NAME,
            spec.failures,
            self._config.ref,
        )
        problems = mcp_config_problems(copy)
        if problems:
            raise PreflightFailed(f"the plugin copy is not keyless and stub-only: {problems}")
        home = spec.home if spec.home is not None else run_dir / HOME_NAME
        work = run_dir / "work"
        work.mkdir()
        if spec.budget and spec.home is None:
            set_budget(copy, home, BUDGET_TOTAL_USD, CONFIRM_ABOVE_USD)
        self._check_guards(copy, run_dir / "guard_home", work, spec.crash_guard)
        stand_in = self._start_api(spec, run_dir) if spec.backend == "scripted" else None
        LOG.info("run %s: starting a %s session in %s", spec.name, spec.backend, run_dir)
        try:
            driven = self._launch(spec, copy, home, work, run_dir, stand_in)
        finally:
            if stand_in is not None:
                stand_in.stop()
        head, dirty = self._code_state()
        # Money first: a damaged ledger must not hide that the session ran and what it cost.
        self._save_session(spec, run_dir, driven, head)
        record = RunRecord.read(spec, run_dir, home, driven, head, dirty)
        self._write_summary(record)
        self._judge(record)
        return record

    def _new_run_dir(self, spec: RunSpec) -> Path:
        self._config.runs_root.mkdir(parents=True, exist_ok=True)
        taken = [int(p.name.split("-")[0]) for p in self._config.runs_root.glob("[0-9]*-*")]
        run_dir = self._config.runs_root / f"{max(taken, default=0) + 1:02d}-{spec.name}"
        run_dir.mkdir()
        return run_dir

    def _check_guards(self, copy: Path, home: Path, work: Path, crash: bool) -> None:
        """Feeds the guard of the copy a free call by hand, so a broken copy costs no session."""
        self._check_guard(copy, home, work, healthy=True)
        if crash:
            break_guard(copy)
            self._check_guard(copy, home, work, healthy=False)

    def _check_guard(self, copy: Path, home: Path, work: Path, healthy: bool) -> None:
        payload = pre_tool_payload("search_models", {"query": "preflight"}, "toolu_pre", work)
        done = run_guard(copy, "pre", payload, home)
        log = home / HOOK_LOG_NAME
        logged = log.is_file() and NO_DECISION in log.read_text(encoding="utf-8")
        works = done.returncode == 0 and done.stdout == "" and logged
        if works != healthy or (not healthy and done.returncode != CRASH_EXIT):
            state = "works" if healthy else "crashes with exit 1"
            raise PreflightFailed(
                f"the copy's guard should be one that {state}; it exited {done.returncode}: "
                f"{done.stdout[:200]!r} {done.stderr[:200]!r}"
            )

    def _start_api(self, spec: RunSpec, run_dir: Path) -> StandIn:
        script = run_dir / "script.json"
        steps = [
            {"tool": s.tool, "input": dict(s.arguments)} if s.tool else {"text": s.text}
            for s in spec.script
        ]
        script.write_text(json.dumps(steps), encoding="utf-8")
        port_file = run_dir / "api.port"
        command = [sys.executable, "-I", scripted_model.__file__, "--script", str(script)]
        command += ["--log", str(run_dir / API_LOG_NAME), "--port-file", str(port_file)]
        stderr = (run_dir / "api.stderr").open("w", encoding="utf-8")
        process = subprocess.Popen(command, stderr=stderr, text=True)
        deadline = time.monotonic() + API_READY_SECONDS
        while not port_file.exists():
            if time.monotonic() > deadline or process.poll() is not None:
                process.kill()
                process.wait()
                stderr.close()
                raise PreflightFailed("the scripted API did not start; see api.stderr")
            time.sleep(0.05)
        return StandIn(process, f"http://127.0.0.1:{port_file.read_text().strip()}", stderr)

    def _launch(
        self,
        spec: RunSpec,
        copy: Path,
        home: Path,
        work: Path,
        run_dir: Path,
        stand_in: StandIn | None,
    ) -> Driven:
        argv = claude_argv(
            self._config.claude,
            spec.prompt,
            copy,
            run_dir / "claude.debug",
            self._config.isolation,
            spec.max_turns,
        )
        environment = session_env(home, None if stand_in is None else stand_in.url)

        def acceptable(init: Init) -> list[str]:
            return (
                isolation_problems(init)
                + key_problems(init, stand_in is not None)
                + completeness_problems(init)
            )

        return drive(argv, environment, work, run_dir / "claude.stderr", acceptable)

    def _code_state(self) -> tuple[str, tuple[str, ...]]:
        """The commit of the plugin and the uncommitted files among its code, for the run record."""
        plugin = self._config.plugin
        try:
            head = _git(plugin, "rev-parse", "--short", "HEAD").strip()
            status = _git(plugin, "status", "--porcelain", "--", *CODE_FOLDERS)
        except (subprocess.CalledProcessError, FileNotFoundError):
            LOG.warning("%s is not in a git checkout, so the run records no commit", plugin)
            return "unknown", ()
        return head, tuple(line for line in status.splitlines() if line)

    def _save_session(self, spec: RunSpec, run_dir: Path, driven: Driven, head: str) -> None:
        """Keeps the stored events and enters the run in the spend book."""
        (run_dir / EVENTS_NAME).write_text(jsonl_text(driven.events), encoding="utf-8")
        init = driven.session.init
        outcome = driven.session.outcome
        cost = outcome.cost_usd if outcome else 0.0
        self._spend.record(
            {
                "name": spec.name,
                "backend": spec.backend,
                "cost_usd": cost,
                "head": head,
                "claude_code_version": init.version if init else None,
                "when": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        )
        LOG.info("run %s: cost $%.5f, exit %s", spec.name, cost, driven.exit_code)

    def _judge(self, record: RunRecord) -> None:
        """Raises if the session was stopped at its init event or cost more than a run may."""
        if record.driven.breach:
            init = record.session.init
            foreign = isolation_problems(init) if init is not None else []
            reason = "; ".join(record.driven.breach)
            raise IsolationBreach(reason) if foreign else SessionRejected(reason)
        if record.cost_usd > MAX_RUN_USD:
            raise SpendLimitReached(
                f"{record.spec.name} cost ${record.cost_usd}, over ${MAX_RUN_USD}"
            )

    def _write_summary(self, record: RunRecord) -> None:
        summary = json.dumps(record.summary(self._config.ref), indent=2)
        (record.run_dir / SUMMARY_NAME).write_text(summary + "\n", encoding="utf-8")


def _git(plugin: Path, *arguments: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(plugin), *arguments],
        capture_output=True,
        text=True,
        timeout=COMMAND_TIMEOUT_SECONDS,
        check=True,
    )
    return done.stdout
