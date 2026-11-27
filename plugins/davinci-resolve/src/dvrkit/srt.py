"""SRT text from cues given as frames of a timeline at a whole frame rate, never as seconds:
Resolve imports an SRT onto timeline frames, so the caller rounds to a frame once, up front."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

from dvrkit.timecode import MAX_HOURS
from dvrkit.validate import require_whole

LOG = logging.getLogger(__name__)

_ARROW = "-->"
_MS_PER_SECOND = 1_000
_MS_PER_MINUTE = 60 * _MS_PER_SECOND
_MS_PER_HOUR = 60 * _MS_PER_MINUTE


@dataclass(frozen=True)
class SrtCue:
    """One caption, shown from `start_frame` up to but not including `end_frame`."""

    start_frame: int
    end_frame: int
    text: str


def _timestamp(frame: int, fps: int) -> str:
    # floor(frame * 1000 / fps + 1/2) in integers: exact, and rounding the whole count of
    # milliseconds at once lets a .5 carry run on into seconds, minutes and hours.
    total = (2 * _MS_PER_SECOND * frame + fps) // (2 * fps)
    hours, rest = divmod(total, _MS_PER_HOUR)
    if hours > MAX_HOURS:
        raise ValueError(f"frame {frame} at {fps} fps does not fit a two-digit hour")
    minutes, rest = divmod(rest, _MS_PER_MINUTE)
    seconds, millis = divmod(rest, _MS_PER_SECOND)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_timestamp(frame: int, fps: int) -> str:
    """`HH:MM:SS,mmm` of the moment a frame starts, the millisecond rounded half up."""
    return _timestamp(require_whole(frame, "frame"), require_whole(fps, "fps", least=1))


def _require_cues(cues: object) -> list[SrtCue]:
    if not isinstance(cues, Sequence) or isinstance(cues, str | bytes | bytearray):
        raise ValueError(f"cues must be a list or tuple of SrtCue, got {type(cues).__name__}")
    # A copy, so a sequence that reads out differently on a second walk cannot slip past the checks.
    listed = list(cues)
    if not listed:
        raise ValueError("there are no cues to write")
    for number, cue in enumerate(listed, start=1):
        if not isinstance(cue, SrtCue):
            raise ValueError(f"cue {number} must be an SrtCue, got {type(cue).__name__}")
    return listed


def _frames_of(number: int, cue: SrtCue) -> tuple[int, int]:
    start = require_whole(cue.start_frame, f"cue {number} start_frame")
    end = require_whole(cue.end_frame, f"cue {number} end_frame")
    if end <= start:
        raise ValueError(f"cue {number} ends at frame {end}, not after its start at frame {start}")
    return start, end


def _clean_text(number: int, text: object) -> str:
    if not isinstance(text, str):
        raise ValueError(f"cue {number} text must be a text, got {type(text).__name__}")
    if _ARROW in text:
        raise ValueError(f"cue {number} text holds {_ARROW!r}, which a player reads as a time line")
    # A blank line ends a cue in SRT and one at an edge only adds air, so all are dropped; that
    # also removes the empty piece a CR LF pair leaves between its two breaks.
    lines = re.split(r"[\r\n]", text)
    cleaned = "\n".join(line for line in lines if line.strip())
    if not cleaned:
        raise ValueError(f"cue {number} has no text to show")
    try:
        cleaned.encode("utf-8")
    except UnicodeEncodeError as error:
        # The caller writes UTF-8; failing here leaves no half-written file behind.
        raise ValueError(f"cue {number} text cannot be written as UTF-8: {error.reason}") from error
    return cleaned


def cues_to_srt(cues: Sequence[SrtCue], fps: int) -> str:
    """The SRT file text of cues in the order given, numbered from 1; they are never sorted."""
    rate = require_whole(fps, "fps", least=1)
    listed = _require_cues(cues)
    blocks: list[str] = []
    # Frame 0 is no later than any start, so the first cue passes both comparisons below.
    previous_start = previous_end = 0
    overlaps = rewritten = 0
    for number, cue in enumerate(listed, start=1):
        start, end = _frames_of(number, cue)
        text = _clean_text(number, cue.text)
        if start < previous_start:
            raise ValueError(
                f"cue {number} starts at frame {start}, before cue {number - 1} at frame "
                f"{previous_start}; the cues must come in the order of their start"
            )
        if start < previous_end:
            # Legal in SRT, so the overlap is written as given and only counted.
            overlaps += 1
        if text != cue.text:
            rewritten += 1
        blocks.append(f"{number}\n{_timestamp(start, rate)} --> {_timestamp(end, rate)}\n{text}\n")
        previous_start, previous_end = start, end
    LOG.info(
        "%d cue(s) written as SRT at %d fps: %d overlapping, %d with the text normalised",
        len(blocks),
        rate,
        overlaps,
        rewritten,
    )
    return "\n".join(blocks)
