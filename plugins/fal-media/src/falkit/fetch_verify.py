"""Does a downloaded file agree with what was asked for: its type, its streams and the expect."""

from __future__ import annotations

import logging

from falkit.config import (
    DURATION_TOLERANCE_RATIO,
    DURATION_TOLERANCE_SECONDS,
    FPS_TOLERANCE_RATIO,
)
from falkit.expect import Expect
from falkit.fetch_probe import Probe
from falkit.models import KINDS
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

# Only the top-level type is compared, because servers differ on subtypes such as audio/x-wav.
MEDIA_MAJORS = {
    "video": "video",
    "image": "image",
    "speech": "audio",
    "music": "audio",
    "sound": "audio",
}
# A server that does not know the type says one of these, and the bytes then decide alone.
GENERIC_TYPES = frozenset({"application/octet-stream", "binary/octet-stream"})


def verify_file(
    probe: Probe,
    content_type: str | None,
    kind: str | None,
    expect: Expect,
    overrun_s: float = 0.0,
) -> tuple[str, ...]:
    """Every way the file differs from what was paid for; empty when it is that file.

    `overrun_s` is how much longer than expected the length may be, for a model that runs over.
    """
    if not isinstance(probe, Probe):
        raise ValueError(f"probe must be a Probe, got {quoted(probe)}")
    if content_type is not None and not isinstance(content_type, str):
        raise ValueError(f"content_type must be text or None, got {quoted(content_type)}")
    if kind is not None and kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)} or None, got {quoted(kind)}")
    if not isinstance(expect, Expect):
        raise ValueError(f"expect must be an Expect, got {quoted(expect)}")
    if not is_number(overrun_s) or overrun_s < 0:
        raise ValueError(f"overrun_s must be a number of seconds from 0, got {quoted(overrun_s)}")
    # A kind of None means the caller does not know it, so only the media type is checked.
    problems = (
        *_type_problems(content_type, kind),
        *_stream_problems(probe, kind),
        *_expect_problems(probe, expect, overrun_s),
    )
    if problems:
        LOG.info("a %s file failed verification with %d problem(s)", kind or "media", len(problems))
    return problems


def _type_problems(content_type: str | None, kind: str | None) -> list[str]:
    media_type = (content_type or "").split(";", 1)[0].strip().lower()
    if not media_type or media_type in GENERIC_TYPES:
        return []
    major = media_type.split("/", 1)[0]
    if kind is None:
        if major in MEDIA_MAJORS.values():
            return []
        return [f"the server calls it {quoted(media_type)}, which is no media type"]
    wanted = MEDIA_MAJORS[kind]
    if major == wanted:
        return []
    return [f"the server calls it {quoted(media_type)}, but a {kind} file is {wanted}/*"]


def _stream_problems(probe: Probe, kind: str | None) -> list[str]:
    if kind == "video":
        if not probe.has_video:
            return ["it has no picture, but a video was asked for"]
        if not probe.duration_s:
            return ["it is a still picture or has no length, but a video was asked for"]
    elif kind == "image":
        if not probe.has_video:
            return ["it has no picture, but an image was asked for"]
    elif kind in ("speech", "music", "sound"):
        if not probe.has_audio:
            return [f"it has no sound, but {kind} was asked for"]
        if probe.has_video:
            return [f"it has a picture, but {kind} was asked for"]
        if not probe.duration_s:
            return [f"it has no length, but {kind} was asked for"]
    return []


def _expect_problems(probe: Probe, expect: Expect, overrun_s: float) -> list[str]:
    return [
        *_length_problems(probe.duration_s, expect.duration_s, overrun_s),
        *_count_problems("width", probe.width, expect.width),
        *_count_problems("height", probe.height, expect.height),
        *_rate_problems(probe.fps, expect.fps),
        *_sound_problems(probe.has_audio, expect.has_audio),
    ]


def _unreadable(name: str, wanted: object) -> str:
    return f"{name} cannot be read from the file, the plan expects {wanted}"


def _length_problems(found: float | None, wanted: float | None, overrun_s: float) -> list[str]:
    if wanted is None:
        return []
    if found is None:
        return [_unreadable("length", f"{wanted:g} s")]
    allowed = max(DURATION_TOLERANCE_SECONDS, DURATION_TOLERANCE_RATIO * wanted)
    if abs(found - wanted) <= allowed:
        return []
    # Rounded, because 4.7 - 4.0 is 0.7000000000000002 and a clip that runs over by exactly the
    # stated amount must pass.
    if 0 < round(found - wanted, 6) <= overrun_s:
        return []
    apart = f"at most {allowed:.2f} s apart"
    if overrun_s:
        apart += f", or up to {overrun_s:g} s longer"
    return [f"length is {found:.2f} s, the plan expects {wanted:g} s ({apart})"]


def _count_problems(name: str, found: int | None, wanted: int | None) -> list[str]:
    if wanted is None or found == wanted:
        return []
    if found is None:
        return [_unreadable(name, wanted)]
    return [f"{name} is {found}, the plan expects {wanted}"]


def _rate_problems(found: float | None, wanted: float | None) -> list[str]:
    if wanted is None:
        return []
    if found is None:
        return [_unreadable("frame rate", f"{wanted:g}")]
    if abs(found - wanted) <= wanted * FPS_TOLERANCE_RATIO:
        return []
    return [f"frame rate is {found:.3f}, the plan expects {wanted:g}"]


def _sound_problems(found: bool, wanted: bool | None) -> list[str]:
    if wanted is None or found == wanted:
        return []
    if found:
        return ["it has sound, but the plan expects none"]
    return ["it has no sound, but the plan expects some"]
