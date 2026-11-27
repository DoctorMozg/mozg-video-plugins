"""Where what a request promises about its file contradicts its input or its own kind."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import asdict

from falkit.estimate_core import Fields, UnpriceableInputError, plain
from falkit.plan_model import Step

# A file's length is never exact, so only a gap of this many seconds is a contradiction.
LENGTH_TOLERANCE_S = 0.5
# Frame sizes are rounded to even pixels, so a ratio only has to match within this share.
RATIO_TOLERANCE = 0.03
_RATIO = re.compile(r"([1-9][0-9]*):([1-9][0-9]*)")
_PICTURE_FIELDS = ("width", "height", "fps")
_AUDIO_KINDS = ("speech", "music", "sound")


def _flag(value: bool) -> str:
    return "true" if value else "false"


def _whole(values: Mapping[str, object], key: str) -> int | None:
    """A whole number of the input; `auto` and what the price rules refuse give None."""
    try:
        return Fields(values).count(key)
    except UnpriceableInputError:
        return None


def _barred(kind: str) -> Mapping[str, str]:
    """The `expect` fields a kind of request cannot promise, each with the reason."""
    if kind == "image":
        return {
            "duration_s": "an image has no length",
            "fps": "an image has no frame rate",
            "window": "an image has no part to use",
        }
    if kind in _AUDIO_KINDS:
        return {name: f"a {kind} request makes no picture" for name in _PICTURE_FIELDS} | {
            "window": "only a take has a window"
        }
    return {}


def _shown(value: object) -> str:
    if isinstance(value, dict):
        return f"{plain(value['in_s'])} to {plain(value['out_s'])} s"
    return plain(value)  # type: ignore[arg-type]


def _kind_problems(step: Step) -> list[str]:
    promised = asdict(step.expect)
    found = [
        f"{step.id}: expect/{name} is {_shown(promised[name])}, but {reason}"
        for name, reason in _barred(step.kind).items()
        if promised[name] is not None
    ]
    heard = step.expect.has_audio
    if heard is True and step.kind == "image":
        found.append(f"{step.id}: expect/has_audio is true, but an image has no sound")
    if heard is False and step.kind in _AUDIO_KINDS:
        found.append(f"{step.id}: expect/has_audio is false, but a {step.kind} request makes sound")
    return found


def _video_problems(step: Step, values: Mapping[str, object]) -> list[str]:
    found: list[str] = []
    wanted = step.expect.duration_s
    asked = _whole(values, "duration")
    if wanted is not None and asked is not None and abs(asked - wanted) > LENGTH_TOLERANCE_S:
        found.append(
            f"{step.id}: expect/duration_s is {plain(wanted)}, but duration asks for {asked} s"
        )
    audio = values.get("generate_audio")
    heard = step.expect.has_audio
    if heard is not None and isinstance(audio, bool) and audio != heard:
        found.append(
            f"{step.id}: expect/has_audio is {_flag(heard)}, but generate_audio is {_flag(audio)}"
        )
    return found + _window_problems(step, asked) + _shape_problems(step, values)


def _window_problems(step: Step, asked: int | None) -> list[str]:
    window = step.expect.window
    if window is None or asked is None or window.out_s <= asked + LENGTH_TOLERANCE_S:
        return []
    return [
        f"{step.id}: expect/window ends at {plain(window.out_s)} s, but duration asks for {asked} s"
    ]


def _shape_problems(step: Step, values: Mapping[str, object]) -> list[str]:
    width, height = step.expect.width, step.expect.height
    ratio = values.get("aspect_ratio")
    named = _RATIO.fullmatch(ratio) if isinstance(ratio, str) else None
    if width is None or height is None or named is None:
        return []
    if abs(width / height / (int(named[1]) / int(named[2])) - 1) <= RATIO_TOLERANCE:
        return []
    return [
        f"{step.id}: expect/width and expect/height make {width}x{height}, "
        f"but aspect_ratio is {ratio}"
    ]


def _music_problems(step: Step, values: Mapping[str, object]) -> list[str]:
    wanted = step.expect.duration_s
    asked = _whole(values, "music_length_ms")
    if wanted is None or asked is None or abs(asked / 1000 - wanted) <= LENGTH_TOLERANCE_S:
        return []
    return [
        f"{step.id}: expect/duration_s is {plain(wanted)}, "
        f"but music_length_ms asks for {plain(asked / 1000)} s"
    ]


def _sound_problems(step: Step, values: Mapping[str, object]) -> list[str]:
    wanted = step.expect.duration_s
    asked = _whole(values, "seconds_total")
    if wanted is None or asked is None or abs(asked - wanted) <= LENGTH_TOLERANCE_S:
        return []
    return [
        f"{step.id}: expect/duration_s is {plain(wanted)}, but seconds_total asks for {asked} s"
    ]


def expect_problems(step: Step, values: Mapping[str, object]) -> list[str]:
    """Contradictions between `expect`, the kind of the request and its input with defaults."""
    found = _kind_problems(step)
    if step.kind == "video":
        found += _video_problems(step, values)
    elif step.kind == "music":
        found += _music_problems(step, values)
    elif step.kind == "sound":
        found += _sound_problems(step, values)
    return found
