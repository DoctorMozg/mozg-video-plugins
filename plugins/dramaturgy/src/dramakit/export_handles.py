"""The handles of a request: the seconds asked before and after the stretch a shot plans to use,
so that a trim has footage to choose its cut points from.
"""

from __future__ import annotations

import logging
import math

from dramakit.base_sync_source import NoSoundToFollow, SoundSource, SourceKind, sound_to_follow
from dramakit.export_first_frame import opens_on_a_picture
from dramakit.package import Shot
from dramakit.package_takes import NO_HANDLES, Handles, UnresolvedTake
from dramakit.package_terms import AudioContent
from dramakit.profiles import GeneratorProfile
from dramakit.subject import Subject, Unavailable
from dramakit.take_frames import frame_s
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


class HandleLayout:
    """Which handles each shot asks for. A shot that sets a window of its own, a take that other
    shots show a window of, and a side that is pinned (an opening picture, a closing picture, a
    continuation, a voice that starts the take) ask none there. What is left shrinks to the clip
    window of the generator, to the song and to the sound the take follows.
    """

    def __init__(self, subject: Subject) -> None:
        self._subject = subject
        self._found: dict[str, Handles] = {}
        self._busy: set[str] = set()

    def of(self, shot: Shot) -> Handles:
        found = self._found.get(shot.id)
        if found is None:
            if shot.id in self._busy:
                return NO_HANDLES
            self._busy.add(shot.id)
            try:
                found = self._layout(shot)
            finally:
                self._busy.discard(shot.id)
            self._found[shot.id] = found
        return found

    def _layout(self, shot: Shot) -> Handles:
        package = self._subject.package
        if not shot.makes_request or _sets_a_window(shot):
            return NO_HANDLES
        if any(other.take_from == shot.id for other in package.shots):
            return NO_HANDLES
        try:
            profile = self._subject.generator
        except Unavailable as unknown:
            LOG.debug("%s: no handles: %s", package.package_id, unknown)
            return NO_HANDLES
        planned = shot.planned_s
        if not float(planned).is_integer() or package.takes.fault_of(shot) is not None:
            return NO_HANDLES
        head = 0 if self._head_pinned(shot) else profile.handle_s
        tail = 0 if self._tail_pinned(shot, profile) else profile.handle_s
        head, tail = self._within_the_source(shot, head, tail)
        room = max(0, int(profile.clip_window.high) - int(planned))
        while head + tail > room:
            # The tail is kept longer: a take that ends mid-motion is the likelier one to cut.
            if head >= tail and head > 0:
                head -= 1
            else:
                tail -= 1
        return Handles(head, tail)

    @staticmethod
    def _head_pinned(shot: Shot) -> bool:
        return (
            opens_on_a_picture(shot)
            or shot.continuity_from is not None
            or shot.audio_content is AudioContent.SPEECH_LIPSYNC
        )

    def _tail_pinned(self, shot: Shot, profile: GeneratorProfile) -> bool:
        continued = any(other.continuity_from == shot.id for other in self._subject.package.shots)
        # A take made against a voice file ends with it; longer than the file is UNTESTED.
        voiced = shot.audio_content is AudioContent.SPEECH_LIPSYNC and not profile.speech_audio
        return shot.last_frame is not None or continued or voiced

    def _within_the_source(self, shot: Shot, head: int, tail: int) -> tuple[int, int]:
        """The handles a song or a followed sound has seconds for on each side."""
        if shot.song_sync:
            return self._within_the_song(shot, head, tail)
        if shot.base_sync:
            return self._within_the_sound(shot, head, tail)
        return head, tail

    def _within_the_song(self, shot: Shot, head: int, tail: int) -> tuple[int, int]:
        song = self._subject.package.brief.song
        if song is None:
            return 0, 0
        anchor = self._subject.package.takes.of(shot).anchor_s or 0.0
        before = max(anchor, 0.0)
        after = song.length_s - (anchor + shot.planned_s)
        return min(head, _whole_below(before)), min(tail, _whole_below(after))

    def _within_the_sound(self, shot: Shot, head: int, tail: int) -> tuple[int, int]:
        package = self._subject.package
        anchor = None if shot.insert_over is None else package.shot(shot.insert_over)
        # A shot made against a sound that is no insert has no anchor; the base sync check tells it.
        if anchor is None:
            return 0, 0
        try:
            source = sound_to_follow(self._subject, anchor)
        except (NoSoundToFollow, Unavailable, UnresolvedTake):
            return 0, 0
        begin = self.sound_start_s(shot, source)
        if begin is None:
            return 0, 0
        length = self.sound_length_s(source)
        after = (
            math.inf
            if length is None
            else length + frame_s(self._subject) - (begin + shot.planned_s)
        )
        return min(head, _whole_below(begin)), min(tail, _whole_below(after))

    def sound_start_s(self, shot: Shot, source: SoundSource) -> float | None:
        """The second of the sound where the take of `shot` would start with no handle: where its
        window sits in the sound, counted in the file of the maker when a video makes it.
        """
        take = self._subject.package.takes.of(shot)
        begin = take.aligned_s + source.shift_s
        if source.kind is SourceKind.VIDEO and source.maker is not None:
            begin += self.of(source.maker).head_s
        return max(begin, 0.0)

    def sound_length_s(self, source: SoundSource) -> float | None:
        """How long the sound lasts where the package says: a voice is only estimated."""
        if source.kind is SourceKind.VIDEO and source.maker is not None:
            return source.maker.asked_s + self.of(source.maker).total_s
        if source.kind is SourceKind.CLIP:
            clip = self._subject.package.clip(source.ref)
            return None if clip is None else clip.duration_s
        return None


def _sets_a_window(shot: Shot) -> bool:
    return shot.take_s is not None or shot.in_s is not None or shot.out_s is not None


def _whole_below(seconds: float) -> int:
    """The whole seconds that fit in `seconds`, none for a negative one."""
    return max(0, math.floor(seconds + EPSILON)) if math.isfinite(seconds) else 10**6
