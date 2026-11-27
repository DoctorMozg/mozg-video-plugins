"""The sound a shot made against its anchor follows: whose sound plays under the anchor, and
where that sound sits against the timeline.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum

from dramakit.package import Shot
from dramakit.package_song_fit import MUSIC_VIDEO
from dramakit.package_terms import AudioContent, DeliveryMode, Origin
from dramakit.subject import Subject

LOG = logging.getLogger(__name__)


class SourceKind(StrEnum):
    VOICE = "voice"
    VIDEO = "video"
    CLIP = "clip"


@dataclass(frozen=True)
class SoundSource:
    """The sound under an anchor. `ref` is the id of the voice request or of the video request
    whose sound plays, or the id of the footage clip; `shift_s` added to a second of the timeline
    gives the second of that sound.
    """

    kind: SourceKind
    ref: str
    shift_s: float
    # The shot whose request makes the sound; None for a footage clip, which no request makes.
    maker: Shot | None


class NoSoundToFollow(ValueError):
    """The anchor plays no sound a take can follow: `reason` follows the id of the anchor, and
    `fix` says what to do instead.
    """

    def __init__(self, reason: str, fix: str) -> None:
        super().__init__(reason)
        self.reason = reason
        self.fix = fix


def _song_plays() -> NoSoundToFollow:
    return NoSoundToFollow(
        "plays the song, which a take is made against with song_sync",
        "Use song_sync on the insert, so that it follows the song and not the anchor.",
    )


def sound_to_follow(subject: Subject, anchor: Shot) -> SoundSource:
    """The sound that plays under an anchor, by the first rule that fits: a piece with a song
    plays the song; a take made against a voice plays that voice; a take that makes its own sound
    plays it; footage plays its clip. Any other anchor plays nothing a take can follow. Raises
    Unavailable while the brief names no generator profile that loads.
    """
    package = subject.package
    shift = (anchor.in_s or 0.0) - package.timeline.start_of(anchor)
    if subject.brief.family == MUSIC_VIDEO:
        raise _song_plays()
    if anchor.origin is Origin.FOOTAGE:
        return _clip_sound(subject, anchor, shift)
    if anchor.origin is not Origin.GENERATED:
        raise NoSoundToFollow(
            f"is a {anchor.origin.value} shot, which plays no sound",
            "Anchor the insert to a shot that plays a sound, or take base_sync out of it.",
        )
    fault = package.takes.fault_of(anchor)
    if fault is not None:
        raise NoSoundToFollow(fault, "Repair the take of the anchor first.")
    maker = package.takes.owner_of(anchor)
    if anchor.song_sync or maker.song_sync:
        raise _song_plays()
    profile = subject.generator
    if maker.audio_content is AudioContent.SPEECH_LIPSYNC and not profile.speech_audio:
        lines = [
            line
            for line in package.narration
            if line.shot_id == maker.id and line.delivery_mode is DeliveryMode.LIP_SYNC
        ]
        if len(lines) == 1:
            return SoundSource(SourceKind.VOICE, lines[0].id, shift, maker)
    makes_sound = profile.speech_audio or profile.request.audio_flag is not None
    if makes_sound and maker.audio_content is not AudioContent.NONE:
        return SoundSource(SourceKind.VIDEO, maker.id, shift, maker)
    raise NoSoundToFollow(
        "plays no sound of its own to follow: its video is written without sound, or the "
        f"generator {profile.name} makes none",
        "Anchor the insert to a shot that plays a sound, or take base_sync out of it.",
    )


def _clip_sound(subject: Subject, anchor: Shot, shift: float) -> SoundSource:
    clip = None if anchor.clip_id is None else subject.package.clip(anchor.clip_id)
    if clip is None:
        raise NoSoundToFollow(
            f"names the clip {anchor.clip_id!r}, which the footage list lacks",
            "Name a clip of the footage list in the anchor, or take base_sync out of the insert.",
        )
    if clip.has_audio is False:
        raise NoSoundToFollow(
            f"is cut from the clip {clip.id}, which has no sound",
            "Anchor the insert to a shot that plays a sound, or take base_sync out of it.",
        )
    LOG.debug("the sound under %s is the clip %s", anchor.id, clip.id)
    return SoundSource(SourceKind.CLIP, clip.id, shift, None)
