"""Reads the film-viewing document that `ffkit viewing` wrote: the film's words and sheets."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from dramakit.contract_schema import bundled_contract
from dramakit.errors import DramaError
from dramakit.jsondata import as_list, as_number, as_text, as_whole
from dramakit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)

CONTRACT: Final = "film-viewing"
_SHOWN_BREAKS: Final = 3


class ViewingError(DramaError):
    """A viewing document cannot be read, or does not fit the film-viewing contract."""


@dataclass(frozen=True)
class Word:
    text: str
    start_s: float
    end_s: float


@dataclass(frozen=True)
class Sheet:
    file: Path
    start_s: float
    end_s: float
    columns: int
    rows: int
    frames_s: tuple[float, ...]


@dataclass(frozen=True)
class Viewing:
    path: Path
    duration_s: float
    words: tuple[Word, ...]
    sheets: tuple[Sheet, ...]


def read_viewing(path: Path) -> Viewing:
    """Reads a viewing document held to its contract; sheet files resolve beside the document."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {path!r}")
    try:
        document = read_json_file(path, "the viewing document")
    except (StrictJsonError, OSError) as error:
        raise ViewingError(str(error)) from error
    breaks = bundled_contract(CONTRACT).validate(document)
    if breaks:
        shown = "; ".join(f"{each.path or '$'} {each.message}" for each in breaks[:_SHOWN_BREAKS])
        more = len(breaks) - _SHOWN_BREAKS
        raise ViewingError(
            f"the viewing document {path} breaks the {CONTRACT} contract: {shown}"
            + (f"; and {more} more" if more > 0 else "")
        )
    # The contract makes the document an object, with every member below of its stated type.
    fields = cast(dict[str, object], document)
    film = cast(dict[str, object], fields["film"])
    transcript = cast(dict[str, object], fields["transcript"])
    words = tuple(_word(item) for item in as_list(transcript["words"], "transcript.words"))
    sheets = tuple(_sheet(item, path.parent) for item in as_list(fields["sheets"], "sheets"))
    LOG.info("%s: %d words, %d sheets", path, len(words), len(sheets))
    return Viewing(path, as_number(film["duration_s"], "film.duration_s"), words, sheets)


def _word(item: object) -> Word:
    fields = cast(dict[str, object], item)
    return Word(
        as_text(fields["word"], "word"),
        as_number(fields["start_s"], "start_s"),
        as_number(fields["end_s"], "end_s"),
    )


def _sheet(item: object, folder: Path) -> Sheet:
    fields = cast(dict[str, object], item)
    frames = tuple(as_number(each, "frames") for each in as_list(fields["frames"], "frames"))
    return Sheet(
        folder / as_text(fields["file"], "sheet file"),
        as_number(fields["start_s"], "start_s"),
        as_number(fields["end_s"], "end_s"),
        as_whole(fields["columns"], "columns"),
        as_whole(fields["rows"], "rows"),
        frames,
    )
