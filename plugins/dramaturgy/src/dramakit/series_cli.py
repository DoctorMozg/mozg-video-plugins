"""The `series` command: starts the bible of a series, reads its canon as of a story day, renders
its handbook and checks it."""

from __future__ import annotations

import argparse
import re
import shlex
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Final, TextIO

from dramakit.cli import EXIT_OK, Command
from dramakit.footage_files import Unhashable, digest_of
from dramakit.freshness import Moment
from dramakit.package import StoryTime
from dramakit.report import Check, Level, Report
from dramakit.series_canon import CanonIndex
from dramakit.series_handbook import (
    HANDBOOK_FILE,
    day_text,
    handbook_html,
    read_style,
    write_handbook,
)
from dramakit.series_loader import SeriesBibleError, load_bible
from dramakit.series_model import Bible, SeriesCharacter, SeriesPlace, SeriesProp
from dramakit.series_packages import bible_sha, stale_episodes
from dramakit.series_terms import EpisodeStatus
from dramakit.series_write import Approval, start_bible
from dramakit.strict_json import read_json_file
from dramakit.text import counted

BIBLE_FILE: Final = Path("series") / "bible.json"
_UNDER_WAY = (EpisodeStatus.OPEN, EpisodeStatus.RELEASED)
_AS_OF = re.compile(r"(-?[0-9]+)(?:\.([0-9]+))?")
# A check names this many broken files; the rest are counted.
_SHOWN_FILES: Final = 5


@dataclass(frozen=True)
class SeriesContext:
    """What the actions are built with: the clock that stamps each write of the bible."""

    now: Moment


ActionMaker = Callable[[SeriesContext], Command]


def series_command(now: Moment) -> Command:
    context = SeriesContext(now)

    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        for make in ACTIONS:
            action = make(context)
            leaf = actions.add_parser(action.name, help=action.summary, description=action.summary)
            action.configure(leaf)

    return Command(
        "series",
        "start the bible of a series, read its canon as of a story day, check it",
        configure,
    )


def bible_in(args: argparse.Namespace) -> Path:
    """The bible of the series folder that `--series` names."""
    return Path(args.series) / BIBLE_FILE


def add_series(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--series",
        default=".",
        metavar="DIR",
        help="the series folder, which holds series/bible.json (default: the current folder)",
    )


def add_words(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--words",
        required=True,
        help="the owner's words that allow this write, quoted as they were said",
    )


def _action_in(module: str, maker: str = "action") -> ActionMaker:
    """The action that `module` makes in its `action(context)`, or in the function `maker` names
    for a module that holds several, imported when the command is."""

    def make(context: SeriesContext) -> Command:
        made = getattr(import_module(module), maker)(context)
        if not isinstance(made, Command):
            raise TypeError(f"{module}.{maker} made {made!r}, not a command")
        return made

    return make


def _init(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Start a series: write DIR/series/bible.json from a draft, with the owner's words as "
            "the first entry of its log, and render series/handbook.html beside it. The draft is "
            "the whole bible but its log, its paths relative to DIR/series. An existing bible is "
            "never replaced. Exit status 0 when the bible is written, 2 when a bible is already "
            "there or the draft does not hold together."
        )
        parser.add_argument("dir", help="the series folder")
        parser.add_argument(
            "--from", dest="draft", required=True, help="the draft bible, a JSON file"
        )
        add_words(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        bible_path = Path(args.dir) / BIBLE_FILE
        command = shlex.join(["dramakit", "series", "init", args.dir, "--from", args.draft])
        approval = Approval(command=command, words=args.words, at=context.now())
        draft = read_json_file(Path(args.draft), "the draft bible")
        if not isinstance(draft, dict):
            raise SeriesBibleError(f"the draft bible {args.draft} is not a JSON object")
        bible = start_bible(bible_path, draft, approval)
        handbook = bible_path.parent / HANDBOOK_FILE
        out.write(f"started {bible.series_id}: {bible_path}\nhandbook: {handbook}\n")
        return EXIT_OK

    return Command("init", "start a series from a draft bible and render its handbook", configure)


def _show(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Print the canon as of a story day: the status, state and plates of every character, "
            "place and prop, who holds each prop, who knows each secret, and the loops open after "
            "the last released episode. Without --as-of, as of the latest moment the bible names. "
            "Nothing is written. Exit status 0, or 2 when the bible cannot be read."
        )
        add_series(parser)
        parser.add_argument(
            "--as-of",
            type=story_moment,
            metavar="DAY",
            help="a story day, the end of it (4), or a moment within it (4.2)",
        )
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        bible = load_bible(bible_in(args))
        moments = list(_moments(bible))
        if args.as_of is None:
            at = max(moments, default=StoryTime(day=1))
        else:
            day, order = args.as_of
            same_day = [each.order for each in moments if each.day == day]
            at = StoryTime(day=day, order=max(same_day, default=0) if order is None else order)
        out.write("\n".join(_canon_lines(bible, at)) + "\n")
        return EXIT_OK

    return Command("show", "print the canon of a series as of a story day", configure)


def _handbook(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Render series/handbook.html again from the bible, as every write of the bible does. "
            "Exit status 0, or 2 when the bible cannot be read."
        )
        add_series(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        bible_path = bible_in(args)
        out.write(f"handbook: {write_handbook(load_bible(bible_path), bible_path)}\n")
        return EXIT_OK

    return Command("handbook", "render the handbook of a series again from its bible", configure)


def _check(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Check the bible itself: it fits its contract and every reference in it holds, every "
            "file it records is there with the bytes it recorded, the handbook is the one the "
            "bible renders, and no loop is open past its window. The episodes' packages are "
            "checked by `dramakit check`. Exit status 0 when nothing failed, 1 when a check "
            "failed, 2 when there is no bible."
        )
        add_series(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        bible_path = bible_in(args)
        if not bible_path.is_file():
            raise SeriesBibleError(f"there is no series bible at {bible_path}")
        report = Report.of("series check", _checks(bible_path))
        out.write(report.render() + "\n")
        return report.exit_code()

    return Command("check", "check that a series bible holds together", configure)


# One line per action, in the order the help lists them. An action in a module of its own is
# named with `_action_in`, so adding one changes this table alone.
ACTIONS: tuple[ActionMaker, ...] = (
    _init,
    _show,
    _handbook,
    _check,
    _action_in("dramakit.series_open"),
    _action_in("dramakit.series_cast"),
    _action_in("dramakit.series_resync"),
    _action_in("dramakit.series_window"),
    _action_in("dramakit.series_close", "release_action"),
    _action_in("dramakit.series_close", "close_action"),
    _action_in("dramakit.series_adopt"),
    _action_in("dramakit.series_library", "plates_action"),
    _action_in("dramakit.series_library", "look_action"),
    _action_in("dramakit.series_library", "intro_action"),
    _action_in("dramakit.series_library", "outro_action"),
    _action_in("dramakit.series_assets", "library_action"),
    _action_in("dramakit.series_edit"),
    _action_in("dramakit.series_ruling"),
    _action_in("dramakit.series_retcon"),
)


def story_moment(text: str) -> tuple[int, int | None]:
    """A story day typed as 4, or a moment within it as 4.2: the day and the order, if given."""
    found = _AS_OF.fullmatch(text)
    if found is None:
        raise argparse.ArgumentTypeError(
            f"a story day is a whole number such as 4 or 4.2, not {text!r}"
        )
    day, order = found.groups()
    return int(day), None if order is None else int(order)


def _moments(bible: Bible) -> Iterator[StoryTime]:
    """Every story time the bible names."""
    everyone: tuple[SeriesCharacter | SeriesPlace | SeriesProp, ...] = (
        *bible.cast,
        *bible.places,
        *bible.props,
    )
    for subject in everyone:
        yield from (state.from_story_time for state in subject.states)
        yield from (mark.from_story_time for mark in subject.status)
    yield from (fact.story_time for fact in bible.facts)
    yield from (event.story_time for event in bible.events)
    yield from (knower.since for secret in bible.secrets for knower in secret.known_by)
    for episode in bible.episodes:
        if episode.story_time is not None:
            yield from (episode.story_time.start, episode.story_time.end)


def _following(bible: Bible) -> int:
    """The episode after the last one released; loops are open or closed in release order."""
    out = (EpisodeStatus.RELEASED, EpisodeStatus.CLOSED)
    return max((each.number for each in bible.episodes if each.status in out), default=0) + 1


def _canon_lines(bible: Bible, at: StoryTime) -> Iterator[str]:
    index = CanonIndex(bible)
    yield f"{bible.title} ({bible.series_id}), as of {day_text(at)}"
    for heading, subjects in (
        ("cast", bible.cast),
        ("places", bible.places),
        ("props", bible.props),
    ):
        yield heading if subjects else f"{heading}: none"
        yield from (f"  {_subject_line(index, each, at)}" for each in subjects)
    if bible.secrets:
        yield "secrets"
    for secret in bible.secrets:
        knowers = sorted(index.knowers_of(secret.id, at))
        yield f"  {secret.id}: known to {', '.join(knowers) or 'no one'}"
    following = _following(bible)
    yield f"loops open going into e{following:02d}: " + (
        ", ".join(
            f"{loop.id} ({loop.weight.value}, window e{loop.window.first:02d} to "
            f"e{loop.window.last:02d})"
            for loop in index.open_loops(following)
        )
        or "none"
    )
    overdue = index.overdue_loops(following)
    if overdue:
        yield "past their window: " + ", ".join(loop.id for loop in overdue)
    # The rulings per rule are the judge's calibration record: each is a finding ruled wrong.
    ruled = Counter(ruling.rule for ruling in bible.rulings)
    if ruled:
        counts = sorted(ruled.items(), key=lambda item: (-item[1], item[0]))
        yield "rulings per rule: " + ", ".join(f"{rule} {count}" for rule, count in counts)


def _subject_line(
    index: CanonIndex, subject: SeriesCharacter | SeriesPlace | SeriesProp, at: StoryTime
) -> str:
    if isinstance(subject, SeriesCharacter):
        parts = [index.status_of(subject.id, at).value]
    else:
        parts = [index.thing_status(subject.id, at).value]
    state = index.state_of(subject.id, at)
    if state is None:
        parts.append("no state yet")
    else:
        parts.append(f"state {state.id} from {day_text(state.from_story_time)}")
        levels = index.levels_of(subject.id, at)
        if levels:
            parts.append(", ".join(f"{name} {level}" for name, level in sorted(levels.items())))
        plates = index.plates_of(subject.id, at)
        if plates:
            parts.append("plates " + ", ".join(plate.id for plate in plates))
    if isinstance(subject, SeriesProp):
        holders = index.prop_at(subject.id, at).holders
        parts.append("held by " + (" and ".join(holders) or "no one"))
    return f"{subject.id} ({subject.name}): " + "; ".join(parts)


def _checks(bible_path: Path) -> Iterator[Check]:
    try:
        bible = load_bible(bible_path)
    except SeriesBibleError as error:
        yield Check("bible", Level.FAIL, str(error), "mend the bible, then check it again")
        return
    yield Check(
        "bible",
        Level.OK,
        f"{bible.series_id} holds together: {counted(len(bible.cast), 'character')}, "
        f"{counted(len(bible.places), 'place')}, {counted(len(bible.props), 'prop')}, "
        f"{counted(len(bible.facts), 'fact')}, {counted(len(bible.episodes), 'episode')}",
    )
    yield _files_check(bible, bible_path.parent)
    yield _handbook_check(bible, bible_path.parent / HANDBOOK_FILE)
    yield _loops_check(bible)
    yield _episodes_check(bible_path, bible)
    yield _order_check(bible)


def _episodes_check(bible_path: Path, bible: Bible) -> Check:
    shas = stale_episodes(bible_path, bible)
    if shas.unreadable:
        return Check(
            "episodes",
            Level.FAIL,
            "; ".join(f"e{each.number:02d}: {each.reason}" for each in shas.unreadable),
            "mend the package or export the episode again, then check again",
        )
    stale = shas.stale
    if not stale:
        return Check("episodes", Level.OK, "each open episode records the bible as it stands")
    now = bible_sha(bible_path)[:12]
    return Check(
        "episodes",
        Level.WARN,
        "; ".join(
            f"e{each.number:02d} records the bible at {each.recorded_sha[:12]}, and it is {now} now"
            for each in stale
        ),
        "dramakit series resync N, for each open episode that is to read the bible as it stands",
    )


def _order_check(bible: Bible) -> Check:
    # Canon changes at the close, so a later episode under way reads a canon without this one.
    unclosed = sorted(
        (each for each in bible.episodes if each.status in _UNDER_WAY), key=lambda each: each.number
    )
    late = [(each, unclosed[0]) for each in unclosed[1:]]
    if not late:
        return Check(
            "order", Level.OK, "no episode is under way behind an earlier one that is not closed"
        )
    return Check(
        "order",
        Level.WARN,
        "; ".join(
            f"e{later.number:02d} is {later.status.value} "
            f"while the earlier e{first.number:02d} is not closed"
            for later, first in late
        ),
        f"dramakit series close {unclosed[0].number}, before the later episodes are judged",
    )


def _recorded_files(bible: Bible) -> Iterator[tuple[str, str]]:
    library = bible.library
    # A retired plate's file may be archived, so only the plates in use must still be there.
    yield from ((plate.file, plate.sha256) for plate in library.plates if plate.in_use)
    for clip in (library.look, library.intro, library.outro):
        if clip is not None:
            yield clip.file, clip.sha256
    yield from ((item.file, item.sha256) for item in library.items)
    for voice in library.voices:
        yield from (
            (each.file, each.sha256) for each in (voice.embedding, voice.reference_line) if each
        )
    for character in bible.cast:
        if character.person is not None:
            yield from ((each.file, each.sha256) for each in character.person.sources)
    for episode in bible.episodes:
        if episode.package is not None:
            yield episode.package.file, episode.package.sha256


def _files_check(bible: Bible, folder: Path) -> Check:
    recorded = list(_recorded_files(bible))
    broken = []
    for file, sha256 in recorded:
        try:
            found = digest_of(folder / file)
        except Unhashable as problem:
            broken.append(f"the file {problem}")
            continue
        if found != sha256:
            broken.append(f"{file} has changed since the bible recorded it")
    if not broken:
        found = counted(len(recorded), "recorded file")
        return Check("files", Level.OK, f"{found}, each with the bytes recorded")
    more = len(broken) - _SHOWN_FILES
    return Check(
        "files",
        Level.FAIL,
        "; ".join(broken[:_SHOWN_FILES]) + (f"; and {more} more" if more > 0 else ""),
        "put the recorded file back, or record the new one through the command that adds it",
    )


def _handbook_check(bible: Bible, handbook: Path) -> Check:
    try:
        current = handbook.read_text(encoding="utf-8") == handbook_html(bible, read_style())
    except FileNotFoundError:
        current = False
    if current:
        return Check("handbook", Level.OK, f"{handbook} is the one the bible renders")
    return Check(
        "handbook",
        Level.WARN,
        f"{handbook} is missing or older than the bible",
        "dramakit series handbook",
    )


def _loops_check(bible: Bible) -> Check:
    following = _following(bible)
    overdue = CanonIndex(bible).overdue_loops(following)
    if not overdue:
        return Check("loops", Level.OK, f"no loop is open past its window at e{following:02d}")
    return Check(
        "loops",
        Level.WARN,
        f"open past their window at e{following:02d}: " + ", ".join(loop.id for loop in overdue),
        "close them in the next window, or widen their window with the owner",
    )
