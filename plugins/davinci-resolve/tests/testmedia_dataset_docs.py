"""Stand-ins and checks for the dataset tests: a source that makes no video, a tiny recipe."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import jsonschema
from dvrkit.manifest import SCHEMA_PATH, ManifestChecker
from dvrkit.strict_json import loads_strict
from dvrkit.testmedia_dataset import ClipJob, DatasetWriter, IndexRow
from dvrkit.testmedia_facts import parse_facts
from dvrkit.testmedia_files import write_text_once
from dvrkit.testmedia_kinds import ClipError, ClipPlan, Scale
from dvrkit.testmedia_maker import MadeClip
from dvrkit.testmedia_registry import dataset_named
from testmedia_fakes import plan_for, probe_document, text_of

LEDGER_SCHEMA_PATH = SCHEMA_PATH.with_name("generation-ledger.schema.json")


def ledger_errors(document: object) -> list[str]:
    """What the generation-ledger schema has against a document; empty when it is valid."""
    schema = loads_strict(LEDGER_SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    return [error.message for error in validator.iter_errors(document)]


def manifest_findings(document: object) -> tuple[object, ...]:
    """What the plugin's manifest checker has against a document; empty when it is clean."""
    return ManifestChecker.bundled().check_document(document).findings


def read_document(folder: Path, name: str) -> Any:  # noqa: ANN401
    """A JSON document of a dataset folder, read the strict way the plugin reads its own."""
    return loads_strict((folder / name).read_text(encoding="utf-8"))


class DatasetShelf:
    """Writes each dataset once at the small scale; a test module shares one shelf."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._written: dict[tuple[str, str], Path] = {}

    def dataset(self, name: str, run: str = "first") -> Path:
        """The folder of the dataset; another `run` writes the same dataset again."""
        key = (name, run)
        if key not in self._written:
            target = self.folder / f"{name}-{run}"
            DatasetWriter().write(dataset_named(name), target, Scale.SMALL)
            self._written[key] = target
        return self._written[key]


class WriteRefusing:
    """Stands in for write_text_once: writes as it does, except the one file it refuses."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __call__(self, path: Path, text: str) -> None:
        if path.name == self.name:
            raise ClipError("the disk is full")
        write_text_once(path, text)


class FakeSource:
    """Stands in for ClipMaker: a few bytes per clip and the facts its kind claims.

    Every path that reaches it must lie under `root`, so a mutated writer cannot write elsewhere.
    """

    def __init__(self, root: Path) -> None:
        self.root = root
        self.ready: list[Path] = []
        self.made: list[Path] = []
        self.ready_error: Exception | None = None
        self.fail_on: str | None = None
        self.fail_with: BaseException = ClipError("ffmpeg could not make that clip")
        # A clip may claim more bytes than it holds, to reach the size limit without a big file.
        self.reported_size: int | None = None

    def _inside(self, path: Path) -> None:
        assert path.is_absolute(), f"a relative path reached the source: {path}"
        assert path == self.root or self.root in path.parents, f"outside the test folder: {path}"

    def check_ready(self, folder: Path) -> None:
        self._inside(folder)
        self.ready.append(folder)
        if self.ready_error is not None:
            raise self.ready_error

    def make(self, plan: ClipPlan, target: Path) -> MadeClip:
        self._inside(target)
        if target.name == self.fail_on:
            raise self.fail_with
        content = f"{plan.kind.name}|{plan.kind.title}|{plan.scale.value}|{plan.seconds}".encode()
        target.write_bytes(content)
        self.made.append(target)
        facts = parse_facts(text_of(probe_document(plan)), target.name)
        size = len(content) if self.reported_size is None else self.reported_size
        return MadeClip(target, plan, facts, hashlib.sha256(content).hexdigest(), size)


class StubRecipe:
    """A dataset of plain clips; the lists can be changed to build a recipe that is wrong."""

    name = "stub"
    summary = "Two plain clips and one document."

    def __init__(self) -> None:
        self.clips: list[str] = ["a.mp4", "b.mp4"]
        self.document_names: list[str] = ["docs.json"]
        self.note_lines: list[str] = ["A note under the table."]
        self.row_files: list[str | None] | None = None

    def jobs(self, scale: Scale) -> list[ClipJob]:
        return [ClipJob(name, plan_for("plain-24n1", scale)) for name in self.clips]

    def documents(self, scale: Scale, made: Mapping[str, MadeClip]) -> dict[str, object]:
        return {name: {"clips": sorted(made), "scale": scale.value} for name in self.document_names}

    def rows(self, scale: Scale) -> list[IndexRow]:
        files = self.clips if self.row_files is None else self.row_files
        return [self._row(file, number) for number, file in enumerate(files)]

    def notes(self, scale: Scale) -> Sequence[str]:
        return self.note_lines

    @staticmethod
    def _row(file: str | None, number: int) -> IndexRow:
        return IndexRow(
            shot_id=f"x{number}",
            file=file,
            tests="A plain clip",
            probe=(("warn", "colour_untagged"),),
            shot_status="ok",
            bind="ok",
            prepare="AAC sound to PCM",
            kind=None if file is None else "plain-24n1",
        )
