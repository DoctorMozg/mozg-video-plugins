"""A transcript read from SRT, WebVTT or the word-level JSON of `dvr-transcribe`, in one shape."""

from __future__ import annotations

import html
import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass

from dramakit.errors import DramaError
from dramakit.fields import Fields
from dramakit.footage_source import source_text
from dramakit.jsondata import describe
from dramakit.strict_json import loads_strict
from dramakit.text import MAX_MESSAGE, shown
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

FORMAT_SRT = "srt"
FORMAT_VTT = "vtt"
FORMAT_JSON = "json"

_VTT_HEADER = re.compile(r"WEBVTT(?:[ \t][^\r\n]*)?(?:\r\n|\r|\n|$)")
_SIDE_BLOCK = re.compile(r"(?:NOTE|STYLE|REGION)(?:[ \t].*)?")
# Hours are optional in WebVTT, and a decimal comma or point both occur in the wild.
_TIME = r"(?:(\d{1,3}):)?(\d{1,2}):(\d{2})[.,](\d{1,3})"
# What follows the end time is cue settings in WebVTT and screen coordinates in some SRT files.
_TIMING = re.compile(rf"\s*{_TIME}\s*-->\s*{_TIME}(?:\s.*)?")
# Markup in a cue: tags, WebVTT timestamp tags and the {\an8} overrides SRT files borrow from ASS.
# A tag opens with a letter, so a "3 < 5" in the speech is not taken for one.
_MARKUP = re.compile(r"</?[A-Za-z][^<>]*>|<\d[\d:.,]*>|\{\\[^{}]*\}")
_TIMING_EXAMPLE = "00:00:01,000 --> 00:00:02,500"

_Block = list[tuple[int, str]]


@dataclass(frozen=True)
class Word:
    """One spoken word with its times in seconds; the probability is None when none was given."""

    text: str
    start: float
    end: float
    probability: float | None


@dataclass(frozen=True)
class Segment:
    """A stretch of speech with its times in seconds; a subtitle file gives no words."""

    start: float
    end: float
    text: str
    words: tuple[Word, ...]


@dataclass(frozen=True)
class Transcript:
    format: str
    segments: tuple[Segment, ...]

    @property
    def word_count(self) -> int:
        return sum(len(segment.words) for segment in self.segments)

    @property
    def end_s(self) -> float:
        return max((segment.end for segment in self.segments), default=0.0)


def read_transcript(text: str) -> Transcript:
    """The transcript in `text`: JSON when it opens a list or an object, WebVTT when it opens with
    the WEBVTT header, SRT otherwise.
    """
    body = source_text(text)
    head = body.lstrip()
    if not head:
        raise DramaError("the transcript is empty")
    if head.startswith(("[", "{")):
        transcript = _from_json(body)
    elif _VTT_HEADER.match(head):
        transcript = _from_subtitles(body, FORMAT_VTT)
    else:
        transcript = _from_subtitles(body, FORMAT_SRT)
    LOG.info(
        "read a transcript (%s): %d segments, %d words",
        transcript.format,
        len(transcript.segments),
        transcript.word_count,
    )
    return transcript


def transcript_dict(transcript: Transcript, source: str) -> dict[str, object]:
    require_text(source, "source")
    return {
        "source": source,
        "format": transcript.format,
        "segments": [
            _segment_dict(index, segment)
            for index, segment in enumerate(transcript.segments, start=1)
        ],
        "summary": {
            "segments": len(transcript.segments),
            "words": transcript.word_count,
            "end_s": transcript.end_s,
        },
    }


def _segment_dict(index: int, segment: Segment) -> dict[str, object]:
    return {
        "index": index,
        "start": segment.start,
        "end": segment.end,
        "text": segment.text,
        "words": [asdict(word) for word in segment.words],
    }


def _from_json(text: str) -> Transcript:
    try:
        document = loads_strict(text)
        if not isinstance(document, list):
            raise DramaError(f"it must be a list of segments, got {describe(document)}")
        segments = Fields({"segments": document}, "").items("segments", _read_segment)
    except (ValueError, DramaError) as error:
        raise DramaError(
            f"the JSON transcript is not what `dvr-transcribe` writes: {error}"
        ) from error
    return Transcript(FORMAT_JSON, segments)


def _read_segment(segment: Fields) -> Segment:
    start, end = segment.number("start"), segment.number("end")
    _require_span(start, end, "the segment")
    return Segment(start, end, segment.text("text").strip(), segment.items("words", _read_word))


def _read_word(word: Fields) -> Word:
    start, end = word.number("start"), word.number("end")
    _require_span(start, end, "the word")
    probability = word.maybe_number("probability")
    if probability is not None and not 0 <= probability <= 1:
        raise ValueError(f"the probability must be from 0 to 1, got {probability:g}")
    return Word(word.text("text"), start, end, probability)


def _require_span(start: float, end: float, what: str) -> None:
    if start < 0:
        raise ValueError(f"{what} starts at {start:g} s, before the start of the media")
    if end < start:
        raise ValueError(f"{what} ends at {end:g} s, before it starts at {start:g} s")


def _from_subtitles(text: str, fmt: str) -> Transcript:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks = _blocks(lines)
    if fmt == FORMAT_VTT:
        blocks = _cue_blocks(blocks)
    return Transcript(fmt, tuple(_segment_of(block) for block in blocks))


def _blocks(lines: Sequence[str]) -> list[_Block]:
    """The runs of lines between blank lines, each line with its number in the file."""
    blocks: list[_Block] = []
    current: _Block = []
    for number, line in enumerate(lines, start=1):
        if line.strip():
            current.append((number, line))
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return blocks


def _cue_blocks(blocks: list[_Block]) -> list[_Block]:
    """The blocks of a WebVTT file that can be cues: no header, no NOTE, STYLE or REGION."""
    # The header may be followed by metadata lines, or even by the first cue with no blank line.
    first = blocks[0][1:]
    kept = [first] if any("-->" in line for _, line in first) else []
    return kept + [block for block in blocks[1:] if not _SIDE_BLOCK.fullmatch(block[0][1].strip())]


def _segment_of(block: _Block) -> Segment:
    # The line before the timing is the number of an SRT cue or the identifier of a WebVTT one.
    for position, (number, line) in enumerate(block[:2]):
        if "-->" in line:
            start, end = _timing(line, number)
            return Segment(start, end, _plain(text for _, text in block[position + 1 :]), ())
    number, line = block[0]
    raise DramaError(
        f"line {number}: expected a timing line such as {_TIMING_EXAMPLE}, "
        f"got {shown(line, MAX_MESSAGE)}"
    )


def _timing(line: str, number: int) -> tuple[float, float]:
    found = _TIMING.fullmatch(line)
    if found is None:
        raise DramaError(
            f"line {number}: cannot read the timing {shown(line, MAX_MESSAGE)}; "
            f"expected a line such as {_TIMING_EXAMPLE}"
        )
    start = _seconds(found.group(1, 2, 3, 4), number)
    end = _seconds(found.group(5, 6, 7, 8), number)
    if end < start:
        raise DramaError(
            f"line {number}: the cue ends at {end:g} s, before it starts at {start:g} s"
        )
    return start, end


def _seconds(parts: Sequence[str | None], number: int) -> float:
    hours, minutes, seconds, fraction = (part or "0" for part in parts)
    if int(minutes) >= 60 or int(seconds) >= 60:
        raise DramaError(f"line {number}: minutes and seconds of a time stay below 60")
    milliseconds = int(fraction.ljust(3, "0"))
    return (((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + milliseconds) / 1000


def _plain(lines: Iterable[str]) -> str:
    """The text of a cue as one line, with the markup taken out and the entities read."""
    return " ".join(html.unescape(_MARKUP.sub("", " ".join(lines))).split())
