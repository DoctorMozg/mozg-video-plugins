"""What a render of a timeline has to come out as: the timeline's facts, the room its master takes
and the check of the file Resolve wrote."""

from __future__ import annotations

import logging
import math
import re
import time
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from types import MappingProxyType

from dvrkit.deliver import MediaFacts
from dvrkit.master_facts import MasterSpec, fact_problems
from dvrkit.probe_rules import QcFinding
from dvrkit.report import clipped, joined_or_none
from dvrkit.sizes import GIB, MIB
from dvrkit.stamps import COMPACT_FORMAT
from dvrkit.timecode import exact_rate as timecode_rate
from dvrkit.timecode import to_frames, whole_rate
from dvrkit.validate import is_number, require_positive, require_text, require_whole

LOG = logging.getLogger(__name__)

FALLBACK_SLUG = "timeline"
# The longest name renders.NAME_PATTERN takes; that module does not export the number.
MAX_NAME_LENGTH = 100
# Far above any real timeline, and low enough that no sum below can overflow a float.
MAX_SIDE = 65_536
MAX_FRAMES = 10**9
MAX_FRAME_RATE = 1000.0

SOUND_RATE = 48000
SOUND_CHANNELS = 2
SOUND_BYTES_PER_SECOND = SOUND_RATE * SOUND_CHANNELS * 3
# The only measured master: 26 s of 1080x1920 at 30 fps was 709 MB (install measurement of
# 2026-10-18), read as decimal megabytes. Every estimate is scaled from it.
MEASURED_BYTES = 709_000_000
MEASURED_SECONDS = 26
MEASURED_PIXELS = 1080 * 1920
MEASURED_FPS = 30
VIDEO_BYTES_PER_PIXEL_FRAME = Fraction(
    MEASURED_BYTES - MEASURED_SECONDS * SOUND_BYTES_PER_SECOND,
    MEASURED_SECONDS * MEASURED_FPS * MEASURED_PIXELS,
)
# ProRes frames grow with the picture, so a busier shot or another size can run past the scaling.
MARGIN_PERCENT = 25
BASIS = (
    f"scaled from one measurement, {MEASURED_SECONDS} s of 1080x1920 at {MEASURED_FPS} fps "
    f"= {MEASURED_BYTES // 10**6} MB, plus {MARGIN_PERCENT} percent"
)
# A name or path in a message is cut here; report.quoted cuts at 60 and hides folders.
SHOWN_LIMIT = 120
# The output colour space of the reel's master, the first whose tags were measured.
MEASURED_OUTPUT_SPACE = "Rec.709 Gamma 2.2"
SCENE_OUTPUT_SPACE = "Rec.709 (Scene)"
# Matrix, transfer and primaries ffprobe reads on a master: Gamma 2.2 from the reel (2026-10-18),
# Scene from one film master's report (read 2026-11-02), UNTESTED beyond that DaVinci YRGB project.
OUTPUT_SPACE_TAGS: Mapping[str, tuple[str, str, str]] = MappingProxyType(
    {
        MEASURED_OUTPUT_SPACE: ("bt709", "bt470m", "bt709"),
        SCENE_OUTPUT_SPACE: ("bt709", "bt709", "bt709"),
    }
)

# ffprobe prints the container length with six decimals, so a gap this small is its rounding.
DURATION_NOISE_S = 1e-6
COLOUR_CODE = "master_colour"
FALLBACK_CODE = "master_fact"
# deliver_parse.parse_probe ends its message for a file without sound in exactly this.
NO_SOUND_ENDING = " has no audio stream"
# The start of every line master_facts.fact_problems writes, and the code that line gets.
_FACT_CODES = (
    ("picture is", "master_size"),
    ("frame rate is", "master_rate"),
    ("length is", "master_length"),
    ("video is", "master_video"),
    ("colour tags are", COLOUR_CODE),
    ("sound is", "master_sound"),
    ("sound length is", "master_sound_length"),
)

_OUTSIDE_NAME = re.compile(r"[^A-Za-z0-9_-]+")
# A frame count or a timecode on each side of one hyphen; the timecode is parsed later.
RANGE_PATTERN = re.compile(
    r"([0-9]+|[0-9]{2}:[0-9]{2}:[0-9]{2}:[0-9]{2})-([0-9]+|[0-9]{2}:[0-9]{2}:[0-9]{2}:[0-9]{2})"
)


def slugify(text: str) -> str:
    """Letters and digits of the text in ASCII, accents folded away, any other run as one `_`."""
    if not isinstance(text, str):
        raise ValueError(f"text to slug must be a string, got {text!r}")
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return _OUTSIDE_NAME.sub("_", folded).strip("_-")


def default_name(timeline: str, now: float, suffix: str = "") -> str:
    """`<timeline-slug>_<YYYYmmdd-HHMMSS>[_<suffix>]` in local time, short enough to render."""
    if not is_number(now):
        raise ValueError(f"the time of the name must be a finite number of seconds, got {now!r}")
    try:
        stamp = time.strftime(COMPACT_FORMAT, time.localtime(now))
    except (OverflowError, OSError, ValueError) as error:
        raise ValueError(f"cannot date a name with {now!r} seconds: {error}") from error
    tail = f"_{suffix}" if suffix else ""
    room = MAX_NAME_LENGTH - len(stamp) - len(tail) - 1
    slug = slugify(timeline)[:room].strip("_-") or FALLBACK_SLUG
    return f"{slug}_{stamp}{tail}"


def _require_rate(rate: object, name: str) -> float:
    checked = require_positive(rate, name)
    if checked > MAX_FRAME_RATE:
        raise ValueError(f"{name} must be at most {MAX_FRAME_RATE:g}, got {rate!r}")
    return checked


def _require_up_to(value: object, name: str, most: int, least: int = 0) -> int:
    checked = require_whole(value, name, least=least)
    if checked > most:
        raise ValueError(f"{name} must be at most {most}, got {value!r}")
    return checked


def exact_rate(rate: float) -> Fraction:
    """The frame rate as a fraction, within the rates a render can have."""
    return timecode_rate(_require_rate(rate, "the frame rate"))


def shown(text: object, limit: int = SHOWN_LIMIT) -> str:
    """A name or path from Resolve or the disk as one quoted, cut line of a message."""
    return clipped(repr(str(text)), limit)


def describe_size(count: int) -> str:
    """A byte count in the unit that reads best: MiB below a GiB, GiB from there."""
    require_whole(count, "a size in bytes")
    return f"{count / GIB:.2f} GiB" if count >= GIB else f"{count / MIB:.1f} MiB"


@dataclass(frozen=True)
class FrameRange:
    """Frames of a timeline counted from its first one: `first` is rendered, `end` is not."""

    first: int
    end: int

    def __post_init__(self) -> None:
        first = require_whole(self.first, "the first frame of the range", least=0)
        end = require_whole(self.end, "the end frame of the range", least=0)
        if end <= first:
            raise ValueError(f"the range must end after it starts, got {first} to {end}")

    @property
    def frames(self) -> int:
        return self.end - self.first

    @property
    def label(self) -> str:
        """The range as a file name part."""
        return f"r{self.first}-{self.end}"


def parse_range(text: str, timeline: TimelineFacts) -> FrameRange:
    """`IN-OUT` as frames from the timeline start, or as the timecodes Resolve shows; OUT is the
    first frame left out, so 00:00:10:00-00:00:12:00 is two seconds."""
    found = RANGE_PATTERN.fullmatch(text) if isinstance(text, str) else None
    if found is None:
        raise ValueError(f"the range must look like 48-96 or 01:00:02:00-01:00:04:00, got {text!r}")
    rate = whole_rate(timeline.rate)

    def frame(part: str) -> int:
        if ":" not in part:
            return int(part)
        return to_frames(part, rate) - timeline.start_frame

    first, end = (frame(part) for part in found.groups())
    if first < 0:
        raise ValueError(f"the range starts before the timeline does, got {text!r}")
    if end > timeline.frames:
        raise ValueError(
            f"the range ends at frame {end}, past the {timeline.frames} frames of the timeline"
        )
    return FrameRange(first, end)


@dataclass(frozen=True)
class TimelineFacts:
    """What a render of a timeline depends on, read once; `output_space` is "" when not stated."""

    name: str
    width: int
    height: int
    rate: float
    frames: int
    video_items: int
    output_space: str = ""
    # The absolute number of the first frame (86400 at 01:00:00:00 and 24 fps); 0 when not read.
    start_frame: int = 0

    def __post_init__(self) -> None:
        require_text(self.name, "the timeline name")
        _require_up_to(self.width, "the timeline width", MAX_SIDE, least=1)
        _require_up_to(self.height, "the timeline height", MAX_SIDE, least=1)
        object.__setattr__(self, "rate", _require_rate(self.rate, "the timeline frame rate"))
        frames = _require_up_to(self.frames, "the timeline length in frames", MAX_FRAMES)
        items = require_whole(self.video_items, "the number of video clips")
        if items and not frames:
            raise ValueError(f"a timeline with {items} video clip(s) cannot be 0 frames long")
        if not isinstance(self.output_space, str):
            raise ValueError(f"the output colour space must be a string, got {self.output_space!r}")
        require_whole(self.start_frame, "the timeline start frame")

    @property
    def exact_rate(self) -> Fraction:
        return exact_rate(self.rate)

    @property
    def seconds(self) -> Fraction:
        return Fraction(self.frames) / self.exact_rate

    @property
    def colour_judged(self) -> bool:
        """Only an output space with measured tags gives tags that a master can be held to."""
        return self.output_space in OUTPUT_SPACE_TAGS

    def within(self, window: FrameRange) -> TimelineFacts:
        """The facts of a render of the window alone: what a master of it must come out as."""
        return replace(self, frames=window.frames)

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "frame_rate": self.rate,
            "frames": self.frames,
            "seconds": round(float(self.seconds), 6),
            "video_items": self.video_items,
            "output_space": self.output_space,
        }


@dataclass(frozen=True)
class SizeEstimate:
    """The bytes a master is expected to take; `total_bytes` includes the margin."""

    video_bytes: int
    sound_bytes: int
    total_bytes: int

    def as_dict(self) -> dict[str, object]:
        return {
            "video_bytes": self.video_bytes,
            "sound_bytes": self.sound_bytes,
            "margin_percent": MARGIN_PERCENT,
            "total_bytes": self.total_bytes,
            "basis": BASIS,
        }


def _require_timeline(timeline: object) -> TimelineFacts:
    if not isinstance(timeline, TimelineFacts):
        raise ValueError(f"the timeline facts must be TimelineFacts, got {timeline!r}")
    return timeline


def estimate_size(timeline: TimelineFacts) -> SizeEstimate:
    """The picture scales with pixels and frames, the sound with the seconds."""
    facts = _require_timeline(timeline)
    pixels = facts.width * facts.height
    video = math.ceil(facts.frames * pixels * VIDEO_BYTES_PER_PIXEL_FRAME)
    sound = math.ceil(facts.seconds * SOUND_BYTES_PER_SECOND)
    total = math.ceil(Fraction((video + sound) * (100 + MARGIN_PERCENT), 100))
    return SizeEstimate(video, sound, total)


def expected_sound_samples(timeline: TimelineFacts) -> Fraction:
    """The timeline's length in samples; a frame at 29.97 fps is not a whole number of them."""
    return _require_timeline(timeline).seconds * SOUND_RATE


def master_spec(timeline: TimelineFacts, probed_samples: int | None = None) -> MasterSpec:
    """The facts a master of this timeline must have; the codec and tags are MasterSpec's own."""
    facts = _require_timeline(timeline)
    if facts.frames < 1:
        raise ValueError(f"timeline {facts.name!r} has no frames, so no master can match it")
    exact = expected_sound_samples(facts)
    samples = round(exact)
    # Resolve's rounding of a half-sample frame has not been measured, so either neighbour passes.
    neighbours = (math.floor(exact), math.ceil(exact))
    if probed_samples is not None and probed_samples in neighbours:
        samples = probed_samples
    spec = MasterSpec(
        width=facts.width,
        height=facts.height,
        fps=float(facts.exact_rate),
        frames=facts.frames,
        sample_rate=SOUND_RATE,
        channels=SOUND_CHANNELS,
        audio_samples=samples,
    )
    tags = OUTPUT_SPACE_TAGS.get(facts.output_space)
    # An output space without measured tags keeps MasterSpec's, which check_master then ignores.
    if tags is None:
        return spec
    matrix, transfer, primaries = tags
    return replace(spec, colour_matrix=matrix, colour_transfer=transfer, colour_primaries=primaries)


def fact_finding(problem: str) -> QcFinding:
    """A line of fact_problems as a failure; an unknown kind of line keeps a general code."""
    for start, code in _FACT_CODES:
        if problem.startswith(start):
            return QcFinding("fail", code, problem)
    return QcFinding("fail", FALLBACK_CODE, problem)


def probe_finding(error: Exception) -> QcFinding:
    """Why ffprobe gave nothing to judge; a file without sound is named, the rest is as said."""
    text = str(error)
    code = "master_no_sound" if text.endswith(NO_SOUND_ENDING) else "master_unreadable"
    return QcFinding("fail", code, f"the master could not be read: {text}")


def _duration_findings(timeline: TimelineFacts, facts: MediaFacts) -> list[QcFinding]:
    frame_s = float(1 / timeline.exact_rate)
    wanted = float(timeline.seconds)
    # Written as a match, not as a mismatch, so that a NaN length counts as a failure.
    if abs(facts.duration - wanted) <= frame_s + DURATION_NOISE_S:
        return []
    return [
        QcFinding(
            "fail",
            "master_duration",
            f"the file lasts {facts.duration:.3f} s, the timeline {wanted:.3f} s: "
            f"more than one frame ({frame_s * 1000:.1f} ms) apart",
        )
    ]


def check_master(timeline: TimelineFacts, facts: MediaFacts) -> list[QcFinding]:
    """The failures of a rendered file: its facts against the timeline's, and its length."""
    wanted = _require_timeline(timeline)
    if not isinstance(facts, MediaFacts):
        raise ValueError(f"the file facts must be the MediaFacts of a file, got {facts!r}")
    problems = fact_problems(facts, master_spec(wanted, facts.audio_samples))
    findings = [fact_finding(problem) for problem in problems]
    if not wanted.colour_judged:
        # The tags of an unmeasured output space are shown in the report, not held to a spec.
        findings = [finding for finding in findings if finding.code != COLOUR_CODE]
    findings += _duration_findings(wanted, facts)
    LOG.info("checked the master against %r: %d failure(s)", wanted.name, len(findings))
    return findings


def facts_as_dict(facts: MediaFacts) -> dict[str, object]:
    """What ffprobe read, under the names the report uses."""
    if not isinstance(facts, MediaFacts):
        raise ValueError(f"the file facts must be the MediaFacts of a file, got {facts!r}")
    return {
        "width": facts.width,
        "height": facts.height,
        "frame_rate": facts.fps,
        "frames": facts.frames,
        "duration_seconds": facts.duration,
        "video_codec": facts.video_codec,
        "video_profile": facts.video_profile,
        "pix_fmt": facts.pix_fmt,
        "colour": dict(facts.colour._asdict()),
        "audio_codec": facts.audio_codec,
        "sample_rate": facts.sample_rate,
        "channels": facts.channels,
        "audio_samples": facts.audio_samples,
    }


def describe_facts(facts: MediaFacts) -> str:
    """One line for a person; the words come from a file, so they are folded and cut."""
    if not isinstance(facts, MediaFacts):
        raise ValueError(f"the file facts must be the MediaFacts of a file, got {facts!r}")
    picture = joined_or_none((facts.video_codec, facts.video_profile, facts.pix_fmt), " ")
    colour = joined_or_none(
        (facts.colour.matrix, facts.colour.transfer, facts.colour.primaries), "/"
    )
    return clipped(
        f"{picture} {facts.width}x{facts.height} at {facts.fps:g} fps, "
        f"{facts.frames} frames, {facts.duration:.3f} s, colour {colour}; "
        f"sound {facts.audio_codec} {facts.sample_rate} Hz {facts.channels} ch, "
        f"{facts.audio_samples} samples"
    )
