"""Documents for the staged-check tests: the examples cut down to what a stage has written."""

from __future__ import annotations

import io
import itertools
import json
import shutil
from collections.abc import Callable, Mapping
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.catalog import Catalog
from dramakit.package import Package
from dramakit.package_loader import read_package
from dramakit.stages import needs_through, stage_named
from dramakit.subject import Subject
from shipped_docs import run_shipped

MakeDocument = Callable[..., Json]
WriteCut = Callable[..., Path]

# What each stage adds to the package file, written out here so that a test holds the code to it.
WRITES: dict[str, tuple[str, ...]] = {
    "brief": ("brief", "footage", "owner_notes"),
    "story": ("script.beats", "script.facts"),
    "bible": ("characters", "locations", "props", "assets"),
    "script": ("script.format", "script.file", "script.sha256", "script.words"),
    "shots": ("scenes", "shots", "versions"),
    "audio": ("narration", "audio_cues", "overlays"),
    "package": ("series_delta", "tail.provenance", "tail.canon"),
}

STAGE_NAMES = tuple(WRITES)

SKILLS = {
    "brief": "drama-brief",
    "story": "drama-story",
    "bible": "drama-bible",
    "script": "drama-script",
    "shots": "drama-shots",
    "audio": "drama-audio",
    "package": "drama-package",
}

# The parts a stage owns but never insists on: the word count, the facts a story may not have,
# what only an episode of a series writes, and the cut-downs only an ad may ask for.
NEVER_NEEDED = frozenset(
    {"script.words", "script.facts", "series_delta", "tail.canon", "owner_notes", "versions"}
)

# The parts of a footage piece that the invented-material stage leaves out.
CAST_PARTS = ("characters", "locations", "props", "assets")


def written_through(stage: str) -> list[str]:
    """The paths that `stage` and the stages before it write."""
    last = STAGE_NAMES.index(stage)
    return [path for name in STAGE_NAMES[: last + 1] for path in WRITES[name]]


def written_after(stage: str) -> list[str]:
    """The paths that only the stages after `stage` write."""
    last = STAGE_NAMES.index(stage)
    return [path for name in STAGE_NAMES[last + 1 :] for path in WRITES[name]]


def without(document: Json, *paths: str) -> Json:
    """A copy of the document without the members at these paths (`script.beats`); one that is
    not there is left alone.
    """
    copy = deepcopy(document)
    for path in paths:
        *sections, member = path.split(".")
        owner = copy
        for name in sections:
            owner = owner.get(name, {})
        owner.pop(member, None)
    return copy


def cut(document: Json, stage: str, keep: tuple[str, ...] = ()) -> Json:
    """The document as it stands when `stage` has been written: the later parts are taken out,
    except those in `keep`, which a test leaves in to see them read.
    """
    return without(document, *(path for path in written_after(stage) if path not in keep))


def read_at(document: Json, stage: str) -> Package:
    """The document read as a package written up to `stage`, the later parts allowed to be out."""
    return read_package(document, "the package", needs=needs_through(stage_named(stage)))


def subject_at(document: Json, stage: str, catalog: Catalog) -> Subject:
    """The subject of a run up to `stage` over the document: the package read as written to that
    stage and no script read, as `dramakit check --stage` hands it to the checks.
    """
    return Subject(read_at(document, stage), None, catalog)


def staged(subject: Subject, document: Json, stage: str) -> Subject:
    """The subject with its package read from `document` as written up to `stage`; the script and
    the data stay, so a check that reads them can still be called.
    """
    return replace(subject, package=read_at(document, stage))


def drop_part(path: Path, *parts: str) -> Path:
    """Takes these parts (`script.beats`) out of the package file at `path`; gives the path."""
    document = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(without(document, *parts), indent=2), encoding="utf-8")
    return path


def run_command(*argv: str) -> tuple[int, str, str]:
    """Runs `dramakit` with the shipped rules; gives the exit status, the answer and the refusal."""
    out, err = io.StringIO(), io.StringIO()
    status = run_shipped(argv, out, err)
    return status, out.getvalue(), err.getvalue()


def check_at(path: Path, *argv: str) -> tuple[int, Json, str]:
    """Runs `dramakit check --json` on the file; the report is empty when the command refuses."""
    status, out, err = run_command("check", str(path), "--json", *argv)
    report: Json = json.loads(out) if out else {}
    return status, report, err


@pytest.fixture
def write_cut(make_document: MakeDocument, examples_dir: Path, tmp_path: Path) -> WriteCut:
    """Writes an example cut at a stage, with its Fountain script beside it, in a folder of its
    own; gives the package file. No stage writes the whole example.
    """
    folders = itertools.count()

    def write(
        stage: str | None = None,
        *,
        base: str = "harbour",
        keep: tuple[str, ...] = (),
        edits: Mapping[str, object] | None = None,
    ) -> Path:
        whole = make_document(edits, base=base)
        document = whole if stage is None else cut(whole, stage, keep)
        folder = tmp_path / f"package-{next(folders)}"
        folder.mkdir()
        # The edits may break the name of the script, but the example still has its file.
        script = make_document(base=base)["script"]["file"]
        shutil.copy(examples_dir / script, folder / script)
        path = folder / f"{whole['package_id']}.json"
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        return path

    return write
