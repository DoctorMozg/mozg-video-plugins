# From speech to an SRT, outside Resolve

<!-- toc:start -->

## Contents

- When this route is the one
- The transcript
- What the model gets wrong
- The scripts
- What it does, in order
- Running it
- Not covered

<!-- toc:end -->

Provenance: the scripts never contact Resolve and ran for real on 2026-10-21, on a `dvr-transcribe` transcript of the audio of the 60 s short film (a real build of the author, cited as such; faster-whisper large-v3-turbo on CPU with int8: 6 segments, 34 words, English) and on hand-made transcripts. The exit statuses and the cue table below are observed. The film's own utterance times (read off spectrograms) are the reference for what the model got wrong.

## When this route is the one

The speech is not known as text, or the text is known only as what was said. The words and their times come from a local speech model; the script groups them into cues. When the text is known in advance (a script, a manifest), `align-known-text.md` is better: it keeps the written text and borrows only the times. Resolve's own AI captions are the third way (`resolve-own-captions.md`).

## The transcript

`dvr-transcribe` writes a word-level transcript as JSON with a faster-whisper model. Nothing is overwritten.

```bash
dvr-transcribe --language en --out voice.json voice.wav
```

The model is whisper-large-v3-turbo in CTranslate2 form (`deepdml/faster-whisper-large-v3-turbo-ct2`, MIT), pinned by commit, size and SHA-256 and fetched into the per-user weights cache on first use, 1.62 GB (`dvr-doctor weights` lists it, `--fetch` fetches it ahead of time); `--model <folder>` names another converted model instead. The short-film run used a Hugging Face cache copy of the same repository; `--device` defaults to `cpu`, which leaves the GPU to Resolve; `--language` takes `en`, `ru` and the like. Exit status 0 means the file is written, 2 that nothing was. A CPU decode is not bit-exact: a rerun moved word times by up to 0.3 s in the reel, so keep the first transcript file as the reference.

Resolve's own transcript (`GetTranscription`) is another structure: an object with `language` and `segments`, timecode strings for times and no word probabilities. The scripts expect the plain list that `dvr-transcribe` writes. An object is refused with `is no transcript: expected a list of segments` (observed on a hand-made object; no real Resolve transcript was fed in).

## What the model gets wrong

Measured on the short film's transcript (2026-10-21), and the reason the scripts do more than group words:

- A segment's first word can be pinned at the segment start, far before the sentence: "Do" at 15.16 s with the next word at 35.95 s (a 20.0 s hole), "We" at 41.33 s with the next at 55.91 s (13.8 s). The gaps between later words were 0.26 s at most (22 gaps). The scripts move such a word next to the second word (`--repin-gap`, `PINNED_WORD`).
- Words arrive in pieces: "Forty" and "-eight", "U" and "-turn.", "ma" and "'am?". The scripts glue them.
- Two of the eight scripted lines ("Mind the paint!", "Bingo!") were not heard at all, so they are missing from the SRT. A transcript route cannot know what it missed: compare the cue count with the script.
- The model writes its own text: "400" for "four hundred", "Cookie officer?" for "Cookie, officer?". Known text keeps its own words only on the `align-known-text.md` route.

## The scripts

Save both beside `captionkit.py` (cue-rules.md). `transcripts.py` is shared with `align_to_srt.py`.

Save as `transcripts.py`.

```python
"""Reads a dvr-transcribe transcript into timed words for grouping or matching."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from dvrkit.strict_json import loads_strict
from dvrkit.transcribe import Segment, Word
from dvrkit.validate import require_number

from captionkit import CueRules

PINNED_WORD = 0.3  # median length (0.29 s) of the 28 words that open no segment of the short film
# The model splits U-turn into "U" and "-turn." and ma'am into "ma" and "'am?".
_JOINS_PREVIOUS = re.compile(
    r"(?:[-\N{HYPHEN}\N{NON-BREAKING HYPHEN}]\w.*"
    r"|['\N{RIGHT SINGLE QUOTATION MARK}](?:s|t|re|ve|ll|d|m|am)\W*)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Heard:
    """One spoken word with its times in seconds from the start of the audio."""

    text: str
    start: float
    end: float


def glue(words: Sequence[Heard]) -> list[Heard]:
    """Joins the pieces the model split off a word, so the text reads and matches as written."""
    joined: list[Heard] = []
    for word in words:
        if joined and _JOINS_PREVIOUS.fullmatch(word.text):
            before = joined.pop()
            word = Heard(before.text + word.text, before.start, word.end)
        joined.append(word)
    return joined


def _segment_words(raw: object, number: int) -> list[Heard]:
    if not isinstance(raw, dict) or not isinstance(raw.get("words"), list):
        raise ValueError(f"segment {number}: expected an object with a list of words")
    try:
        segment = Segment(**{**raw, "words": tuple(Word(**word) for word in raw["words"])})
    except TypeError as error:
        # A missing or extra field would otherwise surface as Python's own wording.
        raise ValueError(f"segment {number}: not in the dvr-transcribe format ({error})") from error
    except ValueError as error:
        raise ValueError(f"segment {number}: {error}") from error
    if not segment.words:
        raise ValueError(f"segment {number} has no word times, and captions are timed from words")
    return glue([Heard(word.text, word.start, word.end) for word in segment.words])


def load_segments(path: Path) -> list[list[Heard]]:
    """The words of each segment of a dvr-transcribe JSON file."""
    if not path.is_file():
        raise ValueError(f"transcript not found: {path}")
    try:
        data = loads_strict(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise ValueError(f"{path.name} is not readable JSON: {error}") from error
    if data == []:
        raise ValueError(f"{path.name} holds no speech, so there is nothing to caption")
    if not isinstance(data, list):
        raise ValueError(f"{path.name} is no transcript: expected a list of segments")
    return [_segment_words(raw, number) for number, raw in enumerate(data, start=1)]


def speech_words(
    segments: Sequence[Sequence[Heard]], rules: CueRules, offset: float
) -> tuple[list[Heard], list[str]]:
    """All words in time order, moved by `offset`; a first word stranded far off is pulled in."""
    require_number(offset, "offset")
    if not segments or not all(segments):
        raise ValueError("every segment needs at least one word")
    words: list[Heard] = []
    notes: list[str] = []
    for first, *rest in segments:
        hole = rest[0].start - first.end if rest else 0.0
        if rules.repin_gap and hole > rules.repin_gap:
            length = min(first.end - first.start, PINNED_WORD)
            moved = Heard(first.text, rest[0].start - length, rest[0].start)
            notes.append(
                f"{first.text!r} at {first.start:.2f} s, {hole:.1f} s before the next word: "
                f"moved to {moved.start:.2f} s"
            )
            first = moved
        words.extend([first, *rest])
    shifted = [Heard(w.text, w.start + offset, w.end + offset) for w in words]
    for before, word in pairwise(shifted):
        if word.start < before.start:
            raise ValueError(
                f"words are out of time order: {word.text!r} at {word.start:.2f} s "
                f"follows {before.text!r} at {before.start:.2f} s"
            )
    if shifted[0].start < 0:
        raise ValueError(
            f"offset {offset:g} s puts {shifted[0].text!r} before the start of the timeline"
        )
    return shifted, notes
```

Save as `transcript_to_srt.py`.

```python
"""Turns a dvr-transcribe transcript into an SRT file in whole frames; Resolve is not needed."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from captionkit import (
    CueRules,
    Draft,
    add_rule_arguments,
    break_lines,
    describe,
    finish,
    fits,
    rules_from,
    write_srt,
)
from transcripts import Heard, load_segments, speech_words

_SENTENCE_END = re.compile(
    r"[.!?\N{HORIZONTAL ELLIPSIS}]"
    r"[\"'\N{RIGHT DOUBLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK})\]]*$"
)
_TITLES = frozenset({"mr.", "mrs.", "ms.", "dr.", "st.", "vs."})


def ends_sentence(text: str) -> bool:
    return _SENTENCE_END.search(text) is not None and text.casefold() not in _TITLES


def closing_reason(current: Sequence[Heard], word: Heard, rules: CueRules) -> str | None:
    """Why `word` cannot join the cue being built: pause, sentence or size; None if it can."""
    last, spoken = current[-1], current[-1].end - current[0].start
    if word.start - last.end > rules.max_pause:
        return "pause"
    # A sentence shorter than the minimum stays with the next one, so "Yes. No." does not flicker.
    if ends_sentence(last.text) and spoken >= rules.min_seconds:
        return "sentence"
    if word.end - current[0].start > rules.max_seconds:
        return "size"
    return None if fits(" ".join(w.text for w in [*current, word]), rules) else "size"


def split_at_clause(current: list[Heard]) -> tuple[list[Heard], list[Heard]]:
    """A cue that grew too big ends at its last comma in the second half, else at its last word."""
    for index in range(len(current) - 2, len(current) // 2 - 1, -1):
        if current[index].text.endswith((",", ";", ":")):
            return current[: index + 1], current[index + 1 :]
    return current, []


def group_words(words: Sequence[Heard], rules: CueRules) -> list[list[Heard]]:
    groups: list[list[Heard]] = []
    current: list[Heard] = []
    for word in words:
        reason = closing_reason(current, word, rules) if current else None
        if reason:
            head, tail = split_at_clause(current) if reason == "size" else (current, [])
            groups.append(head)
            current = tail
        current.append(word)
    groups.append(current)
    return groups


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path, help="JSON file written by dvr-transcribe")
    add_rule_arguments(parser)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        rules = rules_from(args)
        words, notes = speech_words(load_segments(args.transcript), rules, args.offset)
        drafts = [
            Draft(
                group[0].start, group[-1].end, break_lines(" ".join(w.text for w in group), rules)
            )
            for group in group_words(words, rules)
        ]
        cues, warnings = finish(drafts, rules)
        write_srt(cues, rules, args.out)
    except (ValueError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for line in describe(cues, rules):
        print(line, file=sys.stderr)
    for note in notes:
        print(f"retimed: {note}", file=sys.stderr)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

Checked offline on 2026-10-21: `ruff check`, `ruff format --check` and `mypy --strict` pass on scratch copies outside the repository; 55 tests of `transcripts.py` and 28 of `transcript_to_srt.py` pass (not shipped).

## What it does, in order

1. Reads the style from the options (`--fps` is required; the rest default to cue-rules.md) and refuses a value outside its range before reading any file.
1. Loads the transcript through the plugin's own `Segment` and `Word` classes and refuses a missing file, unreadable JSON, a repeated key, an empty list, a segment without words, a word that ends before it starts and any shape other than the `dvr-transcribe` one.
1. Glues the split pieces. The apostrophe forms joined are `'s 't 're 've 'll 'd 'm 'am`; "'em" is deliberately left alone.
1. Moves a stranded first word: when the hole after a segment's first word is above `--repin-gap` (2.0 s; 0 turns it off), the word is placed to end where the second word starts and to last at most `PINNED_WORD` (0.3 s, the median length of the 28 words that open no segment of the short film). Each move is a `retimed:` line.
1. Adds `--offset` to every time and refuses words out of time order or a first word before 0.
1. Groups the words into cues: a pause above `--max-pause` closes a cue; a sentence end closes it once it has lasted `--min-seconds`, so "Yes. No." does not flicker; a cue that outgrows two lines or `--max-seconds` is cut at its last comma in the second half, otherwise at its last word.
1. Breaks the lines, turns times into whole frames, applies the tail, the gaps and the reading time (`finish` in cue-rules.md) and prints every rule that still fails as a `warning:` line.
1. Writes the SRT to a new file; stdout carries only its path, stderr the cue table.

Observed on the short film's transcript at 24 fps:

```
  1  00:00:05:07    70 f  Forty-eight minutes, Mabel.
  2  00:00:08:07    60 f  Plenty of time, dear.
  3  00:00:10:21    95 f  In 400 million miles, make a legal U-turn.
  4  00:00:35:16    73 f  Do you know how fast / you were going, ma'am?
  5  00:00:38:19    40 f  Cookie officer?
  6  00:00:55:15    60 f  We haven't started, ma'am.
retimed: 'Do' at 15.16 s, 20.0 s before the next word: moved to 35.65 s
retimed: 'We' at 41.33 s, 13.8 s before the next word: moved to 55.61 s
```

## Running it

No Resolve, so no backup and no `dvr-doctor`. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1 (this file is plain text, so the plugin-root variable is not expanded here).

```bash
PYTHONPATH="<plugin>/src" python3 -B transcript_to_srt.py voice.json --fps 24 --out captions.srt
```

`--fps` is the timeline's whole frame rate, so the frames in the SRT match the timeline. `--offset` is the number of seconds the voice starts after the timeline's first frame. A Russian run adds `--max-cps 17`.

Exit statuses, observed on 2026-10-21:

- 0: the file is written. A `warning:` line is a rule that still fails; the file is written anyway and the cue is named.
- 1: a `failed:` line. Observed for a missing transcript, unreadable JSON, a repeated key, a list that is empty or not a list, a segment without words, a backwards word, a word without `probability`, words out of order, `--fps 0`, `--max-chars 5`, a minimum above the maximum, `--offset nan`, an offset that puts the first word before 0, an output folder that does not exist, and an output file that exists (never overwritten).
- 2: usage, from argparse: no `--fps`, or `--fps 29.97`.

## Not covered

- Acoustic forced alignment and anything that listens to the audio itself (UNTESTED, `captions-cue-timing-needs-alignment`).
- Speaker names, sound descriptions and music cues.
- Transcripts from another tool than `dvr-transcribe`.
- A real Russian transcription through this script: Russian text passed through hand-made transcripts only.
- Fixing a mishearing: the SRT repeats the model's words. Read the table against the voice before importing (`import-srt-first.md`).
