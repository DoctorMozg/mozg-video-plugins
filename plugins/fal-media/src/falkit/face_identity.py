"""Who the faces of a file are: each person's similarity, reflections, extra faces, copied poses."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from statistics import median

from falkit.config import PLUGIN_ROOT
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.estimate_render import JsonObject
from falkit.face_frames import ColourFrame
from falkit.face_models import FaceBox, FaceEmbedder, FaceModels
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

IDENTITY_PATH = PLUGIN_ROOT / "data" / "face_identity.json"
SCHEMA_VERSION = 1
# Name -> (lowest, highest): a value outside is a slip of the unit, not a setting.
_BOUNDS: Mapping[str, tuple[float, float]] = {
    "match_floor": (0.0, 1.0),
    "reflection_floor": (0.0, 1.0),
    "copy_floor": (0.0, 1.0),
    "min_face_side": (1.0, 1000.0),
    "identity_floor": (0.0, 1.0),
}
_DIGITS = 3
REFLECTION = "reflection"
COPY_PASTE = "copy_paste"


class FaceIdentityError(FalError):
    """The face identity data file breaks a rule of its own format."""


@dataclass(frozen=True)
class IdentityRules:
    """The starting values of data/face_identity.json, all UNTESTED."""

    version: str
    decided_on: date
    match_floor: float
    reflection_floor: float
    copy_floor: float
    min_face_side: float
    identity_floor: float

    @classmethod
    def parse(cls, document: object, origin: str = "face identity data") -> IdentityRules:
        return _Reader(origin).check(document)

    @classmethod
    def load(cls, path: Path = IDENTITY_PATH) -> IdentityRules:
        try:
            document = read_json_file(path, "face identity data")
        except (StrictJsonError, OSError) as error:
            raise FaceIdentityError(str(error)) from error
        return cls.parse(document, str(path))


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, FaceIdentityError)

    def check(self, document: object) -> IdentityRules:
        top = self.as_object(document, "the file")
        self.require_keys(
            top,
            "the file",
            ("schema_version", "version", "decided_on", "source", "what", "thresholds"),
        )
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_text(top, "source", "the file")
        self.require_text(top, "what", "the file")
        values = self._values(self.as_object(top["thresholds"], "thresholds"))
        return IdentityRules(
            version=self.require_text(top, "version", "the file"),
            decided_on=self.require_day(top, "decided_on", "the file"),
            **values,
        )

    def _values(self, body: Mapping[str, object]) -> dict[str, float]:
        self.require_keys(body, "thresholds", tuple(_BOUNDS))
        found: dict[str, float] = {}
        for name, (low, high) in _BOUNDS.items():
            where = f"thresholds/{name}"
            entry = self.as_object(body[name], where)
            self.require_keys(entry, where, ("value", "unit", "means"))
            self.require_text(entry, "unit", where)
            self.require_text(entry, "means", where)
            value = entry["value"]
            if not is_number(value) or not low <= value <= high:
                raise self.failure(
                    f"{where}/value",
                    f"must be a number from {low:g} to {high:g}, got {quoted(value)}",
                )
            found[name] = float(value)
        return found


@lru_cache(maxsize=1)
def shipped_identity_rules() -> IdentityRules:
    return IdentityRules.load()


@dataclass(frozen=True)
class SampledFace:
    """One face found in one sampled frame, with the identity the embedder gave it."""

    seconds: float
    box: FaceBox
    identity: object


@dataclass(frozen=True)
class Person:
    """A person the request shows, with the identities of their reference faces."""

    name: str
    references: tuple[object, ...]

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("a person needs a name")


def sample_faces(
    frames: Iterable[ColourFrame], models: FaceModels, rules: IdentityRules
) -> list[SampledFace]:
    """The faces of each frame large enough to score, each embedded once."""
    found: list[SampledFace] = []
    small = 0
    for frame in frames:
        for box in models.detector.detect(frame):
            if min(box.width, box.height) < rules.min_face_side:
                small += 1
                continue
            found.append(SampledFace(frame.seconds, box, models.embedder.embed(frame, box)))
    if small:
        LOG.info("%d faces under %g pixels were not scored", small, rules.min_face_side)
    return found


@dataclass
class _Group:
    person: str | None
    reflection: bool
    first: SampledFace
    scores: list[float] = field(default_factory=list)
    samples: list[SampledFace] = field(default_factory=list)


class IdentityScorer:
    """Turns the sampled faces of one file into the `faces` entries of its metrics."""

    def __init__(self, embedder: FaceEmbedder, rules: IdentityRules) -> None:
        self._embedder = embedder
        self._rules = rules

    def entries(self, samples: Sequence[SampledFace], people: Sequence[Person]) -> list[JsonObject]:
        """One entry per person shown, their reflections after them, then the extra faces."""
        return [entry for entry, _ in self.grouped(samples, people)]

    def grouped(
        self, samples: Sequence[SampledFace], people: Sequence[Person]
    ) -> list[tuple[JsonObject, tuple[SampledFace, ...]]]:
        """The entries, each with the samples it was scored from, for measures of those faces."""
        names = [person.name for person in people]
        if len(set(names)) != len(names):
            raise ValueError(f"each person is named once, got {names}")
        groups: dict[tuple[str, bool], _Group] = {}
        extras: list[_Group] = []
        for when in sorted({sample.seconds for sample in samples}):
            frame = [sample for sample in samples if sample.seconds == when]
            self._place(frame, people, groups, extras)
        found: list[tuple[JsonObject, tuple[SampledFace, ...]]] = []
        for person in people:
            own = groups.get((person.name, False))
            if own:
                found.append((self._entry(person, own), tuple(own.samples)))
            else:
                found.append(({"person": person.name, "readable": False}, ()))
            mirrored = groups.get((person.name, True))
            if mirrored:
                found.append((self._entry(person, mirrored), tuple(mirrored.samples)))
        found += [(_extra(group), tuple(group.samples)) for group in extras]
        LOG.info("%d samples gave %d face entries", len(samples), len(found))
        return found

    def _place(
        self,
        frame: Sequence[SampledFace],
        people: Sequence[Person],
        groups: dict[tuple[str, bool], _Group],
        extras: list[_Group],
    ) -> None:
        copies = self._copies(frame)
        best = {id(sample): self._best(sample, people) for sample in frame}
        claimed: dict[str, SampledFace] = {}
        # The surest face claims its person first; a second face like them in the frame is not them.
        for sample in sorted(frame, key=lambda each: best[id(each)][1], reverse=True):
            name, score = best[id(sample)]
            if id(sample) in copies or name is None or score < self._rules.match_floor:
                continue
            if name not in claimed:
                claimed[name] = sample
                self._add(groups, name, False, sample, score)
        for sample in frame:
            original = copies.get(id(sample))
            owner = _owner(original, claimed) if original is not None else None
            if owner is not None:
                person = next(each for each in people if each.name == owner)
                self._add(groups, owner, True, sample, self._match(sample, person))
            elif all(sample is not each for each in claimed.values()):
                self._extra(extras, sample, reflection=original is not None)

    def _copies(self, frame: Sequence[SampledFace]) -> dict[int, SampledFace]:
        """Each face that copies a larger one in the same frame, mapped to that larger face."""
        copies: dict[int, SampledFace] = {}
        for first in frame:
            for second in frame:
                if first is second or _area(first) >= _area(second):
                    continue
                close = self._embedder.similarity(first.identity, second.identity)
                if close >= self._rules.reflection_floor:
                    copies[id(first)] = second
        return copies

    def _best(self, sample: SampledFace, people: Sequence[Person]) -> tuple[str | None, float]:
        scored = [
            (person.name, self._match(sample, person)) for person in people if person.references
        ]
        return max(scored, key=lambda each: each[1], default=(None, -1.0))

    def _match(self, sample: SampledFace, person: Person) -> float:
        return max(self._embedder.similarity(sample.identity, ref) for ref in person.references)

    def _add(
        self,
        groups: dict[tuple[str, bool], _Group],
        name: str,
        reflection: bool,
        sample: SampledFace,
        score: float,
    ) -> None:
        group = groups.setdefault((name, reflection), _Group(name, reflection, sample))
        group.scores.append(score)
        group.samples.append(sample)

    def _extra(self, extras: list[_Group], sample: SampledFace, reflection: bool) -> None:
        for group in extras:
            if group.reflection != reflection:
                continue
            if (
                self._embedder.similarity(sample.identity, group.first.identity)
                >= self._rules.match_floor
            ):
                group.samples.append(sample)
                return
        extras.append(_Group(None, reflection, sample, samples=[sample]))

    def _entry(self, person: Person, group: _Group) -> JsonObject:
        entry: JsonObject = {
            "person": person.name,
            "readable": True,
            "similarity": {
                "median": round(median(group.scores), _DIGITS),
                "min": round(min(group.scores), _DIGITS),
            },
        }
        flags = [REFLECTION] if group.reflection else []
        if not group.reflection and self._copied(group, person):
            flags.append(COPY_PASTE)
        if flags:
            entry["flags"] = flags
        return entry

    def _copied(self, group: _Group, person: Person) -> bool:
        """Whether the samples sit, as a median, too close to one single reference face."""
        return any(
            median(self._embedder.similarity(each.identity, ref) for each in group.samples)
            >= self._rules.copy_floor
            for ref in person.references
        )


def _owner(original: SampledFace, claimed: Mapping[str, SampledFace]) -> str | None:
    return next((name for name, sample in claimed.items() if sample is original), None)


def _area(sample: SampledFace) -> float:
    return sample.box.width * sample.box.height


def _extra(group: _Group) -> JsonObject:
    entry: JsonObject = {"readable": True}
    if group.reflection:
        entry["flags"] = [REFLECTION]
    return entry
