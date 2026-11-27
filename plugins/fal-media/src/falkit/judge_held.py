"""Props a take's plan says are held: where the judge sees each one, cell by cell."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, cast, get_args

from falkit.judge_layout import LAST_REF, Layout
from falkit.judge_sheet import Sheet
from falkit.plan_shows import ShownProp
from falkit.text import quoted

LOG = logging.getLogger(__name__)

HELD_KEY = "held_track"
HeldState = Literal["held", "empty", "let_go", "unseen"]
HELD_STATES: tuple[str, ...] = get_args(HeldState)
_MEANINGS = (
    ("held", "the prop is in a hand of its holder"),
    ("empty", "the hand that held it is in view and does not hold it"),
    ("let_go", "the prop is in view leaving the hand: falling, thrown, set down or handed over"),
    (
        "unseen",
        "the hand or the prop cannot be seen well enough to tell: out of frame, hidden or too "
        "blurred",
    ),
)
_MISSING_SHOWN = 6


@dataclass(frozen=True)
class HeldTrack:
    """Where one held prop is in each place asked, in the order of the take."""

    prop: str
    holder: str
    states: tuple[tuple[str, HeldState], ...]

    def as_document(self) -> dict[str, object]:
        return {"prop": self.prop, "held_by": self.holder, "cells": dict(self.states)}


def held_props(sheet: Sheet) -> tuple[ShownProp, ...]:
    """The held props a take's sheet follows; none for a still or a plan that names no holder."""
    shows = sheet.step.shows
    if sheet.layout is None or shows is None:
        return ()
    return shows.held_props


def tracked_refs(layout: Layout) -> tuple[str, ...]:
    """Every cell of the contact sheets and the large last frame, in the order of the take."""
    return (*(cell.ref for picture in layout.sheets for cell in picture.cells), LAST_REF)


def state_lines(indent: str) -> list[str]:
    return [f"{indent}{state}: {meaning}" for state, meaning in _MEANINGS]


def held_lines(sheet: Sheet) -> list[str]:
    """The block of a take's sheet that asks where each held prop is, or nothing without one."""
    props = held_props(sheet)
    if not props or sheet.layout is None:
        return []
    refs = tracked_refs(sheet.layout)
    shown = dict.fromkeys(refs[:3], "held") | {refs[-1]: "unseen"}
    example = json.dumps({HELD_KEY: {props[0].name: shown}}, ensure_ascii=False)
    return [
        "held props: the plan says these props are held, and the code follows each one cell by "
        f'cell; give it as "{HELD_KEY}" in the answer',
        *(f"  {prop.name}, held by {prop.held_by}" for prop in props),
        f"  for each held prop, one entry per cell of the contact sheets ({refs[0]} to "
        f"{refs[-2]}) and {LAST_REF}, each one of:",
        *state_lines("    "),
        "  judge each cell on its own, by what that cell shows; do not fill a cell from the cells "
        "around it",
        f"  for example {example}, with every cell named",
    ]


def held_document(sheet: Sheet) -> dict[str, object] | None:
    """The held props and the cells the block asks about, for the JSON sheet."""
    props = held_props(sheet)
    if not props or sheet.layout is None:
        return None
    return {
        "key": HELD_KEY,
        "props": [{"name": prop.name, "held_by": prop.held_by} for prop in props],
        "cells": list(tracked_refs(sheet.layout)),
        "states": list(HELD_STATES),
    }


def read_states(
    raw: object, refs: tuple[str, ...], where: str, problems: list[str]
) -> tuple[tuple[str, HeldState], ...]:
    """One state for each place asked, in the order asked; each fault goes to `problems`."""
    if not isinstance(raw, Mapping):
        problems.append(f"{where} must be an object of places and states, got {quoted(raw)}")
        return ()
    unknown = [str(ref) for ref in raw if ref not in refs]
    if unknown:
        problems.append(f"{where} names {', '.join(unknown)}, which the block does not ask")
    missing = [ref for ref in refs if ref not in raw]
    if missing:
        more = len(missing) - _MISSING_SHOWN
        tail = f" and {more} more" if more > 0 else ""
        problems.append(f"{where} has no state for {', '.join(missing[:_MISSING_SHOWN])}{tail}")
    found: list[tuple[str, HeldState]] = []
    for ref in refs:
        if ref not in raw:
            continue
        state = raw[ref]
        if state not in HELD_STATES:
            problems.append(
                f"{where} {ref} must be one of {', '.join(HELD_STATES)}, got {quoted(state)}"
            )
            continue
        found.append((ref, cast("HeldState", state)))
    return tuple(found)


def read_held(sheet: Sheet, raw: object) -> tuple[tuple[HeldTrack, ...], list[str]]:
    """The track of every held prop of the sheet, and every fault found in the answer's block."""
    props = held_props(sheet)
    if not props or sheet.layout is None:
        return (), [f"{HELD_KEY} follows a prop the plan says is held, and this sheet has none"]
    if not isinstance(raw, Mapping):
        return (), [f"{HELD_KEY} must be an object with one entry per held prop, got {quoted(raw)}"]
    problems: list[str] = []
    names = [prop.name for prop in props]
    stray = [str(name) for name in raw if name not in names]
    if stray:
        held_names = ", ".join(names)
        problems.append(f"{HELD_KEY} names {', '.join(stray)}; the held props are {held_names}")
    refs = tracked_refs(sheet.layout)
    tracks: list[HeldTrack] = []
    for prop in props:
        if prop.name not in raw:
            problems.append(f"{HELD_KEY} has no entry for {prop.name}")
            continue
        states = read_states(raw[prop.name], refs, f"{HELD_KEY} {prop.name}", problems)
        tracks.append(HeldTrack(prop.name, str(prop.held_by), states))
    LOG.debug("%s: %d held track(s) read", sheet.step.id, len(tracks))
    return tuple(tracks), problems


def missing_held(sheet: Sheet) -> str | None:
    """The fault of an answer that leaves the block out while the sheet asks it."""
    props = held_props(sheet)
    if not props:
        return None
    return (
        f"{HELD_KEY} is needed: the plan says {', '.join(prop.name for prop in props)} "
        "is held, so give its state in every cell"
    )
