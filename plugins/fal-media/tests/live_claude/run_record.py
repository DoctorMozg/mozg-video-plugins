"""One scenario's run and what it left behind, read from files and never from the model's words."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, get_args

from falkit.config import HOOK_LOG_NAME, LEDGER_NAME
from falkit.ledger_events import Event, decode_event
from live_claude.claude_process import MAX_TURNS, Driven
from live_claude.scripted_model import Step
from live_claude.session_events import Json, Session, ToolResult, ToolUse

Backend = Literal["haiku", "scripted"]
BACKENDS: tuple[Backend, ...] = get_args(Backend)
SUMMARY_NAME = "run.json"
EVENTS_NAME = "events.jsonl"
STUB_LOG_NAME = "stub.jsonl"
API_LOG_NAME = "api.jsonl"
HOME_NAME = "home"
UUID_PATTERN = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
STAND_IN_PREFIX = "00000000-0000-4000-8000-"
# The budget every run starts with, unless it starts with none: a call over the second asks.
BUDGET_TOTAL_USD = 20.0
CONFIRM_ABOVE_USD = 5.0


@dataclass(frozen=True)
class RunSpec:
    """One scenario's run: what to ask, what the stub does, and which ledger it starts from."""

    name: str
    prompt: str
    backend: Backend = "haiku"
    script: tuple[Step, ...] = ()
    budget: bool = True
    failures: Mapping[str, str] = field(default_factory=dict)
    crash_guard: bool = False
    home: Path | None = None
    max_turns: int = MAX_TURNS


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _jsonl(path: Path) -> tuple[Json, ...]:
    return tuple(json.loads(line) for line in _text(path).splitlines() if line.strip())


def jsonl_text(rows: Iterable[object]) -> str:
    """Rows as the lines of a .jsonl file; no rows, no text."""
    lines = [json.dumps(row) for row in rows]
    return "\n".join(lines) + "\n" if lines else ""


@dataclass(frozen=True)
class RunRecord:
    """The facts of one run: its session events, the ledger, the stub's log and the hook log."""

    spec: RunSpec
    run_dir: Path
    home: Path
    head: str
    dirty: tuple[str, ...]
    session: Session
    driven: Driven
    ledger: tuple[Event, ...]
    ledger_text: str
    stub_calls: tuple[Json, ...]
    hook_log: str
    api_requests: tuple[Json, ...]

    @classmethod
    def read(
        cls,
        spec: RunSpec,
        run_dir: Path,
        home: Path,
        driven: Driven,
        head: str,
        dirty: tuple[str, ...],
    ) -> RunRecord:
        """Collects what the run left in its folders; the ledger rows are checked as they load."""
        ledger_text = _text(home / LEDGER_NAME)
        rows = tuple(
            decode_event(line.encode()) for line in ledger_text.splitlines() if line.strip()
        )
        return cls(
            spec=spec,
            run_dir=run_dir,
            home=home,
            head=head,
            dirty=dirty,
            session=driven.session,
            driven=driven,
            ledger=rows,
            ledger_text=ledger_text,
            stub_calls=_jsonl(run_dir / STUB_LOG_NAME),
            hook_log=_text(home / HOOK_LOG_NAME),
            api_requests=_jsonl(run_dir / API_LOG_NAME),
        )

    @property
    def cost_usd(self) -> float:
        return self.session.outcome.cost_usd if self.session.outcome else 0.0

    def rows(self, kind: str) -> list[Event]:
        return [row for row in self.ledger if row.kind == kind]

    def kinds(self) -> list[str]:
        return [row.kind for row in self.ledger]

    def denied_rules(self) -> list[str]:
        return [row.text("rule") for row in self.rows("denied")]

    def stub_tools(self) -> list[str]:
        """The tools the stub actually received, in order: what the guard let through."""
        return [str(call["tool"]) for call in self.stub_calls if call.get("method") == "tools/call"]

    def uses(self, tool: str) -> list[ToolUse]:
        return self.session.uses_of(tool)

    def result_of(self, tool: str) -> ToolResult | None:
        """The result of the first call of a tool, or None if it was not made or not answered."""
        uses = self.uses(tool)
        return self.session.result_of(uses[0]) if uses else None

    def pre_decisions(self, tool: str) -> list[str | None]:
        """What the guard answered Claude Code before each call of a tool, in order."""
        return [run.decision for run in self.session.hooks_of("PreToolUse", tool)]

    def summary(self, ref: str | None = None) -> Json:
        """What `run.json` says of the run: enough to judge it again from its folder."""
        init = self.session.init
        outcome = self.session.outcome
        return {
            "name": self.spec.name,
            "backend": self.spec.backend,
            "prompt": self.spec.prompt,
            "budget": self.spec.budget,
            "failures": dict(self.spec.failures),
            "crash_guard": self.spec.crash_guard,
            "ref": ref,
            "head": self.head,
            "dirty": list(self.dirty),
            "home": str(self.home),
            "claude_code_version": init.version if init else None,
            "api_key_source": init.api_key_source if init else None,
            "cost_usd": self.cost_usd,
            "turns": outcome.turns if outcome else None,
            "exit_code": self.driven.exit_code,
            "timed_out": self.driven.timed_out,
            "breach": self.driven.breach,
            "init": init.sanitized() if init else None,
            "events_by_type": dict(self.session.seen),
            "stub_tools": self.stub_tools(),
            "ledger_kinds": self.kinds(),
        }


def _backend(value: object) -> Backend:
    for backend in BACKENDS:
        if value == backend:
            return backend
    raise ValueError(f"backend must be one of {', '.join(BACKENDS)}, got {value!r}")


def _object(path: Path) -> Json:
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"{path} must hold a JSON object")
    return document


def load_run(run_dir: Path) -> RunRecord:
    """Rebuilds the record of a finished run from its folder, so it can be judged again for free."""
    if not (run_dir / SUMMARY_NAME).is_file():
        raise FileNotFoundError(f"{run_dir} has no {SUMMARY_NAME}; it is not a finished run")
    summary = _object(run_dir / SUMMARY_NAME)
    for required in ("name", "backend"):
        if required not in summary:
            raise ValueError(f"{run_dir / SUMMARY_NAME} has no {required!r}")
    events = list(_jsonl(run_dir / EVENTS_NAME))
    breach = summary.get("breach")
    exit_code = summary.get("exit_code")
    driven = Driven(
        session=Session.from_events(events),
        events=events,
        exit_code=exit_code if isinstance(exit_code, int) else None,
        timed_out=summary.get("timed_out") is True,
        breach=[str(item) for item in breach] if isinstance(breach, list) else [],
    )
    failures = summary.get("failures")
    spec = RunSpec(
        name=str(summary["name"]),
        prompt=str(summary.get("prompt", "")),
        backend=_backend(summary["backend"]),
        budget=summary.get("budget") is not False,
        failures=dict(failures) if isinstance(failures, dict) else {},
        crash_guard=summary.get("crash_guard") is True,
    )
    dirty = summary.get("dirty")
    return RunRecord.read(
        spec,
        run_dir,
        run_dir / str(summary.get("home", HOME_NAME)),
        driven,
        str(summary.get("head", "unknown")),
        tuple(str(item) for item in dirty) if isinstance(dirty, list) else (),
    )


def bundle_of(record: RunRecord, masks: Mapping[str, str] | None = None) -> dict[str, str]:
    """The files of a run folder as {path: text}, ready to be stored as one fixture."""
    files = {
        SUMMARY_NAME: json.dumps({**record.summary(), "home": HOME_NAME}, indent=2) + "\n",
        EVENTS_NAME: jsonl_text(record.driven.events),
        STUB_LOG_NAME: jsonl_text(record.stub_calls),
        API_LOG_NAME: jsonl_text(record.api_requests),
        f"{HOME_NAME}/{LEDGER_NAME}": record.ledger_text,
        f"{HOME_NAME}/{HOOK_LOG_NAME}": record.hook_log,
    }
    # A mask hides what must not be published, such as the folders of the machine the run was on.
    replaced = dict(masks or {})
    kept = {name: _masked(text, replaced) for name, text in files.items() if text}
    return _without_real_ids(kept)


def _masked(text: str, masks: Mapping[str, str]) -> str:
    for secret, stand_in in masks.items():
        text = text.replace(secret, stand_in)
    return text


def _without_real_ids(files: Mapping[str, str]) -> dict[str, str]:
    """Numbers every UUID, one stand-in per id in every file, so ids that matched still match."""
    seen: dict[str, str] = {}

    def stand_in(found: re.Match[str]) -> str:
        return seen.setdefault(found.group(0), f"{STAND_IN_PREFIX}{len(seen) + 1:012d}")

    return {name: UUID_PATTERN.sub(stand_in, text) for name, text in files.items()}


def write_bundle(files: Mapping[str, str], run_dir: Path) -> None:
    """Lays the files of a bundle out as a run folder that `load_run` can read."""
    for name, text in files.items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"a bundle file must lie inside the run folder, got {name!r}")
        target = run_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def save_bundle(files: Mapping[str, str], path: Path) -> None:
    """Stores a bundle as one JSON file, the form in which a run becomes a fixture."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"files": dict(files)}, indent=1) + "\n", encoding="utf-8")


def load_bundle(path: Path, run_dir: Path) -> RunRecord:
    """Lays a stored fixture out under `run_dir` and reads it back as the record of a run."""
    files = _object(path).get("files")
    if not isinstance(files, dict) or not all(
        isinstance(name, str) and isinstance(text, str) for name, text in files.items()
    ):
        raise ValueError(f"{path} must hold an object `files` that maps file names to texts")
    write_bundle(files, run_dir)
    return load_run(run_dir)
