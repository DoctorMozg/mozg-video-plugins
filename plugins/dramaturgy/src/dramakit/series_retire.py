"""`dramakit series plates retire` and `replace`: a library plate leaves use and its record stays,
so the owner's words survive, parents still resolve and an archived file no longer fails a check.
"""

from __future__ import annotations

import argparse
import logging
import re
import shlex
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from dramakit.cli import EXIT_OK
from dramakit.series_cli import SeriesContext, add_series, add_words, bible_in
from dramakit.series_library import file_entry
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.series_write import Approval, write_bible

LOG = logging.getLogger(__name__)

_VERSION_SUFFIX = re.compile(r"-v[0-9]+$")
# Keys of a plate record that the plate drawn from new photos does not inherit.
_NOT_INHERITED = frozenset({"id", "file", "sha256", "parent_plate", "made_by", "retired"})

Json = dict[str, object]


@dataclass(frozen=True)
class NewFile:
    """The picture that takes the place of a retired plate."""

    file: Path
    made_by: str | None = None


@dataclass(frozen=True)
class Retired:
    """What a retirement did: the plate retired and the one recorded in its place, if any."""

    plate: str
    successor: str | None


def retire_plate(
    bible_path: Path, plate_id: str, approval: Approval, replacement: NewFile | None = None
) -> Retired:
    """Marks the plate retired with the owner's words. With a `replacement`, records a plate of
    the same subject, state and view under the next id of the plate, in the same write."""
    document = read_bible(bible_path)
    bible = bible_of(document, str(bible_path))
    held = next((each for each in bible.library.plates if each.id == plate_id), None)
    if held is None:
        raise SeriesBibleError(f"the library has no plate {plate_id}")
    if held.retired is not None:
        raise SeriesBibleError(f"the plate {plate_id} is retired already")
    library = cast(Json, document.get("library", {}))
    plates = [dict(each) for each in cast(list[Json], library["plates"])]
    old = next(each for each in plates if each["id"] == plate_id)
    successor = None
    if replacement is not None:
        successor = _successor(plate_id, {str(each["id"]) for each in plates})
        plates.append(_replacement(old, successor, replacement, bible_path))
    retirement: Json = {"words": approval.words}
    if successor is not None:
        retirement["replaced_by"] = successor
    old["retired"] = retirement
    write_bible(bible_path, {**document, "library": {**library, "plates": plates}}, approval)
    LOG.info("retired the plate %s, replaced by %s", plate_id, successor)
    return Retired(plate_id, successor)


def _successor(plate_id: str, taken: set[str]) -> str:
    base = _VERSION_SUFFIX.sub("", plate_id)
    number = 2
    while f"{base}-v{number}" in taken:
        number += 1
    return f"{base}-v{number}"


def _replacement(old: Json, plate_id: str, new: NewFile, bible_path: Path) -> Json:
    inherited = {key: value for key, value in old.items() if key not in _NOT_INHERITED}
    return {
        "id": plate_id,
        **inherited,
        **file_entry(new.file, bible_path),
        **({} if new.made_by is None else {"made_by": new.made_by}),
    }


def retire_parsers(
    actions: argparse._SubParsersAction[argparse.ArgumentParser], context: SeriesContext
) -> None:
    retire = actions.add_parser(
        "retire",
        help="take a plate out of use, keeping its record",
        description=(
            "Mark library plate ID retired with the owner's words. The record stays in the "
            "library, no episode takes the plate any more, and its file may be archived. Exit "
            "status 0 when the plate is retired, 2 when it cannot be."
        ),
    )
    retire.add_argument("plate", metavar="ID", help="the library plate to retire")
    add_words(retire)
    add_series(retire)
    retire.set_defaults(handler=_handler(context, replacing=False))
    replace = actions.add_parser(
        "replace",
        help="retire a plate and record a new one in its place",
        description=(
            "Retire library plate ID and record FILE as a plate of the same subject, state and "
            "view under the next id (ID-v2, then ID-v3). The new plate is made anew, with no "
            "parent. Exit status 0 when both are written, 2 when neither is."
        ),
    )
    replace.add_argument("plate", metavar="ID", help="the library plate to replace")
    replace.add_argument("file", help="the new picture, which stays where it is")
    replace.add_argument("--made-by", help="what made it, such as a plan and its request id")
    add_words(replace)
    add_series(replace)
    replace.set_defaults(handler=_handler(context, replacing=True))


def _handler(
    context: SeriesContext, *, replacing: bool
) -> Callable[[argparse.Namespace, TextIO, TextIO], int]:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        typed = ["dramakit", "series", "plates", "replace" if replacing else "retire", args.plate]
        if replacing:
            typed.append(args.file)
        approval = Approval(command=shlex.join(typed), words=args.words, at=context.now())
        new = NewFile(Path(args.file), args.made_by) if replacing else None
        done = retire_plate(bible_in(args), args.plate, approval, new)
        if done.successor is None:
            out.write(f"retired the plate {done.plate}\n")
        else:
            out.write(
                f"retired the plate {done.plate} and recorded {done.successor} in its place\n"
            )
        return EXIT_OK

    return handle
