"""A viewer round's answers, their quotes checked against the transcripts, and the grading sheet."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dramakit.errors import DramaError
from dramakit.text import one_line

LOG = logging.getLogger(__name__)

ARMS = ("narration", "full", "control")
QUOTE_WINDOW_S = 3.0
# A sheet's last cell can sit a little past the film's last second.
FRAME_SLACK_S = 1.0
FOUND = "found"
NOT_FOUND = "not_found"
NONE = "none"

_LINE = re.compile(r"^\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)$")
_CLOCK = re.compile(r"\b(\d+):(\d{2}(?:\.\d+)?)\b")
_SECONDS = re.compile(r"\b(\d+(?:\.\d+)?)\s*s\b")
_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)


@dataclass(frozen=True)
class KeyProbe:
    id: str
    kind: str
    question: str
    answer: str
    carried_by: str | None


@dataclass(frozen=True)
class Key:
    package_id: str
    probes: dict[str, KeyProbe]
    open: dict[str, str]
    outcome: str | None


@dataclass(frozen=True)
class Evidence:
    status: str
    detail: str


@dataclass(frozen=True)
class ViewerAnswer:
    arm: str
    run: int
    part: str
    id: str
    answer: str | None
    cannot_tell: bool
    quote: str | None
    time_s: float | None
    frame_s: float | None
    evidence: Evidence

    @property
    def slot(self) -> tuple[str, str, int]:
        return (self.id, self.arm, self.run)


def load_key(path: Path) -> Key:
    document = read_json_object(path)
    try:
        probes = {
            each["id"]: KeyProbe(
                each["id"], each["kind"], each["question"], each["answer"], each.get("carried_by")
            )
            for each in document["probes"]
        }
        open_questions = {each["id"]: each["question"] for each in document["open"]}
        package_id = str(document["package_id"])
        outcome = document["outcome"]
    except (KeyError, TypeError) as error:
        raise DramaError(f"{path}: the key lacks {error}") from error
    if outcome is not None and not isinstance(outcome, str):
        raise DramaError(f"{path}: outcome must be text or null, got {outcome!r}")
    return Key(package_id, probes, open_questions, outcome)


def normalise(text: str) -> str:
    return " ".join(_NON_WORD.sub(" ", text.lower()).split())


class Transcript:
    """The `[mm:ss.s] words` lines of one arm."""

    def __init__(self, path: Path) -> None:
        self.lines: list[tuple[float, str]] = []
        for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            # `viewer view` opens each transcript with a one-line `#` heading for the viewer.
            if not raw.strip() or raw.startswith("#"):
                continue
            match = _LINE.match(raw)
            if match is None:
                raise DramaError(f"{path}:{number}: not a [mm:ss.s] transcript line: {raw!r}")
            self.lines.append((int(match[1]) * 60 + float(match[2]), match[3]))

    def contains(self, quote: str, time_s: float) -> bool:
        # A line runs until the next one starts, so a quote late in a long line is still near it;
        # joined, so a quote that crosses a pause between two lines is found too.
        ends = [at for at, _ in self.lines[1:]] + [float("inf")]
        near = [
            text
            for (at, text), end in zip(self.lines, ends, strict=True)
            if at <= time_s + QUOTE_WINDOW_S and end >= time_s - QUOTE_WINDOW_S
        ]
        wanted = normalise(quote)
        return bool(wanted) and wanted in normalise(" ".join(near))


def sheet_span(path: Path) -> tuple[float, float]:
    """The first and last time sheets.txt mentions, as `mm:ss` or `12.5s`."""
    text = path.read_text(encoding="utf-8")
    times = [int(m[1]) * 60 + float(m[2]) for m in _CLOCK.finditer(text)]
    times += [float(m[1]) for m in _SECONDS.finditer(text)]
    if not times:
        raise DramaError(f"{path}: no sheet time found, expected mm:ss or seconds with an s")
    return min(times), max(times)


class RoundReader:
    """Reads the answer files of a round folder and checks the evidence of each answer."""

    def __init__(self, folder: Path, key: Key) -> None:
        self.folder = folder
        self.key = key
        self._transcripts: dict[str, Transcript] = {}
        self._span: tuple[float, float] | None = None

    def answers(self) -> list[ViewerAnswer]:
        found: list[ViewerAnswer] = []
        for arm in ARMS:
            for file in sorted((self.folder / arm).glob("*.answer.json")):
                found.extend(self._read_file(arm, file))
        slots = [each.slot for each in found]
        for slot in sorted(set(slots)):
            if slots.count(slot) > 1:
                raise DramaError(
                    f"{self.folder}: two answers for {slot[0]} of {slot[1]} run {slot[2]}"
                )
        return found

    def _read_file(self, arm: str, file: Path) -> list[ViewerAnswer]:
        document = read_json_object(file)
        part, run = document.get("part"), document.get("run")
        if document.get("arm") != arm or part not in ("open", "probes") or not isinstance(run, int):
            raise DramaError(f"{file}: needs arm {arm}, part open or probes and an integer run")
        known = self.key.open if part == "open" else self.key.probes
        read: list[ViewerAnswer] = []
        for each in document.get("answers", []):
            if each.get("id") not in known:
                raise DramaError(f"{file}: id {each.get('id')!r} is not a {part} id of the key")
            read.append(self._answer(arm, run, part, each))
        return read

    def _answer(self, arm: str, run: int, part: str, raw: dict[str, Any]) -> ViewerAnswer:
        cannot = bool(raw.get("cannot_tell"))
        quote, time_s, frame_s = raw.get("quote"), raw.get("time_s"), raw.get("frame_s")
        if cannot:
            evidence = Evidence(NONE, "cannot tell")
        else:
            evidence = self._check(arm, quote, time_s, frame_s)
        return ViewerAnswer(
            arm, run, part, raw["id"], raw.get("answer"), cannot, quote, time_s, frame_s, evidence
        )

    def _check(
        self, arm: str, quote: str | None, time_s: float | None, frame_s: float | None
    ) -> Evidence:
        if arm == "control":
            return Evidence(NONE, "the control arm has no film")
        reasons: list[str] = []
        if quote is not None and time_s is not None:
            if self._transcript(arm).contains(quote, time_s):
                return Evidence(FOUND, f"quote found within {QUOTE_WINDOW_S:g} s of {time_s:g} s")
            reasons.append(f"quote not found within {QUOTE_WINDOW_S:g} s of {time_s:g} s")
        elif quote is not None:
            reasons.append("quote given without time_s")
        if frame_s is not None and arm == "full":
            low, high = self._sheet_span()
            if low <= frame_s <= high + FRAME_SLACK_S:
                return Evidence(FOUND, f"frame at {frame_s:g} s is on a sheet")
            reasons.append(f"frame {frame_s:g} s is outside the sheets ({low:g}-{high:g} s)")
        elif frame_s is not None:
            reasons.append("frames exist only in the full arm")
        if not reasons:
            reasons.append("no quote and no frame")
        LOG.info("evidence withdrawn: %s", "; ".join(reasons))
        return Evidence(NOT_FOUND, "; ".join(reasons))

    def _transcript(self, arm: str) -> Transcript:
        if arm not in self._transcripts:
            self._transcripts[arm] = Transcript(self.folder / arm / "transcript.txt")
        return self._transcripts[arm]

    def _sheet_span(self) -> tuple[float, float]:
        if self._span is None:
            self._span = sheet_span(self.folder / "full" / "sheets.txt")
        return self._span


def grading_sheet(key: Key, answers: list[ViewerAnswer]) -> str:
    """The sheet viewer-keeper grades from, one block for each answer."""
    lines = [
        f"# Grading sheet: {key.package_id}",
        "",
        "Mode: grade. Grade each probe answer below against its key answer.",
        "Withdrawn evidence was not found in the transcript or on the sheets: set "
        "`evidence_supports` to false for it.",
        "",
        "Open answers (O ids) are graded here too: for each, list in `covers` the ids of probes "
        "whose key meaning the open answer states. Entry shape: "
        '`{"id": "O1", "arm": "narration", "run": 1, "covers": ["P01"], "why": "..."}`. '
        "Put them in the same `grades` list.",
        _outcome_instruction(key),
        "",
        "## Probe answers",
    ]
    for each in sorted((a for a in answers if a.part == "probes"), key=_order):
        probe = key.probes[each.id]
        lines += [
            "",
            f"### {each.id} / {each.arm} / run {each.run}",
            f"- question: {probe.question}",
        ]
        lines += [f"- key answer: {probe.answer}", *_answer_lines(each)]
    lines += ["", "## Open answers", "", "Key meanings, for the `covers` lists:"]
    lines += [f"- {probe.id}: {probe.answer}" for probe in key.probes.values()]
    lines += ["", _outcome_line(key)]
    for each in sorted((a for a in answers if a.part == "open"), key=_order):
        lines += ["", f"### {each.id} / {each.arm} / run {each.run}"]
        lines += [f"- question: {key.open[each.id]}", *_answer_lines(each)]
    return "\n".join(lines) + "\n"


def _outcome_instruction(key: Key) -> str:
    if key.outcome is None:
        return "The brief names no outcome: add no `states_outcome` to any entry."
    return (
        "For each O2 entry also add `states_outcome`: true when the open answer gives the main "
        "feeling, thought or action of the brief's outcome (what the viewer should feel, think or "
        "do), shown under the open answers, in any words, on the same evidence rule; detail "
        "clauses may be missing. False when it names another point or none."
    )


def _outcome_line(key: Key) -> str:
    if key.outcome is None:
        return "Brief outcome: none, the brief names no outcome."
    return f"Brief outcome, for `states_outcome` of O2: {one_line(key.outcome)}"


def _answer_lines(each: ViewerAnswer) -> list[str]:
    if each.cannot_tell:
        return ["- viewer answer: cannot tell"]
    lines = [f"- viewer answer: {one_line(each.answer or '')}"]
    if each.quote is not None:
        lines.append(f"- quote: {one_line(each.quote)} (at {each.time_s} s)")
    if each.frame_s is not None:
        lines.append(f"- frame: {each.frame_s} s")
    status = "found" if each.evidence.status == FOUND else f"WITHDRAWN ({each.evidence.detail})"
    return [*lines, f"- evidence: {status}"]


def _order(each: ViewerAnswer) -> tuple[str, int, int]:
    return (each.id, ARMS.index(each.arm), each.run)


def read_json_object(path: Path) -> dict[str, Any]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise DramaError(f"{path}: not JSON: {error}") from error
    if not isinstance(document, dict):
        raise DramaError(f"{path}: expected a JSON object")
    return document
