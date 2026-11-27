"""SCR-004: action lines carry no camera directions, because the shot list owns the camera."""

from __future__ import annotations

import re

from dramakit.findings import Issue
from dramakit.fountain import Script
from dramakit.fountain_craft import Lexicon, caseless

FIX = "Say what is in the scene and how it moves; the shot list chooses the camera."

# Terms of the trade that have no other use in an action line.
_TERMS = (
    "extreme close-up",
    "extreme closeup",
    "extreme wide shot",
    "wide shot",
    "medium shot",
    "medium close-up",
    "close-up",
    "closeup",
    "two-shot",
    "two shot",
    "establishing shot",
    "insert shot",
    "reaction shot",
    "over-the-shoulder shot",
    "over the shoulder shot",
    "tracking shot",
    "dolly shot",
    "crane shot",
    "aerial shot",
    "drone shot",
    "overhead shot",
    "pov shot",
    "handheld camera",
    "handheld shot",
    "dutch angle",
    "rack focus",
    "pull focus",
    "shallow focus",
    "deep focus",
    "depth of field",
    "wide-angle lens",
    "wide angle lens",
    "telephoto lens",
    "long lens",
    "fisheye lens",
    "anamorphic",
    "slow motion",
    "slow-motion",
    "time-lapse",
    "time lapse",
    "timelapse",
    "freeze frame",
    "split screen",
    "smash cut",
    "jump cut",
    "match cut",
    "whip pan",
    "slow pan",
    "quick pan",
    "crash zoom",
    "slow zoom",
    "dolly zoom",
    "push-in",
)
_CAMERA_ACTS = (
    "pans|tilts|pushes|pulls|tracks|follows|moves|dollies|cranes|zooms|holds|lingers|circles"
    "|orbits|drifts|rises|descends|reveals|cuts|stays|focuses|glides|sweeps|retreats|approaches"
    "|peers|finds"
)
_PHRASES = (
    # The camera is `the camera` or starts a sentence; a camera in the scene is left alone.
    rf"(?:^|(?<=[.!?:] )|(?<=the ))camera (?:{_CAMERA_ACTS})",
    r"camera (?:angle|shot|move(?:ment)?)",
    r"(?:high|low)[- ]angle (?:shot|view|camera)",
    r"bird['\N{RIGHT SINGLE QUOTATION MARK}]?s?[- ]eye view",
    r"close up (?:on|of)",
    r"pull(?:s|ing)? back to reveal",
    r"we (?:see|watch|follow|cut|pull|push|move|pan|stay|focus|notice|observe|view)",
    r"(?:enters?|exits?|leaves?|cross(?:es)?|fills?) (?:the )?frame",
    r"(?:into|out of) frame",
)
# Directions of a screenplay that are shouted: only the capitals mean the camera.
_SHOUTED = (
    "ANGLE ON|CLOSE ON|CLOSE UP|WIDE ON|TIGHT ON|PAN TO|PAN ACROSS|PAN UP|PAN DOWN|PAN LEFT"
    "|PAN RIGHT|TILT UP|TILT DOWN|TRACK WITH|TRACK IN|ZOOM IN|ZOOM OUT|PUSH IN|PULL BACK"
    "|PULL OUT|DOLLY IN|DOLLY OUT|CRANE UP|CRANE DOWN|CUT TO|DISSOLVE TO|FADE IN|FADE OUT"
    "|FADE TO|INTERCUT|POV|ECU|MCU|OTS"
)
_CAMERA = re.compile(rf"\b(?:{caseless(*map(re.escape, _TERMS), *_PHRASES)}|{_SHOUTED})\b")

_LEXICON = Lexicon(
    _CAMERA,
    "An action line gives a camera direction",
    "an action line names no shot, move or lens",
    FIX,
)


def camera_words(script: Script) -> list[Issue]:
    """One issue for each action row that gives a camera direction, naming what it found."""
    return _LEXICON.issues(script)
