"""`dramakit series open`: the film folder of an episode and the package that holds its brief,
linked to the series and carrying the bible's style and format word for word."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TextIO, cast

from dramakit.atomic_write import write_text_atomically
from dramakit.cli import EXIT_OK, Command
from dramakit.contract_schema import pinned_version
from dramakit.package import StorySpan, StoryTime
from dramakit.series_cli import SeriesContext, add_series, add_words, bible_in, story_moment
from dramakit.series_handbook import day_text, span_text
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.series_model import Episode
from dramakit.series_packages import PACKAGE_FILE
from dramakit.series_terms import EpisodeStatus
from dramakit.series_write import Approval, write_bible

LOG = logging.getLogger(__name__)

# The film folder every episode has, as a film made on its own has it.
FOLDERS: Final = ("drama", "media", "resolve", "delivery", "review")
EPISODES_DIR: Final = "episodes"
# The brief fields a bible's format, style and language give, in the order a brief keeps them.
COPIED: Final = (
    "family",
    "aspect_ratio",
    "resolution",
    "platform",
    "language",
    "style_line",
    "palette",
    "style_family",
    "structure_template",
    "wordless",
    "text_mode",
    "youngest_viewer_age",
    "inserts",
)
_NOT_IN_SLUG = re.compile(r"[^0-9a-z]+")


@dataclass(frozen=True, kw_only=True)
class Opening:
    """The episode to open: its number in the release order and the story time it covers."""

    number: int
    span: StorySpan

    def __post_init__(self) -> None:
        if isinstance(self.number, bool) or not isinstance(self.number, int) or self.number < 1:
            raise ValueError(f"an episode number is a whole number from 1, got {self.number!r}")
        if self.span.end < self.span.start:
            raise ValueError(
                f"episode {self.number} cannot end on {day_text(self.span.end)} before it starts "
                f"on {day_text(self.span.start)}"
            )


@dataclass(frozen=True)
class Opened:
    folder: Path
    package: Path
    # The episode that follows this one in the bible, for the call to action to name.
    following: Episode | None = None
    asks_next_card: bool = False


def open_episode(bible_path: Path, opening: Opening, approval: Approval) -> Opened:
    """Records the episode as open in the bible, then makes its folder and the package of its
    brief; an episode already open, or a folder already there, is refused before any write."""
    document = read_bible(bible_path)
    bible = bible_of(document, str(bible_path))
    number = opening.number
    known = bible.episode(number)
    if known is not None and known.status is not EpisodeStatus.PLANNED:
        raise SeriesBibleError(
            f"episode {number} of {bible.series_id} is {known.status.value} already; "
            "an episode is opened once"
        )
    title = None if known is None else known.title
    folder_text = f"../{EPISODES_DIR}/{_folder_name(number, title)}"
    folder = bible_path.parent / folder_text
    if folder.exists():
        raise SeriesBibleError(f"the folder of episode {number} already exists: {folder}")
    entry = {
        "number": number,
        **({} if title is None else {"title": title}),
        "status": EpisodeStatus.OPEN.value,
        "story_time": _span_json(opening.span),
        "folder": folder_text,
    }
    # The contract holds the shape of every member read below.
    episodes = cast(list[dict[str, object]], document.get("episodes", []))
    others = [each for each in episodes if each["number"] != number]
    in_order = sorted([*others, entry], key=lambda each: cast(int, each["number"]))
    write_bible(bible_path, {**document, "episodes": in_order}, approval)
    for name in FOLDERS:
        (folder / name).mkdir(parents=True)
    package = folder / PACKAGE_FILE
    link = {
        "series_id": bible.series_id,
        "episode": number,
        "bible": Path(os.path.relpath(bible_path, package.parent)).as_posix(),
        "story_time": _span_json(opening.span),
        "bible_sha": hashlib.sha256(bible_path.read_bytes()).hexdigest(),
    }
    brief = {**_copied(document), "film_folder": "..", "series": link}
    write_text_atomically(
        package,
        json.dumps(
            {
                "contract_version": pinned_version("production-package"),
                "package_id": f"{bible.series_id}-e{number:02d}",
                "brief": brief,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
    )
    LOG.info("opened episode %d of %s in %s", number, bible.series_id, folder)
    return Opened(folder, package, bible.episode(number + 1), bible.format.next_card)


def action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Open episode N: record it as open in the bible with the story time it covers, make "
            "its film folder (drama/, media/, resolve/, delivery/, review/) under episodes/, and "
            "write drama/package.json with a brief that links the series and copies the bible's "
            "format, style and language word for word; drama-brief answers the rest. An episode "
            "already open, released or closed, or a folder already there, is refused. Exit "
            "status 0 when the episode is open, 2 when it cannot be."
        )
        parser.add_argument("number", type=int, help="the episode's number in the release order")
        parser.add_argument(
            "--day",
            required=True,
            type=story_moment,
            metavar="DAY",
            help="the story day it starts on (4), or a moment within it (4.2)",
        )
        parser.add_argument(
            "--to",
            type=story_moment,
            metavar="DAY",
            help="the story day it ends on (default: the day it starts on)",
        )
        add_words(parser)
        add_series(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        typed = ["dramakit", "series", "open", str(args.number), "--day", _typed(args.day)]
        if args.to is not None:
            typed += ["--to", _typed(args.to)]
        approval = Approval(command=shlex.join(typed), words=args.words, at=context.now())
        start = _moment(args.day)
        span = StorySpan(start=start, end=start if args.to is None else _moment(args.to))
        opened = open_episode(bible_in(args), Opening(number=args.number, span=span), approval)
        out.write(
            f"opened e{args.number:02d}, {span_text(span)}: {os.path.normpath(opened.folder)}\n"
            f"package: {os.path.normpath(opened.package)}\n"
        )
        if opened.following is not None:
            title = "" if opened.following.title is None else f" {opened.following.title!r}"
            asked = (
                "; format.next_card asks the call to action to name it"
                if opened.asks_next_card
                else ""
            )
            out.write(f"next: e{opened.following.number:02d}{title}{asked}\n")
        return EXIT_OK

    return Command(
        "open", "open an episode: its film folder and the brief of its package", configure
    )


def _copied(document: Mapping[str, object]) -> dict[str, object]:
    """The brief fields the bible fixes for every episode, as the bible words them."""
    given = {
        **cast(dict[str, object], document["format"]),
        **cast(dict[str, object], document["style"]),
        "language": document["language"],
    }
    return {key: given[key] for key in COPIED if key in given}


def _folder_name(number: int, title: str | None) -> str:
    slug = _NOT_IN_SLUG.sub("-", (title or "").lower()).strip("-")
    return f"e{number:02d}-{slug}" if slug else f"e{number:02d}"


def _moment(typed: tuple[int, int | None]) -> StoryTime:
    day, order = typed
    return StoryTime(day=day, order=order or 0)


def _typed(typed: tuple[int, int | None]) -> str:
    day, order = typed
    return str(day) if order is None else f"{day}.{order}"


def _span_json(span: StorySpan) -> dict[str, object]:
    return {"start": _moment_json(span.start), "end": _moment_json(span.end)}


def _moment_json(moment: StoryTime) -> dict[str, int]:
    return {"day": moment.day} if moment.order == 0 else {"day": moment.day, "order": moment.order}
