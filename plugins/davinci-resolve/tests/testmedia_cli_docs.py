"""Stand-in makers and a runner for the dvr-testmedia command line tests."""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dvrkit.strict_json import loads_strict
from dvrkit.testmedia_cli import PROG, Workshop, build_parser, execute
from dvrkit.testmedia_dataset import DatasetRecipe, WrittenDataset, WrittenFile
from dvrkit.testmedia_kinds import ClipPlan, Scale
from dvrkit.testmedia_maker import MadeClip
from dvrkit.testmedia_sheet import MadeSheet
from testmedia_fakes import facts_of, probe_document

DIGEST = "ab12cd34ef56" + "0" * 52
MISMATCH = "a.mp4 (drift) breaks its claims: the picture has 96 frames, the kind has 97"
CLIP_BYTES = 4321
SHEET_BYTES = 1234
# Not square, so that a swapped width and height shows.
SHEET_SIZE = (784, 392)

FileRows = tuple[tuple[str, int, str | None], ...]
DEFAULT_ROWS: FileRows = (("s01.mp4", 100, "plain-24n1"), ("ledger.json", 50, None))
DEFAULT_TILES = ("a.mp4", "b.mp4")


class FakeClips:
    """Stands in for ClipMaker: notes each call and answers with a clip that keeps its claims."""

    def __init__(self) -> None:
        self.calls: list[tuple[ClipPlan, Path]] = []
        self.error: BaseException | None = None

    def make(self, plan: ClipPlan, target: Path) -> MadeClip:
        self.calls.append((plan, target))
        if self.error is not None:
            raise self.error
        return MadeClip(target, plan, facts_of(probe_document(plan)), DIGEST, CLIP_BYTES)


class FakeDatasets:
    """Stands in for DatasetWriter: notes each call and answers with the rows it was given."""

    def __init__(self) -> None:
        self.calls: list[tuple[DatasetRecipe, Path, Scale]] = []
        self.error: BaseException | None = None
        self.rows: FileRows = DEFAULT_ROWS

    def write(self, recipe: DatasetRecipe, folder: Path, scale: Scale) -> WrittenDataset:
        self.calls.append((recipe, folder, scale))
        if self.error is not None:
            raise self.error
        files = tuple(WrittenFile(folder / name, size, kind) for name, size, kind in self.rows)
        return WrittenDataset(recipe.name, scale, folder, files)


class FakeSheets:
    """Stands in for SheetMaker: notes each call and answers with the tiles it was given."""

    def __init__(self) -> None:
        self.calls: list[tuple[Path, Path]] = []
        self.error: BaseException | None = None
        self.tiles: tuple[str, ...] = DEFAULT_TILES

    def make(self, source: Path, target: Path) -> MadeSheet:
        self.calls.append((source, target))
        if self.error is not None:
            raise self.error
        return MadeSheet(target, self.tiles, SHEET_SIZE, DIGEST, SHEET_BYTES)


@dataclass(frozen=True)
class Outcome:
    code: int
    out: str
    err: str

    def document(self) -> dict[str, Any]:
        loaded = loads_strict(self.out)
        assert isinstance(loaded, dict)
        return loaded


def refusal(message: str) -> Outcome:
    """What a run that could not start ends with: status two, nothing printed, the reason."""
    return Outcome(2, "", f"{PROG}: {message}\n")


@dataclass(frozen=True)
class Fakes:
    clips: FakeClips
    datasets: FakeDatasets
    sheets: FakeSheets

    @classmethod
    def fresh(cls) -> Fakes:
        return cls(FakeClips(), FakeDatasets(), FakeSheets())

    @property
    def workshop(self) -> Workshop:
        return Workshop(self.clips, self.datasets, self.sheets)

    @property
    def untouched(self) -> bool:
        return not (self.clips.calls or self.datasets.calls or self.sheets.calls)

    def run(self, argv: Sequence[str]) -> Outcome:
        """Runs a command line against the fakes and returns the status and both streams."""
        out, err = io.StringIO(), io.StringIO()
        code = execute(build_parser().parse_args(argv), out, err, self.workshop)
        return Outcome(code, out.getvalue(), err.getvalue())
