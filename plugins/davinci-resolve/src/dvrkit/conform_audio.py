"""Places the audio stems on tracks above the sound of the pictures, and says which channel layout
each audio track of a plan needs."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from dvrkit.audio_items import LAYOUT_CHANNELS
from dvrkit.conform_beds import BedChooser
from dvrkit.conform_files import AAC_FAIL, Candidate, FileInspector, Source, Unusable, status_reason
from dvrkit.conform_lanes import first_fit_lanes
from dvrkit.conform_layout import PictureLayout
from dvrkit.conform_manifest import Shot, Stem
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_run import MAX_PLAN_SECONDS, RunContext
from dvrkit.conform_values import (
    FIRST_STEM_TRACK,
    STEM_KINDS,
    AudioTrack,
    MediaFile,
    StemKind,
    StemPlacement,
)
from dvrkit.manifest_checks import Finding
from dvrkit.prepare_facts import sound_seconds
from dvrkit.report import quoted
from dvrkit.stem_span import Sounding, bed_pieces, scene_runs, sounding
from dvrkit.timecode import seconds_to_frames

LOG = logging.getLogger(__name__)

LIPSYNC_FAIL = (
    "ledger assemble-ai-media-lipsync-speech-baked-in: the speech of a lip-sync clip is part of "
    "its own sound, and another voice must never be laid over it"
)
# The subtype AddTrack is given for the channel count the clips of a track share. A track added
# without one reads mono, so stereo stems folded to one channel; with "stereo" or "mono" it reads
# back as asked (ledger timeline-addtrack-audio-default-mono).
TRACK_SUBTYPES = {channels: layout for layout, channels in LAYOUT_CHANNELS.items()}


@dataclass(frozen=True)
class StemLayout:
    """The stems of the timeline: the tracks they need, their placements and their files."""

    tracks: tuple[AudioTrack, ...]
    placements: tuple[StemPlacement, ...]
    media: dict[str, MediaFile]


@dataclass(frozen=True)
class _Heard:
    """The frames over which a shot's own speech is heard."""

    shot_id: str
    start_frame: int
    end_frame: int


@dataclass(frozen=True)
class _Wanted:
    """A stem that is going to be placed, in one piece or, a bed of scenes, one for each run."""

    index: int
    stem_id: str
    kind: StemKind
    pieces: tuple[Sounding[int], ...]
    gain_db: float | None
    duck_priority: int | None
    media: MediaFile


def _tracks(
    laid: Sequence[tuple[_Wanted, Sounding[int]]],
) -> tuple[tuple[AudioTrack, ...], list[int]]:
    """Tracks from A2 up, a kind after kind in the order of STEM_KINDS, a kind with stems only;
    a piece takes the first free lane of its kind, sharing one with a piece that ends where it
    starts. The track of each piece, in the order of `laid`."""
    tracks: list[AudioTrack] = []
    track_of = [0] * len(laid)
    first_free = FIRST_STEM_TRACK
    for kind in STEM_KINDS:
        numbers = [number for number, (item, _) in enumerate(laid) if item.kind == kind]
        if not numbers:
            continue
        lanes, count = first_fit_lanes([(laid[n][1].start, laid[n][1].end) for n in numbers])
        tracks += [AudioTrack(first_free + lane, kind, lane) for lane in range(count)]
        for number, lane in zip(numbers, lanes, strict=True):
            track_of[number] = first_free + lane
        first_free += count
    return tuple(tracks), track_of


@dataclass(frozen=True)
class _Lengths:
    """A stem's lengths in frames: the asked duration_s, what its file holds, and its lead."""

    asked: int | None
    in_file: int
    lead: int


_FILE_WORDS = {
    "video": "a video file",
    "image": "a picture file",
    "none": "a file with neither picture nor sound",
}


class StemPlacer:
    """Decides which stems are placed, where, for how long and on which track."""

    def __init__(
        self,
        ctx: RunContext,
        inspector: FileInspector,
        layout: PictureLayout,
        shots: Iterable[Shot],
    ) -> None:
        self._ctx = ctx
        self._inspector = inspector
        self._layout = layout
        self._beds = BedChooser(ctx, inspector, layout)
        listed = tuple(shots)
        self._audio_of = {shot.shot_id: shot.audio_content for shot in listed}
        self._lipsync = self._lipsync_heard(layout, listed)

    @staticmethod
    def _lipsync_heard(layout: PictureLayout, shots: Iterable[Shot]) -> tuple[_Heard, ...]:
        """Where a clip's own speech is heard: a gap has no clip, and an insert that is under
        is silent."""
        speaking = {shot.shot_id for shot in shots if shot.audio_content == "speech_lipsync"}
        heard = [
            _Heard(segment.shot_id, segment.start_frame, segment.end_frame)
            for segment in layout.segments
            if segment.kind == "shot" and segment.shot_id in speaking
        ]
        heard += [
            _Heard(insert.shot_id, insert.start_frame, insert.end_frame)
            for insert in layout.inserts
            if insert.shot_id in speaking
            and insert.sound != "under"
            and layout.media[insert.media_key].has_audio
        ]
        return tuple(heard)

    def place(self, stems: Iterable[Stem]) -> StemLayout:
        listed = tuple(stems)
        wanted = [item for item in map(self._want, listed) if item is not None]
        laid = [(item, piece) for item in wanted for piece in item.pieces]
        tracks, track_of = _tracks(laid)
        pieces = {item.stem_id: item.pieces for item in wanted}
        # A placed stem plays the bed baked with its dips when the bed fits this very layout.
        beds = self._beds.choose([stem for stem in listed if stem.stem_id in pieces], pieces)
        media = {item.stem_id: beds.get(item.stem_id, item.media) for item in wanted}
        placements = tuple(
            StemPlacement(
                stem_id=item.stem_id,
                kind=item.kind,
                media_key=media[item.stem_id].key,
                track=track,
                start_frame=piece.start,
                source_in=piece.source_in,
                source_out=piece.source_in + piece.length,
                gain_db=item.gain_db,
                duck_priority=item.duck_priority,
                ducked=item.stem_id in beds,
            )
            for (item, piece), track in zip(laid, track_of, strict=True)
        )
        return StemLayout(tracks, placements, {chosen.key: chosen for chosen in media.values()})

    def _want(self, stem: Stem) -> _Wanted | None:
        if stem.lip_sync:
            self._settle_lip_sync(stem)
            return None
        if stem.kind == "native":
            LOG.debug("stem %s: native sound rides with its picture", stem.stem_id)
            return None
        kind = stem.kind
        candidate = self._candidate(stem)
        if candidate is None:
            return None
        found = self._pieces(stem, candidate)
        if not found:
            return None
        self._check_sound(stem, candidate)
        self._check_lipsync(stem, found)
        if stem.status == "stale":
            self._ctx.warn(
                "stale_used", stem.pointer, f"stem {stem.stem_id} is stale and used as asked"
            )
        LOG.debug(
            "stem %s: %s", stem.stem_id, ", ".join(f"{p.length} frames at {p.start}" for p in found)
        )
        return _Wanted(
            index=stem.index,
            stem_id=stem.stem_id,
            kind=kind,
            pieces=found,
            gain_db=stem.gain_db,
            duck_priority=stem.duck_priority,
            media=candidate.media_file(f"stem:{stem.stem_id}"),
        )

    def _settle_lip_sync(self, stem: Stem) -> None:
        """A lip-sync stem is the speech its clip carries, so it is never placed; it must be one."""
        flaw = self._lip_sync_flaw(stem)
        if flaw is None:
            LOG.debug(
                "stem %s: its speech rides with the lip-sync clip %s", stem.stem_id, stem.shot_id
            )
            return
        self._ctx.fail(
            "lip_sync_contradiction", stem.pointer, f"stem {stem.stem_id} says lip_sync, but {flaw}"
        )

    def _lip_sync_flaw(self, stem: Stem) -> str | None:
        """Why a stem that says lip_sync cannot be the speech of a clip, or None when it can."""
        if stem.kind != "voice":
            return f"it is a {stem.kind} stem, and only a voice stem can be the speech of a clip"
        if stem.shot_id is None:
            return "it names no shot_id, so there is no clip whose speech it could be"
        # The checker has seen to it that the shot exists; an unknown id would show as such.
        audio = self._audio_of.get(stem.shot_id, "unknown")
        if audio != "speech_lipsync":
            return f"its shot {stem.shot_id} has audio_content {audio}, not speech_lipsync"
        return None

    def _left_out(self, code: str, stem: Stem, why: str) -> None:
        self._ctx.warn(code, stem.pointer, f"stem {stem.stem_id} is left out: {why}")

    def _candidate(self, stem: Stem) -> Candidate | None:
        if status_reason(stem.status, self._ctx.settings.stale) is not None:
            self._left_out("stem_unavailable", stem, f"its status is {stem.status}")
            return None
        found = self._inspector.inspect(Source("stem", stem.stem_id, stem.file, stem.sha256))
        if isinstance(found, Unusable):
            self._left_out("stem_unavailable", stem, f"{found.reason} ({found.detail})")
            return None
        if found.facts.kind != "audio":
            self._left_out("stem_not_audio", stem, f"its file is {_FILE_WORDS[found.facts.kind]}")
            return None
        return found

    def _check_sound(self, stem: Stem, candidate: Candidate) -> None:
        audio = candidate.facts.audio
        if audio is None:
            return
        if audio.codec == "aac":
            self._ctx.fail("aac_audio", stem.pointer, AAC_FAIL)
        wanted = self._ctx.settings.project.audio_rate
        if audio.sample_rate is not None and audio.sample_rate != wanted:
            self._ctx.warn(
                "audio_rate",
                stem.pointer,
                f"stem {stem.stem_id} has {audio.sample_rate} Hz sound and the project {wanted} Hz",
            )

    def _start(self, stem: Stem) -> int | None:
        base = 0
        if stem.shot_id is not None:
            if self._layout.was_skipped(stem.shot_id):
                self._left_out("stem_dropped", stem, f"its shot {stem.shot_id} was skipped")
                return None
            placed = self._layout.start_of(stem.shot_id)
            if placed is None:
                raise ValueError(
                    f"stem {stem.stem_id!r} names the shot {stem.shot_id!r}, which the layout lacks"
                )
            base = placed
        return base + self._ctx.frames(stem.offset_s, f"offset_s of stem {stem.stem_id!r}")

    def _pieces(self, stem: Stem, candidate: Candidate) -> tuple[Sounding[int], ...]:
        """Where it sounds: `lead_s` before its place, for duration_s or the whole file, cut to
        the file and the pictures; a lead before frame 0 plays the file from that much later."""
        if stem.is_bed:
            return self._bed(stem, candidate)
        place = self._start(stem)
        if place is None:
            return ()
        lengths = self._lengths(stem, candidate)
        if lengths is None:
            return ()
        found = self._sounding(stem, place, lengths)
        return () if found is None else (found,)

    def _lengths(self, stem: Stem, candidate: Candidate) -> _Lengths | None:
        ctx = self._ctx
        seconds = sound_seconds(candidate.facts)
        if seconds is None:
            self._left_out("stem_unavailable", stem, "its file does not say how long the sound is")
            return None
        # A sound file of days is no reason to refuse a plan; the cap keeps the arithmetic sane.
        in_file = max(1, seconds_to_frames(min(seconds, MAX_PLAN_SECONDS), ctx.fps))
        asked = None
        if stem.duration_s is not None:
            asked = max(1, ctx.frames(stem.duration_s, f"duration_s of stem {stem.stem_id!r}"))
        lead = ctx.frames(stem.lead_s, f"lead_s of stem {stem.stem_id!r}")
        return _Lengths(asked, in_file, lead)

    def _bed(self, stem: Stem, candidate: Candidate) -> tuple[Sounding[int], ...]:
        """A bed of scenes, laid once for each run of them on the main line, `lead_s` before and
        `tail_s` after each, reading on in its file; a tail past the last picture is cut there."""
        main_line = ((s.scene_id, s.start_frame, s.end_frame) for s in self._layout.segments)
        runs = scene_runs(main_line, stem.bed_for)
        if not runs:
            scenes = ", ".join(stem.bed_for)
            self._left_out("stem_dropped", stem, f"none of its scenes {scenes} is on the timeline")
            return ()
        lengths = self._lengths(stem, candidate)
        if lengths is None:
            return ()
        tail = self._ctx.frames(stem.tail_s, f"tail_s of stem {stem.stem_id!r}")
        asked, held, lead = lengths.asked, lengths.in_file, lengths.lead
        found = bed_pieces(runs, asked, held, self._layout.length, lead=lead, tail=tail)
        laid = tuple(piece for piece in found if piece.length)
        if not laid:
            self._left_out("stem_dropped", stem, "its sound ends before frame 0 with its lead")
            return ()
        if any(piece.cut_to_file for piece in found):
            budget = held if asked is None else min(asked, held)
            self._ctx.warn(
                "stem_trimmed",
                stem.pointer,
                f"stem {stem.stem_id} holds {budget} frames, fewer than its scenes ask for: it "
                f"stops at frame {laid[-1].end}",
            )
        LOG.info("stem %s: a bed of %d run(s) of its scenes", stem.stem_id, len(laid))
        return laid

    def _sounding(self, stem: Stem, place: int, lengths: _Lengths) -> Sounding[int] | None:
        ctx = self._ctx
        asked, in_file = lengths.asked, lengths.in_file
        found = sounding(place, asked, in_file, self._layout.length, lead=lengths.lead)
        if found.source_in:
            LOG.debug("stem %s: lead cut at frame 0, file from %d", stem.stem_id, found.source_in)
        if found.cut_to_file:
            ctx.warn(
                "stem_trimmed",
                stem.pointer,
                f"stem {stem.stem_id} asks for {asked} frames and its file holds {in_file}: "
                "it is cut to the file",
            )
        if not found.length and found.start < self._layout.length:
            self._left_out("stem_dropped", stem, "its sound ends before frame 0 with its lead")
            return None
        if not found.length:
            self._left_out(
                "stem_dropped",
                stem,
                f"it starts at frame {found.start}, at or after the end of the pictures at frame "
                f"{self._layout.length}",
            )
            return None
        if found.cut_at_end:
            ctx.warn(
                "stem_trimmed",
                stem.pointer,
                f"stem {stem.stem_id} runs past the last picture and is cut at frame "
                f"{self._layout.length}",
            )
        return found

    def _check_lipsync(self, stem: Stem, pieces: Sequence[Sounding[int]]) -> None:
        if stem.kind != "voice":
            return
        for heard in self._lipsync:
            attached = stem.shot_id == heard.shot_id
            over = any(p.start < heard.end_frame and heard.start_frame < p.end for p in pieces)
            if attached or over:
                self._ctx.fail(
                    "voice_over_lipsync",
                    stem.pointer,
                    f"voice stem {stem.stem_id} runs over the lip-sync shot {heard.shot_id}; "
                    f"{LIPSYNC_FAIL}",
                )
                return


@dataclass(frozen=True)
class TrackSound:
    """The files whose sound one audio track plays, as the plan lists them."""

    track: int
    files: tuple[MediaFile, ...]

    @property
    def channels(self) -> tuple[int, ...]:
        """The channel counts its files state, each once, fewest first."""
        return tuple(sorted({f.audio_channels for f in self.files if f.audio_channels is not None}))

    @property
    def subtype(self) -> str | None:
        """What AddTrack is given for this track; None when no single subtype fits its files."""
        if self.problem() is not None:
            return None
        return TRACK_SUBTYPES[self.channels[0]]

    def problem(self) -> str | None:
        """Why no single subtype fits the files of this track, or None."""
        unknown = [f.key for f in self.files if f.audio_channels is None]
        if unknown:
            return (
                f"A{self.track} plays {', '.join(unknown)}, whose channel count is unknown, so "
                "the track cannot be added as mono or stereo: plan again from a probed file"
            )
        counts = self.channels
        if len(counts) > 1:
            listed = ", ".join(f"{f.key} {f.audio_channels} ch" for f in self.files)
            return (
                f"A{self.track} plays sound of {' and '.join(map(str, counts))} channels "
                f"({listed}), and one track takes one channel layout"
            )
        if counts[0] not in TRACK_SUBTYPES:
            return (
                f"A{self.track} plays sound of {counts[0]} channels, and the conform adds mono "
                "and stereo tracks only: run dvr-prepare, which refuses or keeps such sound"
            )
        return None


def track_sounds(plan: ConformPlan) -> tuple[TrackSound, ...]:
    """Each audio track that plays sound, lowest first: A1 the pictures and the own inserts, the
    tracks above it the stems and the add inserts."""
    if not isinstance(plan, ConformPlan):
        raise ValueError(f"plan must be a ConformPlan, got {quoted(plan)}")
    media = {item.key: item for item in plan.media}
    placed = [(1, s.media_key) for s in plan.segments if s.media_key is not None]
    placed += [(i.sound_track, i.media_key) for i in plan.inserts if i.sound_track is not None]
    placed += [(s.track, s.media_key) for s in plan.stems]
    files: dict[int, list[MediaFile]] = {}
    for track, key in placed:
        if media[key].has_audio:
            files.setdefault(track, []).append(media[key])
    return tuple(TrackSound(track, tuple(listed)) for track, listed in sorted(files.items()))


def channel_findings(plan: ConformPlan) -> tuple[Finding, ...]:
    """A blocker for each audio track that no single subtype fits, at its first file."""
    numbers = {item.key: number for number, item in enumerate(plan.media)}
    found: list[Finding] = []
    for sound in track_sounds(plan):
        problem = sound.problem()
        if problem is not None:
            LOG.info("audio track A%d cannot be added: %s", sound.track, problem)
            pointer = f"/media/{numbers[sound.files[0].key]}"
            found.append(Finding("fail", "track_channels", pointer, problem))
    return tuple(found)
