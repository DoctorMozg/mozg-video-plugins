"""The shot gate: which findings one probed file earns against what its shot expects."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, get_args

from dvrkit.manifest_checks import Level
from dvrkit.probe import AudioFacts, MediaFacts, Rate, VideoFacts
from dvrkit.report import and_list, clipped, quoted
from dvrkit.validate import require_positive, require_size, require_text, require_whole

logger = logging.getLogger(__name__)

AudioContent = Literal["none", "ambience", "speech_lipsync", "sync_sfx"]
Origin = Literal["generated", "footage", "title", "still"]
AUDIO_CONTENTS: tuple[str, ...] = get_args(AudioContent)
ORIGINS: tuple[str, ...] = get_args(Origin)

DEFAULT_AUDIO_RATE = 48000
# Seedance and Kling clips run 24N+1 frames (97, 121, 145, 193): one over a whole-second plan.
FRAME_TOLERANCE = 1
# 44 of 226 files averaged 23.87 to 23.97 fps against 24/1, 0.13 to 0.54 percent under.
DRIFT_LIMIT_PERMILLE = 1
# 23.976 and 24 are 0.024 apart and must differ; 23.976 and its rounding 23.98 are 0.004.
TIMELINE_FPS_TOLERANCE = 0.01
# Of 226 files, 854x480 is 0.08 percent off 16:9 while 846x484 is 1.7 and 832x480 is 2.5.
ASPECT_LIMIT_PERCENT = 1
# Audio minus video length ran -87 to +199 ms on the 177 clips with sound.
AUDIO_LENGTH_LIMIT_S = 0.25
# A held stretch of 0.25 s read as a pause and a pan stayed under 0.21 s; a second read 1.04 s.
HELD_LIMIT_S = 0.5

_WIDE_SIZES = (
    (3840, 2160),
    (2560, 1440),
    (1920, 1080),
    (1280, 720),
    (960, 540),
    (854, 480),
    (640, 360),
)
# Sizes the conform leaves alone: UHD to 360p in both orientations, and the square and 4:5 ones.
STANDARD_SIZES = frozenset(
    [*_WIDE_SIZES, *((high, wide) for wide, high in _WIDE_SIZES), (1080, 1080), (1080, 1350)]
)
# PQ and HLG, the two HDR transfer curves ffprobe names; bt2020 primaries are wide gamut.
HDR_TRANSFERS = frozenset({"smpte2084", "arib-std-b67"})
HDR_PRIMARIES = "bt2020"
INTERLACED_ORDERS = frozenset({"tt", "bb", "tb", "bt"})
# Only these shots are made of a picture file; every other kind needs moving pictures.
STILL_ORIGINS = ("title", "still")
SOUND_EXPECTED = ("ambience", "speech_lipsync", "sync_sfx")
AAC_LEDGER_ID = "media-pool-aac-input-silent"
SQUARE_PIXELS = Rate(1, 1)


@dataclass(frozen=True)
class QcFinding:
    """One thing the gate found in a file; a manifest keeps it as a QC record (`probe_record`)."""

    level: Level
    code: str
    message: str

    def __post_init__(self) -> None:
        if self.level not in get_args(Level):
            raise ValueError(f"level must be 'warn' or 'fail', got {self.level!r}")
        require_text(self.code, "code")
        require_text(self.message, "message")
        object.__setattr__(self, "message", clipped(self.message))

    def as_dict(self) -> dict[str, str]:
        return {"level": self.level, "code": self.code, "message": self.message}


def _require_member(value: object, allowed: Sequence[str], name: str) -> None:
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}, got {value!r}")


@dataclass(frozen=True, kw_only=True)
class Expectation:
    """What a shot says about its file; a value left out switches off the rules that need it."""

    planned_s: float | None = None
    fps: float | None = None
    size: tuple[int, int] | None = None
    audio_rate: int | None = DEFAULT_AUDIO_RATE
    audio_content: AudioContent = "none"
    origin: Origin = "generated"

    def __post_init__(self) -> None:
        if self.planned_s is not None:
            object.__setattr__(self, "planned_s", require_positive(self.planned_s, "planned_s"))
        if self.fps is not None:
            object.__setattr__(self, "fps", require_positive(self.fps, "fps"))
        if self.size is not None:
            object.__setattr__(self, "size", require_size(self.size))
        if self.audio_rate is not None:
            rate = require_whole(self.audio_rate, "audio_rate", least=1)
            object.__setattr__(self, "audio_rate", rate)
        _require_member(self.audio_content, AUDIO_CONTENTS, "audio_content")
        _require_member(self.origin, ORIGINS, "origin")


@dataclass(frozen=True)
class _Case:
    """One file seen through its shot: which of its streams the rules may judge."""

    facts: MediaFacts
    expectation: Expectation
    # The picture of a moving file, and the picture of a still too when the shot may use one.
    clip: VideoFacts | None
    picture: VideoFacts | None
    sound: AudioFacts | None

    @classmethod
    def of(cls, facts: MediaFacts, expectation: Expectation) -> _Case:
        still = facts.kind == "image" and expectation.origin in STILL_ORIGINS
        picture = facts.video if facts.kind == "video" or still else None
        clip = picture if facts.kind == "video" else None
        return cls(facts, expectation, clip, picture, facts.audio if clip is not None else None)

    @property
    def duration_s(self) -> float | None:
        """The picture's own length, else the container's; matroska states only one of them."""
        if self.clip is not None and self.clip.duration_s is not None:
            return self.clip.duration_s
        return self.facts.duration_s


_Rule = Callable[[_Case], QcFinding | None]


def _figure(value: float, places: int = 3) -> str:
    """A number as a person writes it: 23.976 and 24, not 23.976024 and 24.000."""
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _fail(code: str, message: str) -> QcFinding:
    return QcFinding("fail", code, message)


def _warn(code: str, message: str) -> QcFinding:
    return QcFinding("warn", code, message)


class ProbeRules:
    """The conform gate: a fail keeps a file out, a warn names what the conform must handle."""

    def findings_for(
        self, facts: MediaFacts, expectation: Expectation | None = None
    ) -> tuple[QcFinding, ...]:
        """Fails first, then warns, each in the order of the rule list; a rule fires once."""
        if not isinstance(facts, MediaFacts):
            raise ValueError(f"facts must be a MediaFacts, got {type(facts).__name__}")
        if expectation is not None and not isinstance(expectation, Expectation):
            raise ValueError(
                f"expectation must be an Expectation, got {type(expectation).__name__}"
            )
        case = _Case.of(facts, Expectation() if expectation is None else expectation)
        if case.picture is None:
            logger.debug("%s has no usable picture; picture rules skipped", quoted(facts.path.name))
        found = []
        for rule in self._rules():
            finding = rule(case)
            if finding is not None:
                found.append(finding)
        logger.debug("%s: %s", quoted(facts.path.name), [finding.code for finding in found])
        return tuple(found)

    def _rules(self) -> tuple[_Rule, ...]:
        return (
            self._no_video,
            self._no_frames,
            self._frames_off_plan,
            self._audio_missing,
            self._frame_rate_drift,
            self._frame_rate_not_timeline,
            self._size_nonstandard,
            self._size_odd,
            self._aspect_differs,
            self._colour_untagged,
            self._colour_hdr,
            self._aac_audio,
            self._audio_rate,
            self._audio_length,
            self._interlaced,
            self._rotated,
            self._non_square_pixels,
            self._frame_count_claim,
            self._several_video_streams,
            self._held_picture,
        )

    @staticmethod
    def _no_video(case: _Case) -> QcFinding | None:
        if case.picture is not None:
            return None
        if case.facts.kind == "image":
            origin = case.expectation.origin
            return _fail(
                "no_video",
                "the file is a picture, not a video; only a shot with origin 'still' or 'title' "
                f"may use one, and this shot is {origin!r}",
            )
        if case.facts.audio is not None:
            return _fail("no_video", "the file holds sound and no picture")
        return _fail("no_video", "the file holds neither a picture nor a sound stream")

    @staticmethod
    def _no_frames(case: _Case) -> QcFinding | None:
        clip, duration = case.clip, case.duration_s
        if clip is None:
            return None
        problems = []
        if clip.frames is None:
            problems.append("no frame count")
        elif clip.frames == 0:
            problems.append("0 frames" + ("" if clip.frames_counted else " claimed by the header"))
        if duration is None:
            problems.append("no duration")
        elif duration <= 0:
            problems.append(f"a duration of {_figure(duration)} s")
        if not problems:
            return None
        return _fail("no_frames", f"the clip cannot play: {'; '.join(problems)}")

    @staticmethod
    def _frames_off_plan(case: _Case) -> QcFinding | None:
        clip, planned = case.clip, case.expectation.planned_s
        # A footage shot plans a range of a longer source file, so the file's length says nothing.
        if clip is None or planned is None or case.expectation.origin == "footage":
            return None
        if clip.frames is None or clip.r_frame_rate is None:
            return None
        expected = planned * clip.r_frame_rate.value
        gap = round(abs(clip.frames - expected), 9)
        if gap <= FRAME_TOLERANCE:
            return None
        side = "more" if clip.frames > expected else "fewer"
        basis = "" if clip.frames_counted else " (the header's claim, packets were not counted)"
        return _fail(
            "frames_off_plan",
            f"{clip.frames} frames{basis} where {_figure(planned)} s at "
            f"{_figure(clip.r_frame_rate.value)} fps is {_figure(expected, 2)}: "
            f"{_figure(gap, 2)} {side}, over the {FRAME_TOLERANCE} allowed",
        )

    @staticmethod
    def _audio_missing(case: _Case) -> QcFinding | None:
        content = case.expectation.audio_content
        if content not in SOUND_EXPECTED or case.facts.audio is not None:
            return None
        return _fail(
            "audio_missing",
            f"the shot expects sound (audio_content {content!r}) but the file has no sound stream",
        )

    @staticmethod
    def _frame_rate_drift(case: _Case) -> QcFinding | None:
        clip = case.clip
        if clip is None or clip.r_frame_rate is None or clip.avg_frame_rate is None:
            return None
        nominal, average = clip.r_frame_rate, clip.avg_frame_rate
        # |average - nominal| / nominal in whole numbers, so equal rates differ by exactly 0.
        gap = abs(average.num * nominal.den - nominal.num * average.den)
        scale = nominal.num * average.den
        if gap * 1000 <= scale * DRIFT_LIMIT_PERMILLE:
            return None
        return _warn(
            "frame_rate_drift",
            f"the average rate is {_figure(average.value)} fps against a nominal "
            f"{_figure(nominal.value)} fps, {100 * gap / scale:.2f} percent apart: "
            "timestamps drifted, so the clip is not constant frame rate",
        )

    @staticmethod
    def _frame_rate_not_timeline(case: _Case) -> QcFinding | None:
        clip, fps = case.clip, case.expectation.fps
        if clip is None or clip.r_frame_rate is None or fps is None:
            return None
        rate = clip.r_frame_rate.value
        if round(abs(rate - fps), 9) <= TIMELINE_FPS_TOLERANCE:
            return None
        return _warn(
            "frame_rate_not_timeline",
            f"the clip runs at {_figure(rate)} fps and the timeline at {_figure(fps)} fps; "
            "the conform has to retime it",
        )

    @staticmethod
    def _size_nonstandard(case: _Case) -> QcFinding | None:
        shown = None if case.picture is None else case.picture.display_size
        # A clip that already has the project's own size needs no scaling, whatever the size is.
        if shown is None or shown in STANDARD_SIZES or shown == case.expectation.size:
            return None
        return _warn(
            "size_nonstandard",
            f"{shown[0]}x{shown[1]} is not a common size, so the conform will scale it",
        )

    @staticmethod
    def _size_odd(case: _Case) -> QcFinding | None:
        picture = case.picture
        if picture is None or picture.width is None or picture.height is None:
            return None
        sides = [
            name
            for name, length in (("width", picture.width), ("height", picture.height))
            if length % 2
        ]
        if not sides:
            return None
        return _warn(
            "size_odd",
            f"{picture.width}x{picture.height} has an odd {and_list(sides)}, "
            "and 4:2:0 chroma needs even sizes",
        )

    @staticmethod
    def _aspect_differs(case: _Case) -> QcFinding | None:
        picture, wanted = case.picture, case.expectation.size
        if picture is None or wanted is None:
            return None
        size, shape = picture.display_size, picture.display_aspect
        if size is None or shape is None:
            return None
        wide, high = shape
        # |wide/high - wanted_w/wanted_h| relative to the wanted aspect, in whole numbers.
        gap = abs(wide * wanted[1] - wanted[0] * high)
        scale = wanted[0] * high
        if gap * 100 <= scale * ASPECT_LIMIT_PERCENT:
            return None
        return _warn(
            "aspect_differs",
            f"the picture is {size[0]}x{size[1]} ({_figure(wide / high)}:1) and the project "
            f"{wanted[0]}x{wanted[1]} ({_figure(wanted[0] / wanted[1])}:1), "
            f"{100 * gap / scale:.1f} percent apart, so the conform has to crop or letterbox it",
        )

    @staticmethod
    def _colour_untagged(case: _Case) -> QcFinding | None:
        clip = case.clip
        if clip is None:
            return None
        tags = (
            ("primaries", clip.colour_primaries),
            ("transfer", clip.colour_transfer),
            ("matrix", clip.colour_space),
        )
        missing = [name for name, value in tags if value is None]
        if not missing:
            return None
        return _warn(
            "colour_untagged",
            f"the stream does not tag its colour {and_list(missing)}, so Resolve has to guess "
            "the colour space; H.264 AI outputs carry no tags",
        )

    @staticmethod
    def _colour_hdr(case: _Case) -> QcFinding | None:
        clip = case.clip
        if clip is None:
            return None
        if clip.colour_transfer not in HDR_TRANSFERS and clip.colour_primaries != HDR_PRIMARIES:
            return None
        return _warn(
            "colour_hdr",
            f"the stream is tagged HDR (transfer {quoted(clip.colour_transfer)}, primaries "
            f"{quoted(clip.colour_primaries)}); on an SDR timeline it looks flat until mapped",
        )

    @staticmethod
    def _aac_audio(case: _Case) -> QcFinding | None:
        if case.sound is None or case.sound.codec != "aac":
            return None
        return _warn(
            "aac_audio",
            "the sound is AAC, which Resolve on Linux Studio imports as silence; dvr-prepare "
            f"converts it to PCM (ledger entry {AAC_LEDGER_ID})",
        )

    @staticmethod
    def _audio_rate(case: _Case) -> QcFinding | None:
        sound, wanted = case.sound, case.expectation.audio_rate
        if sound is None or sound.sample_rate is None or wanted is None:
            return None
        if sound.sample_rate == wanted:
            return None
        return _warn(
            "audio_rate",
            f"the sound runs at {sound.sample_rate} Hz and the project at {wanted} Hz; "
            "dvr-prepare resamples it",
        )

    @staticmethod
    def _audio_length(case: _Case) -> QcFinding | None:
        sound, picture_s = case.sound, case.duration_s
        if sound is None or sound.duration_s is None or picture_s is None:
            return None
        gap = round(sound.duration_s - picture_s, 9)
        if abs(gap) <= AUDIO_LENGTH_LIMIT_S:
            return None
        return _warn(
            "audio_length",
            f"the sound is {_figure(sound.duration_s)} s long and the picture "
            f"{_figure(picture_s)} s, {gap:+.3f} s apart, over the {AUDIO_LENGTH_LIMIT_S} s limit",
        )

    @staticmethod
    def _held_picture(case: _Case) -> QcFinding | None:
        clip = case.clip
        if case.expectation.origin != "footage" or clip is None:
            return None
        if clip.frames == 1:
            what = "the clip holds a single frame"
        elif clip.longest_hold_s is not None and clip.longest_hold_s >= HELD_LIMIT_S:
            what = f"the picture stops for {_figure(clip.longest_hold_s, 2)} s"
        else:
            return None
        return _warn(
            "hold_not_shot",
            f"{what}, so a footage shot that plays it holds one picture "
            "and is no shot there; plan a generated shot for that time instead (a shot with fills, "
            "or falkit plan fill): a hold, a slow-down or a push-in is not a fill",
        )

    @staticmethod
    def _interlaced(case: _Case) -> QcFinding | None:
        clip = case.clip
        if clip is None or clip.field_order not in INTERLACED_ORDERS:
            return None
        return _warn(
            "interlaced",
            f"the picture is interlaced (field order {quoted(clip.field_order)}); "
            "it needs deinterlacing",
        )

    @staticmethod
    def _rotated(case: _Case) -> QcFinding | None:
        picture = case.picture
        if picture is None or picture.rotation == 0 or picture.display_size is None:
            return None
        stored = f"{picture.width}x{picture.height}"
        shown = f"{picture.display_size[0]}x{picture.display_size[1]}"
        return _warn(
            "rotated",
            f"the picture is flagged to show {picture.rotation} degrees clockwise "
            f"({stored} stored, {shown} shown)",
        )

    @staticmethod
    def _non_square_pixels(case: _Case) -> QcFinding | None:
        shape = None if case.picture is None else case.picture.sample_aspect_ratio
        if shape is None or shape == SQUARE_PIXELS:
            return None
        return _warn(
            "non_square_pixels",
            f"the pixels are not square (sample aspect ratio {shape.num}:{shape.den}), "
            "so the picture shows wider or narrower than it is stored",
        )

    @staticmethod
    def _frame_count_claim(case: _Case) -> QcFinding | None:
        clip = case.clip
        if clip is None or not clip.frames_counted or clip.frames_claimed is None:
            return None
        if clip.frames_claimed == clip.frames:
            return None
        return _warn(
            "frame_count_claim",
            f"the header claims {clip.frames_claimed} frames but {clip.frames} were counted; "
            "a cut-off or damaged file does this",
        )

    @staticmethod
    def _several_video_streams(case: _Case) -> QcFinding | None:
        if case.picture is None or case.facts.video_streams <= 1:
            return None
        return _warn(
            "several_video_streams",
            f"the file has {case.facts.video_streams} video streams and only the first was probed",
        )
