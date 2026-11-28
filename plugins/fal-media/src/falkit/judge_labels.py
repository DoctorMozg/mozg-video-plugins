"""The R numbers a judge sheet gives to the pictures its questions compare with."""

from __future__ import annotations

from dataclasses import dataclass

from falkit.judge_chain import chain_root
from falkit.media_forms import FILE_PREFIX, FRAME_PREFIX, FrameForm
from falkit.plan_input import REF_PREFIX, forms_in, media_in, split_ref
from falkit.plan_model import Plan, Step

# A frame cut from a take is a picture the request was sent, so the sheet numbers it too.
_PREFIXES = (REF_PREFIX, FILE_PREFIX, FRAME_PREFIX)
# Where the first and the last frame a take is sent sit in an image-to-video input.
_FIRST_FRAME = "input/image_url"
_LAST_FRAME = "input/end_image_url"


def label_at(position: int) -> str:
    """The label of the picture at this place (from 0) in the order the sheet lists them."""
    if position < 0:
        raise ValueError(f"position must not be negative, got {position}")
    return f"R{position + 1}"


def root_text(plan: Plan, step: Step) -> str | None:
    """The `@ref:` of the picture before any fix, for an edit; None for a request fixing none."""
    if step.fixes is None:
        return None
    return f"{REF_PREFIX}{chain_root(plan, step).id}"


def reference_texts(step: Step, root: str | None = None) -> tuple[str, ...]:
    """The sheet's pictures: the input's `@ref:`, `@file:` and `@frame:` strings, then the others.

    The others are the references the plan lists for a person's face, and their identity master,
    that the input does not hold, as when a take starts from a first frame that was drawn from
    them, and last the blockouts of the set. Each stands once. `root` is the picture an edit's
    chain started from; it comes last, so the labels of every other picture stay where they were.
    """
    found: list[str] = []
    for form in forms_in(step.input):
        if form.text.startswith(_PREFIXES) and form.text not in found:
            found.append(form.text)
    people = () if step.shows is None or step.shows.people is None else step.shows.people
    for person in people:
        found += [text for text in person.references or () if text not in found]
        if person.identity is not None and person.identity not in found:
            found.append(person.identity)
    found += [text for text in blockout_texts(step) if text not in found]
    if root is not None and root not in found:
        found.append(root)
    return tuple(found)


def blockout_texts(step: Step) -> tuple[str, ...]:
    """The blockouts of the set the judge holds the picture against: from above, then the camera."""
    place = None if step.shows is None else step.shows.place
    blockouts = None if place is None else place.blockouts
    if blockouts is None:
        return ()
    return tuple(each for each in (blockouts.iso, blockouts.camera) if each is not None)


def reference_labels(step: Step, root: str | None = None) -> dict[str, str]:
    """Each picture of the sheet with its label, so the sheet and its questions name it alike."""
    return {text: label_at(place) for place, text in enumerate(reference_texts(step, root))}


@dataclass(frozen=True)
class SentFrames:
    """The labels of the pictures a take was sent to start from and to end on, when it has them."""

    first: str | None = None
    last: str | None = None


def _frame_request(step: Step, field: str) -> str | None:
    for form in forms_in(step.input):
        if form.path == field and form.text.startswith(REF_PREFIX):
            return split_ref(form.text.removeprefix(REF_PREFIX))[0]
    return None


def first_frame_request(step: Step) -> str | None:
    """The request the take's first frame comes from: a still it is handed, or a take it is cut
    from by `@frame:`; None when it has none, or the frame form does not read."""
    found = _frame_request(step, _FIRST_FRAME)
    if found is not None:
        return found
    cut = (use.form for use in media_in(step.input) if use.path == _FIRST_FRAME)
    return next((form.source for form in cut if isinstance(form, FrameForm)), None)


def is_frame(plan: Plan, step: Step) -> bool:
    """Whether a take of the plan is sent the picture of this still as its first or last frame."""
    if step.kind != "image":
        return False
    return any(
        step.id in (_frame_request(each, _FIRST_FRAME), _frame_request(each, _LAST_FRAME))
        for each in plan.steps
        if each.kind == "video"
    )


def sent_frames(step: Step) -> SentFrames:
    """Which of the sheet's pictures the input hands the take as its first and last frame."""
    labels = reference_labels(step)
    where = {form.path: labels.get(form.text) for form in forms_in(step.input)}
    return SentFrames(where.get(_FIRST_FRAME), where.get(_LAST_FRAME))
