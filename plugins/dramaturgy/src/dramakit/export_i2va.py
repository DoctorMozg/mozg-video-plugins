"""The prompt of an H3 take that opens on a first frame, in the record the vendor's guide gives
for image-to-video: a fixed first line, one description and the two sound fields. The wording is
the plugin's own reading of that guide and no take was made with it yet (UNTESTED).
"""

from __future__ import annotations

from collections.abc import Sequence
from types import MappingProxyType

from dramakit.export_h3_words import (
    ANGLES,
    camera_lines,
    sound_fields,
    soundscape,
)
from dramakit.export_text import capitalised, text_or_none
from dramakit.export_video_prompt import (
    ComposedPrompt,
    ShotView,
    compose_video_prompt,
    voice_statement,
)
from dramakit.profile_values import VideoPart
from dramakit.text import spelling_key

FIRST_LINE = (
    "For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) "
    "is fully referenced."
)
_COMPLETE_SIZES = ("shot", "close-up")
# What the record puts in the description, in the order the profile names them.
_DESCRIBED = (
    VideoPart.CAST,
    VideoPart.START_STATE,
    VideoPart.ACTION,
    VideoPart.CAMERA,
    VideoPart.SINGING,
    VideoPart.END_STATE,
)


def compose_record(view: ShotView, parts: Sequence[VideoPart]) -> ComposedPrompt:
    """The record of a take on a first frame; the sound fills its two fields, and the other parts,
    in the order given, make the description.
    """
    shared = [part for part in parts if part in _DESCRIBED and part is not VideoPart.CAMERA]
    said: dict[VideoPart, tuple[str, ...]] = dict(compose_video_prompt(view, shared).said)
    if VideoPart.CAMERA in parts and (camera := camera_lines(view.shot)):
        said[VideoPart.CAMERA] = tuple(camera)
    described = [part for part in parts if part in said]
    heard = soundscape(
        view.shot,
        sounds=view.sounds,
        voice=voice_statement(view),
        vocals_only=view.vocals_only,
        duration_s=view.asked_s,
    )
    said[VideoPart.AUDIO] = (heard,)
    description = " ".join(line for part in described for line in said[part])
    fields = "\n".join(sound_fields(heard))
    text = (
        f"{FIRST_LINE}\n\n"
        f"integrated_multimodal_description: [Shot 1] {_opening(view)} {description}".rstrip()
        + f"\n{fields}"
    )
    kept = (*described, VideoPart.AUDIO)
    return ComposedPrompt(text, kept, MappingProxyType({part: said[part] for part in kept}))


def _opening(view: ShotView) -> str:
    """The size and angle that open the one shot of the record."""
    camera = view.shot.camera
    size = None if camera is None else text_or_none(camera.size)
    if camera is None or size is None:
        return "Cinematic shot."
    shown = size if size.endswith(_COMPLETE_SIZES) else f"{size} shot"
    angle = ANGLES.get(spelling_key(camera.angle or ""))
    return f"{capitalised(shown)}{'' if angle is None else f' {angle}'}, cinematic."
