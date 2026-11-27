"""`dramakit series window`: the next three to five episodes planned, or planned again, on the
owner's words, with the loops already past their window named."""

from __future__ import annotations

import argparse
import logging
import shlex
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TextIO, cast

from dramakit.cli import EXIT_OK, Command
from dramakit.series_canon import CanonIndex
from dramakit.series_cli import SeriesContext, add_series, add_words, bible_in
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.series_model import Bible, Loop
from dramakit.series_terms import EpisodeStatus
from dramakit.series_write import Approval, write_bible
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

FEWEST_SLOTS: Final = 3
MOST_SLOTS: Final = 5
_DRAFT_KEYS: Final = frozenset({"window", "loops"})
_DONE: Final = (EpisodeStatus.RELEASED, EpisodeStatus.CLOSED)


@dataclass(frozen=True)
class Replanned:
    """The bible as written, the loops whose window the draft moved, and those still overdue."""

    bible: Bible
    moved: tuple[Loop, ...]
    overdue: tuple[Loop, ...]


def replan(bible_path: Path, draft: object, approval: Approval) -> Replanned:
    """Writes the draft's slots as the window of the bible, and the loop windows it moves; a draft
    that plans too few or too many episodes, or an episode already released, writes nothing."""
    document = read_bible(bible_path)
    bible = bible_of(document, str(bible_path))
    slots, moves = _parts(draft)
    if not FEWEST_SLOTS <= len(slots) <= MOST_SLOTS:
        raise SeriesBibleError(
            f"a window plans {FEWEST_SLOTS} to {MOST_SLOTS} episodes; the draft has {len(slots)}"
        )
    new_document = {**document, "window": slots}
    if moves:
        new_document["loops"] = _moved_loops(document, bible, moves)
    # The contract and the references are checked before the episodes the slots name are read.
    planned = bible_of(new_document, str(bible_path))
    for index, slot in enumerate(planned.window):
        episode = planned.episode(slot.episode)
        if episode is not None and episode.status in _DONE:
            raise SeriesBibleError(
                f"window[{index}] plans episode {slot.episode}, which is "
                f"{episode.status.value} already; a window plans the episodes to come"
            )
    written = write_bible(bible_path, new_document, approval)
    moved_ids = {cast(str, each["id"]) for each in moves}
    first = min(slot.episode for slot in written.window)
    LOG.info("%s plans e%02d onwards in %d slots", written.series_id, first, len(slots))
    return Replanned(
        bible=written,
        moved=tuple(each for each in written.loops if each.id in moved_ids),
        overdue=CanonIndex(written).overdue_loops(first),
    )


def action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Plan, or plan again, the next 3 to 5 episodes: DRAFT is a JSON object whose window "
            "holds the slots (episode, purpose, focus character, loops, secrets, payoffs, tension "
            "1 to 5) and whose optional loops move the window of open loops ({id, window {first, "
            "last}}). Every id must name a part of the bible, and no slot may plan an episode "
            "already released or closed. The loops open past their window are listed after the "
            "write. Exit status 0 when the window is written, 2 when it cannot be."
        )
        parser.add_argument(
            "--from", dest="draft", required=True, help="the draft window, a JSON file"
        )
        add_words(parser)
        add_series(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        command = shlex.join(["dramakit", "series", "window", "--from", args.draft])
        approval = Approval(command=command, words=args.words, at=context.now())
        draft = read_json_file(Path(args.draft), "the draft window")
        out.write("\n".join(_lines(replan(bible_in(args), draft, approval))) + "\n")
        return EXIT_OK

    return Command("window", "plan the next three to five episodes of a series", configure)


def _parts(draft: object) -> tuple[list[object], list[Mapping[str, object]]]:
    if not isinstance(draft, dict):
        raise SeriesBibleError("the draft window is not a JSON object")
    unknown = sorted(set(draft) - _DRAFT_KEYS)
    if unknown:
        raise SeriesBibleError(
            f"the draft window has {', '.join(unknown)}; it holds window and loops only"
        )
    slots, moves = draft.get("window"), draft.get("loops", [])
    if not isinstance(slots, list):
        raise SeriesBibleError("the draft window has no window list of slots")
    if not isinstance(moves, list) or not all(_is_move(each) for each in moves):
        raise SeriesBibleError(
            "the loops of the draft window are a list of {id, window {first, last}}"
        )
    return slots, moves


def _is_move(move: object) -> bool:
    return isinstance(move, dict) and set(move) == {"id", "window"} and isinstance(move["id"], str)


def _moved_loops(
    document: Mapping[str, object], bible: Bible, moves: Sequence[Mapping[str, object]]
) -> list[object]:
    """The bible's loops with the draft's windows put in; a closed or unknown loop is refused."""
    by_id = {loop.id: loop for loop in bible.loops}
    seen: set[str] = set()
    for index, move in enumerate(moves):
        loop_id = cast(str, move["id"])
        loop = by_id.get(loop_id)
        if loop is None:
            raise SeriesBibleError(f"loops[{index}].id names no loop of the bible: {loop_id!r}")
        if loop.closed_in is not None:
            raise SeriesBibleError(
                f"the loop {loop_id} closed in e{loop.closed_in:02d}; only an open loop moves"
            )
        if loop_id in seen:
            raise SeriesBibleError(f"the draft window moves the loop {loop_id} twice")
        seen.add(loop_id)
    windows = {cast(str, move["id"]): move["window"] for move in moves}
    # The contract holds every loop to an object with an id.
    loops = cast(list[dict[str, object]], document.get("loops", []))
    return [
        {**each, "window": windows[each["id"]]} if each["id"] in windows else each for each in loops
    ]


def _lines(replanned: Replanned) -> Iterator[str]:
    window = sorted(replanned.bible.window, key=lambda slot: slot.episode)
    first, last = window[0].episode, window[-1].episode
    yield f"window of {replanned.bible.series_id}: e{first:02d} to e{last:02d}, {len(window)} slots"
    for slot in window:
        moves = [
            f"{name} {', '.join(ids)}"
            for name, ids in (
                ("loops", slot.loops),
                ("secrets", slot.secrets),
                ("payoffs", slot.payoffs),
            )
            if ids
        ]
        yield (
            f"  e{slot.episode:02d}, focus {slot.focus}, tension {slot.tension}: {slot.purpose}"
            + "".join(f"; {each}" for each in moves)
        )
    for loop in replanned.moved:
        yield f"moved: {loop.id} (window e{loop.window.first:02d} to e{loop.window.last:02d})"
    planned = {loop_id for slot in window for loop_id in slot.loops}
    overdue = [
        f"{loop.id} (window e{loop.window.first:02d} to e{loop.window.last:02d}, "
        + ("in the window)" if loop.id in planned else "in no slot)")
        for loop in replanned.overdue
    ]
    yield f"past their window going into e{first:02d}: " + (", ".join(overdue) or "none")
