"""A song analysis held to the song of a package: the `brief.song` fields it measured, given only
when its song is the file the package plays and every measure lies inside that song."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from dramakit.contract_schema import bundled_contract, pinned_version
from dramakit.errors import DramaError
from dramakit.footage_files import Unhashable, digest_of
from dramakit.jsondata import as_list, as_number, as_text
from dramakit.package import Song, VocalSpan
from dramakit.strict_json import StrictJsonError, read_json_file
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)

CONTRACT: Final = "song-analysis"
# A file with many breaks is mended in rounds; the first three say what is wrong with it.
_SHOWN_BREAKS: Final = 3
# 0.2.0 only added the hits, so an analysis of 0.1.x is held to the contract as if written in it.
_LIFTED: Final = "0.1."


class SongAnalysisError(DramaError):
    """A song analysis cannot be read, breaks its contract, or does not fit the package's song."""


@dataclass(frozen=True)
class SongAnalysis:
    """What one analysis measured; a measure it did not make is None, unlike an empty one."""

    source: Path
    sha256: str
    vocal_activity: tuple[VocalSpan, ...] | None
    downbeats_s: tuple[float, ...] | None
    # The strongest accents; None for an analysis of 0.1 or one that did not rank the bars.
    hits_s: tuple[float, ...] | None = None

    def brief_fields(self, song: Song, song_sha256: str) -> dict[str, object]:
        """The `brief.song` fields this analysis gives the song whose file has `song_sha256`."""
        if song_sha256 != self.sha256:
            raise SongAnalysisError(
                f"the song analysis {self.source} measured the song with sha256 {self.sha256}, "
                f"and brief.song.file {song.file} has sha256 {song_sha256}; analyse that file"
            )
        self._inside(song.length_s)
        fields: dict[str, object] = {}
        if self.vocal_activity is not None:
            fields["vocal_activity"] = [
                {"from_s": span.from_s, "to_s": span.to_s} for span in self.vocal_activity
            ]
        if self.downbeats_s is not None:
            fields["downbeats_s"] = list(self.downbeats_s)
        if self.hits_s is not None:
            fields["hits_s"] = list(self.hits_s)
        LOG.info(
            "%s: %s sung stretch(es), %s downbeat(s) for %s",
            self.source,
            "no" if self.vocal_activity is None else len(self.vocal_activity),
            "no" if self.downbeats_s is None else len(self.downbeats_s),
            song.file,
        )
        return fields

    def _inside(self, length_s: float) -> None:
        # The writer checks the order of the measures; only the reader knows how long the song is.
        spans = enumerate(self.vocal_activity or ())
        ends = [(f"vocal_activity[{index}].to_s", span.to_s) for index, span in spans]
        ends += [(f"downbeats_s[{index}]", at) for index, at in enumerate(self.downbeats_s or ())]
        ends += [(f"hits_s[{index}]", at) for index, at in enumerate(self.hits_s or ())]
        for where, at in ends:
            if at > length_s + EPSILON:
                raise SongAnalysisError(
                    f"the song analysis {self.source}: {where} is {at:g} s, past the "
                    f"{length_s:g} s of the song in brief.song.length_s"
                )


def read_song_analysis(path: Path) -> SongAnalysis:
    """Reads a song analysis (`ffkit beats`, `dvr-analyze-music --out`) held to its contract."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {path!r}")
    try:
        document = read_json_file(path, "the song analysis")
    except (StrictJsonError, OSError) as error:
        raise SongAnalysisError(str(error)) from error
    breaks = bundled_contract(CONTRACT).validate(_as_current(document))
    if breaks:
        shown = "; ".join(f"{each.path or '$'} {each.message}" for each in breaks[:_SHOWN_BREAKS])
        more = len(breaks) - _SHOWN_BREAKS
        raise SongAnalysisError(
            f"the song analysis {path} breaks the {CONTRACT} contract: {shown}"
            + (f"; and {more} more" if more > 0 else "")
        )
    # The contract makes the document an object, with every member below of its stated type.
    fields = cast(dict[str, object], document)
    song = cast(dict[str, object], fields["song"])
    return SongAnalysis(
        path,
        as_text(song["sha256"], "song.sha256"),
        _spans(fields["vocal_activity"]) if "vocal_activity" in fields else None,
        _seconds(fields["downbeats_s"], "downbeats_s") if "downbeats_s" in fields else None,
        _seconds(fields["hits_s"], "hits_s") if "hits_s" in fields else None,
    )


def _as_current(document: object) -> object:
    if not isinstance(document, dict):
        return document
    version = document.get("contract_version")
    if isinstance(version, str) and version.startswith(_LIFTED):
        return {**document, "contract_version": pinned_version(CONTRACT)}
    return document


def song_digest(folder: Path, song: Song) -> str:
    """The sha256 of the song file; a relative name counts from `folder`, the package's own."""
    try:
        return digest_of(folder / song.file)
    except Unhashable as error:
        raise SongAnalysisError(f"brief.song.file {song.file} {error}") from error


def _spans(value: object) -> tuple[VocalSpan, ...]:
    spans = []
    for index, item in enumerate(as_list(value, "vocal_activity")):
        span = cast(dict[str, object], item)
        spans.append(
            VocalSpan(
                from_s=as_number(span["from_s"], f"vocal_activity[{index}].from_s"),
                to_s=as_number(span["to_s"], f"vocal_activity[{index}].to_s"),
            )
        )
    return tuple(spans)


def _seconds(value: object, name: str) -> tuple[float, ...]:
    return tuple(
        as_number(item, f"{name}[{index}]") for index, item in enumerate(as_list(value, name))
    )
