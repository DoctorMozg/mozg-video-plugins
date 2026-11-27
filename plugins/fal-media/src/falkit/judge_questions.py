"""The general questions of the physical judge and those of the pair sheet, read from the
questions data file."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, cast, get_args

from falkit.config import JUDGE_QUESTIONS_PATH
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.journal_tags import JournalTags, shipped_tags
from falkit.plan_joins import JOIN_KINDS
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_whole

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1
Severity = Literal["critical", "major", "minor"]
SEVERITIES: tuple[str, ...] = get_args(Severity)
# Only these two ever act: a minor fault is written down and nothing more.
ACTING: tuple[str, ...] = ("critical", "major")
# The id of the question about the shot size; a frame of a take is asked it harder than a plate.
FRAMING_KEY = "framing"
# The journal tag of a fault in the size or angle of the shot, whichever question names it.
FRAMING_TAG = "framing"
Applies = Literal["image", "video", "both"]
APPLIES: tuple[str, ...] = get_args(Applies)
_ID = re.compile(r"[a-z][a-z0-9_]*")


class JudgeQuestionsError(FalError):
    """The questions data file breaks a rule of its own format."""


@dataclass(frozen=True)
class Question:
    """One general question: what to ask, what to look for, how hard a fault weighs, its tag."""

    id: str
    applies: Applies
    severity: Severity
    tag: str
    ask: str
    look_for: str
    # A question about movement: a fail of it names the cells of the take's sheet.
    timed: bool = False
    # How hard a fault weighs when the picture is the first or last frame of a take, if harder.
    frame_severity: Severity | None = None
    # True when even a pass has to say what was seen, so a judge cannot skip the look.
    evidence_required: bool = False

    def applies_to(self, kind: str) -> bool:
        """Whether a request of this kind (`image` or `video`) is asked the question."""
        return self.applies in ("both", kind)

    def severity_for(self, *, frame: bool) -> Severity:
        """The weight of a fault of this question on a picture that is, or is not, a frame."""
        return self.frame_severity if frame and self.frame_severity is not None else self.severity


@dataclass(frozen=True)
class PairQuestion:
    """A question of the pair sheet, which sets the two takes of a joint side by side."""

    id: str
    tag: str
    ask: str
    # Followed by the wording of the question `look_for_from` names, where it names one.
    look_for: str
    continuous: Severity
    cut: Severity
    look_for_from: str | None = None

    def severity_for(self, kind: str) -> Severity:
        """The weight of a fault on a joint of this kind: `continuous` or `cut`."""
        if kind == "continuous":
            return self.continuous
        if kind == "cut":
            return self.cut
        raise ValueError(f"kind must be one of {', '.join(JOIN_KINDS)}, got {quoted(kind)}")


class _Reader(DataReader):
    def __init__(self, origin: str, tags: JournalTags) -> None:
        super().__init__(origin, JudgeQuestionsError)
        self._tags = tags

    def everything(self, document: object) -> JudgeQuestions:
        top = self.as_object(document, "the file")
        self.require_keys(
            top, "the file", ("schema_version", "decided_on", "what", "questions"), ("pair",)
        )
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_day(top, "decided_on", "the file")
        self.require_text(top, "what", "the file")
        found = tuple(self._question(index, raw) for index, raw in enumerate(self._rows(top)))
        self._require_unique(found, "questions")
        if "pair" not in top:
            return JudgeQuestions(found)
        general = {question.id: question for question in found}
        pair = tuple(
            self._pair_question(index, raw, general)
            for index, raw in enumerate(self._rows(top, "pair"))
        )
        self._require_unique(pair, "pair")
        return JudgeQuestions(found, pair)

    def _rows(self, top: Mapping[str, object], key: str = "questions") -> list[object]:
        rows = top[key]
        if not isinstance(rows, list) or not rows:
            raise self.failure(key, f"must be a list of questions, got {quoted(rows)}")
        return rows

    def _id(self, body: Mapping[str, object], where: str) -> str:
        name = self.require_text(body, "id", where)
        if not _ID.fullmatch(name):
            raise self.failure(f"{where}/id", f"is not a usable question id: {quoted(name)}")
        return name

    def _tag(self, body: Mapping[str, object], where: str) -> str:
        tag = self.require_text(body, "tag", where)
        if tag not in self._tags.definitions:
            raise self.failure(f"{where}/tag", f"{quoted(tag)} is not a journal tag")
        return tag

    def _pair_question(
        self, index: int, raw: object, general: Mapping[str, Question]
    ) -> PairQuestion:
        where = f"pair[{index}]"
        body = self.as_object(raw, where)
        keys = ("id", "severity", "tag", "ask", "look_for")
        self.require_keys(body, where, keys, optional=("look_for_from",))
        look_for = self._line(body, "look_for", where)
        pointed = (
            self.require_text(body, "look_for_from", where) if "look_for_from" in body else None
        )
        if pointed is not None:
            if pointed not in general:
                raise self.failure(
                    f"{where}/look_for_from", f"{quoted(pointed)} is no question of this file"
                )
            look_for = f"{look_for} {general[pointed].look_for}"
        weights = self.as_object(body["severity"], f"{where}/severity")
        self.require_keys(weights, f"{where}/severity", JOIN_KINDS)
        return PairQuestion(
            id=self._id(body, where),
            tag=self._tag(body, where),
            ask=self._line(body, "ask", where),
            look_for=look_for,
            continuous=self._weight(weights, "continuous", where),
            cut=self._weight(weights, "cut", where),
            look_for_from=pointed,
        )

    def _weight(self, weights: Mapping[str, object], kind: str, where: str) -> Severity:
        return cast("Severity", self.require_choice(weights, kind, SEVERITIES, f"{where}/severity"))

    def _question(self, index: int, raw: object) -> Question:
        where = f"questions[{index}]"
        body = self.as_object(raw, where)
        keys = ("id", "applies", "severity", "tag", "ask", "look_for")
        optional = ("timed", "frame_severity", "evidence_required")
        self.require_keys(body, where, keys, optional=optional)
        name = self._id(body, where)
        applies = self.require_choice(body, "applies", APPLIES, where)
        severity = self.require_choice(body, "severity", SEVERITIES, where)
        return Question(
            id=name,
            applies=cast("Applies", applies),
            severity=cast("Severity", severity),
            tag=self._tag(body, where),
            ask=self._line(body, "ask", where),
            look_for=self._line(body, "look_for", where),
            timed=self._timed(body, applies, where),
            frame_severity=self._frame_severity(body, applies, where),
            evidence_required=self._flag(body, "evidence_required", where),
        )

    def _frame_severity(
        self, body: Mapping[str, object], applies: str, where: str
    ) -> Severity | None:
        if "frame_severity" not in body:
            return None
        if applies == "video":
            raise self.failure(
                f"{where}/frame_severity", "only a question for a picture can be asked of a frame"
            )
        return cast("Severity", self.require_choice(body, "frame_severity", SEVERITIES, where))

    def _flag(self, body: Mapping[str, object], key: str, where: str) -> bool:
        flag = body.get(key, False)
        if not isinstance(flag, bool):
            raise self.failure(f"{where}/{key}", f"must be true or false, got {quoted(flag)}")
        return flag

    def _timed(self, body: Mapping[str, object], applies: str, where: str) -> bool:
        timed = self._flag(body, "timed", where)
        if timed and applies != "video":
            raise self.failure(f"{where}/timed", "only a question for a video has movement to time")
        return timed

    def _line(self, body: Mapping[str, object], key: str, where: str) -> str:
        text = self.require_text(body, key, where)
        if "\n" in text or text != text.strip():
            raise self.failure(f"{where}/{key}", "must be one line with no outer blanks")
        return text

    def _require_unique(self, found: Sequence[Question | PairQuestion], where: str) -> None:
        seen: set[str] = set()
        for question in found:
            if question.id in seen:
                raise self.failure(where, f"the id {quoted(question.id)} is used twice")
            seen.add(question.id)


@dataclass(frozen=True)
class JudgeQuestions:
    """The general questions and those of the pair sheet, each in the order of the file."""

    questions: tuple[Question, ...]
    pair: tuple[PairQuestion, ...] = ()

    @classmethod
    def parse(
        cls,
        document: object,
        origin: str = "judge questions data",
        tags: JournalTags | None = None,
    ) -> JudgeQuestions:
        return _Reader(origin, shipped_tags() if tags is None else tags).everything(document)

    @classmethod
    def load(cls, path: Path = JUDGE_QUESTIONS_PATH) -> JudgeQuestions:
        try:
            document = read_json_file(path, "judge questions data")
        except (StrictJsonError, OSError) as error:
            LOG.warning("judge questions data %s cannot be read: %s", path, error)
            raise JudgeQuestionsError(str(error)) from error
        found = cls.parse(document, str(path))
        LOG.debug(
            "judge questions data %s: %d question(s), %d of the pair sheet",
            path,
            len(found.questions),
            len(found.pair),
        )
        return found

    def for_kind(self, kind: str) -> tuple[Question, ...]:
        """The questions a request of this kind is asked: its own and those for both."""
        if kind not in ("image", "video"):
            raise ValueError(f"kind must be image or video, got {quoted(kind)}")
        return tuple(question for question in self.questions if question.applies_to(kind))


@lru_cache(maxsize=1)
def shipped_questions() -> JudgeQuestions:
    """The list that came with the plugin, read once per process."""
    return JudgeQuestions.load()
