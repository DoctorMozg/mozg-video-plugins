"""The words of an H3 prompt that the image-to-video record and the reference prompt share: the
vendor's camera vocabulary and the two sound fields. They follow the vendor's guides and no take
was made with them yet (UNTESTED).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from dramakit.export_text import capitalised, sentence, text_or_none, tidy_number
from dramakit.export_wording import NOBODY_SPEAKS
from dramakit.package import Camera, Shot
from dramakit.package_terms import AudioContent
from dramakit.shot_cuts import first_cut
from dramakit.text import spelling_key

LOG = logging.getLogger(__name__)

H3_ENDPOINTS = ("minimax/h3/", "minimax/h3-max/")
NO_MUSIC = "N/A"
ONE_SHOT = "One continuous shot."
# What a shot that is planned still but needs no fixed frame is asked for: a move the models
# tend to make anyway (UNTESTED against "locked off").
GENTLE_MOVE = "slow push in"
STATIC = "Static shot: the camera position and lens remain still."
_NATURAL_AMBIENCE = "the natural ambience of the setting"
# The words of the vendor's camera vocabulary for each movement of the plugin's list.
_MOVES = {
    "static": STATIC,
    GENTLE_MOVE: "Slow push in: the camera moves very slowly toward the subject.",
    "push in": "Push in: the camera moves steadily toward the subject.",
    "pull out": "Pull out: the camera moves steadily away from the subject.",
    "track": "Tracking shot: the camera follows the subject as it moves.",
    "pan": "Pan: the camera turns horizontally on its spot.",
    "tilt up": "Tilt up: the camera turns upward on its spot.",
    "tilt down": "Tilt down: the camera turns downward on its spot.",
    "orbit": "Arc shot: the camera circles the subject.",
    "handheld": "Shake: the camera carries a slight handheld shake.",
}
ANGLES = {
    "eye level": "at eye level",
    "low angle": "from a low angle",
    "high angle": "from a high angle",
    "low": "from a low angle",
    "high": "from a high angle",
    "overhead": "from overhead",
    "first person": "in first person",
}


def is_h3(endpoint: str) -> bool:
    """Whether a fal endpoint is one of the H3 family, which the vendor's guides describe."""
    return endpoint.startswith(H3_ENDPOINTS)


def camera_lines(shot: Shot, *, hold_still: bool = False, with_note: bool = True) -> list[str]:
    """One camera sentence in the vendor's words for the one move of the shot, the note of the
    shot, then the line that asks for one shot, unless the words of the shot name a cut of their
    own. A shot that names no move is held still when `hold_still` asks for it; a prompt that says
    the note elsewhere leaves it out with `with_note`.
    """
    camera = shot.camera
    lines = [] if camera is None else _move(camera, hold_still)
    note = None if camera is None else text_or_none(camera.note)
    if note is not None and with_note:
        lines.append(sentence(f"Camera: {note}"))
    cut = first_cut(shot.action, shot.start_state, shot.end_state, note)
    if cut is not None:
        LOG.debug("shot %s names a cut (%r), so it is not asked to be one shot", shot.id, cut)
        return lines
    return [*lines, ONE_SHOT]


def _move(camera: Camera, hold_still: bool) -> list[str]:
    movement = text_or_none(camera.movement)
    if movement is None:
        return [STATIC] if hold_still else []
    found = _MOVES.get(spelling_key(movement))
    return [found if found is not None else sentence(f"The camera: {movement}")]


def soundscape(
    shot: Shot,
    *,
    sounds: Sequence[str],
    voice: str | None,
    vocals_only: bool,
    duration_s: float | None,
) -> str:
    """The `overall_soundscape` of a take: real ambience always, and a voice only where the shot
    has a written line, said as `voice`.
    """
    heard = "; ".join(sounds) or _NATURAL_AMBIENCE
    if shot.song_sync:
        return sentence(
            "The supplied audio is the whole soundtrack, the singing voice with nothing added"
            if vocals_only
            else "The supplied audio is the song and the whole soundtrack"
        )
    if shot.audio_content is AudioContent.SPEECH_LIPSYNC:
        return sentence(f"{capitalised(heard)}; {voice}") if voice else sentence(capitalised(heard))
    if shot.audio_content is AudioContent.SYNC_SFX:
        return sentence(f"{capitalised(heard)}{_when(shot.event_s, duration_s)}; {NOBODY_SPEAKS}")
    return sentence(f"{capitalised(heard)}; {NOBODY_SPEAKS}")


def sound_fields(text: str) -> list[str]:
    """The two sound fields, each a line of its own after the description."""
    return [f"overall_soundscape: {text}", f"non_diegetic_music: {NO_MUSIC}"]


def _when(at: float | None, duration_s: float | None) -> str:
    """The event sounds in sync with the picture; its second is said only where it lies inside the
    take, since a timecode past the end of the clip means nothing to the generator.
    """
    if at is None or duration_s is None or not 0 < at < duration_s:
        return ", in sync with the picture"
    return f", in sync with the picture at {tidy_number(at)} s"
