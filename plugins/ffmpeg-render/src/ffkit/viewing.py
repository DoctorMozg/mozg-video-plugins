"""`ffkit viewing`: what a blind viewer may read of a finished film, as a film-viewing document.
The words come from the final mix and the picture from timed contact sheets."""

from __future__ import annotations

import importlib
import json
import logging
import math
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import ffkit
from ffkit.captionwords import Word
from ffkit.errors import DependencyError, FfkitError
from ffkit.mediarun import ToolError, run_tool
from ffkit.probe import Prober
from ffkit.transcribe import Transcript
from ffkit.weights import file_sha256

LOG = logging.getLogger(__name__)

COLUMNS = 4
ROWS = 3
CELLS = COLUMNS * ROWS
# The longer side of one cell; a 4x3 sheet of 16:9 cells is then 1536 px wide.
CELL_PX = 384
SHEET_TIMEOUT_S = 120.0
# Whisper may end its last word a hair past the file's end; a larger overshoot is an error.
WORD_OVERSHOOT_S = 0.5
TOOL = "ffkit viewing"
SCHEMA_COPY = (
    Path(__file__).resolve().parents[2] / "data" / "contracts" / "film-viewing.schema.json"
)
DOCUMENT_NAME = "viewing.json"
SHEETS_FOLDER = "sheets"


class ViewingError(FfkitError):
    """The film cannot be viewed, or the document would break its contract."""


class Transcribing(Protocol):
    def transcribe(self, media: Path) -> Transcript: ...


def frame_times(duration_s: float) -> list[float]:
    """One frame per second, at whole seconds from 0 so that frame 0 is seen; a film under one
    second gets that one."""
    if duration_s <= 0:
        raise ViewingError(f"the film must be longer than 0 s, got {duration_s}")
    return [float(each) for each in range(math.ceil(duration_s))]


@dataclass(frozen=True)
class SheetPlan:
    number: int
    start_s: float
    end_s: float
    frames: list[float]

    @property
    def file(self) -> str:
        return f"{SHEETS_FOLDER}/sheet-{self.number:02d}.jpg"


def plan_sheets(duration_s: float) -> list[SheetPlan]:
    """Sheets that follow each other and together span the film from 0 to its end."""
    times = frame_times(duration_s)
    plans: list[SheetPlan] = []
    for index in range(0, len(times), CELLS):
        number = index // CELLS + 1
        last = index + CELLS >= len(times)
        end = duration_s if last else float(number * CELLS)
        start = float((number - 1) * CELLS)
        plans.append(SheetPlan(number, start, end, times[index : index + CELLS]))
    return plans


class ViewingSchema:
    """The bundled film-viewing schema and the checks JSON Schema cannot express."""

    def __init__(self, schema_path: Path = SCHEMA_COPY) -> None:
        try:
            jsonschema = importlib.import_module("jsonschema")
        except ModuleNotFoundError as error:
            if error.name != "jsonschema":
                raise
            raise DependencyError(
                "jsonschema is not installed, but ffkit viewing checks its document with it; "
                f"install it with: {sys.executable} -m pip install jsonschema "
                "(a --user install is not seen: ffkit runs python3 -I)"
            ) from error
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.version = str(schema["properties"]["contract_version"]["const"])
        self._validator = jsonschema.Draft202012Validator(schema)

    def validate(self, document: dict[str, Any]) -> None:
        problems = sorted(
            f"{'/'.join(str(part) for part in error.absolute_path) or 'document'}: {error.message}"
            for error in self._validator.iter_errors(document)
        )
        if problems:
            raise ViewingError(
                f"the viewing document breaks film-viewing {self.version}: "
                + "; ".join(problems[:5])
            )
        self._check_words(document)
        self._check_sheets(document)

    @staticmethod
    def _check_words(document: dict[str, Any]) -> None:
        duration = document["film"]["duration_s"]
        ahead = 0.0
        for index, word in enumerate(document["transcript"]["words"]):
            where = f"word {index} ({word['word']!r})"
            start, end = word["start_s"], word["end_s"]
            if end < start:
                raise ViewingError(f"{where} ends at {end} s before it starts at {start} s")
            if start < ahead:
                raise ViewingError(f"{where} starts at {start} s, before the one at {ahead} s")
            if end > duration:
                raise ViewingError(f"{where} ends at {end} s, past the film's {duration} s")
            ahead = start

    @staticmethod
    def _check_sheets(document: dict[str, Any]) -> None:
        duration = document["film"]["duration_s"]
        sheets = document["sheets"]
        first, last = sheets[0]["start_s"], sheets[-1]["end_s"]
        if first != 0 or not math.isclose(last, duration, abs_tol=1e-6):
            raise ViewingError(
                f"the sheets span {first} to {last} s, not the film's 0 to {duration} s"
            )
        ahead = 0.0
        for sheet in sheets:
            where = f"sheet {sheet['file']}"
            start, end, frames = sheet["start_s"], sheet["end_s"], sheet["frames"]
            if end <= start or start < ahead:
                raise ViewingError(f"{where} runs {start} to {end} s, after one to {ahead} s")
            if end > duration:
                raise ViewingError(f"{where} ends at {end} s, past the film's {duration} s")
            capacity = sheet["columns"] * sheet["rows"]
            if len(frames) > capacity:
                raise ViewingError(f"{where} holds {len(frames)} frames in {capacity} cells")
            if frames != sorted(frames) or frames[0] < start or frames[-1] > end:
                raise ViewingError(
                    f"{where} has frame times {frames} that do not rise inside {start} to {end} s"
                )
            ahead = end


class SheetMaker:
    """Draws the contact sheets of a plan with ffmpeg, one pass each, with no metadata."""

    def __init__(self, program: str = "ffmpeg") -> None:
        self._program = program

    def make(self, film: Path, plan: SheetPlan, folder: Path) -> None:
        out = folder / plan.file
        chain = (
            f"fps=1:round=up,scale={CELL_PX}:{CELL_PX}:force_original_aspect_ratio=decrease,"
            f"tile={COLUMNS}x{ROWS}:padding=2:color=black"
        )
        # After the seek, `round=up` makes slot k take the frame at the planned time plus k s; the
        # default rounding takes the last frame of the slot, almost a second late.
        argv = [self._program, "-nostdin", "-v", "error", "-n", "-ss", f"{plan.frames[0]:.3f}"]
        argv += ["-t", str(len(plan.frames)), "-i", str(film), "-an", "-sn", "-map_metadata", "-1"]
        argv += ["-vf", chain, "-frames:v", "1", "-q:v", "4", str(out)]
        LOG.debug("sheet %d: %s", plan.number, argv)
        try:
            run_tool(argv, SHEET_TIMEOUT_S)
        except ToolError as error:
            reason = error.stderr.strip()[-300:] or str(error)
            raise ViewingError(f"no contact sheet {out.name}: {reason}") from error
        if not out.is_file():
            raise ViewingError(f"no contact sheet {out.name}: ffmpeg wrote nothing")


@dataclass(frozen=True)
class Viewing:
    path: Path
    duration_s: float
    words: int
    language: str
    sheets: int


class FilmViewer:
    def __init__(
        self,
        transcriber: Transcribing,
        prober: Prober,
        schema: ViewingSchema,
        sheet_maker: SheetMaker | None = None,
    ) -> None:
        self._transcriber = transcriber
        self._prober = prober
        self._schema = schema
        self._sheets = sheet_maker or SheetMaker()

    def view(self, master: Path, out: Path) -> Viewing:
        document_path = out / DOCUMENT_NAME
        if document_path.exists():
            raise ViewingError(f"{document_path} exists; ffkit never overwrites a file")
        facts = self._prober.probe(master)
        if not facts.has_video or not facts.has_audio or not facts.duration_s:
            raise ViewingError(
                f"{master} needs a picture, a soundtrack and a length to be viewed; ffprobe found "
                f"video={facts.has_video}, audio={facts.has_audio}, duration={facts.duration_s}"
            )
        duration = facts.duration_s
        transcript = self._transcriber.transcribe(master)
        if not transcript.words:
            LOG.warning("no speech is heard in the mix of %s; the narration will be empty", master)
        plans = plan_sheets(duration)
        document: dict[str, Any] = {
            "contract_version": self._schema.version,
            "film": {"file": str(master), "sha256": file_sha256(master), "duration_s": duration},
            "transcript": {
                "source": "mix",
                "language": transcript.language,
                "model": f"faster-whisper {transcript.model} {transcript.compute_type}",
                "words": [self._word(word, duration) for word in transcript.words],
            },
            "sheets": [
                {
                    "file": plan.file,
                    "start_s": plan.start_s,
                    "end_s": plan.end_s,
                    "columns": COLUMNS,
                    "rows": ROWS,
                    "frames": plan.frames,
                }
                for plan in plans
            ],
            "made_by": {"tool": TOOL, "version": ffkit.__version__},
            "made_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        self._schema.validate(document)
        (out / SHEETS_FOLDER).mkdir(parents=True, exist_ok=True)
        for plan in plans:
            self._sheets.make(master, plan, out)
        with open(document_path, "x", encoding="utf-8") as handle:
            json.dump(document, handle, indent=1, ensure_ascii=False)
            handle.write("\n")
        LOG.info(
            "%d words and %d sheets for %.1f s written to %s",
            len(transcript.words),
            len(plans),
            duration,
            document_path,
        )
        return Viewing(
            document_path, duration, len(transcript.words), transcript.language, len(plans)
        )

    @staticmethod
    def _word(word: Word, duration: float) -> dict[str, Any]:
        end = word.end
        if duration < end <= duration + WORD_OVERSHOOT_S:
            LOG.debug("word %r ends at %.2f s, past the end %.2f s; cut", word.text, end, duration)
            end = duration
        return {
            "word": word.text,
            "start_s": word.start,
            "end_s": end,
            "probability": word.probability,
        }
