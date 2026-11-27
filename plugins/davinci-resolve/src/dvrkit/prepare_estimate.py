"""How many bytes a prepared file is expected to take, worked out from the facts of its source."""

from __future__ import annotations

import math

from dvrkit.prepare_facts import picture_seconds, sound_seconds
from dvrkit.prepare_model import Made, Recipe
from dvrkit.probe import MediaFacts
from dvrkit.sizes import GIB, KIB, MIB

PCM_BYTES_PER_SAMPLE = 3
# prores_ks profile 2 (yuv422p10le) in ffmpeg 6.1.1 on noise frames, measured 2026-10-21: 4.7 bits
# per pixel at 128x72, 4.2 at 640x360, 2.8 at 1280x720, 2.5 at 1920x1080. The largest is used.
PRORES_BITS_PER_PIXEL = 4.7
# libx264 wrote a one-line 1080x1920 card at 0.0011 bits per pixel on 2026-11-02; ten times that
# leaves room for a card full of text.
TITLE_BITS_PER_PIXEL = 0.011
# Headers, index tables and rounding; every estimate is raised by this much.
SIZE_MARGIN = 1.1


def describe_size(count: int) -> str:
    """Bytes as a person reads them: 1.5 GiB, 12.0 MiB, 3.0 KiB or 12 B."""
    if count >= GIB:
        return f"{count / GIB:.2f} GiB"
    if count >= MIB:
        return f"{count / MIB:.1f} MiB"
    if count >= KIB:
        return f"{count / KIB:.1f} KiB"
    return f"{count} B"


def _copied_picture(facts: MediaFacts) -> float:
    """A stream copy is as big as the picture stream: its bit rate times its length."""
    seconds = picture_seconds(facts)
    video = facts.video
    if video is not None and video.bit_rate is not None and seconds is not None:
        return video.bit_rate * seconds / 8
    return float(facts.size_bytes)


def _transcoded_picture(facts: MediaFacts, recipe: Recipe) -> float:
    seconds, video = picture_seconds(facts), facts.video
    if video is None or video.width is None or video.height is None:
        return float(facts.size_bytes)
    # A made clip lasts as long as it is asked to; a picture file states no length at all.
    made = recipe.made
    if made is not None:
        return PRORES_BITS_PER_PIXEL * video.width * video.height * made.frames / 8
    frames = round((seconds or 0.0) * recipe.frame_rate.value)
    modelled = PRORES_BITS_PER_PIXEL * video.width * video.height * frames / 8
    # A ProRes file of the same frames is never smaller than the compressed source it is made from.
    return max(modelled, float(facts.size_bytes))


def _title_picture(made: Made) -> float:
    width, height = made.size or (0, 0)
    return TITLE_BITS_PER_PIXEL * width * height * made.frames / 8


def _kept_sound(facts: MediaFacts) -> float:
    sound, seconds = facts.audio, picture_seconds(facts)
    if sound is None or seconds is None:
        return 0.0
    if sound.bit_rate is not None:
        return sound.bit_rate * seconds / 8
    return float(PCM_BYTES_PER_SAMPLE * (sound.sample_rate or 0) * (sound.channels or 0) * seconds)


def estimate_bytes(facts: MediaFacts | None, recipe: Recipe) -> int:
    """The size of the file the recipe makes, margin included; a title card has no source."""
    made = recipe.made
    if made is not None and made.kind == "title":
        written = PCM_BYTES_PER_SAMPLE * recipe.audio_channels * (recipe.audio_samples or 0)
        return math.ceil((_title_picture(made) + written) * SIZE_MARGIN)
    if facts is None:
        raise ValueError("only a title card is estimated without the facts of a source")
    if recipe.container == "wav":
        seconds = sound_seconds(facts) or 0.0
        raw = PCM_BYTES_PER_SAMPLE * recipe.audio_rate * recipe.audio_channels * seconds
        return math.ceil(raw * SIZE_MARGIN)
    picture = (
        _copied_picture(facts) if recipe.video == "copy" else _transcoded_picture(facts, recipe)
    )
    written = PCM_BYTES_PER_SAMPLE * recipe.audio_channels * (recipe.audio_samples or 0)
    sound = _kept_sound(facts) if recipe.audio == "keep" else float(written)
    return math.ceil((picture + sound) * SIZE_MARGIN)
