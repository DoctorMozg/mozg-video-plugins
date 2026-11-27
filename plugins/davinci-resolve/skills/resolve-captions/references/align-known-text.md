# Known caption text, timed by the voice

<!-- toc:start -->

## Contents

- When this route is the one
- How accurate it is
- The script
- What it does, in order
- Running it
- Not covered

<!-- toc:end -->

Provenance: the script never contacts Resolve and ran for real on 2026-10-21 on the short film (a real build of the author, cited as such): eight scripted lines against a `dvr-transcribe` transcript of its 60 s audio (transcript-to-srt.md), and on nine hand-made cases (align-matcher.md). The exit statuses and the accuracy table below are observed. The reference times are the film's own, read off spectrograms.

## When this route is the one

The caption text exists before the voice does: a script, or the `caption` cues of a narration manifest, and the voice was generated from it. The wording must reach the screen as written, with its punctuation and numerals. Only the times are borrowed from a transcript of that voice. Without known text, use transcript-to-srt.md.

A voice service that returns its own character or word timings is a better source of times than a transcript (`captions-cue-timing-needs-alignment`, UNTESTED here: none was available).

## How accurate it is

The short film, 8 scripted lines, `--partial`, 24 fps. "Heard" is the span of the matched words; the SRT in-time is that start rounded to a frame.

| Cue | Film time (s) | Heard (s)                             | Start error | End error |
| --- | ------------- | ------------------------------------- | ----------- | --------- |
| 1   | 5.55 - 7.90   | 5.30 - 7.78                           | -0.25       | -0.12     |
| 2   | 8.70 - 10.45  | 8.30 - 10.18                          | -0.40       | -0.27     |
| 3   | 10.95 - 13.95 | 10.88 - 14.32                         | -0.07       | +0.37     |
| 4   | 28.50 - 30.00 | not placed: `only 0 of 3 words heard` |             |           |
| 5   | 35.90 - 38.30 | 35.65 - 38.15                         | -0.25       | -0.15     |
| 6   | 38.93 - 40.25 | 38.81 - 39.97                         | -0.12       | -0.28     |
| 7   | 51.55 - 54.40 | not placed: `only 0 of 1 words heard` |             |           |
| 8   | 55.55 - 57.80 | 55.61 - 57.61                         | +0.06       | -0.19     |

Six of eight lines were placed. Start errors ran from -0.40 to +0.06 s (mean absolute 0.19 s) and end errors from -0.28 to +0.37 s (mean absolute 0.23 s). A start can be about 0.4 s early, which is about 10 frames at 24 fps: check the first words of each cue against the audio. Without the first-word fix (`--repin-gap 0`) two lines started 14.2 s and 20.7 s early. The two lines not placed were never heard by the model; a cue that is not heard is reported and left out, not guessed.

## The script

Save as `align_to_srt.py`, beside `captionalign.py` (align-matcher.md), `transcripts.py` (transcript-to-srt.md) and `captionkit.py` (cue-rules.md).

```python
"""Times known caption text by the words a speech model heard in the voice, then writes an SRT."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from dvrkit.strict_json import loads_strict
from dvrkit.validate import is_number

from captionalign import MIN_MATCH, Placement, align_cues
from captionkit import (
    Draft,
    add_rule_arguments,
    break_lines,
    describe,
    finish,
    rules_from,
    write_srt,
)
from transcripts import load_segments, speech_words


def manifest_captions(path: Path, text: str) -> list[str]:
    """Texts of the caption cues of a manifest, ordered by their planned start."""
    try:
        manifest = loads_strict(text)
    except ValueError as error:
        raise ValueError(f"{path.name} is not readable JSON: {error}") from error
    listed = manifest.get("cues") if isinstance(manifest, dict) else None
    if not isinstance(listed, list):
        raise ValueError(f"{path.name} is no manifest: it has no list of cues")
    captions = [cue for cue in listed if isinstance(cue, dict) and cue.get("kind") == "caption"]
    if not all(isinstance(cue.get("text"), str) for cue in captions):
        raise ValueError(f"{path.name}: a caption cue has no text")
    if not all(is_number(cue.get("start_s")) for cue in captions):
        raise ValueError(f"{path.name}: a caption cue has no numeric start_s")
    # Cues of a manifest need not be listed in spoken order, but every cue has a start.
    captions.sort(key=lambda cue: cue["start_s"])
    return [cue["text"] for cue in captions]


def read_cues(path: Path) -> list[str]:
    """Cue texts in spoken order: lines of a text file (" | " breaks one) or manifest captions."""
    if not path.is_file():
        raise ValueError(f"cue file is missing or is not a file: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"{path.name} is not UTF-8 text: {error}") from error
    if path.suffix.lower() == ".json":
        cues = manifest_captions(path, text)
    else:
        cues = [re.sub(r"\s*\|\s*", "\n", line.strip()) for line in text.splitlines()]
    cues = [cue.strip() for cue in cues if cue.strip()]
    if not cues:
        raise ValueError(f"{path.name} holds no caption text")
    return cues


def show(placements: Sequence[Placement]) -> list[str]:
    lines: list[str] = []
    for place in placements:
        said = place.text.replace("\n", " / ")
        if place.span is None:
            lines.append(f"{place.number:>3}  NOT PLACED  {place.note}: {said}")
        else:
            lines.append(
                f"{place.number:>3}  {place.span[0]:7.2f} - {place.span[1]:7.2f} s  {said}"
            )
            if place.note:
                lines.append(f"       note: {place.note}")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cues", type=Path, help="text file, one cue per line, or a manifest JSON")
    parser.add_argument(
        "transcript", type=Path, help="JSON written by dvr-transcribe for the voice"
    )
    add_rule_arguments(parser)
    parser.add_argument(
        "--min-match",
        type=float,
        default=MIN_MATCH,
        help="share of a cue's words that must be heard, above 0, at most 1 (default %(default)s)",
    )
    parser.add_argument(
        "--partial",
        action="store_true",
        help="write the cues that were placed even when others were not",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        rules = rules_from(args)
        words, notes = speech_words(load_segments(args.transcript), rules, args.offset)
        placements = align_cues(read_cues(args.cues), words, args.min_match, rules.repin_gap)
        for line in [*show(placements), *(f"retimed: {note}" for note in notes)]:
            print(line, file=sys.stderr)
        missing = [p.number for p in placements if p.span is None]
        if missing and not args.partial:
            raise ValueError(
                f"{len(missing)} of {len(placements)} cues were not placed, nothing was written; "
                "--partial writes the others"
            )
        drafts = [
            Draft(p.span[0], p.span[1], p.text if "\n" in p.text else break_lines(p.text, rules))
            for p in placements
            if p.span is not None
        ]
        if not drafts:
            raise ValueError("no cue was placed, so there is nothing to write")
        cues, warnings = finish(drafts, rules)
        write_srt(cues, rules, args.out)
    except (ValueError, OSError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    for line in describe(cues, rules):
        print(line, file=sys.stderr)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if missing:
        print(f"warning: not written, cue(s) {', '.join(map(str, missing))}", file=sys.stderr)
    print(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

Checked offline on 2026-10-21: `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository, and 23 tests pass (not shipped).

## What it does, in order

1. Reads the cue texts in spoken order: the lines of a text file (a `|` inside a line is a line break of that cue), or the `caption` cues of a manifest JSON (`cues` with `kind`, `text` and a numeric `start_s`), sorted by `start_s`. A blank file, a manifest with no list of cues or a caption without text is refused.
1. Loads the transcript and re-pins stranded first words as `transcript_to_srt.py` does (transcript-to-srt.md).
1. Matches every cue to the heard words (align-matcher.md) and prints one line per cue on stderr: its span and any note, or `NOT PLACED` with the reason.
1. Stops with `failed:` and writes nothing when any cue was not placed. `--partial` writes the placed ones and names the others as `warning: not written, cue(s) 4, 7`. With nothing placed it fails either way.
1. Breaks the lines of cues that carry no line break of their own, applies the frames, tail and gaps of `finish` (cue-rules.md) and writes the SRT to a new file. The text is exactly the cue text.

Observed on the short film at 24 fps with `--partial`:

```
  1     5.30 -    7.78 s  Forty-eight minutes, Mabel!
  3    10.88 -   14.32 s  In four hundred million miles, make a legal U-turn.
  4  NOT PLACED  only 0 of 3 words heard: Mind the paint!
  7  NOT PLACED  only 0 of 1 words heard: Bingo!
warning: not written, cue(s) 4, 7
```

(Lines 2, 5, 6 and 8 omitted here.)

## Running it

No Resolve, so no backup and no `dvr-doctor`. `<plugin>` is the plugin root as `SKILL.md` expands it in Core Process step 1 (this file is plain text, so the plugin-root variable is not expanded here).

```bash
PYTHONPATH="<plugin>/src" python3 -B align_to_srt.py cues.txt voice.json --fps 24 --out captions.srt
```

`--min-match` (default 0.6) is the share of a cue's words that must be heard. Every other option is the one of `transcript_to_srt.py`.

Exit statuses, observed on 2026-10-21:

- 0: the file is written; with `--partial` some cues may be named as not written.
- 1: a `failed:` line. Observed for a missing, blank or non-UTF-8 cue file, a cue file that is a folder, a manifest that is unreadable, has no list of cues, no caption cue, a caption without text or a start given as text, a missing transcript, a backwards word, a cue that was not placed (without `--partial`), nothing placed (with or without `--partial`), `--min-match` 0, 1.5 or nan, and an output file that exists.
- 2: usage, from argparse: no `--out`, or a missing positional argument.

A cue that is not placed has three remedies: fix the cue text to what the voice says, add that cue by hand with a time read from the audio, or regenerate the voice. Accepting a guessed time is not one.

## Not covered

- Acoustic forced alignment (UNTESTED): the times are the transcript's word times.
- A cue list out of spoken order, which lands on similar speech with only a note (align-matcher.md).
- Voice generated in several files: one run per file, with that file's cues and `--offset` set to the file's start on the timeline, gives one SRT per file. Joining the SRTs is not covered.
- Styling and word-by-word highlight (`styled-captions.md`).
