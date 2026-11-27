"""The kinds of file a field takes: picture, video and sound from a probe, or a voice embedding."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final, Literal

from falkit.fetch_probe import Inspection, Probe

MediaKind = Literal["picture", "video", "sound", "voice embedding"]

PICTURE: Final = "picture"
VIDEO: Final = "video"
SOUND: Final = "sound"
EMBEDDING: Final = "voice embedding"

# ffprobe reads a single picture through an image demuxer: png_pipe, jpeg_pipe and the like, or
# image2 for a large JPEG, which it gives the length of one frame at 25 frames a second.
_STILL_FORMAT = "image2"
_STILL_FORMAT_ENDING = "_pipe"
# The length of one frame, with room for the rounding of a recorded probe.
_ONE_FRAME_SLACK = 1.001

# fal names a field after what it takes: image_urls, start_image_url, video_url, audio_urls.
_FIELD_WORDS: Mapping[str, MediaKind] = {"image": PICTURE, "video": VIDEO, "audio": SOUND}
_URL_SUFFIXES = ("_urls", "_url")


def kind_of_field(field: str | None) -> MediaKind | None:
    """What a URL field takes, read from its name; None for a field that names no kind."""
    for suffix in _URL_SUFFIXES:
        if field is not None and field.endswith(suffix):
            return _FIELD_WORDS.get(field.removesuffix(suffix).rsplit("_", 1)[-1])
    return None


def decoding_problem(found: Inspection) -> str | None:
    """Why the streams of a probed file cannot be decoded, or None when they can be."""
    probe = found.probe
    if probe.has_video:
        if probe.width is None or probe.height is None:
            return "its picture has no size, so nothing can be decoded from it"
        return None
    if not (found.sample_rate and found.channels):
        return "its sound has no sample rate or no channels, so nothing can be decoded from it"
    return None


def kind_of(found: Inspection) -> MediaKind | None:
    """What a probed file is; None when it holds no picture and no sound that decodes."""
    if decoding_problem(found) is not None:
        return None
    probe = found.probe
    if not probe.has_video:
        return SOUND
    return PICTURE if _is_still(probe) else VIDEO


def _is_still(probe: Probe) -> bool:
    form = probe.format_name
    if form == _STILL_FORMAT or form.endswith(_STILL_FORMAT_ENDING):
        return True
    # A one-frame file, such as a still GIF, is a picture whatever length its reader gives it;
    # a probe read back from the ledger keeps no container name, only its length and rate.
    if not probe.duration_s or probe.frames == 1:
        return True
    if probe.frames is not None or probe.fps is None:
        return False
    return probe.duration_s * probe.fps <= _ONE_FRAME_SLACK
