"""Where a master take could take a cut-in: the moments its scan and the voice over it mark, and
the filter that keeps the few worth an insert."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from falkit.cutin_limits import CutinLimits
from falkit.judge_take_scan import TakeScan
from falkit.plan_model import Step
from falkit.qc_record import QcRecord

LOG = logging.getLogger(__name__)

MomentKind = Literal["action", "prop", "cover", "pace", "reaction"]
# Frame times are rounded, so an insert that ends a hair past the master's end still fits.
_SLACK = 0.001
_ARTICLE = re.compile(r"(?:the|a|an)\s+", re.IGNORECASE)
_NOUN_LETTERS = 3
_WORD = re.compile("\\w+(?:['\N{RIGHT SINGLE QUOTATION MARK}]\\w+)*")
# A cover insert's still is taken this long before the fault, where the take still looks right.
_PULL_BACK_S = 0.5


@dataclass(frozen=True)
class Moment:
    """A moment of a master: `at_s` seconds into the part of it that is kept, `file_s` into its
    file, and why it is worth a close view."""

    kind: MomentKind
    at_s: float
    file_s: float
    why: str
    subject: str | None = None
    # How long the insert must play; None leaves it to the limits. A cover insert sets it.
    seconds: float | None = None


@dataclass(frozen=True)
class Line:
    """The voice over a master: its words and how long they play from the master's start. A
    lip-synced line also says who speaks it and who else the shot shows, the one who listens."""

    text: str
    seconds: float
    speaker: str | None = None
    lip_sync: bool = False
    listener: str | None = None


def action_moments(scan: TakeScan, kept: tuple[float, float]) -> list[Moment]:
    """Each impact onset the scan found inside the kept part."""
    found = []
    for event in scan.events_of("impact"):
        if kept[0] <= event.from_s < kept[1]:
            found.append(
                Moment(
                    "action",
                    event.from_s - kept[0],
                    event.from_s,
                    f"the scan finds an impact at {event.from_s:.2f} s of the take",
                )
            )
    return found


def prop_moments(step: Step, lines: Sequence[Line], kept_from_s: float) -> list[Moment]:
    """Each prop the take shows that a line over it names, at the second the line says it."""
    shows = step.shows
    if shows is None or not shows.props:
        return []
    found = []
    for prop in shows.props:
        for line in lines:
            hit = _first_mention(prop.name, line.text)
            if hit is None or not line.text:
                continue
            at = round(line.seconds * hit.start() / len(line.text), 3)
            found.append(
                Moment(
                    "prop",
                    at,
                    kept_from_s + at,
                    f"the line names '{hit.group(0)}' at {at:.2f} s",
                    prop.name,
                )
            )
            break
    return found


def reaction_moments(
    lines: Sequence[Line], kept_from_s: float, limits: CutinLimits
) -> list[Moment]:
    """A cut-in of the listener for each lip-synced line that has one, in the middle of the speech
    and clear of its first and last words, so the lips are seen where the speech starts and ends.
    The words are spread over the line by letters; a line too short to hold the insert between
    its edge words gets none."""
    found = []
    for line in lines:
        words = list(_WORD.finditer(line.text))
        if not (line.lip_sync and line.speaker and line.listener and words):
            continue
        per_letter = line.seconds / len(line.text)
        opens, closes = words[0].end() * per_letter, words[-1].start() * per_letter
        room = closes - opens - limits.insert_seconds
        if room < -_SLACK:
            LOG.info(
                "a line of %.2f s has no room for a reaction between its edge words", line.seconds
            )
            continue
        at = round(opens + room / 2, 3)
        why = (
            f"{line.listener} hears the line: the insert lies between {opens:.2f} and "
            f"{closes:.2f} s, clear of the first and the last word of {line.speaker}"
        )
        found.append(Moment("reaction", at, kept_from_s + at, why, line.listener))
    return found


def cover_moments(
    records: Sequence[QcRecord],
    kept: tuple[float, float],
    held: Sequence[tuple[float, float]],
    limits: CutinLimits,
) -> list[Moment]:
    """An insert for each fault still to be mended that lies in the kept part and that no insert
    the plan holds hides already: it starts a margin before the fault and ends a margin after it.
    Faults close together share one. `held` are the spans of the inserts the plan holds, counted
    from the start of the kept part."""
    master_s = kept[1] - kept[0]
    spans = sorted(
        (each.from_s - kept[0], (each.to_s if each.to_s is not None else each.from_s) - kept[0])
        for each in records
        if each.disposition in ("open", "will_fix") and each.from_s is not None
    )
    merged: list[list[float]] = []
    for start, end in spans:
        if merged and start - merged[-1][1] < limits.cover_margin_s * 2:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    found = []
    for start, end in merged:
        if any(low <= start + _SLACK and end <= high + _SLACK for low, high in held):
            continue
        seconds = max(limits.insert_seconds, end - start + 2 * limits.cover_margin_s)
        at = min(max(0.0, start - limits.cover_margin_s), master_s - seconds)
        if at < 0 or at > start + _SLACK or at + seconds < end - _SLACK:
            LOG.info(
                "a fault at %.2f to %.2f s of a master of %.2f s cannot be covered",
                start,
                end,
                master_s,
            )
            continue
        file_s = max(kept[0], kept[0] + start - _PULL_BACK_S)
        why = f"covers a fault at {start:.2f} to {end:.2f} s that no insert hides"
        found.append(Moment("cover", at, file_s, why, None, round(seconds, 3)))
    return found


def pace_moments(
    master_s: float, held: Sequence[tuple[float, float]], kept_from_s: float, limits: CutinLimits
) -> list[Moment]:
    """An insert for each stretch of a master, longer than the uncut limit, that no insert breaks,
    at the middle of the stretch; a stretch that is still too long on either side gets one again.
    `held` are the spans of the inserts over the master, counted from the start of its kept part."""
    edges = sorted({0.0, master_s, *(min(max(edge, 0.0), master_s) for s in held for edge in s)})
    found: list[Moment] = []
    for start, end in pairwise(edges):
        middle = (start + end) / 2
        if not any(low <= middle <= high for low, high in held):
            found.extend(_split_stretch(start, end, kept_from_s, limits))
    return found


def _split_stretch(
    start: float, end: float, kept_from_s: float, limits: CutinLimits
) -> list[Moment]:
    length = end - start
    if length <= limits.max_uncut_s + _SLACK or length < limits.insert_seconds:
        return []
    at = round(start + (length - limits.insert_seconds) / 2, 3)
    why = (
        f"breaks {length:.2f} s of the master with no cut, past the {limits.max_uncut_s:g} s "
        "a stretch may play"
    )
    return [
        *_split_stretch(start, at, kept_from_s, limits),
        Moment("pace", at, kept_from_s + at, why),
        *_split_stretch(at + limits.insert_seconds, end, kept_from_s, limits),
    ]


def _first_mention(name: str, text: str) -> re.Match[str] | None:
    """The earliest whole-word mention of a prop: its name without an article, else the last
    word of the name."""
    plain = _ARTICLE.sub("", name.strip(), count=1)
    last = plain.split()[-1] if plain.split() else ""
    candidates = [plain] + ([last] if last != plain and len(last) >= _NOUN_LETTERS else [])
    hits = [
        found
        for each in candidates
        if (found := re.search(rf"\b{re.escape(each)}\b", text, re.IGNORECASE)) is not None
    ]
    return min(hits, key=lambda found: found.start(), default=None)


def worth_an_insert(
    moments: Sequence[Moment], master_s: float, held_at: Sequence[float], limits: CutinLimits
) -> list[Moment]:
    """The moments to propose over a master whose kept part plays `master_s`, `held_at` being the
    starts of the inserts the plan already holds over it: those that fit inside the master, keep
    their distance from every other insert, and leave room under the count a master takes."""
    if master_s < limits.min_master_s:
        return []
    room = limits.max_per_master - len(held_at)
    starts = list(held_at)
    chosen: list[Moment] = []
    for moment in sorted(moments, key=lambda each: each.at_s):
        if len(chosen) >= room:
            break
        if moment.at_s < 0 or moment.at_s + limits.insert_seconds > master_s + _SLACK:
            continue
        if any(abs(moment.at_s - each) < limits.min_gap_s for each in starts):
            continue
        chosen.append(moment)
        starts.append(moment.at_s)
    return chosen


def held_spans(steps: Sequence[Step], shot: str) -> list[tuple[float, float]]:
    """The spans, from the start of the kept part, of the inserts the plan holds over this shot."""
    return [
        (each.insert.at_s, each.insert.at_s + each.insert.seconds)
        for each in steps
        if each.insert is not None and each.insert.over == shot
    ]


def lines_over(package: Mapping[str, object], shot: str) -> list[Line]:
    """The voice lines the production package plays over a shot: their text and length, and for a
    lip-synced line who speaks it and who else the shot shows."""
    lines = package.get("narration")
    found = []
    for line in lines if isinstance(lines, list) else []:
        if not isinstance(line, Mapping) or line.get("shot_id") != shot:
            continue
        text, seconds = line.get("text"), line.get("est_duration_s")
        if not (isinstance(text, str) and isinstance(seconds, int | float) and seconds > 0):
            continue
        speaker = line.get("speaker_ref")
        speaker = speaker if isinstance(speaker, str) else None
        found.append(
            Line(
                text,
                float(seconds),
                speaker,
                line.get("delivery_mode") == "lip_sync",
                _listener(package, shot, speaker),
            )
        )
    return found


def _listener(package: Mapping[str, object], shot: str, speaker: str | None) -> str | None:
    """The name of the first character the shot shows besides the speaker, else their id."""
    shown = next(
        (
            each.get("characters")
            for each in _records(package.get("shots"))
            if each.get("id") == shot
        ),
        None,
    )
    names = {each.get("id"): each.get("name") for each in _records(package.get("characters"))}
    for who in shown if isinstance(shown, list) else []:
        if isinstance(who, str) and who != speaker:
            name = names.get(who)
            return name if isinstance(name, str) and name else who
    return None


def _records(value: object) -> list[Mapping[str, object]]:
    return [each for each in value if isinstance(each, Mapping)] if isinstance(value, list) else []
