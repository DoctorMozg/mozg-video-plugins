"""The ffmpeg command that makes one prepared file, its time limit and how its failure is told."""

from __future__ import annotations

import functools
import logging
import shlex
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dvrkit.commands import REASON_LINES, BytesRunner, CommandError, run_captured
from dvrkit.errors import ResolveError
from dvrkit.prepare_model import Duck, Made, Recipe, shown
from dvrkit.prepare_title import TITLE_CODEC, TITLE_PIX_FMT, title_filter, title_source
from dvrkit.report import clipped
from dvrkit.validate import require_non_negative

LOG = logging.getLogger(__name__)

FFMPEG = "ffmpeg"
# A start-up allowance plus time per media second. ProRes 422 of 4K took 17 CPU seconds per media
# second here on 2026-10-19, so 30 s per media second holds even on two cores.
TIMEOUT_BASE_S = 60.0
TIMEOUT_PER_MEDIA_S = 30.0
TIMEOUT_CAP_S = 4 * 3600.0
PRORES_PROFILE = "2"
PRORES_PIX_FMT = "yuv422p10le"
PCM_CODEC = "pcm_s24le"
# 4:2:2 and 4:2:0 pictures need even sides; one row or column at most is cut, nothing is scaled.
EVEN_CROP = "crop=trunc(iw/2)*2:trunc(ih/2)*2"
# A picture file is RGB; an untagged clip is read as Rec.709, so it is converted with that matrix.
STILL_MATRIX = "scale=out_color_matrix=bt709:out_range=tv"


class FfmpegError(ResolveError):
    """ffmpeg could not make a file; the message says how it ended."""


class FfmpegUnavailableError(FfmpegError):
    """ffmpeg itself could not be started, so no file can be made until it is installed."""


@dataclass(frozen=True)
class Conversion:
    """One file to make: its source, its `.part`, the recipe and the length of its media."""

    source: Path
    part: Path
    recipe: Recipe
    seconds: float | None = None

    def __post_init__(self) -> None:
        for name in ("source", "part"):
            path = getattr(self, name)
            if not isinstance(path, Path) or not path.is_absolute():
                raise ValueError(f"{name} must be an absolute path, got {path!r}")
        if not isinstance(self.recipe, Recipe):
            raise ValueError(f"recipe must be a Recipe, got {type(self.recipe).__name__}")
        if self.seconds is not None:
            require_non_negative(self.seconds, "seconds")


class Converter(Protocol):
    def convert(self, conversion: Conversion) -> None: ...


def timeout_for(seconds: float | None) -> float:
    """The time one ffmpeg run may take; a media length that is not known gets the cap."""
    if seconds is None:
        return TIMEOUT_CAP_S
    wanted = TIMEOUT_BASE_S + TIMEOUT_PER_MEDIA_S * require_non_negative(seconds, "seconds")
    return min(wanted, TIMEOUT_CAP_S)


def _maps(recipe: Recipe) -> list[str]:
    if recipe.container == "wav":
        return ["-map", "0:a:0"]
    # V skips the cover art that an audio file carries as a picture stream.
    maps = ["-map", "0:V:0"]
    if recipe.audio in ("keep", "pcm"):
        maps += ["-map", "0:a:0"]
    elif recipe.audio == "silence":
        maps += ["-map", "1:a:0"]
    return maps


def _made_filter(recipe: Recipe, made: Made) -> str:
    if made.kind == "loop":
        return f"{EVEN_CROP},{STILL_MATRIX}"
    if made.kind == "freeze" and made.until_frame is not None:
        held = made.until_frame - 1
        fps = recipe.frame_rate
        # Measured on 2026-11-02: every frame of the clip equals frame `held` of the source.
        return (
            f"trim=start_frame={held}:end_frame={held + 1},setpts=PTS-STARTPTS,"
            f"tpad=stop_mode=clone:stop=-1,fps={fps.text},{EVEN_CROP}"
        )
    raise ValueError(f"a made {made.kind} has no filter here")


def _picture_options(recipe: Recipe) -> list[str]:
    if recipe.video == "copy":
        return ["-c:v", "copy", *(["-tag:v", "hvc1"] if recipe.hevc_tag else [])]
    if recipe.video == "prores":
        made = recipe.made
        picture = f"fps={recipe.frame_rate.text}" if made is None else _made_filter(recipe, made)
        frames = [] if made is None else ["-frames:v", str(made.frames)]
        return [
            "-vf",
            picture,
            *frames,
            "-c:v",
            "prores_ks",
            "-profile:v",
            PRORES_PROFILE,
            "-pix_fmt",
            PRORES_PIX_FMT,
        ]
    if recipe.video == "h264" and recipe.made is not None:
        count = str(recipe.made.frames)
        drawn = title_filter(recipe.made)
        return ["-vf", drawn, "-frames:v", count, "-c:v", TITLE_CODEC, "-pix_fmt", TITLE_PIX_FMT]
    return []


def _picture_input(conversion: Conversion) -> list[str]:
    recipe, made = conversion.recipe, conversion.recipe.made
    if made is not None and made.kind == "title":
        # A title card is drawn, so its source is the manifest and is not read here.
        return ["-f", "lavfi", "-i", title_source(made, recipe.frame_rate)]
    # A picture file is one frame; read again and again at the clip's rate it lasts as asked.
    looped = (
        ["-loop", "1", "-framerate", recipe.frame_rate.text]
        if made is not None and made.kind == "loop"
        else []
    )
    # A playlist in the source could name other files or addresses; only plain files open.
    return [*looped, "-protocol_whitelist", "file", "-i", str(conversion.source)]


def _inputs(conversion: Conversion) -> list[str]:
    recipe = conversion.recipe
    argv = _picture_input(conversion)
    if recipe.audio == "silence":
        argv += ["-f", "lavfi", "-i", f"anullsrc=r={recipe.audio_rate}:cl=stereo"]
    return argv


def _fit_filter(recipe: Recipe) -> str | None:
    """Pads or cuts the sound to a whole number of samples, which is what keeps A/V length equal."""
    samples = recipe.audio_samples
    if samples is None:
        return None
    if recipe.audio == "silence":
        return f"atrim=end_sample={samples}"
    resample = f"aresample={recipe.audio_rate}"
    return f"{resample},apad=whole_len={samples},atrim=end_sample={samples}"


def duck_filter(duck: Duck) -> str:
    """The recipe's window dip: half-cosine ramps, fully down when a window starts and rising
    when it ends; the gain is worked out every 256 samples, about 5 ms."""
    attack, release = duck.attack_s, duck.release_s
    dips = [
        f"clip(cos(PI*clip((t-{last:.6f})/{release},0,1))/2"
        f"-cos(PI*clip((t-{first - attack:.6f})/{attack},0,1))/2,0,1)"
        for first, last in duck.seconds()
    ]
    # Overlapping windows make one dip: the deepest of them counts at each moment.
    depth = functools.reduce(lambda done, dip: f"max({done},{dip})", dips)
    floor = 10 ** (-duck.depth_db / 20)
    return f"asetnsamples=n=256:p=0,volume=volume='1-{1 - floor:.6f}*{depth}':eval=frame"


def _sound_options(recipe: Recipe) -> list[str]:
    if recipe.audio == "keep":
        return ["-c:a", "copy"]
    if recipe.audio not in ("pcm", "silence"):
        return []
    chain = [_fit_filter(recipe), None if recipe.duck is None else duck_filter(recipe.duck)]
    filters = [each for each in chain if each is not None]
    options = ["-af", ",".join(filters)] if filters else []
    return [*options, "-c:a", PCM_CODEC, "-ar", str(recipe.audio_rate)]


def build_argv(conversion: Conversion, program: str = FFMPEG) -> list[str]:
    """The command that makes the `.part` file; streams are mapped by hand, never by default."""
    recipe = conversion.recipe
    # The `.part` was claimed by this run, so overwriting it is wanted; -n would prove nothing.
    argv = [program, "-nostdin", "-v", "error", "-y", *_inputs(conversion)]
    argv += _maps(recipe) + _picture_options(recipe) + _sound_options(recipe)
    argv += ["-map_metadata", "0"]
    if recipe.container == "mov":
        # Without it a MOV drops container tags such as the AIGC label of Kling.
        argv += ["-movflags", "+use_metadata_tags"]
    return [*argv, "-f", recipe.container, str(conversion.part)]


def _media_seconds(conversion: Conversion) -> float | None:
    """The media ffmpeg goes through: the source read, plus the clip made when it is made."""
    known = [s for s in (conversion.seconds, conversion.recipe.made_seconds) if s is not None]
    return sum(known) if known else None


def _reason(error: CommandError) -> str:
    """The last lines of stderr, or the exit code, as `run_captured` worded them."""
    text = str(error).removeprefix(f"{error.program} failed (")
    return text.removesuffix(")")


def _tail(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return " | ".join(lines[-REASON_LINES:])


class FfmpegConverter:
    """Runs ffmpeg once per file; `run` stands in for the real program in tests."""

    def __init__(
        self,
        run: BytesRunner = subprocess.run,
        program: str = FFMPEG,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._run = run
        self._program = program
        self._clock = clock

    def convert(self, conversion: Conversion) -> None:
        """Makes the `.part` file; a run that does not end well is an FfmpegError naming why."""
        if not isinstance(conversion, Conversion):
            raise ValueError(f"conversion must be a Conversion, got {type(conversion).__name__}")
        argv = build_argv(conversion, self._program)
        limit = timeout_for(_media_seconds(conversion))
        name = shown(conversion.source.name)
        LOG.info("ffmpeg starts on %s (time limit %g s)", name, limit)
        LOG.debug("running %s", shlex.join(argv))
        started = self._clock()
        try:
            done = run_captured(argv, limit, self._run)
        except CommandError as error:
            raise self._failure(error, name, limit) from error
        elapsed = self._clock() - started
        note = _tail(done.stderr)
        LOG.info("ffmpeg made %s in %.1f s", shown(conversion.part.name), elapsed)
        if note:
            LOG.warning("ffmpeg wrote to stderr on %s although it succeeded: %s", name, note)

    def _failure(self, error: CommandError, name: str, limit: float) -> FfmpegError:
        cause = error.__cause__
        if isinstance(cause, subprocess.TimeoutExpired):
            message = f"ffmpeg did not finish {name} within {limit:g} s"
            LOG.warning("%s", message)
            return FfmpegError(message)
        if not error.ran:
            message = f"ffmpeg could not be started for {name} ({cause}); install FFmpeg"
            LOG.error("%s", message)
            return FfmpegUnavailableError(clipped(message))
        # The file comes first, so that cutting a long cause never hides which file failed.
        message = clipped(f"ffmpeg failed on {name} ({_reason(error)})")
        LOG.warning("%s", message)
        return FfmpegError(message)
