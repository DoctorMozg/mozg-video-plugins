"""The question sheet of one request: the general questions plus those its `shows` asks."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from falkit.judge_colour import ColourKept
from falkit.judge_copies import copy_questions
from falkit.judge_cover import cover_questions
from falkit.judge_figures import figure_names
from falkit.judge_identity import IDENTITY_KEY, IdentityMiss
from falkit.judge_labels import SentFrames, is_frame, reference_labels, root_text, sent_frames
from falkit.judge_layout import Layout
from falkit.judge_motion import (
    TakeFacts,
    current_motion,
    event_questions,
    held_against_prompt,
    motion_questions,
    presets,
)
from falkit.judge_parts import part_questions
from falkit.judge_prior_faults import EditPictures, fault_questions
from falkit.judge_questions import JudgeQuestions, Severity, shipped_questions
from falkit.judge_reflection import reflection_questions, stays_clear_questions
from falkit.judge_scale import PairScope, ScalePair, frame_span_cm
from falkit.judge_scan import ScanEvent
from falkit.judge_set import set_questions
from falkit.judge_shows import Asked, questions_from
from falkit.judge_skin import COLOUR_TAG as COLOUR_TAG
from falkit.judge_skin import ReferenceColours, skin_questions, take_colour_questions
from falkit.plan_input import REF_PREFIX, references_in
from falkit.plan_model import Plan, Step
from falkit.plan_shows import ShownPerson
from falkit.text import quoted

LOG = logging.getLogger(__name__)

KINDS = ("image", "video")
# Sizes are asked right after the critical faults: a wrong size is the one the film showed most.
_RANK = {"critical": 0, "scale": 1, "major": 2, "minor": 3}
_FINGERPRINT_CHARS = 12
COLOUR_KEY = "colour_kept"
COLOUR_FIX = (
    "Bring back the colours of the references: skin, hair, eyes and clothes as saturated as "
    "there, not grey or washed out"
)
_ARTICLE = re.compile(r"^(?:the|an?)\s+", re.IGNORECASE)
_ONLY_COLOURS = "take only the colours from it and keep this picture's own scene and layout"
# A prop that is a ticket, a page or a card has ink and paper, not a material and a finish.
_PRINTED = re.compile(
    r"\b(?:ticket|magazine|card|poster|flyer|leaflet|newspaper|book|letter|note|paper|map|receipt"
    r"|banner|sign|label|cover|photograph|photo|print|page)s?\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SheetQuestion:
    """One numbered question; no severity means the observed ratio of its pair decides it."""

    id: str
    key: str
    severity: Severity | None
    tag: str
    ask: str
    look_for: str
    scale: ScalePair | None = None
    # True when even a pass has to say what was seen.
    evidence_required: bool = False
    # The R numbers of the pictures the question compares with.
    labels: tuple[str, ...] = ()
    # A question about movement: a fail of it names the cells of the take's sheet.
    timed: bool = False
    # Set for a finding the scan makes by itself: such a question is told, never asked.
    preset: ScanEvent | None = None
    # The sentence an edit is told for a finding that a measure makes by itself.
    fix: str | None = None


@dataclass(frozen=True)
class ColourLoss:
    """An edit that kept too little of the colour of `label`: the one picture it was made from,
    or, where `face` names a person, the face picture of them it was made from."""

    label: str
    kept: ColourKept
    face: str | None = None
    # What the picture mainly shows, which words the repair: a person, or the name of a prop or
    # a place; None where the request says nothing and the plain words are used.
    prop: str | None = None
    place: str | None = None

    @property
    def fix(self) -> str:
        """The edit's sentence for the lost colour, worded for what the picture shows."""
        if self.face is not None or (self.prop is None and self.place is None):
            return COLOUR_FIX
        if self.prop is not None:
            what = (
                "its ink, paper and print colours"
                if _PRINTED.search(self.prop)
                else ("its material and finish")
            )
            return (
                f"Bring back the colours of the {self.prop} in {self.label}: {what} as "
                f"saturated as there, not grey or washed out; {_ONLY_COLOURS}"
            )
        return (
            f"Bring back the colours of the {self.place} in {self.label}: walls, surfaces, light "
            f"and sky as saturated as there, not grey or washed out; {_ONLY_COLOURS}"
        )

    @property
    def text(self) -> str:
        kept = self.kept
        if self.face is None:
            told = (
                f"the picture keeps {kept.share:.0%} of the colour of {self.label}, the one "
                "picture it was made from"
            )
        else:
            told = (
                f"the face of {self.face} keeps {kept.share:.0%} of the colour of their face in "
                f"{self.label}, the face picture it was made from (read inside the face only)"
            )
        if kept.subject_only:
            told += " (read over the subject only, the plain ground left out)"
        return (
            f"{told} (mean saturation {kept.edit:.2f} against {kept.source:.2f}); "
            f"under {kept.min_share:.0%} the colour counts as lost (a share not yet calibrated)"
        )


def _bare(name: str) -> str:
    """A name without its leading article, which the sentence adds itself."""
    return _ARTICLE.sub("", name.strip())


def colour_loss(label: str, kept: ColourKept, step: Step) -> ColourLoss:
    """A loss of the whole picture, worded for what the request shows: a person keeps the plain
    words, a prop or a place the colours of its own kind."""
    shows = step.shows
    if shows is None or shows.people:
        return ColourLoss(label, kept)
    if shows.props:
        names = [_bare(each.name) for each in shows.props]
        return ColourLoss(label, kept, prop=names[0] if len(names) == 1 else "objects")
    if shows.place is not None:
        return ColourLoss(label, kept, place=_bare(shows.place.name))
    return ColourLoss(label, kept)


def prompt_of(step: Step) -> str | None:
    """The prompt the request sends, which the judge reads beside the picture."""
    prompt = step.input.get("prompt")
    return prompt if isinstance(prompt, str) and prompt.strip() else None


@dataclass(frozen=True)
class Sheet:
    """The questions a request's picture is asked, in numbered order; a take's adds its scan."""

    step: Step
    questions: tuple[SheetQuestion, ...]
    notes: tuple[str, ...] = ()
    presets: tuple[SheetQuestion, ...] = ()
    take: TakeFacts | None = None
    sent: SentFrames = field(default_factory=SentFrames)
    # Ties the code to its film: two plans may hold a request of one id and one prompt.
    plan_id: str = ""
    # The people of a first or last frame whose colour the judge is asked to box.
    figures: tuple[str, ...] = ()

    @property
    def layout(self) -> Layout | None:
        """The pictures of a take's sheet, which an answer cites cells of."""
        return None if self.take is None else self.take.layout

    @property
    def fingerprint(self) -> str:
        """Changes with the plan, request, prompt, questions and cells: a foreign answer shows."""
        questions = [[q.id, q.key, q.ask, q.evidence_required, q.timed] for q in self.questions]
        found = [[q.id, q.key, q.ask] for q in self.presets]
        layout = "" if self.layout is None else self.layout.key
        parts = [self.step.id, prompt_of(self.step) or "", questions, found, layout]
        if self.plan_id:
            parts.append(self.plan_id)
        digest = hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode("utf-8"))
        return digest.hexdigest()[:_FINGERPRINT_CHARS]

    def by_id(self, question_id: str) -> SheetQuestion | None:
        return next((q for q in self.questions if q.id == question_id), None)


def _unmarked(plan: Plan, step: Step, labels: dict[str, str]) -> dict[str, tuple[str, ...]]:
    """For each person, the request whose picture the input holds and which shows only them.

    The picture a fix repairs is left out: it is the fault, not a likeness to compare with.
    """
    found: dict[str, tuple[str, ...]] = {}
    for reference in references_in(step.input):
        source = plan.step(reference.target)
        if source is None or source.id == step.fixes or source.shows is None:
            continue
        people = source.shows.people
        if people is not None and len(people) == 1:
            label = labels[reference.text]
            found.setdefault(_key(people[0]), (label,))
    return found


def _listed(step: Step, listed: tuple[str, ...], labels: dict[str, str]) -> tuple[str, ...]:
    """The sheet's labels of the pictures the plan lists for a person, in the sheet's order."""
    # The picture a fix repairs stays out here too, whoever listed it.
    repaired = None if step.fixes is None else f"{REF_PREFIX}{step.fixes}"
    return tuple(sorted((labels[text] for text in listed if text != repaired), key=_place))


def _key(person: ShownPerson) -> str:
    return person.name.strip().casefold()


def _place(label: str) -> int:
    return int(label.removeprefix("R"))


def person_references(plan: Plan, step: Step) -> dict[str, tuple[str, ...]]:
    """For each person, the labels of the sheet's pictures that show their face.

    A person with an identity master is given that one picture. A person whose `references` the
    plan lists is given those, each resolved on its own and
    numbered after the input's pictures; a plan that states nothing of them falls back to the
    request whose picture the input holds and which shows only that person.
    """
    labels = reference_labels(step)
    found = _unmarked(plan, step, labels)
    people = () if step.shows is None or step.shows.people is None else step.shows.people
    for person in people:
        if person.identity is not None:
            # The master alone is what the face is compared with, whatever else shows the person.
            found[_key(person)] = (labels[person.identity],)
            continue
        if person.references is None:
            continue
        stated = _listed(step, person.references, labels)
        if stated:
            found[_key(person)] = stated
        else:
            found.pop(_key(person), None)
    return found


def _edit_pictures(plan: Plan, step: Step) -> EditPictures | None:
    """The sheet's labels of the picture an edit repairs and of its chain's root."""
    root = root_text(plan, step)
    if root is None or step.fixes is None:
        return None
    labels = reference_labels(step, root)
    repaired = labels.get(f"{REF_PREFIX}{step.fixes}")
    # An edit whose input does not hold the repaired picture has nothing to compare it with.
    return None if repaired is None else EditPictures(repaired, labels[root])


def _pair_scope(step: Step, frame: bool) -> PairScope:
    """What the request states of where both of a size pair can be in the picture."""
    size = None if step.context is None else step.context.size
    span = frame_span_cm(size, insert=step.insert is not None)
    plate = step.kind == "image" and not frame
    return PairScope(span, size, prompt_of(step) if plate else None)


def _rank(asked: Asked) -> int:
    # No severity means a size pair, which has its own place between critical and major.
    return _RANK["scale"] if asked.severity is None else _RANK[asked.severity]


def _numbered(ordered: list[Asked]) -> tuple[SheetQuestion, ...]:
    return tuple(
        SheetQuestion(
            f"Q{number}",
            a.key,
            a.severity,
            a.tag,
            a.ask,
            a.look_for,
            a.scale,
            a.evidence_required,
            a.labels,
            a.timed,
        )
        for number, a in enumerate(ordered, start=1)
    )


def _found(
    take: TakeFacts | None, colour: ColourLoss | None, identity: Sequence[IdentityMiss] = ()
) -> tuple[SheetQuestion, ...]:
    """What a measure finds by itself, numbered S1, S2, ... apart from the asked questions."""
    scanned = () if take is None else presets(take)
    found = [
        SheetQuestion(
            "", each.key, "major", "artefact", each.text, "told by the scan", preset=each.event
        )
        for each in scanned
    ]
    if colour is not None:
        found.append(
            SheetQuestion(
                "",
                COLOUR_KEY,
                "major",
                COLOUR_TAG,
                colour.text,
                "told by the colour measure",
                fix=colour.fix,
            )
        )
    found += [
        SheetQuestion(
            "",
            f"{IDENTITY_KEY}:{each.person}",
            "critical",
            "face_unlike",
            each.text,
            "told by the face measure",
            labels=(each.label,),
            fix=each.fix,
        )
        for each in identity
    ]
    return tuple(replace(each, id=f"S{number}") for number, each in enumerate(found, start=1))


def build_sheet(
    plan: Plan,
    step: Step,
    general: JudgeQuestions | None = None,
    take: TakeFacts | None = None,
    colour: ColourLoss | None = None,
    reference_colours: ReferenceColours | None = None,
    identity: Sequence[IdentityMiss] = (),
    earlier_faults: Sequence[str] = (),
) -> Sheet:
    """The sheet for a request; it is the same for the same plan and measures, ids included.
    Without `take` the scan's questions are left out; `colour` is an edit's lost colour, and
    `reference_colours` what judging each reference found of its own (none found: all kept);
    `identity` the faces of a picture that no identity master matches; `earlier_faults` what the
    chain's earlier requests were sent back for, asked of a redraw or a fix only."""
    if not isinstance(plan, Plan):
        raise ValueError(f"plan must be a Plan, got {quoted(plan)}")
    if not isinstance(step, Step):
        raise ValueError(f"step must be a Step, got {quoted(step)}")
    if step.kind not in KINDS:
        raise ValueError(f"{step.id} makes {step.kind}; the judge looks at pictures and videos")
    if take is not None and (not isinstance(take, TakeFacts) or step.kind != "video"):
        raise ValueError(f"take facts belong to a video request, and {step.id} makes {step.kind}")
    if colour is not None and (not isinstance(colour, ColourLoss) or step.kind != "image"):
        raise ValueError(f"a colour loss belongs to a picture, and {step.id} makes {step.kind}")
    if reference_colours is not None and step.kind != "image":
        raise ValueError(f"skin colour is asked of a picture, and {step.id} makes {step.kind}")
    catalogue = shipped_questions() if general is None else general
    frame = is_frame(plan, step)
    asked = [
        Asked(
            q.id,
            q.severity_for(frame=frame),
            q.tag,
            q.ask,
            q.look_for,
            evidence_required=q.evidence_required,
            timed=q.timed,
        )
        for q in catalogue.for_kind(step.kind)
    ]
    notes: tuple[str, ...] = ()
    figures: tuple[str, ...] = ()
    asked += reflection_questions(step.shows, step.premise)
    if step.kind == "image":
        asked += part_questions(prompt_of(step))
    asked += copy_questions(step)
    asked += set_questions(step, reference_labels(step))
    if step.shows is not None:
        faces = person_references(plan, step)
        figures = figure_names(plan, step, faces)
        derived = questions_from(step.shows, faces, scope=_pair_scope(step, frame))
        asked += derived.asked
        notes = derived.notes
        if step.shows.cover is not None:
            asked += cover_questions(step.shows.cover)
        if step.kind == "image":
            # A take matches its first frame, so a grey skin is caught where it is born: the still.
            found = ReferenceColours() if reference_colours is None else reference_colours
            skin = skin_questions(step.shows, faces, found)
            asked += skin.asked
            notes += skin.notes
    sent = SentFrames()
    if step.kind == "video":
        sent = sent_frames(step)
        planned = None if step.shows is None else step.shows.motion
        parts = None if step.context is None else step.context.prompt_parts
        motion, dropped = current_motion(planned, parts, prompt_of(step))
        motion, unheld = held_against_prompt(motion, prompt_of(step))
        notes += dropped + unheld
        asked += motion_questions(motion, sent, prompt_of(step), step.expect.window)
        asked += stays_clear_questions(prompt_of(step))
        asked += take_colour_questions(step.shows)
    if take is not None:
        asked += event_questions(take, step.expect.window)
    if step.redraws is not None or step.fixes is not None:
        asked += fault_questions(
            earlier_faults, asked, take=step.kind == "video", pictures=_edit_pictures(plan, step)
        )
    questions = _numbered(sorted(asked, key=_rank))
    LOG.info("%s: %d question(s) on the sheet", step.id, len(questions))
    if identity and step.kind != "image":
        raise ValueError(f"an identity miss belongs to a picture, and {step.id} makes {step.kind}")
    return Sheet(
        step, questions, notes, _found(take, colour, identity), take, sent, plan.plan_id, figures
    )
