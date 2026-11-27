"""Films, plans and QC reports for the review page tests: each call builds files that are valid."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from conform_model_docs import (
    bed_stem,
    gap_segment,
    insert_file,
    insert_placement,
    make_plan,
    manifest_ref,
    music_track,
    picture_file,
    shot_segment,
    sound_file,
)
from dvrkit.conform_model import ConformPlan
from dvrkit.review_page_build import Section, SectionBuilder, SectionSources
from dvrkit.review_page_io import ReviewFolder
from manifest_docs import Doc, insert, manifest, shot, write_media

FILM_NAME = "MyFilm"
# 2027-01-15T08:00:00Z, the moment every test document is written at.
NOW = 1_800_000_000.0
WRITER = "dvrkit test"
# The head that ReviewFolder.write puts before the JSON, and the tail after it.
DATA_HEAD = "window.REVIEW_DATA.resolve = "
PLATFORM_CHECKS = ("container", "video", "gop", "color", "audio", "decode", "loudness", "size")


@dataclass(frozen=True)
class Film:
    """A film folder with its manifest in drama/ and its files in media/."""

    folder: Path
    manifest: Path

    @property
    def review(self) -> Path:
        return self.folder / "review"

    def media(self, name: str) -> Path:
        return self.folder / "media" / name

    def data_text(self, section: str = "resolve") -> str:
        return (self.review / "data" / f"{section}.js").read_text(encoding="utf-8")

    def section(self, section: str = "resolve") -> dict[str, Any]:
        """The document that the data file of a section holds, read back as JSON."""
        text = self.data_text(section)
        body = text.split(f"window.REVIEW_DATA.{section} = ", 1)[1]
        document: dict[str, Any] = json.loads(body.rstrip().removesuffix(";"))
        return document


def ready(shot_id: str, order: int, **fields: object) -> Doc:
    """A shot of 4 s whose take is at media/<shot_id>.mov, as the manifest in drama/ names it."""
    return shot(shot_id, order, **{"status": "ok", "file": f"../media/{shot_id}.mov", **fields})


def ready_insert(shot_id: str, order: int, over: str, at_s: float = 0, **fields: object) -> Doc:
    """An insert of 1 s whose take is at media/<shot_id>.mov."""
    return insert(
        shot_id, order, over, at_s, **{"status": "ok", "file": f"../media/{shot_id}.mov", **fields}
    )


def write_json(path: Path, document: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def make_film(root: Path, shots: list[Doc] | None = None, **manifest_fields: object) -> Film:
    """The folder `MyFilm` under `root` with a manifest that names it and a file for each shot
    that has a take; the default film has one ready shot and one still planned.
    """
    folder = root / FILM_NAME
    (folder / "drama").mkdir(parents=True, exist_ok=True)
    entries = [ready("s01", 1), shot("s02", 2)] if shots is None else shots
    document = manifest(entries, **manifest_fields)  # type: ignore[arg-type]
    document["film_folder"] = ".."
    for entry in entries:
        take = entry.get("file")
        if isinstance(take, str) and entry.get("status") == "ok":
            write_media(folder / "drama", take)
    return Film(folder, write_json(folder / "drama" / "manifest.json", document))


def plan_for(film: Film, **changes: Any) -> ConformPlan:  # noqa: ANN401
    """The plan `make_plan` describes (s01 placed, s02 a gap, a bed on A2) for the files of
    `film`, which are written.
    """
    for name in ("s01.mov", "bed.wav"):
        write_media(film.folder, f"media/{name}")
    fields: dict[str, Any] = {
        "manifest": manifest_ref(manifest_id="demo"),
        "media": (
            picture_file(path=str(film.media("s01.mov"))),
            sound_file(path=str(film.media("bed.wav"))),
        ),
        "segments": (shot_segment(), gap_segment()),
        "audio_tracks": (music_track(),),
        "stems": (bed_stem(),),
    }
    return make_plan(**{**fields, **changes})


def plan_with_insert(film: Film, **changes: Any) -> ConformPlan:  # noqa: ANN401
    """`plan_for` with insert i01 on V2 over s01, 1 s after its start, for 2 s, picture only."""
    write_media(film.folder, "media/i01.mov")
    fields: dict[str, Any] = {
        "media": (
            picture_file(path=str(film.media("s01.mov"))),
            sound_file(path=str(film.media("bed.wav"))),
            insert_file(path=str(film.media("i01.mov"))),
        ),
        "inserts": (insert_placement(),),
    }
    return plan_for(film, **{**fields, **changes})


def write_plan(film: Film, plan: ConformPlan, name: str = "conform_plan.json") -> Path:
    path = film.folder / "resolve" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(plan.to_json(), encoding="utf-8")
    return path


def check_doc(check_id: str, level: str = "pass", message: str | None = None) -> Doc:
    """One entry of the `checks` of a platform report, with one finding of that level."""
    text = message or f"{check_id} is as the platform wants it"
    finding: Doc = {
        "level": level,
        "code": f"{check_id}.{level}",
        "message": text,
        "measured": None,
        "wanted": None,
        "sources": [],
    }
    return {"id": check_id, "level": level, "not_stated": [], "findings": [finding]}


def qc_report(
    render: Path, levels: dict[str, str] | None = None, problems: list[str] | None = None
) -> Doc:
    """The platform report as dvr-deliver keeps it as JSON: eight checks, the named ones not
    passing, and the problems of the delivery's own QC.
    """
    named = levels or {}
    return {
        "platform": "tiktok",
        "ok": not named and not problems,
        "file": str(render),
        "problems": problems or [],
        "checks": [check_doc(each, named.get(each, "pass")) for each in PLATFORM_CHECKS],
        "warnings": [],
    }


def write_render(film: Film, name: str = "cut.mp4") -> Path:
    """A render in delivery/; it is only a file, since the page does not open it."""
    path = film.folder / "delivery" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"mp4")
    return path


def section_of(
    film: Film,
    plan: ConformPlan | None = None,
    render: Path | None = None,
    qc: dict[str, Any] | None = None,
) -> Section:
    """The section for `film` made as the command makes it, the plan and the QC report written
    to their places first; the same clock and writer every time, so documents compare.
    """
    builder = SectionBuilder(ReviewFolder.of_film(film.folder), lambda: NOW, WRITER)
    plan_file = None if plan is None else write_plan(film, plan)
    qc_file = None if qc is None else write_json(film.folder / "delivery" / "cut_qc.json", qc)
    return builder.build(SectionSources(film.manifest, plan_file, render, qc_file))


def document_of(section: Section) -> dict[str, Any]:
    """The document of a section as the plain JSON it is, for a test to read member by member."""
    return section.document


def needs_of(section: Section) -> list[dict[str, Any]]:
    needs: list[dict[str, Any]] = document_of(section)["needs"]
    return needs


def track_names(section: Section) -> list[str]:
    tracks: list[dict[str, Any]] = document_of(section)["timeline"]["tracks"]
    return [track["name"] for track in tracks]


def track_of(section: Section, name: str) -> dict[str, Any]:
    """The track of the document with this name; a missing one fails with the names it has."""
    tracks: list[dict[str, Any]] = document_of(section)["timeline"]["tracks"]
    for track in tracks:
        if track["name"] == name:
            return track
    raise AssertionError(f"no track {name}, only {track_names(section)}")
