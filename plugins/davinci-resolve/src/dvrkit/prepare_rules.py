"""What a probed file needs before Resolve can use it: probe finding codes become actions."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from dvrkit.prepare_facts import picture_seconds, retimed_frames, retimed_samples, samples_for
from dvrkit.prepare_model import (
    AUDIO_REWRITE,
    HOLD_CLIP,
    ITEM_KINDS,
    MAX_CHANNELS,
    SILENCE_ADD,
    SILENCES,
    STILL_CLIP,
    TITLE_CARD,
    VIDEO_COPY,
    VIDEO_TRANSCODE,
    Action,
    AudioMode,
    ItemKind,
    Made,
    Outcome,
    Recipe,
    Silence,
    require_member,
)
from dvrkit.prepare_title import title_lines
from dvrkit.probe import AudioFacts, MediaFacts, Rate, VideoFacts, is_pcm
from dvrkit.probe_rules import AudioContent, Expectation, Origin, ProbeRules, QcFinding
from dvrkit.report import quoted
from dvrkit.testmedia_recipe import DEFAULT_FONTS, MissingFontError
from dvrkit.validate import require_whole

LOG = logging.getLogger(__name__)

# Picture codecs that ffmpeg 6.1.1 was measured to stream-copy into a MOV on 2026-10-19; VP9 and
# AV1 were measured not to (exit 234, nothing usable written).
MOV_COPY_CODECS = frozenset({"h264", "hevc", "prores", "dnxhd", "mjpeg", "mpeg4", "mpeg2video"})
# Resolve decodes these beside PCM (ledger entry media-pool-aac-input-silent); AAC renders silent.
STEM_CODECS = frozenset({"flac", "mp3"})

# The finding codes of the probe that dvr-prepare answers with an action.
AAC_AUDIO = "aac_audio"
AUDIO_RATE = "audio_rate"
AUDIO_LENGTH = "audio_length"
FRAME_RATE_DRIFT = "frame_rate_drift"
# The reasons that are dvr-prepare's own, for what the probe has no finding for.
AUDIO_CODEC = "audio_codec"
NO_AUDIO = "no_audio"
MOV_CONTAINER = "mov_container"
STREAMS_DROPPED = "audio_streams_dropped"
STILL_IMAGE = "still_image"
HOLD_FALLBACK = "hold_fallback"
TITLE_SHOT = "title_shot"


class FindingSource(Protocol):
    """What the rules ask the probe's gate; the real one is `ProbeRules`."""

    def findings_for(
        self, facts: MediaFacts, expectation: Expectation | None = None
    ) -> tuple[QcFinding, ...]: ...


@dataclass(frozen=True)
class Job:
    """What is asked of one file: its kind, its shot's expectations and what to do about silence."""

    kind: ItemKind
    rate: int
    audio_content: AudioContent = "none"
    origin: Origin = "generated"
    silence: Silence = "add"
    # A clip to make instead of one taken from the file, at the timeline's rate.
    made: Made | None = None
    fps: Rate | None = None

    def __post_init__(self) -> None:
        require_member(self.kind, ITEM_KINDS, "kind")
        require_member(self.silence, SILENCES, "silence")
        require_whole(self.rate, "rate", least=1)
        if self.made is not None and not isinstance(self.made, Made):
            raise ValueError(f"made must be a Made, got {type(self.made).__name__}")
        if (self.made is None) != (self.fps is None):
            raise ValueError("a clip to make needs the timeline's rate, and only such a clip")
        # Building it checks the two words that the probe's rules read from it.
        _ = self.expectation

    @property
    def expectation(self) -> Expectation:
        """What the probe's rules are asked about the file: only the project's sound rate counts."""
        return Expectation(
            audio_rate=self.rate, audio_content=self.audio_content, origin=self.origin
        )


@dataclass(frozen=True)
class Judgement:
    """The verdict on one file: leave it, refuse it, or write a copy by this recipe."""

    outcome: Outcome
    actions: tuple[Action, ...] = ()
    recipe: Recipe | None = None
    findings: tuple[QcFinding, ...] = ()
    reason: str | None = None
    reason_code: str | None = None


@dataclass(frozen=True)
class _Clip:
    """A file the probe let through, with the parts that the rules read."""

    facts: MediaFacts
    video: VideoFacts
    sound: AudioFacts | None
    seconds: float
    findings: tuple[QcFinding, ...]

    @classmethod
    def of(cls, facts: MediaFacts, findings: tuple[QcFinding, ...]) -> _Clip | None:
        seconds = picture_seconds(facts)
        if facts.kind != "video" or facts.video is None or seconds is None or seconds <= 0:
            return None
        return cls(facts, facts.video, facts.audio, seconds, findings)


@dataclass(frozen=True)
class _Work:
    """What a clip needs: a constant frame rate, its sound rewritten, silence made."""

    drift: bool
    reasons: tuple[str, ...]
    silence: bool

    @property
    def needed(self) -> bool:
        return self.drift or bool(self.reasons) or self.silence


@dataclass(frozen=True)
class _Length:
    """The samples of the written sound, and the words in which the plan says how long they last."""

    samples: int
    text: str


def _sound_length(clip: _Clip, fps: Rate | None, rate: int) -> _Length:
    """A copied picture keeps the length it has; a re-timed one is whole frames of `fps`."""
    if fps is None:
        samples = samples_for(clip.seconds, rate)
        return _Length(samples, f"{samples} samples ({clip.seconds:.3f} s)")
    frames = retimed_frames(clip.seconds, fps)
    samples = retimed_samples(frames, fps, rate)
    seconds = frames * fps.den / fps.num
    return _Length(
        samples, f"{samples} samples ({seconds:.3f} s, the {frames} frames of the re-timed picture)"
    )


def _refused(code: str, reason: str, findings: tuple[QcFinding, ...] = ()) -> Judgement:
    LOG.warning("refused: %s: %s", code, reason)
    return Judgement("refused", findings=findings, reason=reason, reason_code=code)


def _gate_refusal(findings: tuple[QcFinding, ...]) -> Judgement | None:
    failed = next((finding for finding in findings if finding.level == "fail"), None)
    return None if failed is None else _refused(failed.code, failed.message, findings)


def _asked(job: Job) -> tuple[Made, Rate]:
    if job.made is None or job.fps is None:
        raise ValueError("a picture is made only for a clip to make")
    return job.made, job.fps


def _even_size(picture: VideoFacts | None) -> tuple[int, int] | None:
    """The size a made clip is cut to: 4:2:2 needs even sides, so at most one pixel goes."""
    if picture is None or picture.width is None or picture.height is None:
        return None
    if min(picture.width, picture.height) < 2:
        return None
    return picture.width // 2 * 2, picture.height // 2 * 2


def _sound_text(sound: AudioFacts) -> str:
    # Only sounds with a channel count get here: one without is refused before it is described.
    rate = "unknown rate" if sound.sample_rate is None else f"{sound.sample_rate} Hz"
    return f"{sound.codec or 'unknown codec'} {rate} {sound.channels} ch"


def _channel_refusal(channels: int | None) -> str:
    if channels is None:
        return "the sound states no channel count, so it cannot be converted"
    return (
        f"the sound has {channels} channels; dvr-prepare converts mono and stereo, "
        "and surround needs a channel map made by hand"
    )


def _codec_refusal(codec: str | None) -> str:
    if codec is None:
        return "the picture states no codec, so a copy into a MOV file cannot be promised"
    return (
        f"the picture is {quoted(codec)}, which dvr-prepare does not copy into a MOV file "
        f"(it copies {', '.join(sorted(MOV_COPY_CODECS))}); re-encoding is not offered"
    )


def _streams_warning(facts: MediaFacts) -> tuple[QcFinding, ...]:
    if facts.audio_streams <= 1:
        return ()
    message = f"the file has {facts.audio_streams} sound streams and only the first is kept"
    return (QcFinding("warn", STREAMS_DROPPED, message),)


class PrepareRules:
    """The decisions of dvr-prepare; the probe's rules own every threshold they use."""

    def __init__(self, probe_rules: FindingSource | None = None) -> None:
        self._probe: FindingSource = ProbeRules() if probe_rules is None else probe_rules

    def judge(self, facts: MediaFacts, job: Job) -> Judgement:
        """What to do with one probed file; a stem or a sound file is judged as sound only."""
        if not isinstance(facts, MediaFacts):
            raise ValueError(f"facts must be a MediaFacts, got {type(facts).__name__}")
        if not isinstance(job, Job):
            raise ValueError(f"job must be a Job, got {type(job).__name__}")
        if job.made is not None and job.made.kind == "title":
            raise ValueError("a title card is drawn, not judged from a file; ask for the card")
        is_stem = job.kind == "stem" or (job.kind == "file" and facts.kind == "audio")
        if is_stem:
            judgement = self._stem(facts, job)
        elif job.made is not None and facts.kind == "image":
            judgement = self._still(facts, job)
        elif job.made is not None and job.made.kind == "freeze" and facts.kind == "video":
            judgement = self._held(facts, job)
        else:
            # A still shot whose file moves is a clip like any other.
            judgement = self._clip(facts, job)
        LOG.info("%s %s: %s", job.kind, quoted(facts.path.name), self._summary(judgement))
        return judgement

    @staticmethod
    def _summary(judgement: Judgement) -> str:
        if judgement.outcome == "refused":
            return f"refused ({judgement.reason_code})"
        codes = ", ".join(action.code for action in judgement.actions)
        return f"{judgement.outcome} ({codes})" if codes else judgement.outcome

    def _clip(self, facts: MediaFacts, job: Job) -> Judgement:
        findings = self._probe.findings_for(facts, job.expectation)
        refusal = _gate_refusal(findings)
        if refusal is not None:
            return refusal
        clip = _Clip.of(facts, findings)
        if clip is None:
            return _refused(
                "not_a_clip", f"the {facts.kind} file is not a clip with a length", findings
            )
        work = self._work(clip, job)
        if not work.needed:
            return Judgement("unchanged", findings=findings)
        return self._written(clip, work, job)

    @staticmethod
    def _work(clip: _Clip, job: Job) -> _Work:
        codes = {finding.code for finding in clip.findings}
        drift = FRAME_RATE_DRIFT in codes and clip.video.r_frame_rate is not None
        sound = clip.sound
        if sound is None:
            return _Work(drift, (), silence=job.silence == "add")
        reasons = []
        if AAC_AUDIO in codes:
            reasons.append(AAC_AUDIO)
        elif not is_pcm(sound.codec):
            reasons.append(AUDIO_CODEC)
        reasons += [code for code in (AUDIO_RATE, AUDIO_LENGTH) if code in codes]
        return _Work(drift, tuple(reasons), silence=False)

    def _written(self, clip: _Clip, work: _Work, job: Job) -> Judgement:
        video, sound = clip.video, clip.sound
        if not work.drift and video.codec not in MOV_COPY_CODECS:
            return _refused("video_codec", _codec_refusal(video.codec), clip.findings)
        fps = video.r_frame_rate if work.drift else None
        length = _sound_length(clip, fps, job.rate)
        actions = [self._picture_action(clip, work)]
        audio: AudioMode = "none" if sound is None else "keep"
        channels = 0 if sound is None else sound.channels or 0
        if work.reasons and sound is not None:
            if sound.channels is None or sound.channels > MAX_CHANNELS:
                return _refused("audio_channels", _channel_refusal(sound.channels), clip.findings)
            audio, channels = "pcm", sound.channels
            detail = f"{_sound_text(sound)} -> pcm_s24le {job.rate} Hz {channels} ch, {length.text}"
            actions.insert(0, Action(AUDIO_REWRITE, work.reasons, detail))
        elif work.silence:
            audio, channels = "silence", MAX_CHANNELS
            detail = f"stereo silence at {job.rate} Hz, {length.text}"
            actions.insert(0, Action(SILENCE_ADD, (NO_AUDIO,), detail))
        recipe = Recipe(
            container="mov",
            video="prores" if work.drift else "copy",
            audio=audio,
            audio_rate=job.rate,
            audio_channels=channels,
            audio_samples=length.samples if audio in ("pcm", "silence") else None,
            fps=fps,
            hevc_tag=video.codec == "hevc" and not work.drift,
        )
        findings = (*clip.findings, *_streams_warning(clip.facts))
        return Judgement("prepare", tuple(actions), recipe, findings)

    @staticmethod
    def _picture_action(clip: _Clip, work: _Work) -> Action:
        video = clip.video
        frames = "unknown" if video.frames is None else str(video.frames)
        if work.drift and video.r_frame_rate is not None:
            average = (
                "unknown" if video.avg_frame_rate is None else f"{video.avg_frame_rate.value:.3f}"
            )
            detail = (
                f"constant {video.r_frame_rate.value:g} fps in ProRes 422; the average was "
                f"{average} fps and the file had {frames} frames"
            )
            return Action(VIDEO_TRANSCODE, (FRAME_RATE_DRIFT,), detail)
        detail = f"{video.codec or 'unknown'} picture copied into a MOV file, {frames} frames kept"
        return Action(VIDEO_COPY, (MOV_CONTAINER,), detail)

    def _still(self, facts: MediaFacts, job: Job) -> Judgement:
        """A picture file looped into a clip as long as its shot, at the timeline's rate."""
        findings = self._probe.findings_for(facts, job.expectation)
        refusal = _gate_refusal(findings)
        if refusal is not None:
            return refusal
        asked, fps = _asked(job)
        picture, size = facts.video, _even_size(facts.video)
        if picture is None or size is None:
            return _refused("still_size", "the picture states no size of 2x2 or more", findings)
        # Holding a picture file is looping it, so a hold of a still is a loop too, named a hold.
        made = Made("loop", asked.frames)
        detail = (
            f"{picture.codec or 'unknown'} {picture.width}x{picture.height} looped into "
            f"{made.frames} frames at {fps.text} fps, ProRes 422, cut to {size[0]}x{size[1]}"
        )
        held = asked.kind == "freeze"
        code, reason = (HOLD_CLIP, HOLD_FALLBACK) if held else (STILL_CLIP, STILL_IMAGE)
        return self._made(made, Action(code, (reason,), detail), job, findings)

    def _held(self, facts: MediaFacts, job: Job) -> Judgement:
        """One frame of a clip held for as long as a shot that has no picture of its own."""
        findings = self._probe.findings_for(facts, job.expectation)
        refusal = _gate_refusal(findings)
        if refusal is not None:
            return refusal
        asked, fps = _asked(job)
        picture, size = facts.video, _even_size(facts.video)
        if picture is None or size is None:
            return _refused("hold_size", "the clip states no size of 2x2 or more", findings)
        frames = picture.frames
        if frames is None or frames < 1:
            return _refused(
                "hold_frames",
                "the clip does not say how many frames it has, so the frame to hold is unknown",
                findings,
            )
        # The shot before may be shown to past the end of its file; then its last frame is held.
        until = min(asked.until_frame or frames, frames)
        made = Made("freeze", asked.frames, until_frame=until)
        cut = "" if size == (picture.width, picture.height) else f", cut to {size[0]}x{size[1]}"
        detail = (
            f"frame {until - 1} of {frames} held for {made.frames} frames at {fps.text} fps, "
            f"ProRes 422{cut}"
        )
        return self._made(made, Action(HOLD_CLIP, (HOLD_FALLBACK,), detail), job, findings)

    def card(self, job: Job) -> Judgement:
        """A title card for a shot, drawn from the text of its title cues; no file is read."""
        if not isinstance(job, Job):
            raise ValueError(f"job must be a Job, got {type(job).__name__}")
        asked, fps = _asked(job)
        if asked.kind != "title" or asked.text is None or asked.size is None:
            raise ValueError(f"a card is drawn for a made title, got a made {asked.kind}")
        try:
            DEFAULT_FONTS.require()
            lines = title_lines(asked.text, asked.size)
        except MissingFontError as error:
            return _refused("title_font", str(error))
        except ValueError as error:
            return _refused("title_fit", str(error))
        width, height = asked.size
        detail = (
            f"{len(lines)} line(s) of DejaVu Sans Bold on black, {width}x{height}, "
            f"{asked.frames} frames at {fps.text} fps, H.264 4:2:0"
        )
        judgement = self._made(asked, Action(TITLE_CARD, (TITLE_SHOT,), detail), job, ())
        LOG.info("title card: %s", self._summary(judgement))
        return judgement

    @staticmethod
    def _made(made: Made, action: Action, job: Job, findings: tuple[QcFinding, ...]) -> Judgement:
        """A made picture at the timeline's rate, under stereo silence unless left out; a title
        card is H.264 as the plan asks, a still or a held frame ProRes."""
        _, fps = _asked(job)
        actions = [action]
        samples = retimed_samples(made.frames, fps, job.rate)
        audio: AudioMode = "silence" if job.silence == "add" else "none"
        if audio == "silence":
            seconds = made.frames * fps.den / fps.num
            text = f"stereo silence at {job.rate} Hz, {samples} samples ({seconds:.3f} s)"
            actions.insert(0, Action(SILENCE_ADD, (NO_AUDIO,), text))
        recipe = Recipe(
            container="mov",
            video="h264" if made.kind == "title" else "prores",
            audio=audio,
            audio_rate=job.rate,
            audio_channels=MAX_CHANNELS if audio == "silence" else 0,
            audio_samples=samples if audio == "silence" else None,
            fps=fps,
            made=made,
        )
        return Judgement("prepare", tuple(actions), recipe, findings)

    def _stem(self, facts: MediaFacts, job: Job) -> Judgement:
        sound = facts.audio
        if facts.kind != "audio" or sound is None:
            return _refused(
                "not_audio", f"a stem must be a sound file, this is a {facts.kind} file"
            )
        reasons = []
        if not (is_pcm(sound.codec) or sound.codec in STEM_CODECS):
            reasons.append(AUDIO_CODEC)
        if sound.sample_rate != job.rate:
            reasons.append(AUDIO_RATE)
        if not reasons:
            return Judgement("unchanged")
        channels = sound.channels
        if channels is None or channels > MAX_CHANNELS:
            return _refused("audio_channels", _channel_refusal(channels))
        detail = f"{_sound_text(sound)} -> pcm_s24le {job.rate} Hz {channels} ch"
        action = Action(AUDIO_REWRITE, tuple(reasons), detail)
        recipe = Recipe("wav", None, "pcm", job.rate, channels)
        return Judgement("prepare", (action,), recipe, _streams_warning(facts))
