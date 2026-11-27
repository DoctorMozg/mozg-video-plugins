"""The questions a take is asked about its movement: from its plan and from its scan."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, replace

from falkit.expect import Window
from falkit.judge_labels import SentFrames
from falkit.judge_layout import MAX_WINDOWS, WINDOW_KINDS, Layout
from falkit.judge_motion_verbs import ContactWords, shipped_contact_verbs
from falkit.judge_scan import ScanEvent
from falkit.judge_scan_render import describe_event, span_text
from falkit.judge_shows import Asked
from falkit.judge_take_scan import TakeScan
from falkit.plan_motion import ShownMotion
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# What the later phases tell a freeze and a bad start apart by: the key of the finding.
FREEZE_KEY = "freeze"
BAD_START_KEY = "bad_start"
CONTACT_KEY = "contact"
TURN_SHAPE_KEY = "turn_shape"
# A body that spins or whips round shows its back to the camera in the middle of the take.
_SPIN = re.compile(
    r"\b(?:spin(?:s|ning)?|twirl(?:s|ing)?|pirouette\w*|whirl(?:s|ing)?|rotat(?:es|ing)"
    r"|(?:turns?|swings?|wheels?|whips?) (?:all the way |right |fully )?(?:around|round)"
    r"|turns? (?:his|her|their|its) back)\b",
    re.IGNORECASE,
)
# A move of the camera a prompt asks for, which a still plan beside it contradicts.
_CAMERA_MOVE = re.compile(
    r"\b(?:push(?:es|ing)?[ -]in|pull(?:s|ing)?[ -](?:out|back)|dolly(?:ing)?|dollies"
    r"|zoom(?:s|ing)?[ -](?:in|out)|crane(?:s|ing)?[ -](?:up|down)|orbit(?:s|ing)?"
    r"|tracking shot|camera (?:pans|tilts|moves|drifts|tracks|follows|circles|rises|descends))\b",
    re.IGNORECASE,
)
_PRESET_KEYS = {"freeze": FREEZE_KEY, "bad_start": BAD_START_KEY}


@dataclass(frozen=True)
class TakeFacts:
    """What `judge sheet` measured of a take and drew of it: the scan and the sheet layout."""

    scan: TakeScan
    layout: Layout


@dataclass(frozen=True)
class Preset:
    """A finding the scan makes by itself: nobody is asked, and the judge's word cannot clear it."""

    key: str
    event: ScanEvent
    text: str


def action_question(action: str) -> Asked:
    return Asked(
        "action",
        "critical",
        "action",
        f"Does the take do what it was planned to do: {action}?",
        "Follow the cells in order and find where the action begins and where it ends. Fail when "
        "it does not happen, happens only in part, or is replaced by another action. Name the "
        "cells where it should show, and the ones that show what happens instead.",
        timed=True,
    )


def contact_question(found: ContactWords) -> Asked:
    """Critical when a verb breaks what it touches: a break with no touch has the take redrawn."""
    return Asked(
        CONTACT_KEY,
        "critical" if found.breaks else "major",
        "other",
        f"Is the touch seen before what it causes ({', '.join(found.words)})?",
        "Find the first frame where what strikes, pushes or throws touches the thing it acts on, "
        "and the first frame where that thing reacts: it cracks, breaks, moves or falls. Look at "
        "the large frames around each impact onset first (I1.1 to I1.3, and on) where the sheet "
        "has them, then at the cells. Fail when the thing reacts before the touch or with no "
        "touch at all, such as a door that splits before the boot reaches it or a glass that "
        "shatters on its own, and name the cells or large frames of the touch and of the "
        "reaction. Pass when nothing in the take reacts: a missing action fails the action "
        "question instead.",
        timed=True,
    )


def turn_shape_question() -> Asked:
    return Asked(
        TURN_SHAPE_KEY,
        "major",
        "anatomy",
        "While the subject spins or turns, does it keep the shape of the same body at every cell "
        "of the turn?",
        "Open the cells in the middle of the take, where the turn is half done, and follow the "
        "subject from the front through the side to the back. Fail when the side that faces the "
        "camera mid-turn is a face or a head where the back should be, when the body becomes a "
        "smooth rounded shape, a ball or a blob, or when limbs, clothes or props change between "
        "one cell and the next. Name the cells where the shape is wrong.",
        timed=True,
    )


def end_state_question(end_state: str) -> Asked:
    return Asked(
        "end_state",
        "major",
        "end_state",
        f"Does the take end in the state it was planned to end in: {end_state}?",
        "Compare the large last frame and the last cells with the description: who is where, what "
        "they hold and do, the pose and the place. Fail when the take ends in another state or "
        "stops short of it. Name the cells where the end should be reached.",
        timed=True,
    )


def start_state_question(start_state: str) -> Asked:
    return Asked(
        "start_state",
        "minor",
        "start_state",
        f"Does the take start in the state it was planned to start in: {start_state}?",
        "Compare the first cells with the description. Fail only on a clear mismatch; a start that "
        "the first frame the take was sent already shows is not a fault of the take. Name the "
        "first cell that matches.",
        timed=True,
    )


def _held_span(window: Window | None) -> tuple[str, str]:
    """Where the hold is asked: the whole take, or the window the shot plans to use."""
    if window is None:
        return (
            "from the first cell to the large last frame",
            "the first cell and the large last frame",
        )
    span = f"the cell nearest {window.in_s:g} s and the cell nearest {window.out_s:g} s"
    return (
        f"from {window.in_s:g} s to {window.out_s:g} s, the part of the take the shot uses",
        f"{span} (a move in the seconds outside them is cut away and is no fault)",
    )


def loose_static_question(window: Window | None = None) -> Asked:
    """The question of a shot planned still whose cut does not depend on the hold: a drift is a
    minor finding, mended by a trim to the steady part of the take (UNTESTED).
    """
    span, between = _held_span(window)
    return Asked(
        "static_holds",
        "minor",
        "pull_out",
        "The shot is planned still, though no cut depends on it: does the picture keep its size "
        f"and its place {span}?",
        f"Pick a fixed subject and compare its size and its place between {between}. A slow move "
        "of the camera is no reason to fail the take; fail when it ends clearly larger, smaller "
        "or elsewhere, and name the cells where the picture is steady. The take is then trimmed "
        "to that steady part (the planned window and its handles) rather than drawn again.",
        timed=True,
    )


def static_question(window: Window | None = None) -> Asked:
    span, between = _held_span(window)
    return Asked(
        "static_holds",
        "critical",
        "pull_out",
        f"The shot is locked off: does the picture keep its size and its place {span}?",
        "Pick a fixed subject (a person, a car, a post) and compare its size and its place in the "
        f"frame between {between}, and at the cells between. Fail "
        "when it ends larger (a push in: it fills more of the frame) or smaller (a pull out: more "
        "room around it), or when the horizon and the edges of walls and furniture move (a pan, "
        "a tilt, a roll, a drift). Name the cell where the change shows first.",
        timed=True,
    )


def push_in_question(size: str) -> Asked:
    return Asked(
        "static_push_in",
        "minor",
        "framing",
        f"The shot is locked off and planned as {size}: does the picture push in toward it?",
        "Compare the first cell with the large last frame. A picture that grows nearer toward "
        "the planned size is a fault of the take under the question whether the shot holds; fail "
        "this one only to record the planned size it moves toward, and name the cells where it "
        "starts and where it ends.",
        timed=True,
    )


def last_frame_question(label: str) -> Asked:
    return Asked(
        "lands_on_last_frame",
        "major",
        "other",
        f"Does the take end on the last frame it was sent, picture {label}?",
        f"Open {label} (listed under references) and compare it with the large last frame of the "
        "take: who is in it and where, the pose, the framing and the light. Fail when the take "
        "ends on another picture. Answer unverified when no picture to compare with can be opened.",
        labels=(label,),
        timed=True,
    )


_MOTION_PARTS = ("start_state", "action", "end_state")


def _plain(text: str) -> str:
    return " ".join(text.casefold().split()).rstrip(".")


def current_motion(
    motion: ShownMotion | None, parts: tuple[str, ...] | None, prompt: str | None
) -> tuple[ShownMotion | None, tuple[str, ...]]:
    """The planned movement as far as the prompt still says it, and a note for each part dropped.

    The exporter copies the shot's words into both `shows.motion` and the prompt; an edit of the
    prompt alone leaves the copy old. Where `context.prompt_parts` says the prompt was built from
    a part and its words are gone, the prompt is the current text and the copy is not asked.
    """
    if motion is None or not parts or prompt is None:
        return motion, ()
    current = _plain(prompt)
    stale = [
        key
        for key in _MOTION_PARTS
        if key in parts
        and getattr(motion, key) is not None
        and _plain(getattr(motion, key)) not in current
    ]
    notes = tuple(
        f"shows.motion.{key} ({quoted(getattr(motion, key))}) is no longer in the prompt that the "
        "context says is built from it, so the prompt's words are read and this part is not asked"
        for key in stale
    )
    return replace(motion, **dict.fromkeys(stale)), notes


def held_against_prompt(
    motion: ShownMotion | None, prompt: str | None
) -> tuple[ShownMotion | None, tuple[str, ...]]:
    """The planned movement without its hold where the prompt asks the camera to move, and a
    note that says so; a still plan beside such a prompt was copied or left behind."""
    if motion is None or not motion.static or prompt is None:
        return motion, ()
    move = _CAMERA_MOVE.search(prompt)
    if move is None:
        return motion, ()
    LOG.info("the prompt asks the camera to move (%s), so the hold is not asked", move.group(0))
    note = (
        f"shows.motion.static is true, but the prompt asks the camera to move "
        f"({quoted(move.group(0))}), so whether the picture holds is not asked"
    )
    return replace(motion, static=None, hold_required=None), (note,)


def motion_questions(
    motion: ShownMotion | None,
    sent: SentFrames,
    prompt: str | None = None,
    window: Window | None = None,
) -> list[Asked]:
    """The questions what a request says its take does asks; none for what it leaves unsaid."""
    asked: list[Asked] = []
    action = None if motion is None else motion.action
    if action is not None:
        asked.append(action_question(action))
    # The plan's action says what the take does; a plan without one leaves the prompt to say it.
    said = action if action is not None else prompt
    found = None if said is None else shipped_contact_verbs().found_in(said)
    if found is not None:
        LOG.debug("a touch with an effect is planned: %s", ", ".join(found.words))
        asked.append(contact_question(found))
    if said is not None and _SPIN.search(said):
        asked.append(turn_shape_question())
    if motion is not None:
        if motion.end_state is not None:
            asked.append(end_state_question(motion.end_state))
        if motion.start_state is not None:
            asked.append(start_state_question(motion.start_state))
        if motion.static and motion.hold_required is False:
            asked.append(loose_static_question(window))
        elif motion.static:
            asked.append(static_question(window))
            size = None if motion.camera is None else motion.camera.size
            if size is not None:
                asked.append(push_in_question(size))
    if sent.last is not None:
        asked.append(last_frame_question(sent.last))
    LOG.debug("the take's motion gives %d question(s)", len(asked))
    return asked


def _event_ask(event: ScanEvent) -> str:
    if event.kind == "cut":
        return (
            f"Does one shot run on unbroken between frames {event.from_frame} and "
            f"{event.to_frame} ({event.from_s:.2f} s to {event.to_s:.2f} s), where the scan "
            f"measured a jump of {event.score:.1f} grey levels?"
        )
    if event.kind == "flash":
        return (
            f"Does one shot run on unbroken through {span_text(event)}, where the scan found "
            "frames unlike the ones around them?"
        )
    return (
        f"Is the take free of black frames at {span_text(event)}, where the scan measured a mean "
        f"grey of {event.score:.1f}?"
    )


def _event_look(event: ScanEvent, facts: TakeFacts) -> str:
    window = facts.layout.window_for(event)
    if window is None:
        near = facts.layout.nearest(event.from_frame)
        where = (
            f"No window was drawn for it (the sheet holds {MAX_WINDOWS} at most): compare the "
            f"cells of the contact sheets around frame {event.from_frame}, nearest cell {near.ref}"
        )
    else:
        first, last = window.cells[0], window.cells[-1]
        where = (
            f"Open Picture {window.number}, the frames {first.frame} to {last.frame} at the take's "
            "own rate, and compare each cell with the one before it"
        )
    return (
        f"{where}. Fail on a change to another place, other light, other people or another "
        "framing from one cell to the next, on a flash of white or black, and on black frames. "
        "Pass when the cells follow one another as one shot: fast movement, a whip pan with "
        "motion blur or a change of light that the movement explains is no cut. Name the cells "
        "either side of the change."
    )


def _outside(event: ScanEvent, window: Window | None) -> bool:
    return window is not None and (event.to_s <= window.in_s or event.from_s >= window.out_s)


def event_questions(facts: TakeFacts, window: Window | None = None) -> list[Asked]:
    """A question for each cut, flash or black run the scan found, around its window: critical,
    or minor where it lies wholly outside the seconds the shot plans to use."""
    found = []
    for event in facts.scan.events_of(*WINDOW_KINDS):
        look = _event_look(event, facts)
        outside = _outside(event, window)
        if outside and window is not None:
            look += (
                f" It lies outside {window.in_s:g} s to {window.out_s:g} s, the part of the take "
                "the shot plans to use, so the trim leaves it out and a fault here is minor."
            )
        found.append(
            Asked(
                f"{event.kind}_seen:{event.from_frame}",
                "minor" if outside else "critical",
                "cut",
                _event_ask(event),
                look,
                timed=True,
            )
        )
    LOG.debug("the scan's events give %d question(s)", len(found))
    return found


def presets(facts: TakeFacts) -> list[Preset]:
    """The findings the scan makes without a question: a freeze, and a bad start."""
    return [
        Preset(_PRESET_KEYS[event.kind], event, describe_event(event))
        for event in facts.scan.events_of(*_PRESET_KEYS)
    ]
