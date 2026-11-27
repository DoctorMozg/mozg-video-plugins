"""What a rendered master must be as a file, read off the container before its sound or
picture is trusted."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from dvrkit.deliver import FPS_TOLERANCE, MediaFacts
from dvrkit.report import joined_or_none
from dvrkit.validate import require_positive, require_text, require_whole

logger = logging.getLogger(__name__)

_COUNTS = ("width", "height", "frames", "sample_rate", "channels", "audio_samples")
_WORDS = (
    "video_codec",
    "video_profile",
    "pix_fmt",
    "colour_matrix",
    "colour_transfer",
    "colour_primaries",
    "audio_codec",
)


@dataclass(frozen=True, kw_only=True)
class MasterSpec:
    """The container facts a master must have; the codec and tags default to the ProRes 422 HQ
    file with 24-bit PCM sound that `renders.prores_master` asks Resolve for."""

    width: int
    height: int
    fps: float
    frames: int
    sample_rate: int
    channels: int
    audio_samples: int
    video_codec: str = "prores"
    video_profile: str = "HQ"
    pix_fmt: str = "yuv422p10le"
    # Resolve tags a Rec.709 Gamma 2.2 output bt709/bt470m/bt709; other output colour spaces are
    # UNTESTED. A ProRes .mov cannot carry a range tag, so the range is not part of the spec.
    colour_matrix: str = "bt709"
    colour_transfer: str = "bt470m"
    colour_primaries: str = "bt709"
    audio_codec: str = "pcm_s24le"

    def __post_init__(self) -> None:
        for name in _COUNTS:
            object.__setattr__(self, name, require_whole(getattr(self, name), name, least=1))
        object.__setattr__(self, "fps", require_positive(self.fps, "fps"))
        for name in _WORDS:
            require_text(getattr(self, name), name)


def fact_problems(facts: MediaFacts, spec: MasterSpec) -> list[str]:
    """Everything the container says that is not what the master must say, one line for each
    group of facts, in a stable order; empty when the container is right."""
    if not isinstance(facts, MediaFacts):
        raise ValueError(f"facts must be the MediaFacts of a file, got {facts!r}")
    if not isinstance(spec, MasterSpec):
        raise ValueError(f"spec must be a MasterSpec, got {spec!r}")
    checks = (
        _size_problem,
        _rate_problem,
        _length_problem,
        _video_problem,
        _colour_problem,
        _sound_problem,
        _sound_length_problem,
    )
    problems = [line for check in checks if (line := check(facts, spec)) is not None]
    logger.info("master facts checked: %d problem(s)", len(problems))
    return problems


def _stated(count: int, unit: str) -> str:
    """A count the container does not state reads as 0, which no master can have."""
    return f"{count} {unit}" if count else "not stated"


def _same_rate(found: float, wanted: float) -> bool:
    # Written as a match, not as a mismatch, so that a NaN rate counts as a problem.
    return abs(found - wanted) <= FPS_TOLERANCE


def _size_problem(facts: MediaFacts, spec: MasterSpec) -> str | None:
    if (facts.width, facts.height) == (spec.width, spec.height):
        return None
    return f"picture is {facts.width}x{facts.height}, the master needs {spec.width}x{spec.height}"


def _rate_problem(facts: MediaFacts, spec: MasterSpec) -> str | None:
    # ffprobe prints 29.97 as 30000/1001, so a rate is matched loosely. A fractional master is
    # UNTESTED: its frame and sample counts are compared exactly against what the spec states.
    if _same_rate(facts.fps, spec.fps):
        return None
    return f"frame rate is {facts.fps:g}, the master needs {spec.fps:g}"


def _length_problem(facts: MediaFacts, spec: MasterSpec) -> str | None:
    if facts.frames == spec.frames:
        return None
    return f"length is {_stated(facts.frames, 'frames')}, the master needs {spec.frames} frames"


def _video_problem(facts: MediaFacts, spec: MasterSpec) -> str | None:
    found = (facts.video_codec, facts.video_profile, facts.pix_fmt)
    wanted = (spec.video_codec, spec.video_profile, spec.pix_fmt)
    if found == wanted:
        return None
    return f"video is {joined_or_none(found, ' ')}, the master needs {joined_or_none(wanted, ' ')}"


def _colour_problem(facts: MediaFacts, spec: MasterSpec) -> str | None:
    found = (facts.colour.matrix, facts.colour.transfer, facts.colour.primaries)
    wanted = (spec.colour_matrix, spec.colour_transfer, spec.colour_primaries)
    if found == wanted:
        return None
    return (
        f"colour tags are {joined_or_none(found, '/')}, "
        f"the master needs {joined_or_none(wanted, '/')}"
    )


def _sound_problem(facts: MediaFacts, spec: MasterSpec) -> str | None:
    found = (facts.audio_codec, facts.sample_rate, facts.channels)
    wanted = (spec.audio_codec, spec.sample_rate, spec.channels)
    if found == wanted:
        return None
    return (
        f"sound is {facts.audio_codec} at {facts.sample_rate} Hz with {facts.channels} "
        f"channel(s), the master needs {spec.audio_codec} at {spec.sample_rate} Hz "
        f"with {spec.channels}"
    )


def _sound_length_problem(facts: MediaFacts, spec: MasterSpec) -> str | None:
    if facts.audio_samples == spec.audio_samples:
        return None
    return (
        f"sound length is {_stated(facts.audio_samples, 'samples')}, "
        f"the master needs {spec.audio_samples} samples"
    )
