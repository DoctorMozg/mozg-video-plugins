"""The library of a series in the bible: `plates add`, `look add`, `intro add` and `outro add`
record a file made once, by its path from the bible and the sha256 of its bytes. The other kinds
of file are `series_assets`, which writes through the same functions."""

from __future__ import annotations

import argparse
import logging
import os
import re
import shlex
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, TextIO, cast

from dramakit.cli import EXIT_OK, Command
from dramakit.footage_files import Unhashable, digest_of
from dramakit.media_probe import ProbeUnavailable, UnreadableMedia, ffprobe_duration
from dramakit.package import StoryTime
from dramakit.package_terms import CameraSide
from dramakit.place_view import PlaceAngle, PlaceSize, PlaceView
from dramakit.series_cli import SeriesContext, add_series, add_words, bible_in
from dramakit.series_handbook import day_text
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.series_model import (
    IMPLICIT_STATE,
    Bible,
    Episode,
    Plate,
    SeriesClip,
    SeriesLook,
    SubjectState,
    state_ids,
)
from dramakit.series_packages import package_file
from dramakit.series_swap import swap_parser
from dramakit.series_terms import EpisodeStatus, LookKind
from dramakit.series_write import Approval, write_bible
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

Clip = Literal["intro", "outro"]

_NOT_IN_ID = re.compile(r"[^A-Za-z0-9_.]+")
ADD: Final = "add"


@dataclass(frozen=True, kw_only=True)
class NewPlate:
    """A plate to record: the file, what it shows, and the plate it was edited from."""

    file: Path
    subject: str
    state: str
    view: str
    parent: str | None = None
    made_by: str | None = None
    place_view: PlaceView | None = None

    @property
    def id(self) -> str:
        return "-".join(
            _NOT_IN_ID.sub("-", part).strip("-") for part in (self.subject, self.state, self.view)
        )


def add_plate(bible_path: Path, plate: NewPlate, approval: Approval) -> Plate:
    """Records a plate of a state the subject has; its parent is an earlier plate of the subject."""
    bible = bible_of(read_bible(bible_path), str(bible_path))
    pending = _starting_episode(bible, bible_path, plate)
    state = None if pending is not None else _state(bible, plate.subject, plate.state)
    if any(each.id == plate.id for each in bible.library.plates):
        raise SeriesBibleError(f"the library has a plate {plate.id} already; a plate is made once")
    if state is not None:
        _check_parent(bible, plate, state)
    if plate.place_view is not None and plate.subject not in {p.id for p in bible.places}:
        raise SeriesBibleError(
            f"{plate.subject} is not a place; only a plate of a place has a view with a side"
        )
    entry = {
        "id": plate.id,
        "subject": plate.subject,
        "state": plate.state,
        "view": plate.view,
        **file_entry(plate.file, bible_path),
        **({} if plate.parent is None else {"parent_plate": plate.parent}),
        **({} if plate.place_view is None else {"place_view": plate.place_view.as_json()}),
        **({} if plate.made_by is None else {"made_by": plate.made_by}),
        **({} if pending is None else {"pending_episode": pending}),
    }
    written = append_entry(bible_path, "plates", entry, approval)
    LOG.info("recorded the plate %s in %s", plate.id, written.series_id)
    return next(each for each in written.library.plates if each.id == plate.id)


def append_entry(
    bible_path: Path, key: str, entry: Mapping[str, object], approval: Approval
) -> Bible:
    """Writes the bible with `entry` added to the list `key` of its library."""
    document = read_bible(bible_path)
    library = cast(dict[str, object], document.get("library", {}))
    kept = cast(list[object], library.get(key, []))
    return write_bible(
        bible_path, {**document, "library": {**library, key: [*kept, dict(entry)]}}, approval
    )


def set_look(
    bible_path: Path, file: Path, kind: LookKind, made_by: str | None, approval: Approval
) -> tuple[SeriesLook, SeriesLook | None]:
    """Records the grade of the series; the look it replaces, if any, comes back beside it."""
    entry = {"kind": kind.value, **({} if made_by is None else {"made_by": made_by})}
    written, before = _set_library(
        bible_path, "look", {**file_entry(file, bible_path), **entry}, approval
    )
    return cast(SeriesLook, written.library.look), cast("SeriesLook | None", before)


def set_clip(
    bible_path: Path,
    which: Clip,
    file: Path,
    made_by: str | None,
    approval: Approval,
) -> tuple[SeriesClip, SeriesClip | None]:
    """Records the intro or the outro with its length; the clip it replaces comes back beside it."""
    try:
        length = ffprobe_duration(file)
    except (UnreadableMedia, ProbeUnavailable) as error:
        raise SeriesBibleError(f"the {which} {file} has no length to record: {error}") from error
    entry = {
        **file_entry(file, bible_path),
        "length_s": length,
        **({} if made_by is None else {"made_by": made_by}),
    }
    written, before = _set_library(bible_path, which, entry, approval)
    return cast(SeriesClip, getattr(written.library, which)), cast("SeriesClip | None", before)


def plates_action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = _actions(parser)
        add = _add_parser(
            actions,
            "Record a plate made once: its file, the subject and state it shows and its view. "
            "The id is SUBJECT-STATE-VIEW. A plate edited from another names it with --parent, "
            "an earlier plate of the same subject. Exit status 0 when the plate is recorded, 2 "
            "when it cannot be.",
        )
        add.add_argument("--subject", required=True, help="the character, place or prop it shows")
        add.add_argument("--state", required=True, help="the state of the subject it shows")
        add.add_argument("--view", required=True, help="its view, such as front or wide")
        add.add_argument("--parent", metavar="PLATE", help="the plate it was edited from")
        add.add_argument(
            "--side",
            choices=[each.value for each in CameraSide],
            help="a view of a place: the side of the line of action the camera stands on",
        )
        add.add_argument(
            "--size",
            choices=[each.value for each in PlaceSize],
            help="a view of a place: how far the camera stands",
        )
        add.add_argument(
            "--angle",
            choices=[each.value for each in PlaceAngle],
            help="a view of a place: the height it looks from",
        )
        add.add_argument("--faces", help="a view of a place: what it looks toward, in words")
        add.set_defaults(handler=_handler(context, "plates", _plate))
        swap_parser(actions)
        # series_retire records files through this module, so it is imported once it is needed.
        from dramakit.series_retire import retire_parsers

        retire_parsers(actions, context)

    return Command("plates", "record the plates of a series library", configure)


def look_action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        add = _add_parser(
            _actions(parser),
            "Record the grade of the series, a LUT or a DRX file made once, replacing the one "
            "recorded before. Exit status 0 when the look is recorded, 2 when it cannot be.",
        )
        add.add_argument(
            "--kind",
            required=True,
            choices=[each.value for each in LookKind],
            help="the file's kind",
        )
        add.set_defaults(handler=_handler(context, "look", _look))

    return Command("look", "record the look of a series", configure)


def intro_action(context: SeriesContext) -> Command:
    return _clip_action(context, "intro")


def outro_action(context: SeriesContext) -> Command:
    return _clip_action(context, "outro")


def _clip_action(context: SeriesContext, which: Clip) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        add = _add_parser(
            _actions(parser),
            f"Record the {which} laid around the main line of every episode, with the length "
            f"ffprobe reads, replacing the one recorded before. Exit status 0 when the {which} "
            "is recorded, 2 when it cannot be.",
        )
        add.set_defaults(handler=_handler(context, which, _clip_handler(which)))

    return Command(which, f"record the {which} of a series", configure)


def _actions(
    parser: argparse.ArgumentParser,
) -> argparse._SubParsersAction[argparse.ArgumentParser]:
    return parser.add_subparsers(dest="library_action", required=True, metavar="action")


def _add_parser(
    actions: argparse._SubParsersAction[argparse.ArgumentParser], description: str
) -> argparse.ArgumentParser:
    add = actions.add_parser(ADD, help="record a file", description=description)
    add.add_argument("file", help="the file, which stays where it is")
    add.add_argument("--made-by", help="what made it, such as a plan and its request id")
    add_words(add)
    add_series(add)
    return add


def _handler(
    context: SeriesContext, name: str, record: Callable[[argparse.Namespace, Approval], str]
) -> Callable[[argparse.Namespace, TextIO, TextIO], int]:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        approval = Approval(command=_typed(name, args), words=args.words, at=context.now())
        out.write(record(args, approval) + "\n")
        return EXIT_OK

    return handle


def _view_of(args: argparse.Namespace) -> PlaceView | None:
    given = (args.side, args.size, args.angle, args.faces)
    if all(word is None for word in given):
        return None
    if any(word is None for word in given):
        raise SeriesBibleError(
            "a view of a place needs --side, --size, --angle and --faces together"
        )
    return PlaceView(
        side=CameraSide(args.side),
        size=PlaceSize(args.size),
        angle=PlaceAngle(args.angle),
        faces=args.faces,
    )


def _plate(args: argparse.Namespace, approval: Approval) -> str:
    new = NewPlate(
        file=Path(args.file),
        subject=args.subject,
        state=args.state,
        view=args.view,
        parent=args.parent,
        made_by=args.made_by,
        place_view=_view_of(args),
    )
    plate = add_plate(bible_in(args), new, approval)
    parent = "" if plate.parent_plate is None else f", edited from {plate.parent_plate}"
    waits = (
        ""
        if plate.pending_episode is None
        else f"; it waits for the close of e{plate.pending_episode:02d}, which starts the state"
    )
    return (
        f"recorded the plate {plate.id}: {plate.subject} in {plate.state}, {plate.view}"
        f"{parent}{waits}"
    )


def _look(args: argparse.Namespace, approval: Approval) -> str:
    look, before = set_look(
        bible_in(args), Path(args.file), LookKind(args.kind), args.made_by, approval
    )
    return f"recorded the look: {look.file} ({look.kind.value})" + _replaced(before)


def _clip_handler(which: Clip) -> Callable[[argparse.Namespace, Approval], str]:
    def record(args: argparse.Namespace, approval: Approval) -> str:
        clip, before = set_clip(bible_in(args), which, Path(args.file), args.made_by, approval)
        return f"recorded the {which}: {clip.file}, {clip.length_s:g} s" + _replaced(before)

    return record


def _replaced(before: SeriesLook | SeriesClip | None) -> str:
    return "" if before is None else f"; it replaces {before.file}"


def _typed(name: str, args: argparse.Namespace) -> str:
    typed = ["dramakit", "series", name, ADD, args.file]
    for option in ("subject", "state", "view", "parent", "kind", "made_by"):
        value = getattr(args, option, None)
        if value is not None:
            typed += [f"--{option.replace('_', '-')}", value]
    return shlex.join(typed)


def _state(bible: Bible, subject_id: str, state_id: str) -> SubjectState:
    subject = bible.subjects.get(subject_id)
    if subject is None:
        raise SeriesBibleError(
            f"{bible.series_id} has no character, place or prop {subject_id!r} to record a plate of"
        )
    if not subject.states and state_id == IMPLICIT_STATE:
        return SubjectState(id=IMPLICIT_STATE, from_story_time=StoryTime(day=0))
    state = next((each for each in subject.states if each.id == state_id), None)
    if state is None:
        known = ", ".join(sorted(state_ids(subject)))
        raise SeriesBibleError(f"{subject_id} has no state {state_id!r}; its states: {known}")
    return state


def _starting_episode(bible: Bible, bible_path: Path, plate: NewPlate) -> int | None:
    """The open or released episode whose delta starts a state the subject does not have yet."""
    subject = bible.subjects.get(plate.subject)
    if subject is None or plate.state in state_ids(subject):
        return None
    starting = [
        each.number
        for each in sorted(bible.episodes, key=lambda each: each.number)
        if each.status in (EpisodeStatus.OPEN, EpisodeStatus.RELEASED)
        and _starts(bible_path, each, plate.subject, plate.state)
    ]
    if len(starting) > 1:
        raise SeriesBibleError(
            f"the episodes {', '.join(str(number) for number in starting)} all start the state "
            f"{plate.state!r} of {plate.subject}; one of them is to start it"
        )
    return starting[0] if starting else None


def _starts(bible_path: Path, episode: Episode, subject: str, state: str) -> bool:
    file = package_file(bible_path, episode)
    if file is None:
        return False
    document = read_json_file(file, f"the package of e{episode.number:02d}")
    delta = document.get("series_delta") if isinstance(document, dict) else None
    started = delta.get("states_started", []) if isinstance(delta, dict) else []
    return any(
        isinstance(each, dict) and each.get("subject") == subject and each.get("state") == state
        for each in started
    )


def _check_parent(bible: Bible, plate: NewPlate, state: SubjectState) -> None:
    # A missing parent or one of another subject is named by the bible's own reference check.
    parent = next((each for each in bible.library.plates if each.id == plate.parent), None)
    if parent is None or parent.subject != plate.subject:
        return
    parent_state = _state(bible, parent.subject, parent.state)
    if state.from_story_time < parent_state.from_story_time:
        raise SeriesBibleError(
            f"the parent {parent.id} shows {parent.state} from "
            f"{day_text(parent_state.from_story_time)}, after {plate.state} starts on "
            f"{day_text(state.from_story_time)}; a parent is an earlier plate of the subject"
        )


def _set_library(
    bible_path: Path, key: str, entry: Mapping[str, object], approval: Approval
) -> tuple[Bible, object]:
    document = read_bible(bible_path)
    before = getattr(bible_of(document, str(bible_path)).library, key)
    library = cast(dict[str, object], document.get("library", {}))
    written = write_bible(
        bible_path, {**document, "library": {**library, key: dict(entry)}}, approval
    )
    LOG.info("recorded the %s of %s: %s", key, written.series_id, entry["file"])
    return written, before


def file_entry(file: Path, bible_path: Path) -> dict[str, object]:
    try:
        sha256 = digest_of(file)
    except Unhashable as problem:
        raise SeriesBibleError(f"the file {problem}") from problem
    return {"file": Path(os.path.relpath(file, bible_path.parent)).as_posix(), "sha256": sha256}
