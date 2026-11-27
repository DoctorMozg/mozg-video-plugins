"""Viewer boards: a synthetic film made from a package example, and copies of it with one narration
line's words removed from the transcript. The key comes from `dramakit viewer key`; the sheets are
plain generated frames, so no master or model is needed to build a board."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dramakit.app import main
from judge_scoring import Finding, Plant, PlantKind, Run
from PIL import Image

LOG = logging.getLogger(__name__)

PLUGIN = Path(__file__).resolve().parents[2]
BOARD = PLUGIN / "tests" / "calibration" / "viewer_plants.json"
EXAMPLES = PLUGIN.parents[1] / "contracts" / "production-package" / "examples"
SHEET_COLUMNS, SHEET_ROWS = 4, 3
# One frame a second, as `ffkit viewing` cuts them.
SHEET_SECONDS = SHEET_COLUMNS * SHEET_ROWS
MISSED = ("missed_by_narration", "missed_everywhere")

Json = dict[str, Any]


class ViewerBoardError(ValueError):
    """The board file or a plant of it cannot be applied as written."""


@dataclass(frozen=True)
class Line:
    id: str
    start_s: float
    end_s: float
    text: str
    probe: str | None


@dataclass(frozen=True)
class ViewerPlant:
    board: str
    remove: str
    missed: tuple[str, ...]


@dataclass(frozen=True)
class ViewerBoard:
    package: str
    duration_s: float
    lines: tuple[Line, ...]
    plants: tuple[ViewerPlant, ...]

    def line(self, line_id: str) -> Line:
        found = [each for each in self.lines if each.id == line_id]
        if not found:
            raise ViewerBoardError(f"the board has no line {line_id!r}")
        return found[0]


@dataclass(frozen=True)
class BuiltBoard:
    """One film on disk: the key stays outside `round`, which is all a viewer is shown."""

    name: str
    key: Path
    viewing: Path
    plant: ViewerPlant | None


def load_board(path: Path = BOARD) -> ViewerBoard:
    document = json.loads(path.read_text(encoding="utf-8"))
    lines = tuple(
        Line(each["id"], each["start_s"], each["end_s"], each["text"], each["probe"])
        for each in document["lines"]
    )
    plants = tuple(
        ViewerPlant(each["board"], each["remove"], tuple(each["missed"]))
        for each in document["plants"]
    )
    board = ViewerBoard(document["package"], document["duration_s"], lines, plants)
    for plant in plants:
        removed = board.line(plant.remove)
        if removed.probe is None or plant.missed != (removed.probe,):
            raise ViewerBoardError(
                f"plant {plant.board} removes {plant.remove} but names {plant.missed}"
            )
    return board


def words_of(line: Line) -> list[Json]:
    """The words of a line with times spread evenly over its window, as a stand-in for whisper."""
    texts = line.text.split()
    step = (line.end_s - line.start_s) / len(texts)
    return [
        {
            "word": text,
            "start_s": round(line.start_s + index * step, 3),
            "end_s": round(line.start_s + (index + 1) * step, 3),
            "probability": 0.95,
        }
        for index, text in enumerate(texts)
    ]


def viewing_document(board: ViewerBoard, plant: ViewerPlant | None) -> Json:
    """A film-viewing document; the plant's line is silent."""
    skipped = None if plant is None else plant.remove
    words = [word for line in board.lines if line.id != skipped for word in words_of(line)]
    sheets = []
    seconds = int(board.duration_s)
    for number, first in enumerate(range(0, seconds, SHEET_SECONDS), start=1):
        last = min(first + SHEET_SECONDS, seconds)
        sheets.append(
            {
                "file": f"sheets/sheet-{number:02d}.jpg",
                "start_s": float(first),
                "end_s": float(last),
                "columns": SHEET_COLUMNS,
                "rows": SHEET_ROWS,
                "frames": [each + 0.5 for each in range(first, last)],
            }
        )
    return {
        "contract_version": "1.0.0",
        "film": {
            "file": f"master/{board.package}.mp4",
            "sha256": "0" * 64,
            "duration_s": board.duration_s,
        },
        "transcript": {
            "source": "mix",
            "language": "en",
            "model": "synthetic board",
            "words": words,
        },
        "sheets": sheets,
        "made_by": {"tool": "viewer board", "version": "0.0.0"},
        "made_at": "2026-11-21T00:00:00Z",
    }


def _write_sheet(path: Path) -> None:
    """A plain grey frame: the board tests the transcript, and a sheet only has to exist."""
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.BytesIO()
    Image.new("RGB", (96, 54), (90, 90, 96)).save(buffer, "JPEG")
    path.write_bytes(buffer.getvalue())


def run_viewer(*argv: str | Path) -> str:
    out, err = io.StringIO(), io.StringIO()
    status = main(["viewer", *(str(each) for each in argv)], out, err)
    # Status 1 of `gate` is a result (a meaning is not carried); only 2 refuses.
    if status not in (0, 1):
        raise ViewerBoardError(f"dramakit viewer {argv[0]} exited {status}: {err.getvalue()}")
    return out.getvalue()


def package_copy(board: ViewerBoard, folder: Path) -> Path:
    """The example with both beats carried by the narration, so a lost line is a real failure."""
    document = json.loads((EXAMPLES / f"{board.package}.json").read_text(encoding="utf-8"))
    for beat in document["script"]["beats"]:
        beat["carried_by"] = "narration"
    target = folder / f"{board.package}.json"
    target.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return target


def build_film(board: ViewerBoard, plant: ViewerPlant | None, folder: Path) -> BuiltBoard:
    """Writes key.json and viewing/ for the clean film or one plant under `folder`."""
    name = "clean" if plant is None else plant.board
    film = folder / name
    film.mkdir(parents=True)
    package = package_copy(board, film)
    key = film / "key.json"
    run_viewer("key", package, "--out", key)
    viewing = film / "viewing" / "viewing.json"
    viewing.parent.mkdir()
    viewing.write_text(json.dumps(viewing_document(board, plant), indent=2), encoding="utf-8")
    for sheet in json.loads(viewing.read_text())["sheets"]:
        _write_sheet(viewing.parent / sheet["file"])
    LOG.info("viewer board film %s built under %s", name, film)
    return BuiltBoard(name, key, viewing, plant)


def scoring_boards(board: ViewerBoard) -> dict[str, tuple[Plant, ...]]:
    """The planted misses in the shape judge_scoring reads: a probe id stands for a rule."""
    return {
        each.board: tuple(Plant(probe, "", PlantKind.DEFECT) for probe in each.missed)
        for each in board.plants
    }


def run_of(board: str | None, report: Mapping[str, Any]) -> Run:
    """A gate report as a scored run: the meanings marked missed are the kept findings."""
    kept = tuple(Finding(each["id"], "") for each in report["probes"] if each["verdict"] in MISSED)
    return Run(board, kept, 0, {each["id"]: _result(each) for each in report["probes"]})


def _result(probe: Mapping[str, Any]) -> str:
    return "finding" if probe["verdict"] in MISSED else "holds"


def verdicts(report: Mapping[str, Any]) -> dict[str, str]:
    return {each["id"]: each["verdict"] for each in report["probes"]}


def planted_outcomes(
    runs: Sequence[tuple[ViewerPlant | None, Mapping[str, Any]]],
) -> tuple[int, int, int, int]:
    """Hits and trials of the planted misses, then false alarms and trials of the clean meanings.

    A clean meaning is every probe of the clean film plus every probe a plant did not remove.
    """
    hits = trials = alarms = clean = 0
    for plant, report in runs:
        planted = set(plant.missed) if plant else set()
        for each in report["probes"]:
            marked = each["verdict"] in MISSED
            if each["id"] in planted:
                trials += 1
                hits += marked
            else:
                clean += 1
                alarms += marked
    return hits, trials, alarms, clean
