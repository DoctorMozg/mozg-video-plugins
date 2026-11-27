"""How `falkit journal` writes calls and counts for a person and for a JSON document."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import median

from falkit.estimate_render import JsonObject
from falkit.journal_calls import JournalCall
from falkit.journal_rows import Row
from falkit.journal_stats import Group, Overturns, RedoAfterPass, Stats, Tally, words_in
from falkit.journal_store import JournalRead
from falkit.moments import ledger_time
from falkit.text import clipped, one_line

_PROMPT_CHARS = 100
_REASON_CHARS = 100
_KEY_WIDTH = 28


def _row_document(row: Row) -> JsonObject:
    return {"t": row.t, **row.fields}


def call_document(call: JournalCall) -> JsonObject:
    """One call with every row it has: the input as sent, how it ended, each verdict."""
    sent = call.sent
    return {
        "call": call.call,
        "endpoint": call.endpoint,
        "request_id": call.request_id,
        "film": call.film,
        "plan_id": call.plan_id,
        "step_id": call.step_id,
        "started": ledger_time(call.started),
        "result": call.result,
        "verdict": call.standing(),
        "tags": list(call.tags()),
        "sent": None if sent is None else _row_document(sent),
        "outcomes": [_row_document(row) for row in call.outcomes],
        "verdicts": [_row_document(row) for row in call.verdicts],
    }


def damage_document(read: JournalRead) -> JsonObject:
    return {"damaged_lines": list(read.damaged), "cut_off_row": read.torn_tail}


def listing_document(shown: Sequence[JournalCall], total: int, read: JournalRead) -> JsonObject:
    return {
        "calls": [call_document(call) for call in shown],
        "shown": len(shown),
        "total": total,
        "journal": damage_document(read),
    }


def _take_of(call: JournalCall) -> object:
    return next(
        (row.fields["take"] for row in reversed(call.outcomes) if "take" in row.fields), None
    )


def _where(call: JournalCall) -> str:
    place = [one_line(call.endpoint)]
    if call.film is not None:
        place.append(f"film {clipped(Path(call.film).name, 40)}")
    if call.step_id is not None:
        place.append(f"step {clipped(call.step_id, 40)}")
    if (take := _take_of(call)) is not None:
        place.append(f"take {take}")
    return "  ".join(place)


def _sent_line(call: JournalCall) -> str:
    sent = call.sent
    if sent is None:
        return "  sent     (no sent row: the call was made before the journal, or elsewhere)"
    asked = " (asked first)" if sent.fields.get("asked") else ""
    if call.prompt is None:
        return f"  sent     no prompt in the input{asked}"
    shown = clipped(call.prompt, _PROMPT_CHARS)
    return f'  sent     "{shown}" ({words_in(call)} words){asked}'


def _failure_text(error: Mapping[str, object]) -> str:
    text = one_line(str(error.get("kind")))
    if "phase" in error:
        text += f" in the {one_line(str(error['phase']))} phase"
    if "flagged" in error:
        text += f"; {clipped(str(error['flagged']), _REASON_CHARS)}"
    if error.get("message"):
        text += f": {clipped(str(error['message']), _REASON_CHARS)}"
    return text


def _files_text(row: Row) -> str:
    files = row.fields.get("files")
    text = f"{len(files) if isinstance(files, list) else 0} file(s)"
    problems = row.fields.get("problems")
    if isinstance(problems, list) and problems:
        text += f": {clipped('; '.join(str(each) for each in problems), _REASON_CHARS)}"
    return text


def _outcome_line(row: Row) -> str:
    result = row.fields["result"]
    error = row.mapping("error")
    if error is not None:
        return f"  outcome  {result}: {_failure_text(error)}"
    return f"  outcome  {result}, {_files_text(row)}"


def _verdict_line(row: Row) -> str:
    parts = [f"  verdict  {row.text('by')} {row.text('verdict')}"]
    tags = row.fields.get("tags")
    if isinstance(tags, list) and tags:
        parts.append(f"[{', '.join(str(tag) for tag in tags)}]")
    reason = row.text("reason")
    if reason:
        parts.append(f'"{clipped(reason, _REASON_CHARS)}"')
    return " ".join(parts)


def call_text(call: JournalCall) -> str:
    head = f"{one_line(call.call)}  {_where(call)}  {ledger_time(call.started)}"
    lines = [head, _sent_line(call)]
    lines += [_outcome_line(row) for row in call.outcomes]
    lines += [_verdict_line(row) for row in call.verdicts]
    return "\n".join(lines) + "\n"


def listing_text(shown: Sequence[JournalCall], total: int) -> str:
    if not shown:
        return f"no calls match: the journal holds {total} call(s)\n"
    body = "\n".join(call_text(call) for call in shown)
    return f"{body}\n{len(shown)} of {total} call(s)\n"


def _tally_document(tally: Tally) -> JsonObject:
    return {
        "calls": tally.calls,
        "pass": tally.passed,
        "redo": tally.redone,
        "unjudged": tally.unjudged,
        "failed": tally.failed,
    }


def _delays(redos: Sequence[RedoAfterPass]) -> tuple[float, float] | None:
    """The median and the longest delay from a pass to the shot made again; None for no redo."""
    found = [redo.delay_s for redo in redos]
    return (median(found), max(found)) if found else None


def _share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def _behaviour_document(stats: Stats) -> JsonObject:
    delays = _delays(stats.redos_after_pass)
    turns = stats.overturns
    return {
        "redo_after_pass": {
            "calls": len(stats.redos_after_pass),
            "median_delay_s": None if delays is None else delays[0],
            "longest_delay_s": None if delays is None else delays[1],
            "redos": [
                {"call": redo.call, "redo": redo.redo, "delay_s": redo.delay_s}
                for redo in stats.redos_after_pass
            ],
        },
        "user_overturned_agent": {
            "agent_judged": turns.agent_judged,
            "overturned": turns.overturned,
            "to_redo": turns.to_redo,
            "to_pass": turns.to_pass,
            "rate": _share(turns.overturned, turns.agent_judged),
        },
    }


def stats_document(stats: Stats, read: JournalRead) -> JsonObject:
    return {
        "total": _tally_document(stats.total),
        "groups": {
            group.name: [{"value": value, **_tally_document(each)} for value, each in group.rows]
            for group in stats.groups
        },
        "behaviour": _behaviour_document(stats),
        "journal": damage_document(read),
    }


def _tally_text(tally: Tally) -> str:
    return (
        f"calls {tally.calls:>4}  pass {tally.passed:>4}  redo {tally.redone:>4}  "
        f"unjudged {tally.unjudged:>4}  failed {tally.failed:>4}"
    )


def _group_text(group: Group) -> str:
    if not group.rows:
        return f"by {group.name}: none\n"
    lines = [f"by {group.name}"]
    lines += [
        f"  {clipped(value, _KEY_WIDTH).ljust(_KEY_WIDTH)}  {_tally_text(each)}"
        for value, each in group.rows
    ]
    return "\n".join(lines) + "\n"


def delay_text(seconds: float) -> str:
    """A delay to the second below a minute, to the minute below an hour, and in hours above."""
    whole = round(seconds)
    if whole < 60:
        return f"{whole} s"
    if whole < 3600:
        return f"{whole // 60} min {whole % 60:02d} s"
    return f"{whole // 3600} h {whole % 3600 // 60:02d} min"


def _redo_line(redos: Sequence[RedoAfterPass]) -> str:
    label = "redo after pass".ljust(_KEY_WIDTH)
    delays = _delays(redos)
    if delays is None:
        return f"  {label}  no shot was made again after it passed"
    return (
        f"  {label}  {len(redos)} call(s) passed and their shot was made again; from the pass "
        f"to the redo: median {delay_text(delays[0])}, longest {delay_text(delays[1])}"
    )


def _overturn_line(turns: Overturns) -> str:
    label = "user overturned agent".ljust(_KEY_WIDTH)
    rate = _share(turns.overturned, turns.agent_judged)
    if rate is None:
        return f"  {label}  the agent judged no call"
    return (
        f"  {label}  {turns.overturned} of {turns.agent_judged} call(s) the agent judged "
        f"({rate:.0%}): {turns.to_redo} to redo, {turns.to_pass} to pass"
    )


def _behaviour_text(stats: Stats) -> str:
    lines = ["what the judges did", _redo_line(stats.redos_after_pass)]
    lines.append(_overturn_line(stats.overturns))
    return "\n".join(lines) + "\n"


def stats_text(stats: Stats) -> str:
    if stats.total.calls == 0:
        return "no calls to count\n"
    total = f"all calls\n  {'total'.ljust(_KEY_WIDTH)}  {_tally_text(stats.total)}\n"
    groups = [_group_text(group) for group in stats.groups]
    return "\n".join([total, *groups, _behaviour_text(stats)])
