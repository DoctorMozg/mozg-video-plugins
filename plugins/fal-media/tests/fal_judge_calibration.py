"""A recorded calibration round of the physical judge, replayed against today's question builder.

The judges' answers are recorded; the questions are built again from each request's `shows`, so a
change to the size pairs or to the decision shows up here. The model itself is not tested.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, TypeVar, cast

import pytest
from fal_judge_docs import a_clip_request, everything_passes, sheet_in, still, toy_plan
from fal_motion_docs import scan_of
from fal_motion_docs import sheet_for as take_sheet
from fal_plan_docs import Json
from falkit.judge_actions import with_prefilter
from falkit.judge_answer import Answer, check_answer
from falkit.judge_contact import ContactSheets
from falkit.judge_decision import Faults, FirstFrame, Standing, decide, flag_unchecked
from falkit.judge_files import JudgedFile
from falkit.judge_prefilter import PrefilterVerdict
from falkit.judge_render import SheetView, sheet_text
from falkit.judge_scan_render import scan_lines
from falkit.judge_sheet import Sheet
from falkit.judge_take_scan import scan_from_document
from falkit.media_kinds import VIDEO
from falkit.prefilter_measure import PrefilterValues
from falkit.strict_json import read_json_file

CALIBRATION = Path(__file__).parent / "calibration"
PENDING = CALIBRATION / "pending_wording.json"
# What a record's `rules` hash covers, named in a refusal like a question key.
SHEET_TEXT = "sheet text"
T = TypeVar("T")
# The rounds were recorded before a take had cells: every take replays as a calm one of 2 s.
CALM_TAKE = scan_of(48)
FIRST_CELL = ["1.1"]
STAND_IN_PREFILTER = PrefilterVerdict(
    PrefilterValues(6, 0.25, 0.3, 0.6, 5.0, 0.01, "0f" * 8), None, ()
)


class Round:
    """One fixture: the requests with their `shows`, and the answers a judge gave to each file."""

    def __init__(self, name: str) -> None:
        document = json.loads((CALIBRATION / f"{name}.json").read_text(encoding="utf-8"))
        self.requests: dict[str, dict[str, Any]] = document["requests"]
        self.judged: list[dict[str, Any]] = document["judged"]

    def item(self, label: str) -> dict[str, Any]:
        [found] = [each for each in self.judged if each["file"] == label]
        return found

    def sheet_for(self, request_id: str) -> Sheet:
        body = self.requests[request_id]
        prompt = {"prompt": "The shot as the plan words it."}
        pictures = body.get("inputs", [])
        if body["kind"] == "image":
            input_ = prompt | ({"image_urls": pictures} if pictures else {})
            request = still(request_id, input=input_, shows=body["shows"])
            return sheet_in(toy_plan(request), request_id)
        input_ = {"duration": "4", **prompt}
        input_ |= {"reference_image_urls": pictures} if pictures else {}
        return take_sheet(
            a_clip_request(request_id, input=input_, shows=body["shows"]), scan=CALM_TAKE
        )

    def document_for(self, sheet: Sheet, item: dict[str, Any]) -> Json:
        """The recorded answers where the sheet still asks the question; a new question passes."""
        document = everything_passes(sheet)
        answers = cast("dict[str, Any]", document["answers"])
        by_key = item["answers"]
        for question in sheet.questions:
            if question.key not in by_key:
                continue
            entry = dict(by_key[question.key])
            if question.timed and entry.get("result") == "fail" and "cells" not in entry:
                entry["cells"] = FIRST_CELL
            if question.evidence_required and "evidence" not in entry:
                # The first round was run before a place answer had to carry what was seen.
                entry["evidence"] = "the landmarks in view, as the judge saw them"
            answers[question.id] = entry
        return document

    def answer_of(self, item: dict[str, Any]) -> tuple[Sheet, Answer]:
        sheet = self.sheet_for(item["request"])
        fixable = self.requests[item["request"]]["kind"] == "image"
        return sheet, check_answer(sheet, self.document_for(sheet, item), fixable=fixable)

    def decision_of(self, item: dict[str, Any], answer: Answer) -> str:
        kind = self.requests[item["request"]]["kind"]
        return decide(Faults.of(answer), Standing(kind, 0, False, ())).decision


class StaleRound(Exception):
    """A recorded answer replayed against questions other than the ones it was given to."""


class PendingRound(StaleRound):
    """A recorded answer whose wording changed only by changes that wait for a fresh round."""


def _digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def wording_of(sheet: Sheet) -> str:
    """A hash of what each question says; the sheet's fingerprint leaves the look-for text out."""
    return _digest(
        [[question.key, question.ask, question.look_for] for question in sheet.questions]
    )


def asked_of(sheet: Sheet) -> dict[str, str]:
    """Each question's ask and look-for by its key, so a replay names the questions that moved."""
    return {
        question.key: _digest([question.ask, question.look_for]) for question in sheet.questions
    }


def rules_of(sheet: Sheet, prompt: str | None) -> str:
    """A hash of the sheet's text besides its questions: the blocks that tell the judge what to do.

    Rendered from stand-in paths; the lines of the scan and of the prefilter are measured data,
    so they are left out.
    """
    folder = Path("/pictures")
    layout = sheet.layout
    contact = None
    if layout is not None:
        paths = tuple(folder / f"picture-{each.number:02d}.png" for each in layout.pictures)
        large = tuple(folder / f"large-{each.ref}.png" for each in layout.large)
        contact = ContactSheets(folder, layout, paths, folder / "last-frame-large.png", large)
    judged = JudgedFile(Path("/take.mp4"), "0" * 64, VIDEO, None, None)
    measured: set[str] = set()
    if sheet.take is not None:
        measured |= {*scan_lines("the take", sheet.take.scan), *_noted(STAND_IN_PREFILTER)}
        # `judge sheet` puts the prefilter's lines among a take's notes, as here.
        sheet = with_prefilter(sheet, STAND_IN_PREFILTER)
    # The rounds were answered before the code held the plan's id, and the id is no wording.
    bare = replace(sheet, questions=(), plan_id="")
    text = sheet_text(SheetView("plan", sheet.step, judged, bare, prompt, (), contact))
    return _digest([line for line in text.splitlines() if line not in measured])


def _noted(verdict: PrefilterVerdict) -> list[str]:
    return [f"  - {line}" for line in verdict.lines()]


@dataclass(frozen=True)
class PendingWording:
    """A wording change made since the rounds were answered, waiting for the fresh round."""

    name: str
    item: str
    # The keys of the questions it adds, removes or rewords, and whether it changes the sheet text.
    questions: frozenset[str]
    sheet_text: bool
    # A dated waiver letting a release out before the fresh round; empty while it blocks.
    waived: str = ""

    def covers(self, change: str) -> bool:
        return change in self.questions or (self.sheet_text and change == SHEET_TEXT)


def pending_wordings(path: Path = PENDING) -> tuple[PendingWording, ...]:
    """The named wording changes that wait for a fresh round; empty once that round is recorded."""
    document = cast("dict[str, Any]", read_json_file(path, "the pending wording"))
    return tuple(
        PendingWording(
            entry["name"],
            entry["item"],
            frozenset(entry["questions"]),
            entry["sheet_text"],
            entry.get("waived", ""),
        )
        for entry in document["pending"]
    )


def unless_pending(replay: Callable[[], T]) -> T:
    """The replay's result, or a skip that names the pending wording the record waits for."""
    try:
        return replay()
    except PendingRound as pending:
        pytest.skip(str(pending))


class MotionRound:
    """The motion judge's round: each take's request as sent, its scan and its judge's answers."""

    def __init__(
        self, name: str = "motion_round", pending: tuple[PendingWording, ...] | None = None
    ) -> None:
        self.document = json.loads((CALIBRATION / f"{name}.json").read_text(encoding="utf-8"))
        self.judged: list[dict[str, Any]] = self.document["judged"]
        self.pending = pending_wordings() if pending is None else pending

    def item(self, label: str) -> dict[str, Any]:
        [found] = [each for each in self.judged if each["file"] == label]
        return found

    def sheet_for(self, item: dict[str, Any]) -> Sheet:
        scan = item["scan"]
        # Every take of the round was scanned at an even rate, so its frame times follow from it.
        times = [round(place / scan["fps"], 6) for place in range(scan["frames"])]
        return take_sheet(item["request"], scan=scan_from_document(scan | {"times": times}))

    def changes(self, item: dict[str, Any], sheet: Sheet) -> list[str]:
        """The question keys whose text moved since the record, and the sheet text if it moved."""
        asked, recorded = asked_of(sheet), item["asked"]
        moved = sorted(
            key for key in asked.keys() | recorded.keys() if asked.get(key) != recorded.get(key)
        )
        if rules_of(sheet, item["request"]["input"].get("prompt")) != item["rules"]:
            moved.append(SHEET_TEXT)
        return moved

    def refuse_moved(self, item: dict[str, Any], sheet: Sheet) -> None:
        """Refuses a record whose wording moved: skipped by name when pending, stale otherwise."""
        moved = self.changes(item, sheet)
        if not moved:
            return
        loose = [change for change in moved if not any(w.covers(change) for w in self.pending)]
        if loose:
            raise StaleRound(
                f"{item['file']} was answered under other wording ({', '.join(loose)}), and no "
                "pending wording names it: judge it again"
            )
        names = [w.name for w in self.pending if any(w.covers(change) for change in moved)]
        raise PendingRound(f"{item['file']} waits for the fresh round of {', '.join(names)}")

    def answer_of(self, item: dict[str, Any]) -> tuple[Sheet, Answer]:
        sheet = self.sheet_for(item)
        self.refuse_moved(item, sheet)
        if wording_of(sheet) != item["wording"]:
            raise StaleRound(f"{item['file']} was answered under other wording: judge it again")
        ids = {question.key: question.id for question in sheet.questions}
        if set(ids) != set(item["answers"]):
            raise StaleRound(f"{item['file']} holds answers to other questions than its sheet asks")
        answers = {ids[key]: entry for key, entry in item["answers"].items()}
        document = {"sheet": sheet.fingerprint, "answers": answers, "summary": item["summary"]}
        return sheet, check_answer(sheet, document, fixable=True)

    def decision_of(self, item: dict[str, Any], answer: Answer) -> str:
        """As recorded: a fault the first frame shows too is decided by that frame's standing."""
        standing = Standing("video", 0, False, (), first_frame=FirstFrame(**item["first_frame"]))
        return flag_unchecked(decide(Faults.of(answer), standing), answer).decision


def counted(item: dict[str, Any]) -> bool:
    """A held-out take the tally counts: not the leaked shot and not a second judge of a take."""
    return item["half"] == "held_out" and "leak" not in item and "repeat_of" not in item


def held_out_tally(judged: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, int]]:
    """Recorded decisions of the held-out half by who labelled each take and by its class."""
    tally: dict[tuple[str, str], Counter[str]] = {}
    for item in filter(counted, judged):
        tally.setdefault((item["labeller"], item["class"]), Counter())[item["decision"]] += 1
    return {key: dict(decisions) for key, decisions in sorted(tally.items())}


def second_judges(judged: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Each held-out take beside the record of its second judge, who never saw the first."""
    firsts = {item["file"]: item for item in judged if "repeat_of" not in item}
    return [(firsts[item["repeat_of"]], item) for item in judged if "repeat_of" in item]


def decisions_agree(judged: list[dict[str, Any]]) -> tuple[int, int]:
    """How many of the two-judge takes got the same decision from both, and how many there are."""
    pairs = second_judges(judged)
    return sum(first["decision"] == second["decision"] for first, second in pairs), len(pairs)


def questions_agree(judged: list[dict[str, Any]]) -> tuple[int, int]:
    """How many question results (pass, fail, unverified) the two judges of a take share, of all
    the results both gave; a result the code derives from a measured ratio counts as its own."""
    agreed = total = 0
    for first, second in second_judges(judged):
        for key in first["answers"].keys() & second["answers"].keys():
            total += 1
            agreed += _result(first["answers"][key]) == _result(second["answers"][key])
    return agreed, total


def _result(entry: dict[str, Any]) -> str:
    return cast("str", entry.get("result", "measured"))


def leaked(judged: list[dict[str, Any]]) -> dict[str, str]:
    """The decision on each leaked take, reported on its own line and never in the tally."""
    return {item["file"]: item["decision"] for item in judged if "leak" in item}


def catches(answer: Answer, caught_by: Sequence[str]) -> bool:
    """Whether the named fault fails a question that acts; a question not built yet catches none."""
    return any(entry.question.key in caught_by for entry in answer.acting)


class A10Round(MotionRound):
    """Takes found faulty at the review of a cut after all passed, and its motion-round takes."""

    def __init__(self, pending: tuple[PendingWording, ...] | None = None) -> None:
        super().__init__("a10_round", pending)
        # The question keys that catch each motion-round take's named fault, by its file.
        self.also: dict[str, list[str]] = self.document["also"]

    def named(self, motion: MotionRound) -> list[tuple[MotionRound, dict[str, Any], list[str]]]:
        """Every take of the review: its round, its record and the keys that catch its fault."""
        own = [
            (cast("MotionRound", self), item, item["caught_by"])
            for item in self.judged
            if "repeat_of" not in item
        ]
        return own + [(motion, motion.item(label), keys) for label, keys in self.also.items()]

    def caught(self, motion: MotionRound) -> list[str]:
        """The takes whose named fault today's replay catches."""
        found = [
            (item["file"], catches(owner.answer_of(item)[1], keys))
            for owner, item, keys in self.named(motion)
        ]
        return [label for label, hit in found if hit]
