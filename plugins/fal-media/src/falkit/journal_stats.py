"""Counts of the journal's calls by endpoint, tag, first frame, shot size and prompt length, and
what the judges did: a shot made again after it passed, and the user overturning the agent."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from falkit.journal_calls import JournalCall
from falkit.journal_rows import Row
from falkit.journal_tags import shipped_tags

UNKNOWN = "unknown"
# Upper ends, in words, of the prompt bands; a longer prompt falls in the last, open one.
PROMPT_BAND_ENDS = (50, 100, 150, 200)


@dataclass(frozen=True)
class Tally:
    """What became of the calls of one group."""

    calls: int = 0
    passed: int = 0
    redone: int = 0
    unjudged: int = 0
    failed: int = 0


def tally(calls: Sequence[JournalCall], by: str | None) -> Tally:
    standings = [call.standing(by) for call in calls]
    return Tally(
        len(calls),
        standings.count("pass"),
        standings.count("redo"),
        standings.count(None),
        sum(call.failed for call in calls),
    )


Rows = tuple[tuple[str, Tally], ...]


@dataclass(frozen=True)
class Group:
    """One kind of count: its name, and a tally for each value it takes."""

    name: str
    rows: Rows


@dataclass(frozen=True)
class RedoAfterPass:
    """A call that stood at pass when another call for its shot was sent: a dislike nobody said."""

    call: str
    redo: str
    delay_s: float


@dataclass(frozen=True)
class Overturns:
    """The calls the agent judged, and those where the user's later verdict on a file differed."""

    agent_judged: int = 0
    to_redo: int = 0
    to_pass: int = 0

    @property
    def overturned(self) -> int:
        return self.to_redo + self.to_pass


@dataclass(frozen=True)
class Stats:
    total: Tally
    groups: tuple[Group, ...]
    redos_after_pass: tuple[RedoAfterPass, ...] = ()
    overturns: Overturns = Overturns()


def words_in(call: JournalCall) -> int | None:
    """The words of the prompt that was sent; the plan's own count when the prompt is not there."""
    if call.prompt is not None and call.prompt.strip():
        return len(call.prompt.split())
    counted = call.context.get("prompt_words")
    return counted if isinstance(counted, int) and not isinstance(counted, bool) else None


def prompt_band(words: int | None) -> str:
    if words is None:
        return UNKNOWN
    low = 1
    for end in PROMPT_BAND_ENDS:
        if words <= end:
            return f"{low}-{end} words"
        low = end + 1
    return f"{low}+ words"


def prompt_bands() -> tuple[str, ...]:
    """Every band label in order, from the shortest prompt to the unknown ones."""
    closed = [prompt_band(end) for end in PROMPT_BAND_ENDS]
    return (*closed, prompt_band(PROMPT_BAND_ENDS[-1] + 1), UNKNOWN)


# Rows written before the split filed these faults under `other`; the reason still names them.
_SPLIT_OUT = re.compile(r"\bQ\d+ (action|start_state|end_state):")
_STAYS_OTHER = re.compile(r"\bQ\d+ (?:gaze_position|placement|contact|lands_on_last_frame)\b")


def tags_of(call: JournalCall, by: str | None) -> tuple[str, ...]:
    """The tags of the call; an old `other` whose reason names a question that has a tag of its
    own now counts under that tag, and stays `other` too when the reason names a fault that
    still files there (a reason is clipped, so the split is a floor)."""
    found = call.tags(by)
    split: list[str] = []
    keeps = False
    for row in _judged(call, by):
        tags = row.fields.get("tags")
        reason = row.text("reason") or ""
        if isinstance(tags, list) and "other" in tags:
            split.extend(_SPLIT_OUT.findall(reason))
            keeps = (
                keeps or _STAYS_OTHER.search(reason) is not None or not _SPLIT_OUT.search(reason)
            )
    if not split:
        return found
    named = [tag for tag in found if tag != "other" or keeps]
    return tuple(dict.fromkeys([*named, *split]))


def _on_frame(call: JournalCall) -> str:
    found = call.context.get("on_frame")
    return UNKNOWN if not isinstance(found, bool) else ("yes" if found else "no")


def _size(call: JournalCall) -> str:
    found = call.context.get("size")
    return found if isinstance(found, str) else UNKNOWN


def _grouped(
    calls: Sequence[JournalCall], key: Callable[[JournalCall], Sequence[str]], by: str | None
) -> dict[str, Tally]:
    members: dict[str, list[JournalCall]] = {}
    for call in calls:
        for value in key(call):
            members.setdefault(value, []).append(call)
    return {value: tally(found, by) for value, found in members.items()}


def _ordered(found: dict[str, Tally], order: Sequence[str] = ()) -> Rows:
    """Rows in the order given, then the values it lacks with the biggest group first."""
    known = [(value, found[value]) for value in order if value in found]
    others = [(value, each) for value, each in found.items() if value not in order]
    others.sort(key=lambda item: (-item[1].calls, item[0]))
    return (*known, *others)


# A redraw or a fix is named after the first request of its chain, so the shot is that name.
_REMADE = re.compile(r"-(?:redraw|fix)[1-9][0-9]*$")


def _shot(call: JournalCall) -> tuple[str | None, str | None, str] | None:
    step = call.step_id
    return None if step is None else (call.film, call.plan_id, _REMADE.sub("", step))


def _judged(call: JournalCall, by: str | None) -> list[Row]:
    return [row for row in call.verdicts if by is None or row.text("by") == by]


def _redo_of(
    call: JournalCall, later: Sequence[JournalCall], by: str | None
) -> RedoAfterPass | None:
    """The first later call of the shot sent while `call` stood at pass, with the delay."""
    for other in later:
        then = replace(call, rows=tuple(row for row in call.rows if row.t <= other.started))
        if other.started > call.started and then.standing(by) == "pass":
            passed = _judged(then, by)[-1].t
            return RedoAfterPass(call.call, other.call, other.started - passed)
    return None


def redos_after_pass(
    calls: Sequence[JournalCall], by: str | None = None
) -> tuple[RedoAfterPass, ...]:
    """Each call that passed and whose shot was made again after it; a call outside a plan
    names no shot and is left out."""
    shots: dict[tuple[str | None, str | None, str], list[JournalCall]] = {}
    for call in calls:
        shot = _shot(call)
        if shot is not None:
            shots.setdefault(shot, []).append(call)
    found: list[RedoAfterPass] = []
    for members in shots.values():
        members.sort(key=lambda each: each.started)
        for index, call in enumerate(members):
            redo = _redo_of(call, members[index + 1 :], by)
            if redo is not None:
                found.append(redo)
    return tuple(found)


def _overturn(call: JournalCall) -> str | None:
    """The verdict the user turned the agent's into on some file of the call, redo first."""
    turned: set[str] = set()
    for sha in dict.fromkeys(row.fields["file_sha256"] for row in call.verdicts):
        rows = [row for row in call.verdicts if row.fields["file_sha256"] == sha]
        users = [row for row in rows if row.text("by") == "user"]
        if not users:
            continue
        agents = [row for row in rows if row.text("by") == "agent" and row.t <= users[-1].t]
        if agents and agents[-1].text("verdict") != users[-1].text("verdict"):
            turned.add(str(users[-1].text("verdict")))
    return "redo" if "redo" in turned else ("pass" if turned else None)


def overturns_of(calls: Sequence[JournalCall]) -> Overturns:
    judged = [call for call in calls if call.judged_by("agent")]
    turned = [_overturn(call) for call in judged]
    return Overturns(len(judged), turned.count("redo"), turned.count("pass"))


def stats_of(calls: Sequence[JournalCall], by: str | None = None) -> Stats:
    """The tallies of the calls; `by` counts the verdicts and tags of that judge alone, and the
    passes a remade shot follows. The user overturning the agent reads both, whatever `by` is."""
    endpoints = _grouped(calls, lambda call: [call.endpoint], by)
    tags = _grouped(calls, lambda call: tags_of(call, by), by)
    on_frame = _grouped(calls, lambda call: [_on_frame(call)], by)
    sizes = _grouped(calls, lambda call: [_size(call)], by)
    bands = _grouped(calls, lambda call: [prompt_band(words_in(call))], by)
    return Stats(
        tally(calls, by),
        (
            Group("endpoint", _ordered(endpoints)),
            Group("tag", _ordered(tags, shipped_tags().names)),
            Group("on_frame", _ordered(on_frame, ("yes", "no", UNKNOWN))),
            Group("size", _ordered(sizes)),
            Group("prompt_length", _ordered(bands, prompt_bands())),
        ),
        redos_after_pass(calls, by),
        overturns_of(calls),
    )
