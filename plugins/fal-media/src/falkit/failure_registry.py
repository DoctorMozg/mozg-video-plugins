"""One record per journal tag, read from the failure registry data file: the questions whose fault
carries the tag, a prevention sentence, when it is due, a correction and cheaper restagings."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

from falkit.config import FAILURE_REGISTRY_PATH
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.journal_tags import JournalTags, shipped_tags
from falkit.judge_questions import JudgeQuestions, shipped_questions
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_whole

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1
NEEDS: tuple[str, ...] = ("place_view", "no_place_view")
_NAME = re.compile(r"[a-z][a-z0-9_]*")
# The questions the code builds from the shows, the scans and the measures, by the part of their
# key before any colon, with the tag their fault carries; the questions data file holds the rest.
BUILT_QUESTIONS: Mapping[str, str] = MappingProxyType(
    {
        "extra_person": "extra_person",
        "stays_clear": "extra_person",
        "face_unlike": "face_unlike",
        "face_shown": "extra_person",
        "wardrobe": "wardrobe",
        "build": "other",
        "location": "location",
        "openings": "location",
        "light": "light",
        "light_people": "light",
        "medium": "artefact",
        "reflection": "artefact",
        "reflection_of": "artefact",
        "freeze": "artefact",
        "bad_start": "artefact",
        "scale": "scale",
        "action": "action",
        "contact": "other",
        "placement": "other",
        "part_placement": "other",
        "end_state": "end_state",
        "start_state": "start_state",
        "lands_on_last_frame": "other",
        "turn_shape": "anatomy",
        "earlier_fault": "other",
        "static_holds": "pull_out",
        "static_push_in": "framing",
        "cut_seen": "cut",
        "flash_seen": "cut",
        "black_seen": "cut",
        "skin_colour": "colour",
        "colour_kept": "colour",
        "colour_holds": "colour",
        "cover_band": "framing",
        "cover_faces": "anatomy",
        "cover_title": "artefact",
        "cover_no_text": "artefact",
        "copies_reference": "artefact",
        "set_layout": "location",
        "facing_whom": "other",
        "eyes_off_lens": "other",
        "eyes_to_lens": "other",
        "prop_shape": "continuity",
    }
)


class FailureRegistryError(FalError):
    """The failure registry data file breaks a rule of its own format."""


@dataclass(frozen=True)
class Restaging:
    """A cheaper way to stage a flagged shot: what to change, how long it runs, which faults."""

    id: str
    text: str
    # None keeps the length of the take it restages.
    seconds: int | None = None
    # Empty: offered for a fault of any question of the tag.
    questions: tuple[str, ...] = ()
    # Offered only to a take that opens on the plate of its place: `place_view` when the plan
    # holds a view to send, `no_place_view` when it holds none. None: offered for the faults alone.
    needs: str | None = None

    def fits(self, key: str) -> bool:
        """Whether it is offered for a fault of the question with this key, a name included."""
        return not self.questions or key.split(":")[0] in self.questions

    def told(self, views: Sequence[str], shot: str) -> Restaging:
        """The same with the views the plan holds and the shot they must match written in."""
        text = self.text.replace("{views}", ", ".join(views)).replace("{shot}", shot)
        return replace(self, text=text)


@dataclass(frozen=True)
class FailureRecord:
    """What the registry holds for one journal tag."""

    tag: str
    questions: tuple[str, ...]
    prevention: str
    # Hits of the tag for one model before its prevention sentence is due.
    prevent_after: int
    # None where only the judge's own sentence can say what to correct.
    correction: str | None
    restagings: tuple[Restaging, ...]
    # The correction for a shot whose point is writing, where the plain one bans text.
    writing_correction: str | None = None
    # The same for the prevention sentence of a plan that has such a shot.
    writing_prevention: str | None = None


def question_tags(questions: JudgeQuestions) -> dict[str, str]:
    """Every question key a fault can come from, by the part before any colon, with its tag."""
    found = {question.id: question.tag for question in questions.questions}
    found.update({question.id: question.tag for question in questions.pair})
    found.update(BUILT_QUESTIONS)
    return found


class _Reader(DataReader):
    def __init__(self, origin: str, tags: JournalTags, known: Mapping[str, str]) -> None:
        super().__init__(origin, FailureRegistryError)
        self._tags = tags
        self._known = known

    def registry(self, document: object) -> dict[str, FailureRecord]:
        top = self.as_object(document, "the file")
        keys = ("schema_version", "decided_on", "what", "source", "records")
        self.require_keys(top, "the file", keys)
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_day(top, "decided_on", "the file")
        self.require_text(top, "what", "the file")
        self.require_text(top, "source", "the file")
        rows = self.as_object(top["records"], "records")
        unknown = [name for name in rows if name not in self._tags.definitions]
        if unknown:
            raise self.failure("records", f"{', '.join(map(quoted, unknown))} is no journal tag")
        missing = [tag for tag in self._tags.names if tag not in rows]
        if missing:
            raise self.failure("records", f"lacks a record for {', '.join(missing)}")
        return {tag: self._record(tag, rows[tag]) for tag in self._tags.names}

    def _record(self, tag: str, raw: object) -> FailureRecord:
        where = f"records/{tag}"
        body = self.as_object(raw, where)
        keys = ("questions", "prevention", "prevent_after", "correction", "restagings")
        self.require_keys(body, where, keys, ("writing_correction", "writing_prevention"))
        questions = self._questions(body["questions"], tag, f"{where}/questions")
        correction = body["correction"]
        writing = (
            self._line(body, "writing_correction", where) if "writing_correction" in body else None
        )
        if writing is not None and correction is None:
            raise self.failure(where, "writing_correction needs a correction to stand beside")
        return FailureRecord(
            tag=tag,
            questions=questions,
            prevention=self._line(body, "prevention", where),
            prevent_after=self._count(body, "prevent_after", where),
            correction=None if correction is None else self._line(body, "correction", where),
            restagings=self._restagings(body["restagings"], questions, f"{where}/restagings"),
            writing_correction=writing,
            writing_prevention=(
                self._line(body, "writing_prevention", where)
                if "writing_prevention" in body
                else None
            ),
        )

    def _questions(self, raw: object, tag: str, where: str) -> tuple[str, ...]:
        names = self._names(raw, where, allow_empty=True)
        for name in names:
            if name not in self._known:
                raise self.failure(where, f"{quoted(name)} is no judge question")
            if self._known[name] != tag:
                raise self.failure(
                    where, f"a fault of {quoted(name)} carries the tag {self._known[name]!r}"
                )
        return names

    def _restagings(
        self, raw: object, questions: tuple[str, ...], where: str
    ) -> tuple[Restaging, ...]:
        if not isinstance(raw, list):
            raise self.failure(where, f"must be a list, got {quoted(raw)}")
        found = tuple(
            self._restaging(item, questions, f"{where}[{index}]") for index, item in enumerate(raw)
        )
        ids = [each.id for each in found]
        twice = sorted({name for name in ids if ids.count(name) > 1})
        if twice:
            raise self.failure(where, f"the id {', '.join(map(quoted, twice))} is used twice")
        return found

    def _restaging(self, raw: object, questions: tuple[str, ...], where: str) -> Restaging:
        body = self.as_object(raw, where)
        self.require_keys(body, where, ("id", "text"), ("seconds", "questions", "needs"))
        name = self.require_text(body, "id", where)
        if not _NAME.fullmatch(name):
            raise self.failure(f"{where}/id", f"is not a usable id: {quoted(name)}")
        scope: tuple[str, ...] = ()
        if "questions" in body:
            scope = self._names(body["questions"], f"{where}/questions", allow_empty=False)
            stray = [each for each in scope if each not in questions]
            if stray:
                raise self.failure(
                    f"{where}/questions",
                    f"{', '.join(map(quoted, stray))} is no question of this record",
                )
        needs = body.get("needs")
        if "needs" in body and needs not in NEEDS:
            problem = f"must be one of {', '.join(NEEDS)}, got {quoted(needs)}"
            raise self.failure(f"{where}/needs", problem)
        return Restaging(
            id=name,
            text=self._line(body, "text", where),
            seconds=self._count(body, "seconds", where) if "seconds" in body else None,
            questions=scope,
            needs=None if needs is None else str(needs),
        )

    def _names(self, raw: object, where: str, *, allow_empty: bool) -> tuple[str, ...]:
        if not isinstance(raw, list) or not (allow_empty or raw):
            raise self.failure(where, f"must be a list of question keys, got {quoted(raw)}")
        if any(not isinstance(name, str) for name in raw):
            raise self.failure(where, f"must hold only texts, got {quoted(raw)}")
        twice = sorted({name for name in raw if raw.count(name) > 1})
        if twice:
            raise self.failure(where, f"{', '.join(map(quoted, twice))} is named twice")
        return tuple(raw)

    def _count(self, body: Mapping[str, object], key: str, where: str) -> int:
        value = body[key]
        if not is_whole(value) or value < 1:
            problem = f"must be a whole number from 1, got {quoted(value)}"
            raise self.failure(f"{where}/{key}", problem)
        return int(value)

    def _line(self, body: Mapping[str, object], key: str, where: str) -> str:
        text = self.require_text(body, key, where)
        if "\n" in text or text != text.strip():
            raise self.failure(f"{where}/{key}", "must be one line with no outer blanks")
        return text


@dataclass(frozen=True)
class FailureRegistry:
    """A record for every journal tag, in the order of the tags."""

    records: Mapping[str, FailureRecord]

    def __post_init__(self) -> None:
        object.__setattr__(self, "records", MappingProxyType(dict(self.records)))

    @classmethod
    def parse(
        cls,
        document: object,
        origin: str = "failure registry data",
        tags: JournalTags | None = None,
        questions: JudgeQuestions | None = None,
    ) -> FailureRegistry:
        known = question_tags(shipped_questions() if questions is None else questions)
        reader = _Reader(origin, shipped_tags() if tags is None else tags, known)
        return cls(reader.registry(document))

    @classmethod
    def load(cls, path: Path = FAILURE_REGISTRY_PATH) -> FailureRegistry:
        try:
            document = read_json_file(path, "failure registry data")
        except (StrictJsonError, OSError) as error:
            LOG.warning("failure registry data %s cannot be read: %s", path, error)
            raise FailureRegistryError(str(error)) from error
        found = cls.parse(document, str(path))
        LOG.debug("failure registry data %s: %d record(s)", path, len(found.records))
        return found


@lru_cache(maxsize=1)
def shipped_registry() -> FailureRegistry:
    """The registry that came with the plugin, read once per process."""
    return FailureRegistry.load()
