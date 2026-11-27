"""Questions that hold a picture against the set and the staging: the furniture against the
blockouts of the floor plan, who faces whom, prop shapes against their pictures, and the eyes.

Judges passed takes whose set contradicted the plan and the shot before, and a woman speaking to
the camera with her back to the man she addressed (one 12-shot ad, 2026-11-14). The second
calibration round (2026-11-15, tests/calibration/set_staging_round_2.json, 10 fresh takes of
that ad) held for set_layout and facing_whom. The prop and eyes round (2026-11-15,
tests/calibration/prop_eyes_round.json, 19 takes of that ad) held for eyes_off_lens; prop_shape
missed renamed props, and it and eyes_to_lens stay UNTESTED. The second prop round (2026-11-15,
tests/calibration/prop_round_2.json) caught drift from a picture, but a prompt naming another prop
still won over it, so prop_shape stays UNTESTED.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from falkit.judge_labels import blockout_texts
from falkit.judge_shows import Asked
from falkit.plan_model import Step
from falkit.plan_shows import ShownPerson

LOG = logging.getLogger(__name__)


def set_questions(step: Step, labels: Mapping[str, str]) -> tuple[Asked, ...]:
    """The questions of a picture's set and staging, from what its request says it shows."""
    shows = step.shows
    if shows is None:
        return ()
    asked: list[Asked] = []
    layout = _layout(step, labels)
    if layout is not None:
        asked.append(layout)
    people = shows.people or ()
    if sum(person.face_seen for person in people) >= 2:
        asked.append(_facing())
    asked += [_eyes(person) for person in people if person.eyes and person.face_seen]
    if shows.props and any(
        label not in _blockout_labels(step, labels) for label in labels.values()
    ):
        asked.append(_prop_shape(tuple(prop.name for prop in shows.props)))
    LOG.debug("%s: %d question(s) of the set and staging", step.id, len(asked))
    return tuple(asked)


def _blockout_labels(step: Step, labels: Mapping[str, str]) -> tuple[str, ...]:
    return tuple(labels[text] for text in blockout_texts(step) if text in labels)


def _layout(step: Step, labels: Mapping[str, str]) -> Asked | None:
    place = None if step.shows is None else step.shows.place
    blockouts = None if place is None else place.blockouts
    if blockouts is None:
        return None
    iso = None if blockouts.iso is None else labels.get(blockouts.iso)
    camera = None if blockouts.camera is None else labels.get(blockouts.camera)
    named = [
        f"{label} {what}"
        for label, what in (
            (iso, "the whole floor seen from above at an angle"),
            (camera, "the floor from the camera this picture is drawn from"),
        )
        if label is not None
    ]
    if not named:
        return None
    pictures = " and ".join(label for label in (iso, camera) if label is not None)
    moving = (
        " As the camera moves, hold each wall against the blockout as it turns into view: a door, "
        "window or fitting that appears on it needs a box there."
        if step.kind == "video"
        else ""
    )
    return Asked(
        "set_layout",
        "major",
        "location",
        f"Does every door, window and piece of furniture stand where the blockout {pictures} puts "
        "it, on the same wall and facing the same way?",
        f"The blockout is the set drawn from its floor plan as grey boxes: {'; '.join(named)}. "
        "List each door, window and piece of furniture the picture shows at any moment, and find "
        "its box by its place among the others. Fail when a piece stands elsewhere, faces another "
        "way, is added or doubled, or when a door or window is on a wall where the blockout has "
        "none, whether or not the prompt names that wall. What shows through a door or window is "
        "the set too: steps, a stair, a path or a building outside that the blockout puts "
        "elsewhere or lacks is a fault. Surfaces, colours, materials and small objects that no "
        "box stands for are no fault, and neither is a piece the frame leaves out. The evidence "
        "names each door and window seen and the wall it is on." + moving,
        labels=tuple(label for label in (iso, camera) if label is not None),
    )


def _facing() -> Asked:
    return Asked(
        "facing_whom",
        "critical",
        "other",
        "Does each person face the one the prompt has them speak to or look at, with nobody "
        "turned away from the person they address?",
        "Find which way each body and face is turned, and whom the prompt has them address. Fail "
        "when someone speaks to or looks at a person with their back, or the back of their head, "
        "turned to them, when two who talk face away from each other, or when one looks into the "
        "camera while another speaks to them and the prompt does not ask for it. A speaker who "
        "talks into the lens while the one they address is behind them, or beside them out of "
        "their sight, fails too, however warm the line. Answer unverified when the faces cannot "
        "be seen.",
    )


def _eyes(person: ShownPerson) -> Asked:
    if person.eyes == "lens":
        return Asked(
            f"eyes_to_lens:{person.name}",
            "minor",
            "other",
            f"Does {person.name} look straight into the lens, as the shot asks?",
            f"Find the eyes of {person.name}: eyes that meet the viewer's look into the lens. "
            "Fail when they look elsewhere throughout. Answer unverified when the eyes cannot be "
            "seen.",
        )
    return Asked(
        f"eyes_off_lens:{person.name}",
        "major",
        "other",
        f"Does {person.name} keep their eyes off the lens, never looking straight into the camera?",
        f"Find the eyes of {person.name}: eyes that meet the viewer's look into the lens. Fail "
        "when they look straight into the lens at any moment; a look just past it, at another "
        "person or at something in the scene is right. Answer unverified when the eyes cannot "
        "be seen.",
    )


def _prop_shape(names: tuple[str, ...]) -> Asked:
    return Asked(
        "prop_shape",
        "major",
        "continuity",
        "Does each prop keep the shape, parts and proportions of its picture among the references?",
        f"Find each prop ({', '.join(names)}) and the reference picture that shows it, where one "
        "does. Fail when its outline, its number of parts or its proportions differ from that "
        "picture, such as a sliding door for a hinged one or a bench for a chair; colour and "
        'light are no fault. A prop no reference shows is a pass with the evidence "no picture '
        'of it"; a prop whose picture the references list but mark NOT FOUND is unverified, not a '
        "pass.",
    )
