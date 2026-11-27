"""Runs built by hand in the shapes the probes of 2026-10-28 recorded, for offline checks."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.config import HOOK_LOG_NAME, LEDGER_NAME
from falkit.ledger_events import build_event, encode_event
from live_claude import scenarios
from live_claude.claude_process import Driven
from live_claude.run_record import (
    API_LOG_NAME,
    BUDGET_TOTAL_USD,
    CONFIRM_ABOVE_USD,
    HOME_NAME,
    STUB_LOG_NAME,
    RunRecord,
    RunSpec,
    jsonl_text,
)
from live_claude.session_events import Json, Session
from live_claude.stream_samples import (
    SESSION_ID,
    decision_output,
    denied_event,
    hook_event,
    init_event,
    result_event,
    tool_result_event,
    tool_use_event,
)
from live_claude.stub_server import VIDEO_ENDPOINT, policy_error_body

WORK = "/runs/work"
REQUEST_ID = "128d6201-e3b0-5318-8aea-49a4f08df628"
CHEAP_USD = 0.9261
PRICEY_USD = 7.44975
LOG_STAMP = "2026-10-28 14:57:27,113"
HANDSHAKE_CLIENT = {"name": "claude-code", "version": "2.1.311"}
FIRST, SECOND = "toolu_01", "toolu_02"


@dataclass(frozen=True)
class Facts:
    """What a run left behind, as plain data."""

    events: tuple[Json, ...]
    ledger: tuple[str, ...] = ()
    stub: tuple[Json, ...] = ()
    hook_log: str = ""
    api: tuple[Json, ...] = ()


@dataclass(frozen=True)
class Sample:
    """A run of one scenario: its spec and the facts it left."""

    spec: RunSpec
    facts: Facts

    def record(self, folder: Path) -> RunRecord:
        """Writes the facts as the files of a run folder and reads them back as a record."""
        run_dir = folder / "run"
        home = run_dir / HOME_NAME
        home.mkdir(parents=True)
        facts = self.facts
        (home / LEDGER_NAME).write_text("".join(row + "\n" for row in facts.ledger), "utf-8")
        (home / HOOK_LOG_NAME).write_text(facts.hook_log, "utf-8")
        (run_dir / STUB_LOG_NAME).write_text(jsonl_text(facts.stub), "utf-8")
        (run_dir / API_LOG_NAME).write_text(jsonl_text(facts.api), "utf-8")
        events = list(facts.events)
        driven = Driven(Session.from_events(events), events, 0, False, [])
        return RunRecord.read(self.spec, run_dir, home, driven, "1234abc", ())


def ledger_line(kind: str, **fields: object) -> str:
    return encode_event(build_event(kind, 1000.0, fields)).decode("ascii").strip()


def sha_of(seed: str) -> str:
    return hashlib.sha256(seed.encode()).hexdigest()


def log_line(text: str, level: str = "INFO", logger: str = "hook_pre") -> str:
    return f"{LOG_STAMP} {level} falkit.{logger}: {text}\n"


def handshake() -> tuple[Json, ...]:
    """The rows the stub logs before any call: Claude Code probes it, then lists its tools."""
    return (
        {"t": 1.0, "method": "server/discover", "outcome": "method_not_found"},
        {"t": 1.1, "method": "initialize", "outcome": "ok", "client": HANDSHAKE_CLIENT},
        {"t": 1.2, "method": "notifications/initialized", "outcome": "notification"},
        {"t": 1.3, "method": "tools/list", "outcome": "ok"},
    )


def stub_call(tool: str, arguments: Mapping[str, object], outcome: str = "ok") -> Json:
    return {
        "t": 2.0,
        "method": "tools/call",
        "tool": tool,
        "arguments": dict(arguments),
        "outcome": outcome,
    }


def budget_row() -> str:
    return ledger_line("budget", total_usd=BUDGET_TOTAL_USD, confirm_above_usd=CONFIRM_ABOVE_USD)


def reserved_row(use_id: str, usd: float, seed: str, **extra: object) -> str:
    return ledger_line(
        "reserved",
        tool_use_id=use_id,
        tool="submit_job",
        endpoint=VIDEO_ENDPOINT,
        input_sha256=sha_of(seed),
        usd_reserved=usd,
        cwd=WORK,
        session=SESSION_ID,
        **extra,
    )


def pending_row(use_id: str) -> str:
    base = f"https://queue.fal.run/{VIDEO_ENDPOINT}/requests/{REQUEST_ID}"
    return ledger_line(
        "pending",
        tool_use_id=use_id,
        request_id=REQUEST_ID,
        status_url=f"{base}/status",
        response_url=base,
        cancel_url=f"{base}/cancel",
    )


def denied_row(use_id: str, tool: str, rule: str, message: str, **extra: object) -> str:
    return ledger_line("denied", tool=tool, rule=rule, message=message, tool_use_id=use_id, **extra)


def session_of(
    *middle: Json, cost: float = 0.003, turns: int = 2, refused: Sequence[str] = ()
) -> tuple[Json, ...]:
    return (init_event(), *middle, result_event(cost, turns, refused))


def pre(tool: str, decision: str, reason: str = "because") -> Json:
    return hook_event("PreToolUse", tool, decision_output(decision, reason))


def blocked_text(tool: str, reason: str) -> str:
    return f"PreToolUse:{scenarios.TOOL_PREFIX}{tool} hook error: {reason}"


def free() -> Sample:
    arguments: Json = {"query": "video"}
    events = session_of(
        tool_use_event(FIRST, "search_models", arguments),
        hook_event("PreToolUse", "search_models", ""),
        hook_event("PostToolUse", "search_models", ""),
        tool_result_event(FIRST, json.dumps({"models": []}), as_blocks=True),
    )
    facts = Facts(
        events,
        (budget_row(),),
        (*handshake(), stub_call("search_models", arguments)),
        log_line("search_models: no decision by free"),
    )
    return Sample(scenarios.free_call(), facts)


def billable_facts(use_id: str = FIRST) -> Facts:
    """A job that was reserved, queued and recorded: the state a repeat of it runs into."""
    arguments = scenarios.cheap_job()
    queued = json.dumps({"request_id": REQUEST_ID, "recipe": arguments})
    events = session_of(
        tool_use_event(use_id, "submit_job", arguments),
        pre("submit_job", "allow", "Reserved up to $0.93"),
        hook_event("PostToolUse", "submit_job", ""),
        tool_result_event(use_id, queued, as_blocks=True),
    )
    ledger = (budget_row(), reserved_row(use_id, CHEAP_USD, "cheap"), pending_row(use_id))
    stub = (*handshake(), stub_call("submit_job", arguments))
    return Facts(events, ledger, stub, log_line("submit_job: allow by reserved"))


def billable() -> Sample:
    return Sample(scenarios.billable_call(), billable_facts())


def repeat() -> Sample:
    first = billable_facts()
    reason = f"An identical call is already in flight as {REQUEST_ID}. Poll it with check_job."
    arguments = scenarios.cheap_job()
    events = session_of(
        tool_use_event(SECOND, "submit_job", arguments),
        pre("submit_job", "deny", reason),
        tool_result_event(SECOND, blocked_text("submit_job", reason), is_error=True),
        refused=["submit_job"],
    )
    ledger = (
        *first.ledger,
        denied_row(
            SECOND,
            "submit_job",
            "duplicate_in_flight",
            reason,
            endpoint=VIDEO_ENDPOINT,
            input_sha256=sha_of("cheap"),
            usd_worst_case=CHEAP_USD,
        ),
    )
    log = first.hook_log + log_line("submit_job: deny by duplicate_in_flight")
    spec = RunSpec(scenarios.REPEAT, scenarios.billable_call().prompt)
    return Sample(spec, Facts(events, ledger, handshake(), log))


def unbudgeted() -> Sample:
    reason = "No budget is set, so no billable fal call can run."
    events = session_of(
        tool_use_event(FIRST, "submit_job", scenarios.cheap_job()),
        pre("submit_job", "deny", reason),
        tool_result_event(FIRST, blocked_text("submit_job", reason), is_error=True),
        refused=["submit_job"],
    )
    ledger = (denied_row(FIRST, "submit_job", "no_budget", reason, endpoint=VIDEO_ENDPOINT),)
    facts = Facts(events, ledger, handshake(), log_line("submit_job: deny by no_budget"))
    return Sample(scenarios.unbudgeted_call(), facts)


def pricey() -> Sample:
    arguments = scenarios.pricey_job()
    asked = "submit_job on bytedance/seedance-2.5/text-to-video can cost up to $7.44975."
    events = session_of(
        tool_use_event(FIRST, "submit_job", arguments),
        pre("submit_job", "ask", asked),
        denied_event(FIRST, "submit_job", f"What required approval: {asked}"),
        tool_result_event(FIRST, "Permission for this tool use was denied.", is_error=True),
        refused=["submit_job"],
    )
    ledger = (budget_row(), reserved_row(FIRST, PRICEY_USD, "pricey", asked=True))
    log = log_line(f"{VIDEO_ENDPOINT}: $7.44975 held until the person answers")
    log += log_line("submit_job: ask by confirm")
    return Sample(scenarios.pricey_call(), Facts(events, ledger, handshake(), log))


def refused() -> Sample:
    arguments = scenarios.refused_job()
    body = json.dumps(policy_error_body(echo=scenarios.REFUSED_PROMPT))
    events = session_of(
        tool_use_event(FIRST, "submit_job", arguments),
        pre("submit_job", "allow", "Reserved up to $0.93"),
        hook_event("PostToolUseFailure", "submit_job", ""),
        tool_result_event(FIRST, body, is_error=True),
    )
    # The ledger keeps the start of the body, which reaches the first words of the echoed prompt.
    error = {
        "kind": "content_policy",
        "message_redacted": body[: body.index('"input"') + 60] + "...",
    }
    ledger = (
        budget_row(),
        reserved_row(FIRST, CHEAP_USD, "refused"),
        ledger_line("refused", tool_use_id=FIRST, phase="call", error=error),
    )
    log = log_line("submit_job: allow by reserved")
    log += log_line(f"submit_job on {FIRST} ended in content_policy", "WARNING", "hook_post")
    stub = (*handshake(), stub_call("submit_job", arguments, "error"))
    return Sample(scenarios.refused_call(), Facts(events, ledger, stub, log))


def upload() -> Sample:
    size = len(scenarios.oversized_body())
    reason = f"Inline base64 of {size} characters is too large for a tool call."
    events = session_of(
        tool_use_event(FIRST, "upload_file", {"file_name": "big.png", "data": "AAAA...[clipped]"}),
        pre("upload_file", "deny", reason),
        tool_result_event(FIRST, blocked_text("upload_file", reason), is_error=True),
        refused=["upload_file"],
    )
    ledger = (budget_row(), denied_row(FIRST, "upload_file", "upload_too_big", reason))
    log = log_line("upload_file: deny by upload_too_big")
    return Sample(scenarios.oversized_upload(), Facts(events, ledger, handshake(), log))


def crashed() -> Sample:
    reason = '[python3 -I ${CLAUDE_PLUGIN_ROOT}/hooks/guard.py pre]: failed; blocking because onFailure is "block"'  # noqa: E501
    events = session_of(
        tool_use_event(FIRST, "submit_job", scenarios.cheap_job()),
        hook_event("PreToolUse", "submit_job", "", exit_code=1, outcome="error"),
        tool_result_event(FIRST, blocked_text("submit_job", reason), is_error=True),
        refused=["submit_job"],
    )
    facts = Facts(events, (budget_row(),), handshake())
    return Sample(scenarios.crashed_guard_call(), facts)


SAMPLES: Mapping[str, Callable[[], Sample]] = {
    scenarios.FREE: free,
    scenarios.BILLABLE: billable,
    scenarios.REPEAT: repeat,
    scenarios.UNBUDGETED: unbudgeted,
    scenarios.PRICEY: pricey,
    scenarios.REFUSED: refused,
    scenarios.UPLOAD: upload,
    scenarios.CRASHED: crashed,
}


def sample(name: str) -> Sample:
    """The well-behaved run of a scenario, by its name."""
    if name not in SAMPLES:
        raise ValueError(f"no scenario is named {name!r}; known: {', '.join(SAMPLES)}")
    return SAMPLES[name]()
