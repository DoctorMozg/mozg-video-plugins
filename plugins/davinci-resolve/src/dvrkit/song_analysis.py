"""Writes a song-analysis file: where the voice sings, the beats and the hardest-hitting bars. The
beats and hits are not measured here: they are read from the file `ffkit beats` writes."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

from dvrkit.cli_io import FileTooLargeError, read_capped_text
from dvrkit.manifest import strict_validator
from dvrkit.optional import require_package
from dvrkit.paths import DATA_DIR
from dvrkit.report import and_more, clipped, quoted
from dvrkit.strict_json import RepeatedKeyError, loads_strict
from dvrkit.validate import is_number
from dvrkit.weights import file_sha256

LOG = logging.getLogger(__name__)

SCHEMA_PATH = DATA_DIR / "contracts" / "song-analysis.schema.json"
VocalSource = Literal["stem", "separated"]
SHOWN_PROBLEMS = 5


class SongAnalysisRefused(ValueError):
    """The document breaks its contract, so no file was written; `problems` says where."""

    def __init__(self, problems: Sequence[str]) -> None:
        listed = "; ".join(problems[:SHOWN_PROBLEMS])
        super().__init__(
            f"the song analysis breaks its contract: {listed}"
            f"{and_more(len(problems), min(len(problems), SHOWN_PROBLEMS))}"
        )
        self.problems = tuple(problems)


@dataclass(frozen=True)
class Tool:
    """What made one measure; a model also names the sha256 of the weights it ran with."""

    name: str
    version: str
    weights_sha256: str | None = None

    def as_dict(self) -> dict[str, object]:
        found: dict[str, object] = {"name": self.name, "version": self.version}
        if self.weights_sha256 is not None:
            found["weights_sha256"] = self.weights_sha256
        return found


@dataclass(frozen=True)
class VocalMap:
    """Where the voice sings, the stem it was heard in, and what found the spans."""

    source: VocalSource
    spans: tuple[tuple[float, float], ...]
    rule: Tool
    separation: Tool | None = None


@dataclass(frozen=True)
class BeatGrid:
    """The beats, the first beat of each bar, and the model that found both."""

    beats_s: tuple[float, ...]
    downbeats_s: tuple[float, ...]
    model: Tool


@dataclass(frozen=True)
class HitMap:
    """The downbeats with the strongest accents, the share of bars kept, and what ranked them."""

    hits_s: tuple[float, ...]
    share: float
    rule: Tool


@dataclass(frozen=True)
class SongAnalysis:
    """The measures of one song, tied to its bytes by their sha256."""

    song_file: str
    song_sha256: str
    vocals: VocalMap | None = None
    beats: BeatGrid | None = None
    hits: HitMap | None = None

    @classmethod
    def of_song(
        cls,
        song: Path,
        vocals: VocalMap | None = None,
        beats: BeatGrid | None = None,
        hits: HitMap | None = None,
    ) -> SongAnalysis:
        """The measures tied to the song's bytes, its file named as the command was given it."""
        return cls(str(song), file_sha256(song), vocals, beats, hits)

    def document(self, version: str) -> dict[str, object]:
        """The contract document, keys in the order of the schema."""
        document: dict[str, object] = {
            "contract_version": version,
            "song": {"file": self.song_file, "sha256": self.song_sha256},
        }
        method: dict[str, object] = {}
        if self.vocals is not None:
            document["vocal_source"] = self.vocals.source
            document["vocal_activity"] = [
                {"from_s": start, "to_s": end} for start, end in self.vocals.spans
            ]
            method["vocal_activity"] = self.vocals.rule.as_dict()
            if self.vocals.separation is not None:
                method["separation"] = self.vocals.separation.as_dict()
        if self.beats is not None:
            document["beats_s"] = list(self.beats.beats_s)
            document["downbeats_s"] = list(self.beats.downbeats_s)
            method["beats"] = self.beats.model.as_dict()
        if self.hits is not None:
            document["hits_s"] = list(self.hits.hits_s)
            document["hits_share"] = self.hits.share
            method["hits"] = self.hits.rule.as_dict()
        document["method"] = method
        return document


def _place(path: Iterable[object]) -> str:
    parts = [str(part) for part in path]
    return "/" + "/".join(parts) if parts else "(document)"


def _span_problems(spans: object) -> list[str]:
    if not isinstance(spans, list):
        return []
    found: list[str] = []
    last_end: float | None = None
    for index, span in enumerate(spans):
        start = span.get("from_s") if isinstance(span, Mapping) else None
        end = span.get("to_s") if isinstance(span, Mapping) else None
        if not (is_number(start) and is_number(end)):
            found.append(f"/vocal_activity/{index}: from_s and to_s must be finite numbers")
            continue
        if end <= start:
            found.append(f"/vocal_activity/{index}: ends at {end:g} s, not after its start")
        if last_end is not None and start < last_end:
            found.append(
                f"/vocal_activity/{index}: starts at {start:g} s, before the span before it "
                f"ends at {last_end:g} s"
            )
        last_end = end
    return found


def _rise_problems(name: str, times: object) -> list[str]:
    if not isinstance(times, list):
        return []
    found: list[str] = []
    for index, time in enumerate(times):
        if not is_number(time):
            found.append(f"/{name}/{index}: {quoted(time)} is not a finite number")
        elif index and is_number(times[index - 1]) and time <= times[index - 1]:
            found.append(f"/{name}/{index}: {time:g} s does not come after {times[index - 1]:g} s")
    return found


def _hit_problems(hits: object, downbeats: object) -> list[str]:
    if not isinstance(hits, list) or not isinstance(downbeats, list):
        return []
    return [
        f"/hits_s/{index}: {hit:g} s is not a downbeat"
        for index, hit in enumerate(hits)
        if is_number(hit) and hit not in downbeats
    ]


class SongAnalysisSchema:
    """The bundled song-analysis schema, and the order rules it cannot state."""

    def __init__(self, schema: Mapping[str, object]) -> None:
        if not isinstance(schema, Mapping):
            raise ValueError(f"schema must be a JSON object, got {quoted(schema)}")
        properties = schema.get("properties")
        pinned = properties.get("contract_version") if isinstance(properties, Mapping) else None
        version = pinned.get("const") if isinstance(pinned, Mapping) else None
        if not isinstance(version, str) or not version:
            raise ValueError("the schema must pin properties.contract_version to a text with const")
        self.version = version
        jsonschema = require_package("jsonschema", "checking a song analysis against its schema")
        self._validator = strict_validator(jsonschema)(schema)

    @classmethod
    def bundled(cls) -> SongAnalysisSchema:
        schema = loads_strict(SCHEMA_PATH.read_text(encoding="utf-8"))
        if not isinstance(schema, dict):
            raise ValueError(f"{SCHEMA_PATH} must hold a JSON object")
        return cls(schema)

    def problems(self, document: object) -> tuple[str, ...]:
        """Every place where `document` breaks the contract; empty when it keeps it."""
        errors = sorted(
            self._validator.iter_errors(document),
            key=lambda error: [str(part) for part in error.absolute_path],
        )
        found = [f"{_place(error.absolute_path)}: {clipped(error.message)}" for error in errors]
        if isinstance(document, Mapping):
            found += _span_problems(document.get("vocal_activity"))
            for name in ("beats_s", "downbeats_s", "hits_s"):
                found += _rise_problems(name, document.get(name))
            found += _hit_problems(document.get("hits_s"), document.get("downbeats_s"))
        return tuple(found)


def write_song_analysis(
    analysis: SongAnalysis, path: Path, schema: SongAnalysisSchema | None = None
) -> dict[str, object]:
    """Writes the document to a new file at `path` and gives it back; never over a file."""
    if not isinstance(analysis, SongAnalysis):
        raise ValueError(f"analysis must be a SongAnalysis, got {quoted(analysis)}")
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    checker = schema or SongAnalysisSchema.bundled()
    document = analysis.document(checker.version)
    problems = checker.problems(document)
    if problems:
        LOG.warning("song analysis of %s not written: %d problem(s)", path, len(problems))
        raise SongAnalysisRefused(problems)
    text = json.dumps(document, indent=2, allow_nan=False) + "\n"
    try:
        # Exclusive create, so a parallel run cannot slip in between a check and the write.
        with path.open("x", encoding="utf-8") as handle:
            handle.write(text)
    except FileExistsError as error:
        raise ValueError(
            f"{path} already exists and is never overwritten; name a new file"
        ) from error
    LOG.info("wrote the song analysis of %s to %s", analysis.song_file, path)
    return document


def _tool(found: object, where: str) -> Tool:
    if not isinstance(found, Mapping) or not isinstance(found.get("name"), str):
        raise ValueError(f"{where} must name the tool that made it, got {quoted(found)}")
    weights = found.get("weights_sha256")
    return Tool(
        found["name"],
        str(found.get("version", "unknown")),
        weights if isinstance(weights, str) else None,
    )


def read_beats_file(
    path: Path, song: Path, schema: SongAnalysisSchema | None = None
) -> tuple[BeatGrid, HitMap | None]:
    """The beats, downbeats and hits that `ffkit beats` wrote for `song`; a file that breaks the
    contract, holds no beats or was made from another song is refused."""
    try:
        text = read_capped_text(path, encoding="utf-8-sig")
    except FileTooLargeError as error:
        raise ValueError(f"{path} is larger than {error.limit} bytes") from None
    try:
        document = loads_strict(text)
    except RepeatedKeyError as error:
        raise ValueError(f"{path} repeats the key {error.key!r} inside one object") from error
    except ValueError as error:
        raise ValueError(f"{path} is not valid JSON: {error}") from error
    problems = (schema or SongAnalysisSchema.bundled()).problems(document)
    if problems:
        raise SongAnalysisRefused(problems)
    # The contract check above proved the shape, which mypy cannot follow from an object.
    document = cast("dict[str, Any]", document)
    method = document["method"]
    if "beats_s" not in document or "beats" not in method:
        raise ValueError(f"{path} holds no beats_s and downbeats_s; make it with `ffkit beats`")
    if document["song"]["sha256"] != file_sha256(song):
        raise ValueError(f"{path} was made from another song than {song}: the sha256 differs")
    grid = BeatGrid(
        tuple(document["beats_s"]),
        tuple(document["downbeats_s"]),
        _tool(method["beats"], "method.beats"),
    )
    hits = None
    if "hits_s" in document:
        hits = HitMap(
            tuple(document["hits_s"]), document["hits_share"], _tool(method["hits"], "method.hits")
        )
    LOG.info(
        "read %d beats and %d hits from %s",
        len(grid.beats_s),
        len(hits.hits_s) if hits else 0,
        path,
    )
    return grid, hits
