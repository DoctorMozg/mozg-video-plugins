"""The judge's answer to a sheet: checked entry by entry, then turned into results with weights."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, cast, get_args

from falkit.judge_cells import Placed, read_placed
from falkit.judge_copies import COPIES_KEY
from falkit.judge_cover import SUBJECT_BOX_KEY, SubjectBox, is_cover, read_subject_box
from falkit.judge_figures import FIGURES_KEY, Figure, read_figures
from falkit.judge_held import HELD_KEY, HeldState, HeldTrack, missing_held, read_held
from falkit.judge_marks import (
    MARKS_KEY,
    ScaleMarks,
    is_marked,
    marked_pair,
    marked_question,
    measure,
    read_marks,
)
from falkit.judge_observed import OBSERVED_KEY, Observation, read_observed
from falkit.judge_prior import PRIOR_KEY, Prior, prior_notes, read_prior
from falkit.judge_questions import ACTING, FRAMING_KEY, FRAMING_TAG, Severity
from falkit.judge_scale import (
    ScalePair,
    drawn_off_text,
    off_by,
    person_repair_sentence,
    repair_sentence,
    require_ratio,
    severity_of,
)
from falkit.judge_sheet import Sheet, SheetQuestion
from falkit.ledger_cli_write import Refusal
from falkit.text import clipped, quoted

LOG = logging.getLogger(__name__)

Result = Literal["pass", "fail", "unverified"]
RESULTS: tuple[str, ...] = get_args(Result)
TOP_KEYS = (
    "sheet",
    PRIOR_KEY,
    "answers",
    "summary",
    OBSERVED_KEY,
    SUBJECT_BOX_KEY,
    MARKS_KEY,
    FIGURES_KEY,
    HELD_KEY,
)
ENTRY_KEYS = ("result", "evidence", "observed_ratio", "fix", "cells", "in_first_frame")
_PROBLEMS_SHOWN = 8
_EVIDENCE_CHARS = 160
_ASK_CHARS = 140


@dataclass(frozen=True)
class QuestionAnswer:
    """One answered question; a size pair's `result` and `severity` come from the ratio."""

    question: SheetQuestion
    result: Result
    severity: Severity | None
    evidence: str | None = None
    fix: str | None = None
    observed_ratio: float | None = None
    off_by: float | None = None
    # The cells the judge named, the seconds they lie at, and whether the first frame sent shows it.
    cells: tuple[str, ...] = ()
    from_s: float | None = None
    to_s: float | None = None
    in_first_frame: bool = False

    @property
    def failed(self) -> bool:
        return self.result == "fail"

    @property
    def acts(self) -> bool:
        """Only a failed critical or major question can lead to an edit or a flag."""
        return self.failed and self.severity in ACTING

    @property
    def unchecked(self) -> bool:
        """Unverified on a question that decides pass or fail: a pass would rest on no look."""
        return self.result == "unverified" and self.severity in ACTING

    @property
    def unmeasured(self) -> bool:
        """A size nobody could measure: shown as a warning, which blocks nothing."""
        return self.result == "unverified" and self.question.scale is not None

    @property
    def framing(self) -> bool:
        """A fault in the size or angle of the shot, which an edit of a picture keeps as it is."""
        return self.question.key == FRAMING_KEY or self.question.tag == FRAMING_TAG

    @property
    def copies(self) -> bool:
        """A picture that repeats its reference, which an edit of that picture would repeat too."""
        return self.question.key == COPIES_KEY

    def sentence(self) -> str | None:
        """The edit's sentence: a marked size resizes the person, else the size repair or fix."""
        pair = self.question.scale
        if pair is not None and self.observed_ratio is not None:
            if is_marked(self.question):
                return person_repair_sentence(pair, self.observed_ratio)
            return repair_sentence(pair, self.observed_ratio)
        return self.fix

    def brief(self) -> str:
        """`Q2 support: evidence`, short enough for a reason line."""
        parts: list[str] = []
        if self.observed_ratio is not None and self.off_by is not None:
            parts.append(drawn_off_text(self.observed_ratio, self.off_by))
        if self.evidence:
            parts.append(clipped(self.evidence, _EVIDENCE_CHARS))
        if self.from_s is not None:
            parts.append(f"at {seconds_text(self.from_s, self.to_s)}")
        if self.in_first_frame:
            parts.append("the first frame it was sent shows it too")
        label = f"{self.question.id} {self.question.key}"
        return f"{label}: {'; '.join(parts)}" if parts else label


@dataclass(frozen=True)
class Answer:
    """A checked answer: one entry for every question of the sheet, in the sheet's order."""

    sheet: Sheet
    entries: tuple[QuestionAnswer, ...]
    summary: str
    # What a take shows where its windows end; empty when the judge left it out.
    observed: tuple[Observation, ...] = ()
    # What the take should show by physics, written before the answers; None when left out.
    prior: Prior | None = None
    # What was read more loosely than the sheet asks, and what was ignored, each in a line.
    notes: tuple[str, ...] = ()
    # The box a cover's subject fills, in fractions of the picture; None when the judge left it out.
    subject_box: SubjectBox | None = None
    # The points the judge marked for a size, which the code measured; None when left out.
    marks: ScaleMarks | None = None
    # The boxes the judge drew around the people of a first or last frame; empty when left out.
    figures: tuple[Figure, ...] = ()
    # Where each held prop of a take is, cell by cell; empty when the plan holds none.
    held: tuple[HeldTrack, ...] = ()
    # The states the judge gave the frames of the held props' windows, by window cell.
    held_window: tuple[tuple[str, HeldState], ...] = ()

    @property
    def acting(self) -> tuple[QuestionAnswer, ...]:
        return tuple(entry for entry in self.entries if entry.acts)

    @property
    def minor(self) -> tuple[QuestionAnswer, ...]:
        return tuple(entry for entry in self.entries if entry.failed and not entry.acts)

    @property
    def unverified(self) -> tuple[QuestionAnswer, ...]:
        return tuple(entry for entry in self.entries if entry.result == "unverified")

    @property
    def unchecked(self) -> tuple[QuestionAnswer, ...]:
        """The unverified answers on questions that decide, which no pass may stand on."""
        return tuple(entry for entry in self.entries if entry.unchecked)

    @property
    def unmeasured(self) -> tuple[QuestionAnswer, ...]:
        """The sizes nobody could measure; they warn and never flag."""
        return tuple(entry for entry in self.entries if entry.unmeasured)

    def tags(self) -> tuple[str, ...]:
        """The tags of the faults that act, once each, in the order of the sheet."""
        return tuple(dict.fromkeys(entry.question.tag for entry in self.acting))

    def as_document(self) -> dict[str, object]:
        """The entries as the `.judge.json` file keeps them, by question id."""
        found: dict[str, object] = {}
        for entry in self.entries:
            body: dict[str, object] = {"result": entry.result}
            if entry.severity is not None:
                body["severity"] = entry.severity
            if entry.evidence is not None:
                body["evidence"] = entry.evidence
            if entry.observed_ratio is not None:
                body["observed_ratio"] = entry.observed_ratio
            if entry.off_by is not None:
                body["off_by"] = entry.off_by
            if entry.fix is not None:
                body["fix"] = entry.fix
            if entry.cells:
                body["cells"] = list(entry.cells)
            if entry.from_s is not None:
                body["from_s"] = entry.from_s
            if entry.to_s is not None:
                body["to_s"] = entry.to_s
            if entry.in_first_frame:
                body["in_first_frame"] = True
            found[entry.question.id] = body
        return found


def seconds_text(from_s: float, to_s: float | None) -> str:
    """`2.10 s`, or `2.10 s to 3.40 s` for a fault that lasts."""
    return f"{from_s:.2f} s" if to_s is None else f"{from_s:.2f} s to {to_s:.2f} s"


def _text(entry: Mapping[str, object], key: str) -> str | None:
    value = entry.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else None


# `Q6:wardrobe` and the like: the number, then the question's name or text.
_NUMBERED = re.compile(r"\s*(Q\d+)\s*[:.)\-]?\s*(.*)", re.IGNORECASE | re.DOTALL)


def _same(text: str, *candidates: str) -> bool:
    folded = " ".join(text.split()).casefold()
    return bool(folded) and any(folded == " ".join(each.split()).casefold() for each in candidates)


_PASS_FORM = '{"result": "pass", "evidence": "why"}'


def _unmeasured(evidence: str | None) -> str:
    form = json.dumps({"result": "unverified", "evidence": evidence or "why"}, ensure_ascii=False)
    return f"a size that cannot be measured is answered {form} with no observed_ratio at all"


def _answer(
    question: SheetQuestion,
    result: Result,
    severity: Severity | None,
    placed: Placed,
    evidence: str | None,
    fix: str | None,
    measured: tuple[float, float] | None = None,
) -> QuestionAnswer:
    ratio, off = (None, None) if measured is None else measured
    return QuestionAnswer(
        question,
        result,
        severity,
        evidence,
        fix,
        ratio,
        off,
        placed.cells,
        placed.from_s,
        placed.to_s,
        placed.in_first_frame,
    )


class _Checker:
    """Walks the entries once, noting every fault instead of stopping at the first."""

    def __init__(self, sheet: Sheet, fixable: bool) -> None:
        self._sheet = sheet
        self._fixable = fixable
        self.problems: list[str] = []
        self.notes: list[str] = []

    def answers(self, raw: object) -> tuple[QuestionAnswer, ...]:
        if not isinstance(raw, Mapping):
            self.problems.append(f"answers must be an object of question ids, got {quoted(raw)}")
            return ()
        told = {question.id for question in self._sheet.presets}
        given: dict[str, object] = {}
        for name, entry in raw.items():
            if name in told:
                self.problems.append(f"{name} was found by a measure, and takes no answer")
                continue
            question = self._question_named(str(name))
            if question is None:
                self.problems.append(f"{name} is not a question of this sheet")
            elif question.id in given:
                self.problems.append(f"{question.id} is answered twice, the second time as {name}")
            else:
                given[question.id] = entry
        found: list[QuestionAnswer] = []
        for question in self._sheet.questions:
            if question.id not in given:
                self.problems.append(f"{question.id} has no answer")
                continue
            answered = self._entry(question, given[question.id])
            if answered is not None:
                found.append(answered)
        return tuple(found)

    def _question_named(self, name: str) -> SheetQuestion | None:
        """The question an answer's key stands for: its id, else its key or its text. The number
        shifts between sheets, so a key that adds the question's name is read by the name."""
        exact = self._sheet.by_id(name)
        if exact is not None:
            return exact
        numbered = _NUMBERED.fullmatch(name)
        text = name if numbered is None else numbered.group(2)
        named = next(
            (each for each in self._sheet.questions if _same(text, each.key, each.ask)), None
        )
        by_number = None if numbered is None else self._sheet.by_id(numbered.group(1).upper())
        found = named or by_number
        if found is not None:
            self.notes.append(f"the answer {quoted(name)} was read as {found.id} {found.key}")
        return found

    def _entry(self, question: SheetQuestion, raw: object) -> QuestionAnswer | None:
        if not isinstance(raw, Mapping):
            self.problems.append(f"{question.id} must be an object, got {quoted(raw)}")
            return None
        unknown = sorted(str(key) for key in raw if key not in ENTRY_KEYS)
        # The answer is whole without them, and a fault is not worth a refusal for a stray field.
        if question.scale is not None:
            if unknown:
                self.notes.append(
                    f"{question.id} has fields nobody reads, ignored: {', '.join(unknown)}"
                )
            return self._scale_entry(question, question.scale, raw)
        ignored = [key for key in unknown if key != "observed_ratio"]
        if ignored:
            self.notes.append(
                f"{question.id} has fields nobody reads, ignored: {', '.join(ignored)}"
            )
        return self._plain_entry(question, raw)

    def _plain_entry(
        self, question: SheetQuestion, raw: Mapping[str, object]
    ) -> QuestionAnswer | None:
        name = question.id
        if "observed_ratio" in raw:
            self.notes.append(f"{name} is no size question, so its observed_ratio is ignored")
        result = raw.get("result")
        if not isinstance(result, str) or result not in RESULTS:
            form = f"{name} needs result: one of {', '.join(RESULTS)}, as {_PASS_FORM}"
            if "observed_ratio" in raw:
                form += "; it is no size question, so it takes no observed_ratio"
            self.problems.append(form)
            return None
        evidence, fix = _text(raw, "evidence"), _text(raw, "fix")
        if result != "pass" and evidence is None:
            self.problems.append(f"{name} is {result} but gives no evidence (what and where)")
        elif evidence is None and question.evidence_required:
            self.problems.append(
                f"{name} gives no evidence: this question wants it for a pass too "
                "(what was seen, and where)"
            )
        acts = result == "fail" and question.severity in ACTING
        if acts and self._fixable and fix is None:
            what = "a picture" if self._sheet.step.kind == "image" else "a take"
            self.problems.append(
                f"{name} fails a {question.severity} question of {what} but gives no fix "
                "(one sentence: what to change, what to keep)"
            )
        placed = self._placed(question, raw, result)
        return _answer(question, cast("Result", result), question.severity, placed, evidence, fix)

    def _placed(self, question: SheetQuestion, raw: Mapping[str, object], result: str) -> Placed:
        placed, found = read_placed(self._sheet, question, raw, result)
        self.problems += found
        if (
            question.timed
            and result == "fail"
            and self._sheet.layout is not None
            and not placed.cells
        ):
            self.notes.append(
                f"{question.id} fails a question about movement but names no cells, so the finding "
                f'is kept without its seconds; "cells" lists picture.cell from the legend, such as '
                f'["2.5", "2.9"]'
            )
        return placed

    def _scale_entry(
        self, question: SheetQuestion, pair: ScalePair, raw: Mapping[str, object]
    ) -> QuestionAnswer | None:
        name = question.id
        evidence = _text(raw, "evidence")
        unmeasured = raw.get("result") == "unverified" and raw.get("observed_ratio") is None
        if "observed_ratio" not in raw or unmeasured:
            if raw.get("result") == "unverified":
                if "observed_ratio" in raw:
                    self.notes.append(f"{name} has observed_ratio null, read as no ratio")
                if evidence is None:
                    self.problems.append(f"{name} is unverified but gives no reason")
                return QuestionAnswer(question, "unverified", None, evidence)
            self.problems.append(
                f"{name} is a size question: give observed_ratio (a number) and evidence, "
                "or result unverified with the reason"
            )
            return None
        try:
            ratio = require_ratio(raw["observed_ratio"], f"{name} observed_ratio")
        except ValueError as error:
            if raw.get("result") == "unverified":
                self.notes.append(f"{name} has an observed_ratio that is no size, read as no ratio")
                if evidence is None:
                    self.problems.append(f"{name} is unverified but gives no reason")
                return QuestionAnswer(question, "unverified", None, evidence)
            self.problems.append(f"{error}; {_unmeasured(evidence)}")
            return None
        if evidence is None:
            self.problems.append(f"{name} gives observed_ratio but no evidence (what was measured)")
        off = off_by(pair.expected, ratio)
        severity = severity_of(off)
        result: Result = "pass" if severity is None else "fail"
        placed = self._placed(question, raw, result)
        return _answer(question, result, severity, placed, evidence, None, (ratio, off))


def _told(sheet: Sheet) -> tuple[QuestionAnswer, ...]:
    """The findings of a measure, entered as failed answers: the judge's word cannot clear them.

    A scan's finding is placed in the take; a picture's has no place, and brings its edit sentence.
    """
    found: list[QuestionAnswer] = []
    for question in sheet.presets:
        event = question.preset
        if question.severity is None or (event is None) == (question.fix is None):
            raise ValueError(f"{question.id} is no finding of the scan or of a measure")
        placed = (
            Placed((), None, None)
            if event is None
            else Placed((), event.from_s, None if event.to_s == event.from_s else event.to_s)
        )
        found.append(
            _answer(question, "fail", question.severity, placed, question.ask, question.fix)
        )
    return tuple(found)


def _marked(sheet: Sheet, marks: ScaleMarks, notes: list[str]) -> QuestionAnswer | None:
    """The fault the marked points show, as a failed answer the judge's word cannot clear; none
    where the points agree with the plan, which is only noted."""
    pair = marked_pair(sheet)
    measured = None if pair is None else measure(pair, marks)
    if pair is None or measured is None:
        notes.append("scale marks give no ratio a picture can show, and were not measured")
        return None
    if measured.severity is None:
        notes.append(
            f"scale marks agree with the plan: drawn {measured.ratio:.3g} against "
            f"{pair.expected:.3g} expected"
        )
        return None
    return QuestionAnswer(
        marked_question(pair, measured),
        "fail",
        measured.severity,
        measured.evidence(marks),
        None,
        measured.ratio,
        measured.off,
    )


def _changed_questions(sheet: Sheet, filed: Sequence[tuple[str, str, str]]) -> str:
    """Which questions of the sheet differ from the ones the earlier record answered."""
    before = {(key, ask) for _, key, ask in filed}
    now = {(each.key, each.ask) for each in sheet.questions}
    reworded = [each for each in sheet.questions if (each.key, each.ask) not in before]
    gone = [(number, key) for number, key, ask in filed if (key, ask) not in now]
    if not reworded and not gone:
        return (
            "; no question's words differ from the earlier record, so the request's prompt, "
            "its id or the plan's id changed"
        )
    parts = [f"{each.id} {each.key} now asks {quoted(each.ask, _ASK_CHARS)}" for each in reworded]
    parts += [f"{number} {key} is no longer asked" for number, key in gone]
    return "; questions that differ from the earlier record: " + "; ".join(parts)


def check_answer(
    sheet: Sheet,
    document: object,
    *,
    fixable: bool,
    filed: Sequence[tuple[str, str, str]] = (),
) -> Answer:
    """The answer for the sheet; every fault found is named in the refusal, not only the first.

    `filed` holds the (id, key, ask) of the earlier record's questions, so a refusal for another
    sheet can name the questions that changed."""
    if not isinstance(sheet, Sheet):
        raise ValueError(f"sheet must be a Sheet, got {quoted(sheet)}")
    if not isinstance(document, Mapping):
        raise Refusal(f"the answer must be a JSON object, got {quoted(document)}")
    checker = _Checker(sheet, fixable)
    extra = sorted(str(key) for key in document if key not in TOP_KEYS)
    if extra:
        checker.problems.append(f"the answer has fields nobody reads: {', '.join(extra)}")
    code = document.get("sheet")
    if code is not None and code != sheet.fingerprint:
        checker.problems.append(
            f"the answer is for sheet {quoted(code)}, and this sheet is {sheet.fingerprint}: "
            "ask for the sheet again, as the plan or the questions changed"
            + (
                _changed_questions(sheet, filed) + "; record the new answer with --supersede REASON"
                if filed
                else ""
            )
        )
    prior = None
    if PRIOR_KEY in document:
        prior, wrong = read_prior(sheet, document[PRIOR_KEY])
        checker.problems += wrong
        checker.notes += prior_notes(sheet, document[PRIOR_KEY])
    entries = checker.answers(document.get("answers"))
    observed: tuple[Observation, ...] = ()
    if OBSERVED_KEY in document:
        observed, found, kept = read_observed(sheet, document[OBSERVED_KEY])
        checker.problems += found
        checker.notes += kept
    subject_box = None
    if SUBJECT_BOX_KEY in document:
        if is_cover(sheet.step):
            subject_box, found = read_subject_box(document[SUBJECT_BOX_KEY])
            checker.problems += found
        else:
            checker.problems.append(
                f"{SUBJECT_BOX_KEY} is the box of a cover's subject, and {sheet.step.id} is no "
                "cover: leave it out"
            )
    marks = None
    marked: QuestionAnswer | None = None
    if MARKS_KEY in document:
        marks, found = read_marks(sheet, document[MARKS_KEY])
        checker.problems += found
        if marks is not None:
            marked = _marked(sheet, marks, checker.notes)
    held: tuple[HeldTrack, ...] = ()
    if HELD_KEY in document:
        held, found = read_held(sheet, document[HELD_KEY])
        checker.problems += found
    elif (absent := missing_held(sheet)) is not None:
        checker.problems.append(absent)
    figures: tuple[Figure, ...] = ()
    if FIGURES_KEY in document:
        figures, found = read_figures(sheet.figures, document[FIGURES_KEY])
        checker.problems += found
    summary = _text(document, "summary")
    if summary is None:
        checker.problems.append("summary is needed: one or two sentences")
    if not checker.problems and all(entry.result == "unverified" for entry in entries):
        checker.problems.append(
            "every question is unverified, so nothing was judged; if the file cannot be opened, "
            "say so instead of recording an answer"
        )
    if checker.problems or summary is None:
        shown = checker.problems[:_PROBLEMS_SHOWN]
        more = len(checker.problems) - len(shown)
        tail = f"; and {more} more" if more else ""
        LOG.warning("the answer for %s is refused: %d problem(s)", sheet.step.id, len(shown) + more)
        raise Refusal(f"the answer is refused: {'; '.join(shown)}{tail}")
    if checker.notes:
        LOG.info("the answer for %s was read with %d note(s)", sheet.step.id, len(checker.notes))
    return Answer(
        sheet,
        (*entries, *_told(sheet), *(() if marked is None else (marked,))),
        summary,
        observed,
        prior,
        tuple(checker.notes),
        subject_box,
        marks,
        figures,
        held,
    )
