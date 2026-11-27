"""What a shot asked of its generator, written into the request for the generation journal."""

from __future__ import annotations

import re

from dramakit.export_model import JsonObject
from dramakit.export_text import text_or_none
from dramakit.export_video_prompt import ComposedPrompt
from dramakit.package import Package, Shot
from dramakit.profile_values import VideoPart
from dramakit.shot_last_frame import last_frame_form

# Words in double quotes are what the writer wants said or shown as written, such as a spoken line.
_QUOTED = re.compile(r'"[^"\n]+"|\u201c[^\u201d\n]+\u201d')


def take_context(
    package: Package, shot: Shot, prompt: ComposedPrompt, *, on_frame: bool
) -> JsonObject:
    """The camera words of the shot, how the take starts and ends, and how its prompt was made."""
    context: JsonObject = {}
    camera = shot.camera
    if camera is not None:
        for key, value in (
            ("size", camera.size),
            ("angle", camera.angle),
            ("movement", camera.movement),
        ):
            if (said := text_or_none(value)) is not None:
                context[key] = said
    context["on_frame"] = on_frame
    if (form := last_frame_form(package, shot)) is not None:
        context["last_frame"] = form.value
    context["prompt_parts"] = [part.value for part in prompt.parts]
    context["prompt_words"] = len(prompt.text.split())
    context["prompt_chars"] = len(prompt.text)
    if literals := _literals(prompt):
        context["prompt_literals"] = literals
    return context


def _literals(prompt: ComposedPrompt) -> list[str]:
    """What a fix or a redraw of the prompt must keep word for word: the lines of the camera part,
    which name the size, hold a static camera and ask for one take, then every quote, in order.
    """
    quotes = [found.group(0) for found in _QUOTED.finditer(prompt.text)]
    return list(dict.fromkeys([*prompt.said.get(VideoPart.CAMERA, ()), *quotes]))
