"""The folders of a viewer round: what each blind arm may read of the film, and never the key."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dramakit.atomic_write import write_text_atomically
from dramakit.errors import DramaError
from dramakit.jsondata import as_list, as_object, as_text
from dramakit.review_files import make_folder
from dramakit.strict_json import StrictJsonError, read_json_file
from dramakit.viewer_answer import ARMS
from dramakit.viewer_key import KINDS
from dramakit.viewer_viewing import Sheet, Viewing, Word

LOG = logging.getLogger(__name__)

# A pause this long ends a phrase, so a transcript line is one breath of the film.
PHRASE_GAP_S: Final = 0.6
DEFAULT_NARRATION_RUNS: Final = 5
_NO_SPEECH = "(no speech was heard in the film)"


class RoundError(DramaError):
    """A key cannot be read, or a round folder cannot be written."""


@dataclass(frozen=True)
class Question:
    id: str
    text: str


@dataclass(frozen=True)
class ViewerKey:
    open: tuple[Question, ...]
    probes: tuple[Question, ...]


@dataclass(frozen=True)
class RoundParams:
    narration_runs: int = DEFAULT_NARRATION_RUNS


def read_key(path: Path) -> ViewerKey:
    """Reads the ids and questions of a key.json; answers and beats are not loaded."""
    try:
        document = read_json_file(path, "the key")
        fields = as_object(
            document,
            "the key",
            ("package_id", "package_sha256", "outcome", "open", "probes"),
        )
        opened = tuple(_question(item, "open") for item in as_list(fields["open"], "open"))
        probes = tuple(_question(item, "probes") for item in as_list(fields["probes"], "probes"))
    except (StrictJsonError, ValueError, OSError) as error:
        raise RoundError(f"key {path}: {error}") from error
    ids = [each.id for each in (*opened, *probes)]
    duplicate = next((each for each in ids if ids.count(each) > 1), None)
    if duplicate is not None:
        raise RoundError(f"key {path}: the id {duplicate} is used twice")
    if not opened or not probes:
        raise RoundError(f"key {path}: it holds no open questions or no probes")
    return ViewerKey(opened, probes)


def _question(item: object, where: str) -> Question:
    if isinstance(item, dict) and "kind" in item and item["kind"] not in KINDS:
        raise ValueError(f"{where}: kind {item['kind']!r} is not one of {list(KINDS)}")
    fields = as_object(
        item,
        where,
        ("id", "question"),
        ("kind", "answer", "beat_id", "carried_by", "parent"),
    )
    ident, text = as_text(fields["id"], f"{where} id"), as_text(fields["question"], f"{where} text")
    if not ident or not text.strip():
        raise ValueError(f"{where}: an id and a question must not be empty")
    return Question(ident, text)


def clock(seconds: float) -> str:
    """mm:ss.s, rounded to a tenth first so that 59.96 reads 01:00.0."""
    tenths = round(seconds * 10)
    return f"{tenths // 600:02d}:{(tenths % 600) / 10:04.1f}"


def transcript_lines(words: tuple[Word, ...]) -> list[str]:
    """One `[mm:ss.s] words` line for each phrase; a gap of 0.6 s or more starts a new one."""
    lines: list[str] = []
    phrase: list[Word] = []
    for word in words:
        if phrase and word.start_s - phrase[-1].end_s >= PHRASE_GAP_S:
            lines.append(_line(phrase))
            phrase = []
        phrase.append(word)
    if phrase:
        lines.append(_line(phrase))
    return lines


def _line(phrase: list[Word]) -> str:
    return f"[{clock(phrase[0].start_s)}] " + " ".join(each.text for each in phrase)


def sheets_text(sheets: tuple[Sheet, ...]) -> str:
    # Times are mm:ss.s like the transcript, the style the gate reads a frame time in.
    lines = [
        "# Contact sheets of the picture: each sheet with the time range it covers, then the time "
        "of the frame in each cell, left to right and then top to bottom."
    ]
    for sheet in sheets:
        lines.append(
            f"sheets/{sheet.file.name}  {clock(sheet.start_s)}-{clock(sheet.end_s)}  "
            f"{sheet.columns} columns by {sheet.rows} rows"
        )
        lines.append("  cells: " + " ".join(clock(at) for at in sheet.frames_s))
    return "\n".join(lines) + "\n"


def _questions_file(title: str, questions: tuple[Question, ...]) -> str:
    return "\n".join([title, *(f"{each.id}: {each.text}" for each in questions)]) + "\n"


class RoundWriter:
    """Writes the three arm folders of a round from a key and a viewing."""

    def __init__(self, key: ViewerKey, viewing: Viewing, round_dir: Path) -> None:
        self._key = key
        self._viewing = viewing
        self._dir = round_dir

    def write(self) -> None:
        taken = [arm for arm in ARMS if (self._dir / arm).exists()]
        if taken:
            raise RoundError(f"{self._dir}: the arm folders {taken} exist; use a new round folder")
        names = [each.file.name for each in self._viewing.sheets]
        repeated = next((each for each in names if names.count(each) > 1), None)
        if repeated is not None:
            raise RoundError(
                f"two sheets of the viewing are named {repeated}; sheets are copied flat"
            )
        missing = [str(each.file) for each in self._viewing.sheets if not each.file.is_file()]
        if missing:
            raise RoundError(f"sheet files of the viewing are missing: {missing}")
        make_folder(self._dir)
        self._write_narration()
        self._write_full()
        self._write_control()
        LOG.info("wrote viewer round %s", self._dir)

    def _text(self, arm: str, name: str, text: str) -> None:
        make_folder(self._dir / arm)
        write_text_atomically(self._dir / arm / name, text)

    def _transcript(self, arm: str, header: str) -> None:
        lines = transcript_lines(self._viewing.words) or [_NO_SPEECH]
        self._text(arm, "transcript.txt", "\n".join([header, *lines]) + "\n")

    def _questions(self, arm: str, evidence: str) -> None:
        title = f"# {arm.capitalize()} arm, {{part}}: answer from {evidence}."
        if arm != "control":
            self._text(
                arm, "open.md", _questions_file(title.format(part="open questions"), self._key.open)
            )
        self._text(
            arm,
            "probes.md",
            _questions_file(title.format(part="probe questions"), self._key.probes),
        )

    def _write_narration(self) -> None:
        self._transcript(
            "narration",
            "# Narration arm: the words heard in the film, one line for each phrase, with its time "
            "in minutes and seconds. There is no picture.",
        )
        self._questions("narration", "transcript.txt alone")

    def _write_full(self) -> None:
        self._transcript(
            "full",
            "# Full arm: the words heard in the film with their times, and the contact sheets "
            "of the picture listed in sheets.txt.",
        )
        make_folder(self._dir / "full" / "sheets")
        for sheet in self._viewing.sheets:
            shutil.copyfile(sheet.file, self._dir / "full" / "sheets" / sheet.file.name)
        self._text("full", "sheets.txt", sheets_text(self._viewing.sheets))
        self._questions("full", "transcript.txt and the sheets")

    def _write_control(self) -> None:
        self._text(
            "control",
            "probes.md",
            _questions_file(
                "# Control arm, probe questions: no film is in this folder; answer from the "
                "question alone, or cannot_tell.",
                self._key.probes,
            ),
        )


def dispatch_order(round_dir: Path, params: RoundParams) -> list[str]:
    """The `next:` lines: in each arm, run k opens then probes, with the file each saves to."""
    lines = []
    for arm, runs in (("narration", params.narration_runs), ("full", 1), ("control", 1)):
        steps = []
        for run in range(1, runs + 1):
            if arm != "control":
                steps.append(f"open run {run} -> {round_dir / arm / f'open.run{run}.answer.json'}")
            steps.append(f"probes run {run} -> {round_dir / arm / f'probes.run{run}.answer.json'}")
        lines.append(f"next: {arm}: " + "; ".join(steps))
    return lines
