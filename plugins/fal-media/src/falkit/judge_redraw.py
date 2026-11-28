"""A redraw as an edit of the plan document: the new request, and who now takes its output."""

from __future__ import annotations

import copy
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from falkit.judge_answer import Answer, QuestionAnswer
from falkit.judge_chain import (
    chain_members,
    chain_root,
    free_id,
    holders_of,
    later_in_chain,
    redraws_in_chain,
    with_calls,
)
from falkit.judge_fix import FixEdit, fix_picture
from falkit.judge_fix_prompt import sentences_of
from falkit.judge_labels import first_frame_request
from falkit.judge_plan_file import bump_contract
from falkit.judge_redraw_prompt import amend_prompt, corrections_of
from falkit.judge_repoint import json_object, position_of, repoint, requests_of
from falkit.judge_standing import (
    MAX_REDRAWS,
    fix_blocker,
    redraw_blocker,
    restage_advice,
    standing_of,
)
from falkit.keep_out import scrub
from falkit.ledger_cli_write import Refusal
from falkit.media_forms import FILE_PREFIX
from falkit.plan_model import Step, id_problem
from falkit.plan_redraws import REDRAWN_KINDS
from falkit.plan_schema import PlanSchemas
from falkit.plan_status import PlanStatus
from falkit.text import quoted

LOG = logging.getLogger(__name__)

Json = dict[str, object]
# `redraws` came with the 0.5 series of the generation-plan contract.
REDRAW_CONTRACT = "0.5.0"


# The sentences an edit prompt opens with to name its pictures; a text-to-image draw has none.
_PICTURE_ROLES = re.compile(
    r"(?:^|(?<=[.!?]) )Image \d+ [^.!?]*[.!?] ?|Keep these as the pictures show them\. ?"
)
# A clause that points at a picture the draw no longer gets: " like the card of picture 1".
_PICTURE_CLAUSE = re.compile(
    r",?\s+(?:like|as in|from|matching)\s+[^,.;:]*?\b(?:picture|image|photo)\s+\d+", re.IGNORECASE
)
_EDIT_SUFFIX = "/edit"


@dataclass(frozen=True)
class RedrawEdit:
    """The plan document with the redraw in it, and what else the edit changed."""

    document: Json
    request: Json
    request_id: str
    root: str
    number: int
    fields: Json
    prompt: str
    repointed: tuple[str, ...]
    first_frame_fix: FixEdit | None
    notes: tuple[str, ...]
    # Set where the first frame of the take is drawn again, for a fault of its framing.
    first_frame_redraw: RedrawEdit | None = None
    # Takes that already have a call: they keep the old output and wait for the person's retake.
    kept: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Drawing:
    """What a redraw of one request is to be: its root, its number, its id and its takers."""

    step: Step
    root: Step
    number: int
    name: str
    holders: tuple[Step, ...]
    kept: tuple[str, ...] = ()


def _new_id(status: PlanStatus, root: Step, number: int) -> tuple[str, int]:
    name, number = free_id(status, root, "redraw", number)
    reason = id_problem(name)
    if reason is not None:
        raise Refusal(f"the id {quoted(name)} of the redraw {reason}")
    return name, number


@dataclass(frozen=True)
class _FrameSource:
    """The request a take's first frame comes from, and the take's own chain, which it is for."""

    take: Step
    frame: Step
    chain: frozenset[str]

    @property
    def cut(self) -> bool:
        """A frame cut from a take by `@frame:`, which only a redraw of that take changes."""
        return self.frame.kind == "video"


def _first_frame_of(status: PlanStatus, take: Step, how: str) -> _FrameSource:
    plan = status.plan
    target = first_frame_request(take)
    frame = None if target is None else plan.step(target)
    if frame is None or frame.kind not in ("image", "video"):
        raise Refusal(
            f"{take.id} shows a fault of its first frame, which is not a picture this plan makes, "
            f"so it cannot be {how} first; flag the take for the person"
        )
    return _FrameSource(take, frame, frozenset(each.id for each in chain_members(plan, take)))


def _fix_first_frame(
    document: Json,
    status: PlanStatus,
    first: _FrameSource,
    inherited: list[QuestionAnswer],
    schemas: PlanSchemas,
) -> FixEdit:
    """Fixes the picture the take starts from; the take itself keeps the picture it took."""
    take, frame, chain = first.take, first.frame, first.chain
    blocker = fix_blocker(standing_of(status, frame, ignoring=chain))
    if blocker is not None:
        raise Refusal(
            f"{take.id} shows a fault of its first frame {frame.id}, which cannot be fixed first: "
            f"{blocker}; flag the take for the person"
        )
    return fix_picture(document, status, frame, sentences_of(inherited), schemas, unmoved=chain)


def _redraw_first_frame(
    document: Json,
    status: PlanStatus,
    first: _FrameSource,
    inherited: list[QuestionAnswer],
    limit: int,
) -> RedrawEdit:
    """Draws the still the take starts from again, as an edit would keep its camera, or the take
    its first frame is cut from, as no edit reaches a cut frame."""
    take, frame, chain = first.take, first.frame, first.chain
    blocker = redraw_blocker(standing_of(status, frame, ignoring=chain, redraw_limit=limit))
    if blocker is not None:
        shown = (
            f"its first frame, cut from {frame.id}, and {frame.id}"
            if first.cut
            else f"the framing of its first frame {frame.id}, which"
        )
        raise Refusal(
            f"{take.id} shows a fault of {shown} cannot be drawn again first: {blocker}; "
            "flag the take for the person"
        )
    if first.cut:
        LOG.info(
            "%s starts from a frame cut from %s, so that take is drawn again", take.id, frame.id
        )
    drawing = _drawing(status, frame, chain, limit)
    return _draw_again(
        document, drawing, (*sentences_of(inherited), *corrections_of(inherited, drawing.root))
    )


def _base(step: Step, root: Step) -> Step:
    """A redraw copies the last redraw, which holds the earlier findings, else the root."""
    return step if step.redraws is not None else root


def _guarded(
    status: PlanStatus,
    step: Step,
    unmoved: frozenset[str] = frozenset(),
    limit: int = MAX_REDRAWS,
    keep_called: bool = False,
) -> tuple[Step, int, tuple[Step, ...], tuple[str, ...]]:
    """The root, the number of the new redraw, the takers to move and those that keep the old
    output because they have a call (a refusal unless `keep_called`)."""
    plan = status.plan
    if step.kind not in REDRAWN_KINDS:
        raise Refusal(f"{step.id} makes {step.kind}; only a picture or a take is redrawn")
    if later := later_in_chain(plan, step):
        raise Refusal(f"{', '.join(later)} already stands after {step.id}; judge that one")
    number = redraws_in_chain(plan, step) + 1
    if number > limit:
        reached = (
            "the most allowed" if limit == MAX_REDRAWS else f"the limit this run sets is {limit}"
        )
        raise Refusal(
            f"{step.id} is drawn again {number - 1} times already, {reached}; "
            f"{restage_advice(chain_root(plan, step).id)}"
        )
    # The requests in `unmoved` are being drawn again themselves, so they keep what they took.
    holders = tuple(each for each in holders_of(plan, step.id) if each.id not in unmoved)
    called = with_calls(status, holders)
    if called and not keep_called:
        raise Refusal(
            f"{', '.join(called)} took the output of {step.id} and already has a call, so it is "
            "not replaced under them; flag it for the person"
        )
    moved = tuple(each for each in holders if each.id not in called)
    return chain_root(plan, step), number, moved, called


def _drawing(
    status: PlanStatus,
    step: Step,
    unmoved: frozenset[str] = frozenset(),
    limit: int = MAX_REDRAWS,
    keep_called: bool = False,
) -> _Drawing:
    root, number, holders, kept = _guarded(status, step, unmoved, limit, keep_called)
    name, number = _new_id(status, root, number)
    return _Drawing(step, root, number, name, holders, kept)


def _without_files(request: Json, schemas: PlanSchemas) -> str | None:
    """Takes the user's files out of a redraw of a picture that copied them, and makes it a
    text-to-image draw when no other picture is left. Returns a note, None when it sent no file."""
    fields = json_object(request["input"])
    sent = fields.get("image_urls")
    if not isinstance(sent, list) or not any(
        isinstance(each, str) and each.startswith(FILE_PREFIX) for each in sent
    ):
        return None
    kept = [each for each in sent if not (isinstance(each, str) and each.startswith(FILE_PREFIX))]
    prompt = fields.get("prompt")
    if isinstance(prompt, str):
        fields["prompt"] = _PICTURE_CLAUSE.sub("", _PICTURE_ROLES.sub("", prompt)).strip()
    if kept:
        fields["image_urls"] = kept
        return "the user's file is not sent again: the picture copied it"
    endpoint = str(request["endpoint"])
    drawn = endpoint.removesuffix(_EDIT_SUFFIX)
    if drawn == endpoint or schemas.find(drawn) is None:
        raise Refusal(
            f"{endpoint} has no text-to-image form with a pinned schema, so the copy cannot be "
            "drawn from words; flag the picture for the person"
        )
    del fields["image_urls"]
    request["endpoint"] = drawn
    LOG.info("redraw of a copy goes from %s to %s, with no picture sent", endpoint, drawn)
    return f"drawn from words at {drawn}, with no picture sent: the picture copied its file"


def _draw_again(
    edited: Json,
    drawing: _Drawing,
    sentences: Sequence[str],
    rewire: tuple[str, str] | None = None,
    from_words: PlanSchemas | None = None,
) -> RedrawEdit:
    """Adds the redraw right after its request in the document and points its takers at it.

    `rewire` is a picture the request took and the picture the redraw starts from instead;
    `from_words` is set for a picture that copied its files, which the redraw does not send again.
    """
    step, root, name = drawing.step, drawing.root, drawing.name
    requests = requests_of(edited)
    base = _base(step, root)
    request = copy.deepcopy(requests[position_of(requests, base.id)])
    fields = json_object(request.get("input"))
    prompt = fields.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise Refusal(f"{base.id} has no prompt text to amend")
    fields["prompt"] = scrub(amend_prompt(prompt, sentences), base.keep_out)
    request.update({"id": name, "redraws": root.id, "input": fields})
    note = None if from_words is None else _without_files(request, from_words)
    # A joint is written once on each side; the redraw stands for its root through the chain.
    request.pop("joins", None)
    # The redraw's prompt is the code's amendment, whoever wrote the prompt it amends.
    request.pop("prompt_source", None)
    if rewire is not None:
        repoint(request, *rewire)
    requests.insert(position_of(requests, step.id) + 1, request)
    for holder in drawing.holders:
        repoint(requests[position_of(requests, holder.id)], step.id, name)
    LOG.info("redraw %s of %s: %d request(s) now take it", name, step.id, len(drawing.holders))
    final = json_object(request["input"])
    return RedrawEdit(
        edited,
        request,
        name,
        root.id,
        drawing.number,
        final,
        str(final["prompt"]),
        tuple(each.id for each in drawing.holders),
        None,
        () if note is None else (note,),
        kept=drawing.kept,
    )


def plan_redraw(
    document: Mapping[str, object],
    status: PlanStatus,
    answer: Answer,
    schemas: PlanSchemas,
    limit: int = MAX_REDRAWS,
) -> RedrawEdit:
    """Adds `<root>-redraw<n>` right after the judged request and points its takers at it."""
    step = answer.sheet.step
    drawing = _drawing(status, step, limit=limit)
    inherited = [entry for entry in answer.acting if entry.in_first_frame]
    own = [entry for entry in answer.acting if not entry.in_first_frame]
    sentences = sentences_of(own)
    if not sentences and not inherited:
        raise Refusal(
            f"{step.id} cannot be drawn again from this answer: none of its faults has a "
            "sentence to put in the prompt; give each failed question a fix"
        )
    edited: Json = copy.deepcopy(dict(document))
    # Raised first, so the fix of the first frame does not name an older version of its own.
    notes = [note for note in [bump_contract(edited, REDRAW_CONTRACT, "redraws")] if note]
    fixed: FixEdit | None = None
    redrawn: RedrawEdit | None = None
    rewire: tuple[str, str] | None = None
    if inherited:
        framing = any(entry.framing for entry in inherited)
        first = _first_frame_of(status, step, "drawn again" if framing else "fixed")
        if framing or first.cut:
            redrawn = _redraw_first_frame(edited, status, first, inherited, limit)
            rewire = (first.frame.id, redrawn.request_id)
        else:
            fixed = _fix_first_frame(edited, status, first, inherited, schemas)
            edited, notes = fixed.document, [*notes, *fixed.notes]
            rewire = (first.frame.id, fixed.request_id)
    copied = schemas if any(entry.copies for entry in own) else None
    drawn = _draw_again(
        edited, drawing, (*sentences, *corrections_of(own, drawing.root)), rewire, copied
    )
    return replace(
        drawn,
        first_frame_fix=fixed,
        first_frame_redraw=redrawn,
        notes=(*notes, *drawn.notes),
    )


def plan_pair_redraw(
    document: Mapping[str, object], status: PlanStatus, step: Step, sentences: Sequence[str]
) -> RedrawEdit:
    """Adds `<root>-redraw<n>` of a take at fault across a joint, its prompt amended with what
    must carry across; the take keeps the first frame it was sent."""
    if step.kind != "video":
        raise Refusal(f"{step.id} makes {step.kind}; only a take is drawn again for a joint")
    if not any(text.strip() for text in sentences):
        raise ValueError("a take is drawn again for a joint only with a sentence to amend")
    drawing = _drawing(status, step)
    edited: Json = copy.deepcopy(dict(document))
    notes = tuple(note for note in [bump_contract(edited, REDRAW_CONTRACT, "redraws")] if note)
    return replace(_draw_again(edited, drawing, sentences), notes=notes)


def plan_user_redraw(
    document: Mapping[str, object],
    status: PlanStatus,
    step: Step,
    sentence: str,
    limit: int = MAX_REDRAWS,
) -> RedrawEdit:
    """Adds `<root>-redraw<n>` for a picture or take the user sent back, its prompt amended with
    their sentence; the judge's decision is not read, so it works after a pass, a flag or a fix."""
    if not sentence.strip():
        raise Refusal(f"a redraw of {step.id} for the user needs the sentence to add to its prompt")
    drawing = _drawing(status, step, limit=limit, keep_called=True)
    edited: Json = copy.deepcopy(dict(document))
    notes = tuple(note for note in [bump_contract(edited, REDRAW_CONTRACT, "redraws")] if note)
    return replace(_draw_again(edited, drawing, [sentence.strip()]), notes=notes)
