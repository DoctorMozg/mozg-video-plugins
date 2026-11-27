"""Checks a made file against what its recipe promised and what its source was."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from dvrkit.prepare_facts import picture_seconds, retimed_frames, sound_seconds
from dvrkit.prepare_ffmpeg import PCM_CODEC, PRORES_PIX_FMT
from dvrkit.prepare_model import Made, Recipe, shown
from dvrkit.probe import AudioFacts, MediaFacts, Rate, VideoFacts
from dvrkit.probe_rules import AUDIO_LENGTH_LIMIT_S, QcFinding
from dvrkit.report import capped, quoted

LOG = logging.getLogger(__name__)

PICTURE = "prepared_picture"
SIZE = "prepared_size"
FRAMES = "prepared_frames"
FRAME_RATE = "prepared_frame_rate"
COLOUR = "prepared_colour"
SOUND = "prepared_sound"
SOUND_LENGTH = "prepared_sound_length"
SOUND_FIT = "prepared_sound_fit"
TAGS_LOST = "container_tags_lost"
RANGE_RESCALED = "colour_range_rescaled"

# ffprobe prints a length to the microsecond, so N promised samples read back as N within one.
SAMPLE_TOLERANCE = 1
# ffprobe prints a length to the microsecond and from stamp zero, while `fps=` counts from the first
# frame, so a count can end one off the length times the rate; a held last frame ends further off.
FRAME_TOLERANCE = 1
# A remux writes these itself, so they are not tags to carry.
STRUCTURAL_TAGS = frozenset({"major_brand", "minor_version", "compatible_brands", "encoder"})
MAX_TAGS_SHOWN = 5
FULL_RANGE = "pc"
H264_PIX_FMT = "yuv420p"
# What an encoded picture is promised to be: its codec, its pixel format and its name.
ENCODED = {"prores": ("prores", PRORES_PIX_FMT, "ProRes"), "h264": ("h264", H264_PIX_FMT, "H.264")}


def _fail(code: str, message: str) -> QcFinding:
    return QcFinding("fail", code, message)


def _sound_text(sound: AudioFacts) -> str:
    rate = "unknown rate" if sound.sample_rate is None else f"{sound.sample_rate} Hz"
    channels = "unknown channels" if sound.channels is None else f"{sound.channels} ch"
    return f"{quoted(sound.codec)} {rate} {channels}"


def _size_text(video: VideoFacts) -> str:
    return f"{video.width or '?'}x{video.height or '?'}"


def _encoded(recipe: Recipe, after: VideoFacts) -> list[QcFinding]:
    codec, pix_fmt, name = ENCODED[str(recipe.video)]
    if after.codec != codec:
        return [_fail(PICTURE, f"the picture is {quoted(after.codec)}, {name} was promised")]
    if after.pix_fmt != pix_fmt:
        text = f"the picture format is {quoted(after.pix_fmt)}, {pix_fmt!r} was promised"
        return [_fail(PICTURE, text)]
    return []


def _codec(before: VideoFacts, recipe: Recipe, after: VideoFacts) -> list[QcFinding]:
    if recipe.video in ENCODED:
        return _encoded(recipe, after)
    if after.codec != before.codec:
        text = f"the picture codec changed from {quoted(before.codec)} to {quoted(after.codec)}"
        return [_fail(PICTURE, text)]
    return []


def _frames(
    before: VideoFacts, recipe: Recipe, after: VideoFacts, seconds: float | None
) -> list[QcFinding]:
    if after.frames is None:
        return [_fail(FRAMES, "the made file states no frame count, so it cannot be confirmed")]
    if recipe.video == "copy":
        if before.frames is None or after.frames == before.frames:
            return []
        return [
            _fail(
                FRAMES, f"the made file has {after.frames} frames, the source had {before.frames}"
            )
        ]
    if seconds is None or seconds <= 0:
        return []
    fps = recipe.frame_rate
    expected = retimed_frames(seconds, fps)
    surplus = after.frames - expected
    if abs(surplus) <= FRAME_TOLERANCE:
        return []
    text = (
        f"the made file has {after.frames} frames, {expected} follow from {seconds:.3f} s "
        f"at {fps.text} fps"
    )
    if surplus > 0:
        # ffprobe can leave a held last frame out of the length while ffmpeg keeps it.
        return [QcFinding("warn", FRAMES, f"{text}; the source may hold its last frame longer")]
    return [_fail(FRAMES, text)]


def _constant_rate(recipe: Recipe, after: VideoFacts) -> list[QcFinding]:
    fps = recipe.frame_rate
    if after.r_frame_rate == fps and after.avg_frame_rate == fps:
        return []
    found = f"{_rate_text(after.r_frame_rate)} (average {_rate_text(after.avg_frame_rate)})"
    return [
        _fail(FRAME_RATE, f"the made file runs at {found} fps, a constant {fps.text} was promised")
    ]


def _rate_text(rate: Rate | None) -> str:
    return "unknown" if rate is None else rate.text


def _colour(before: VideoFacts, recipe: Recipe, after: VideoFacts) -> list[QcFinding]:
    named = [
        ("primaries", before.colour_primaries, after.colour_primaries),
        ("transfer", before.colour_transfer, after.colour_transfer),
        ("matrix", before.colour_space, after.colour_space),
    ]
    # ProRes has no place for the range tag, so only a copied picture can keep it.
    if recipe.video == "copy":
        named.append(("range", before.colour_range, after.colour_range))
    return [
        _fail(COLOUR, f"the colour {name} changed from {quoted(was)} to {quoted(now)}")
        for name, was, now in named
        if was != now
    ]


def _rescaled(before: VideoFacts, recipe: Recipe) -> list[QcFinding]:
    if recipe.video != "prores" or before.colour_range != FULL_RANGE:
        return []
    text = (
        "the source was tagged as full range; ProRes carries no range tag, and ffmpeg rescaled "
        "the levels to the limited range it assumes, which keeps the look"
    )
    return [QcFinding("warn", RANGE_RESCALED, text)]


def _made_size(made: Made, before: MediaFacts | None) -> tuple[int | None, int | None]:
    """A title card has the size it was given; a still or a held frame its source's, made even."""
    if made.size is not None:
        return made.size
    if (
        before is None
        or before.video is None
        or before.video.width is None
        or before.video.height is None
    ):
        return None, None
    return before.video.width // 2 * 2, before.video.height // 2 * 2


def _made_picture(
    before: MediaFacts | None, recipe: Recipe, made: Made, after: VideoFacts
) -> list[QcFinding]:
    found = _encoded(recipe, after)
    width, height = _made_size(made, before)
    if (after.width, after.height) != (width, height):
        text = f"the picture is {_size_text(after)}, {width or '?'}x{height or '?'} was promised"
        found.append(_fail(SIZE, text))
    if after.frames != made.frames:
        text = f"the made clip has {after.frames} frames, {made.frames} were promised"
        found.append(_fail(FRAMES, text))
    found += _constant_rate(recipe, after)
    # A held frame keeps its clip's colour; a picture file's tags are no video tags to compare.
    if made.kind == "freeze" and before is not None and before.video is not None:
        found += _colour(before.video, recipe, after) + _rescaled(before.video, recipe)
    return found


def _taken_picture(before: MediaFacts, recipe: Recipe, after: VideoFacts) -> list[QcFinding]:
    """A picture made of its source's own frames: copied, or re-timed to a constant rate."""
    if before.video is None:
        raise ValueError("a mov recipe needs a source with a picture")
    found = _codec(before.video, recipe, after)
    if (before.video.width, before.video.height) != (after.width, after.height):
        text = f"the picture size changed from {_size_text(before.video)} to {_size_text(after)}"
        found.append(_fail(SIZE, text))
    found += _frames(before.video, recipe, after, picture_seconds(before))
    if recipe.video == "prores":
        found += _constant_rate(recipe, after)
    return found + _colour(before.video, recipe, after) + _rescaled(before.video, recipe)


def _picture(before: MediaFacts | None, recipe: Recipe, after: MediaFacts) -> list[QcFinding]:
    video = after.video
    if video is None:
        return [_fail(PICTURE, "the made file has no picture")]
    made = recipe.made
    if made is not None:
        found = _made_picture(before, recipe, made, video)
    elif before is not None:
        found = _taken_picture(before, recipe, video)
    else:
        raise ValueError("a picture taken from a source needs the facts of that source")
    if after.video_streams > 1:
        found.append(
            _fail(PICTURE, f"the made file has {after.video_streams} pictures, one was promised")
        )
    return found


def _same_sound(before: AudioFacts, after: AudioFacts) -> list[QcFinding]:
    same = (before.codec, before.sample_rate, before.channels) == (
        after.codec,
        after.sample_rate,
        after.channels,
    )
    if same:
        return []
    text = f"the sound changed from {_sound_text(before)} to {_sound_text(after)}"
    return [_fail(SOUND, text)]


def _promised_sound(recipe: Recipe, after: AudioFacts) -> list[QcFinding]:
    promised = (PCM_CODEC, recipe.audio_rate, recipe.audio_channels)
    if (after.codec, after.sample_rate, after.channels) == promised:
        return []
    text = (
        f"the sound is {_sound_text(after)}, "
        f"{PCM_CODEC} {recipe.audio_rate} Hz {recipe.audio_channels} ch was promised"
    )
    return [_fail(SOUND, text)]


def _written_length(recipe: Recipe, after: MediaFacts) -> list[QcFinding]:
    """The written sound has the samples that were promised and ends with the made picture."""
    found = _written_samples(after, recipe.audio_rate)
    if recipe.audio_samples is None or found is None:
        return [_fail(SOUND_LENGTH, "the made file states no length for its sound")]
    if abs(found - recipe.audio_samples) > SAMPLE_TOLERANCE:
        text = f"the sound has {found} samples, {recipe.audio_samples} were promised"
        return [_fail(SOUND_LENGTH, text)]
    # A broken promise is named alone; only a kept one is held to the picture.
    return _fits_picture(found, recipe.audio_rate, after.video)


def _written_samples(after: MediaFacts, rate: int) -> int | None:
    """The samples of the sample table at `rate`; else the stated length times the rate."""
    sound = after.audio
    # The stated length of a PCM track in a MOV can end two samples short of its table.
    if sound is not None and sound.samples is not None and sound.sample_rate == rate:
        return sound.samples
    seconds = sound_seconds(after)
    return None if seconds is None else round(seconds * rate)


def _fits_picture(samples: int, rate: int, picture: VideoFacts | None) -> list[QcFinding]:
    """A written sound ends where the made picture ends, to a sample; a short one only warns."""
    if picture is None or picture.duration_s is None:
        return []
    gap = samples - round(picture.duration_s * rate)
    if abs(gap) <= SAMPLE_TOLERANCE:
        return []
    sound_s = samples / rate
    text = f"the sound is {sound_s:.3f} s long, the made picture {picture.duration_s:.3f} s"
    if gap < 0:
        # More frames than the stamps said are no failure, so a sound short of them is not one.
        return [QcFinding("warn", SOUND_FIT, f"{text}; the source may hold its last frame longer")]
    return [_fail(SOUND_FIT, text)]


def _same_length(before: MediaFacts, after: MediaFacts) -> list[QcFinding]:
    was, now = sound_seconds(before), sound_seconds(after)
    if was is None or now is None:
        return [
            _fail(SOUND_LENGTH, "a length of the sound is not stated, so it cannot be compared")
        ]
    if abs(now - was) <= AUDIO_LENGTH_LIMIT_S:
        return []
    text = f"the sound is {now:.3f} s long, the source's was {was:.3f} s"
    return [_fail(SOUND_LENGTH, text)]


def _clip_sound(before: MediaFacts | None, recipe: Recipe, after: MediaFacts) -> list[QcFinding]:
    if recipe.audio == "none":
        if after.audio_streams == 0:
            return []
        return [
            _fail(
                SOUND, f"the made file has {after.audio_streams} sound stream(s), none was promised"
            )
        ]
    if after.audio is None:
        return [_fail(SOUND, "the made file has no sound")]
    found: list[QcFinding] = []
    if after.audio_streams > 1:
        found.append(
            _fail(SOUND, f"the made file has {after.audio_streams} sound streams, one was promised")
        )
    if recipe.audio != "keep":
        return [*found, *_promised_sound(recipe, after.audio), *_written_length(recipe, after)]
    if before is None or before.audio is None:
        raise ValueError("a recipe that keeps the sound needs a source with sound")
    return [*found, *_same_sound(before.audio, after.audio), *_same_length(before, after)]


def _sound_file(before: MediaFacts, recipe: Recipe, after: MediaFacts) -> list[QcFinding]:
    if after.audio is None:
        return [_fail(SOUND, "the made file has no sound")]
    return [*_promised_sound(recipe, after.audio), *_same_length(before, after)]


def _lost_tags(before: MediaFacts, after: MediaFacts, container: str) -> list[QcFinding]:
    carried = _lowered(after.tags)
    lost = sorted(
        name
        for name, value in before.tags.items()
        if name.lower() not in STRUCTURAL_TAGS and carried.get(name.lower()) != value
    )
    if not lost:
        return []
    listed = capped([quoted(name) for name in lost], MAX_TAGS_SHOWN)
    text = f"container tags that the {container.upper()} file does not carry: {listed}"
    return [QcFinding("warn", TAGS_LOST, text)]


def _lowered(tags: Mapping[str, str]) -> dict[str, str]:
    return {name.lower(): value for name, value in tags.items()}


class Verifier:
    """Reads a made file's facts against its recipe; every shortfall is a finding."""

    def verify(
        self, before: MediaFacts | None, recipe: Recipe, after: MediaFacts
    ) -> tuple[QcFinding, ...]:
        """Findings about the made file: fail where a promise broke, warn where a tag was lost.
        A title card has no source, so `before` is None for it alone."""
        if not isinstance(recipe, Recipe):
            raise ValueError(f"recipe must be a Recipe, got {type(recipe).__name__}")
        drawn = recipe.made is not None and recipe.made.kind == "title"
        if not isinstance(after, MediaFacts) or not isinstance(before, MediaFacts | None):
            raise ValueError("before and after must be MediaFacts")
        if (before is None) != drawn:
            raise ValueError("a title card, and only a title card, is checked without a source")
        if before is None:
            found = _picture(None, recipe, after) + _clip_sound(None, recipe, after)
        elif recipe.container == "wav":
            found = _sound_file(before, recipe, after) + _lost_tags(before, after, "wav")
        else:
            found = _picture(before, recipe, after) + _clip_sound(before, recipe, after)
            found += _lost_tags(before, after, recipe.container)
        failed = [finding for finding in found if finding.level == "fail"]
        LOG.info(
            "checked %s: %d failed, %d warned",
            shown(after.path.name),
            len(failed),
            len(found) - len(failed),
        )
        return tuple(found)
