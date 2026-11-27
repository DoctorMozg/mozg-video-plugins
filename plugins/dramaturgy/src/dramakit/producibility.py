"""SHT-095: the class of each generated shot, read from what it asks of the video models, with the
reasons and one restaging for each. The limits are in data/producibility.json.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

from dramakit.catalog import Catalog
from dramakit.export_face_out import gets_a_frame, stages_a_face_out
from dramakit.findings import FixKind, Issue
from dramakit.package import Asset, Package, Shot
from dramakit.package_terms import Face
from dramakit.place_setting import setting_of
from dramakit.producibility_data import Kind, ProducibilityTable, Risk
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.shot_subjects import subjects_of
from dramakit.subject import Subject
from dramakit.text import counted
from dramakit.vocab_shared import shot_texts

LOG = logging.getLogger(__name__)

STATIC = "static"
SIMPLE_MOVE = "simple move"
COMPLEX_ACTION = "complex action"
SPIN = "spin or fast body motion"
# The kinds of the data file that name how the action moves, from the harshest down.
_MOTION_KINDS = {"spin": SPIN, "complex_action": COMPLEX_ACTION}


@dataclass(frozen=True)
class Reason:
    """One thing a shot asks, how risky it is, and what to change."""

    factor: str
    risk: Risk
    what: str
    restage: str


@dataclass(frozen=True)
class ShotRisk:
    shot_id: str
    path: str
    risk: Risk
    motion: str
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class Summary:
    """The shots of a package counted by class, and the score the rubric reads from them."""

    total: int
    low: int
    medium: int
    high: int
    score: int

    @property
    def high_share(self) -> float:
        return self.high / self.total if self.total else 0.0

    def line(self) -> str:
        return (
            f"producibility: {counted(self.total, 'generated shot')}, {self.low} low, "
            f"{self.medium} medium, {self.high} high ({self.high_share:.0%} high); "
            f"rubric criterion 11 reads {self.score} of 2"
        )


def classify(package: Package, catalog: Catalog) -> list[ShotRisk]:
    """The class of each generated shot in the order of the shot list; a package with no generated
    shot raises Unavailable, as the checks that judge generated shots do.
    """
    table = catalog.producibility
    words = _Words(table)
    return [
        _classify(_Reading(package, catalog, listed), table, words)
        for listed in generated_shots(package)
    ]


def summarize(risks: Sequence[ShotRisk], table: ProducibilityTable) -> Summary:
    high = sum(each.risk is Risk.HIGH for each in risks)
    medium = sum(each.risk is Risk.MEDIUM for each in risks)
    share = high / len(risks) if risks else 0.0
    score = 2 if share <= table.two_up_to else 1 if share <= table.one_up_to else 0
    return Summary(len(risks), len(risks) - high - medium, medium, high, score)


def producibility(subject: Subject) -> list[Issue]:
    """SHT-095: a warning for each shot of the high class, with its reasons and restagings."""
    risks = classify(subject.package, subject.catalog)
    issues = [_issue(each) for each in risks if each.risk is Risk.HIGH]
    LOG.debug("%d of %d generated shots are high risk", len(issues), len(risks))
    return issues


def report(risks: Sequence[ShotRisk], table: ProducibilityTable) -> str:
    """The shots that are not low, each with its reasons and restagings, then the summary line."""
    lines = []
    for each in risks:
        if each.risk is Risk.LOW:
            continue
        lines.append(f"{each.shot_id}: {each.risk.value} risk, motion {each.motion}")
        lines.extend(f"  - {why.what} -> {why.restage}" for why in each.reasons)
    lines.append(summarize(risks, table).line())
    return "\n".join(lines)


class _Words:
    """The word lists of the data file as patterns, built once for a table."""

    def __init__(self, table: ProducibilityTable) -> None:
        self.kinds = {each.id: (each, _pattern(each.words)) for each in table.kinds}
        self.simple = _pattern(table.simple_moves)

    def hit(self, kind: str, text: str) -> str | None:
        found = self.kinds[kind][1].search(text)
        return None if found is None else found.group(0).lower()


def _pattern(words: Sequence[str]) -> re.Pattern[str]:
    parts = (r"\s+".join(re.escape(part) for part in word.split()) for word in words)
    return re.compile(rf"\b(?:{'|'.join(parts)})\b", re.IGNORECASE)


@dataclass(frozen=True)
class _Reading:
    """What the class of one shot is read from."""

    package: Package
    catalog: Catalog
    listed: ListedShot

    @property
    def shot(self) -> Shot:
        return self.listed.shot


def _classify(reading: _Reading, table: ProducibilityTable, words: _Words) -> ShotRisk:
    listed, shot, package = reading.listed, reading.shot, reading.package
    text = " . ".join(part.text for part in shot_texts(listed))
    reasons: list[Reason] = []
    motion = _motion_of(text, words)
    for kind, _ in words.kinds.values():
        if (hit := words.hit(kind.id, text)) is not None:
            reasons.append(_reason_of_kind(kind, hit))
    reasons.extend(_count_reasons(reading, table))
    reasons.extend(_scale_reasons(package, shot, table))
    if stages_a_face_out(shot) and not gets_a_frame(shot):
        reasons.append(
            Reason(
                "face out of frame",
                Risk.HIGH,
                "the face is out of frame and the take is sent references",
                table.face_out_restage,
            )
        )
    return ShotRisk(shot.id, listed.path, _class_of(reasons, table), motion, tuple(reasons))


def _motion_of(text: str, words: _Words) -> str:
    for kind, label in _MOTION_KINDS.items():
        if words.hit(kind, text) is not None:
            return label
    return SIMPLE_MOVE if words.simple.search(text) else STATIC


def _reason_of_kind(kind: Kind, hit: str) -> Reason:
    return Reason(
        kind.id.replace("_", " "), kind.risk, f"{kind.id.replace('_', ' ')} ({hit})", kind.restage
    )


def _count_reasons(reading: _Reading, table: ProducibilityTable) -> list[Reason]:
    # Only subjects the bible declares count: an id it lacks is the reference check's fault.
    in_shot = subjects_of(reading.package, reading.shot)
    numbers = {
        "references": _pictures_sent(reading),
        "props": len(in_shot.props),
        "people": len(in_shot.characters),
    }
    found = []
    for name, number in numbers.items():
        limit = table.count(name)
        risk = limit.risk_of(number)
        if risk is not Risk.LOW:
            noun = name.removesuffix("s")
            found.append(Reason(name, risk, counted(number, noun), limit.restage))
    return found


def _pictures_sent(reading: _Reading) -> int:
    """The plates the take would be sent as references: those of the place view it is staged from,
    of each person whose face is in the frame and of each prop. A take that opens on a picture is
    sent none.
    """
    shot, package = reading.shot, reading.package
    if shot.first_frame is not None or shot.first_frame_source is not None or gets_a_frame(shot):
        return 0
    in_shot = subjects_of(package, shot)
    staged = () if shot.staging is None else shot.staging.subjects
    faceless = {each.id for each in staged if each.face is Face.OUT_OF_FRAME}
    sent = 0
    if in_shot.location is not None:
        plates = _plates_of(package, in_shot.location.id)
        chosen = setting_of(plates, shot, reading.catalog.families)
        sent += 0 if chosen.refusal is not None else len(chosen.plates)
    sent += sum(
        len(_plates_of(package, each.id)) for each in in_shot.characters if each.id not in faceless
    )
    return sent + sum(len(_plates_of(package, each.id)) for each in in_shot.props)


def _plates_of(package: Package, subject_id: str) -> list[Asset]:
    """The pictures of a subject that a take may be sent: not a frame, a source photo or a view."""
    return [
        each
        for each in package.assets
        if each.subject_id == subject_id
        and not (each.is_frame or each.is_source_photo or each.is_face_view)
    ]


def _scale_reasons(package: Package, shot: Shot, table: ProducibilityTable) -> list[Reason]:
    if not shot.characters:
        return []
    limit = table.scale
    found = []
    for prop_id in shot.props:
        prop = package.prop(prop_id)
        if prop is None or not prop.has_size or prop.size_cm is None:
            continue
        ratio = prop.size_cm / limit.person_height_cm
        if limit.small_below <= ratio <= limit.large_above:
            continue
        found.append(
            Reason(
                "scale",
                Risk.HIGH,
                f"{prop.name} is {ratio:.2f} of a person's height next to them",
                limit.restage,
            )
        )
    return found


def _class_of(reasons: Sequence[Reason], table: ProducibilityTable) -> Risk:
    if any(each.risk is Risk.HIGH for each in reasons):
        return Risk.HIGH
    if len(reasons) >= table.high_when_medium:
        return Risk.HIGH
    return Risk.MEDIUM if reasons else Risk.LOW


def _issue(each: ShotRisk) -> Issue:
    reasons = "; ".join(why.what for why in each.reasons)
    return Issue(
        each.path,
        f"Shot {each.shot_id} is high producibility risk: {reasons}. Takes of such shots passed "
        "the physical judge rarely in the films measured, and the fixes that worked changed the "
        "design of the shot.",
        f"{each.path} asks {reasons}",
        FixKind.CREATIVE,
        " ".join(dict.fromkeys(why.restage for why in each.reasons)),
    )
