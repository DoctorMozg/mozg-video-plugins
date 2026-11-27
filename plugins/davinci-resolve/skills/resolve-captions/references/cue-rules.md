# Cue rules and the shared kit

<!-- toc:start -->

## Contents

- Where the numbers come from
- The numbers
- Where the sources disagree
- Choices with no source
- The kit
- What it does, in order
- Not covered

<!-- toc:end -->

Provenance: the figures were read on 2026-10-21 from four public Netflix timed text pages, listed below with their URLs. They are one broadcaster's house rules, not a standard, so the kit takes each one as an option. The BBC subtitle guidelines could not be fetched on 2026-10-19 (bbc.github.io answered 404, bbc.co.uk blocked the request) and were not tried again, so no BBC figure is shipped. For vertical video no source for a characters-per-line limit was found: that value is the caller's choice.

## Where the numbers come from

- EN: https://partnerhelp.netflixstudios.com/hc/en-us/articles/217350977-English-Timed-Text-Style-Guide
- RU: https://partnerhelp.netflixstudios.com/hc/en-us/articles/215346638-Russian-Timed-Text-Style-Guide
- GEN: https://partnerhelp.netflixstudios.com/hc/en-us/articles/215758617-Timed-Text-Style-Guide-General-Requirements
- TIM: https://partnerhelp.netflixstudios.com/hc/en-us/articles/360051554394-Timed-Text-Style-Guide-Subtitle-Timing-Guidelines

## The numbers

| Rule                               | Figure                                                                                | Where (all read 2026-10-21)           |
| ---------------------------------- | ------------------------------------------------------------------------------------- | ------------------------------------- |
| Characters per line                | 42                                                                                    | EN I.2 and II.3, RU section 2         |
| Lines per cue                      | 2 at most                                                                             | EN I.10 and II.13, RU section 11, GEN |
| Reading speed, adult programs      | up to 20 characters per second in English, 17 in Russian                              | EN I.14 and II.17, RU section 14      |
| Reading speed, children's programs | up to 17 in English, 13 in Russian                                                    | EN I.14 and II.17, RU section 14      |
| Line shape                         | bottom-heavy pyramid; avoid one or two words alone on the top line                    | EN I.10 and II.13, RU (short words)   |
| Shortest cue                       | 5/6 s, 20 frames at 24 fps                                                            | GEN                                   |
| Longest cue                        | 7 s                                                                                   | GEN                                   |
| Gap between cues                   | at least 2 frames, at every frame rate                                                | TIM, introduction and section 5       |
| Chaining                           | a gap under half a second is closed to 2 frames (12 frames at 24 fps, 15 at 30)       | TIM                                   |
| Tail                               | the out-time ideally at least half a second after the audio ends, when no cue follows | TIM                                   |
| In-time                            | on the first frame of the audio, 1 to 2 frames of tolerance                           | TIM                                   |

## Where the sources disagree

- Shortest cue: GEN says 5/6 s (20 frames at 24 fps); TIM section 3 says "no shorter than 20 frames (or 4/5 sec)". Twenty frames are 4/5 s only at 25 fps. The kit uses 5/6 s, and `--min-seconds` changes it.
- Reading speed: the adult figure is 20 in English and 17 in Russian. The kit defaults to 20; a Russian run passes `--max-cps 17`.
- The Russian guide's 39 characters across the screen (section 7) is a font size target, not a line limit. The 42 limit is from section 2.

## Choices with no source

| Name        | Value | Basis                                                                                                                                                                                                   |
| ----------- | ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `MAX_PAUSE` | 0.8 s | Silence inside speech that starts a new cue. Chosen, not tuned: the gaps between words in the short film's transcript reach 0.26 s at most (22 gaps).                                                   |
| `REPIN_GAP` | 2.0 s | A longer hole after a segment's first word means the model pinned that word far from its sentence. In the short film's transcript the holes after first words were 0.0 s four times, 20.0 s and 13.8 s. |

`PINNED_WORD` is in `transcripts.py` (transcript-to-srt.md). `MIN_MATCH` and `AMBIGUITY_S` are in `captionalign.py` (align-matcher.md).

## The kit

Save as `captionkit.py`, in the working folder beside the scripts that import it (`transcripts.py`, `transcript_to_srt.py`, `align_to_srt.py`, `export_srt.py`). It never contacts Resolve and has no entry point.

Checked offline on 2026-10-21: `ruff check`, `ruff format --check` and `mypy --strict` pass on a scratch copy outside the repository, and 50 tests of its own plus the tests of the scripts that use it pass. The tests are not shipped.

```python
"""The caption rules shared by the SRT scripts: line breaks, frame rounding, checks, the file."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from dvrkit.srt import SrtCue, cues_to_srt
from dvrkit.timecode import seconds_to_frames, to_timecode
from dvrkit.transcribe import require_new_file
from dvrkit.validate import require_non_negative, require_positive, require_whole

# Netflix timed text style guides, fetched 2026-10-21 (cue-rules.md lists each page and figure).
MAX_CHARS = 42  # characters per line, English and Russian guides
MAX_LINES = 2
MIN_SECONDS = 5 / 6  # general requirements: 20 frames at 24 fps
MAX_SECONDS = 7.0
MAX_CPS = 20.0  # adult English programs; the Russian guide says 17
TAIL_SECONDS = 0.5  # out-time at least this long after the speech when no cue follows
GAP_FRAMES = 2
CHAIN_SECONDS = 0.5  # a shorter gap between two cues is closed to GAP_FRAMES
# Choices of these scripts with no published source, read off the short film (cue-rules.md).
MAX_PAUSE = 0.8  # silence inside a cue that starts a new cue
REPIN_GAP = 2.0  # short film: holes between words are 0.26 s at most, a stranded first word 14 s

FLAGS: tuple[tuple[str, Callable[[str], float], float, str], ...] = (
    ("--max-chars", int, MAX_CHARS, "most characters per line, at least 8"),
    ("--min-seconds", float, MIN_SECONDS, "shortest time a cue is shown"),
    ("--max-seconds", float, MAX_SECONDS, "longest time a cue is shown"),
    (
        "--max-cps",
        float,
        MAX_CPS,
        "reading speed above this many characters per second is reported",
    ),
    ("--tail-seconds", float, TAIL_SECONDS, "seconds a cue stays after its last word"),
    ("--gap-frames", int, GAP_FRAMES, "fewest frames between two cues"),
    ("--max-pause", float, MAX_PAUSE, "silence in seconds that starts a new cue"),
    (
        "--repin-gap",
        float,
        REPIN_GAP,
        "hole after a segment's first word that moves it next to the second, 0 to keep",
    ),
)


@dataclass(frozen=True)
class Draft:
    """A cue before the caption rules: speech times in seconds and the text with its line breaks."""

    start: float
    end: float
    text: str


@dataclass(frozen=True)
class CueRules:
    """The caption style; every default is a figure from cue-rules.md."""

    fps: int
    max_chars: int = MAX_CHARS
    min_seconds: float = MIN_SECONDS
    max_seconds: float = MAX_SECONDS
    max_cps: float = MAX_CPS
    tail_seconds: float = TAIL_SECONDS
    gap_frames: int = GAP_FRAMES
    max_pause: float = MAX_PAUSE
    repin_gap: float = REPIN_GAP

    def __post_init__(self) -> None:
        require_whole(self.fps, "fps", least=1)
        require_whole(self.max_chars, "max_chars", least=8)
        require_whole(self.gap_frames, "gap_frames", least=1)
        require_positive(self.min_seconds, "min_seconds")
        require_positive(self.max_seconds, "max_seconds")
        require_positive(self.max_cps, "max_cps")
        require_positive(self.max_pause, "max_pause")
        require_non_negative(self.tail_seconds, "tail_seconds")
        require_non_negative(self.repin_gap, "repin_gap")
        if self.min_seconds > self.max_seconds:
            raise ValueError(
                f"min_seconds {self.min_seconds:g} is above max_seconds {self.max_seconds:g}"
            )


def _flat(text: str) -> int:
    return len(text.replace("\n", " "))


def _lines_needed(words: Sequence[str], width: int) -> int:
    lines, length = 1, 0
    for word in words:
        if len(word) > width:
            return MAX_LINES + 1
        if length and length + 1 + len(word) > width:
            lines, length = lines + 1, len(word)
        else:
            length += len(word) + (1 if length else 0)
    return lines


def fits(text: str, rules: CueRules) -> bool:
    return _lines_needed(text.split(), rules.max_chars) <= MAX_LINES


def break_lines(text: str, rules: CueRules) -> str:
    """One line if it fits; else two with the widest line as narrow as possible, bottom-heavy."""
    words = text.split()
    flat = " ".join(words)
    if len(flat) <= rules.max_chars or len(words) < 2:
        return flat
    options: list[tuple[tuple[bool, int, bool], str]] = []
    for index in range(1, len(words)):
        top, bottom = " ".join(words[:index]), " ".join(words[index:])
        widest = max(len(top), len(bottom))
        if widest <= rules.max_chars:
            # Netflix: not one or two words on top, a bottom-heavy shape, a break after punctuation.
            rank = (index <= 2, widest - (3 if top[-1] in ",;:.!?" else 0), len(top) > len(bottom))
            options.append((rank, f"{top}\n{bottom}"))
    if options:
        return min(options)[1]
    lines = [words[0]]
    for word in words[1:]:
        if len(lines[-1]) + 1 + len(word) <= rules.max_chars:
            lines[-1] += f" {word}"
        else:
            lines.append(word)
    return "\n".join(lines)


def check_style(cues: Sequence[SrtCue], rules: CueRules) -> list[str]:
    """Every place where a cue still breaks the rules, worded so that a person can act on it."""
    least = seconds_to_frames(rules.min_seconds, rules.fps)
    notes: list[str] = []
    for number, cue in enumerate(cues, start=1):
        frames, lines = cue.end_frame - cue.start_frame, cue.text.split("\n")
        if frames < 1:
            raise ValueError(
                f"cue {number} ends at frame {cue.end_frame}, not after its start at frame "
                f"{cue.start_frame}"
            )
        widest, speed = max(map(len, lines)), _flat(cue.text) * rules.fps / frames
        if frames < least:
            notes.append(f"cue {number}: lasts {frames} frames, at least {least} wanted")
        if speed > rules.max_cps + 1e-9:
            notes.append(
                f"cue {number}: {speed:.1f} characters per second, at most {rules.max_cps:g} wanted"
            )
        if len(lines) > MAX_LINES or widest > rules.max_chars:
            notes.append(
                f"cue {number}: {len(lines)} lines, the widest {widest} characters; "
                f"at most {MAX_LINES} lines of {rules.max_chars} wanted"
            )
        room = cues[number].start_frame - cue.end_frame if number < len(cues) else rules.gap_frames
        if room < rules.gap_frames:
            notes.append(
                f"cue {number}: ends {room} frames before the next cue, "
                f"at least {rules.gap_frames} wanted"
            )
    return notes


def finish(drafts: Sequence[Draft], rules: CueRules) -> tuple[list[SrtCue], list[str]]:
    """Frames, reading time, tail and gaps; the second result lists what still breaks the rules."""
    if not drafts:
        raise ValueError("there are no cues to finish")
    fps = rules.fps
    starts = [seconds_to_frames(draft.start, fps) for draft in drafts]
    chain = seconds_to_frames(CHAIN_SECONDS, fps)
    longest = seconds_to_frames(rules.max_seconds, fps)
    cues: list[SrtCue] = []
    for index, draft in enumerate(drafts):
        shown = max(
            draft.end + rules.tail_seconds - draft.start,
            rules.min_seconds,
            _flat(draft.text) / rules.max_cps,
        )
        end = max(
            starts[index] + 1, seconds_to_frames(draft.start + min(shown, rules.max_seconds), fps)
        )
        if index + 1 < len(drafts):
            room = starts[index + 1] - rules.gap_frames
            closes = starts[index + 1] - end < chain and room - starts[index] <= longest
            if end > room or closes:
                end = max(room, starts[index] + 1)
        cues.append(SrtCue(starts[index], end, draft.text))
    return cues, check_style(cues, rules)


def describe(cues: Sequence[SrtCue], rules: CueRules) -> list[str]:
    return [
        f"{n:>3}  {to_timecode(cue.start_frame, rules.fps)}  "
        f"{cue.end_frame - cue.start_frame:>4} f  " + cue.text.replace("\n", " / ")
        for n, cue in enumerate(cues, start=1)
    ]


def write_srt(cues: Sequence[SrtCue], rules: CueRules, out: Path) -> None:
    """UTF-8 without BOM, a new file only; the text is built first, so a refusal leaves no file."""
    require_new_file(out)
    text = cues_to_srt(cues, rules.fps)
    try:
        handle = out.open("x", encoding="utf-8", newline="\n")
    except FileExistsError as error:
        raise ValueError(f"refusing to overwrite existing file: {out}") from error
    try:
        with handle:
            handle.write(text)
    except OSError:
        out.unlink(missing_ok=True)
        raise


def add_rule_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--fps", type=int, required=True, help="whole frame rate of the timeline")
    parser.add_argument("--out", type=Path, required=True, help="SRT file to write; must not exist")
    parser.add_argument(
        "--offset", type=float, default=0.0, help="seconds added to every time (default 0)"
    )
    for flag, kind, default, text in FLAGS:
        parser.add_argument(flag, type=kind, default=default, help=f"{text} (default {default:g})")


def rules_from(args: argparse.Namespace) -> CueRules:
    return CueRules(
        fps=args.fps,
        max_chars=args.max_chars,
        min_seconds=args.min_seconds,
        max_seconds=args.max_seconds,
        max_cps=args.max_cps,
        tail_seconds=args.tail_seconds,
        gap_frames=args.gap_frames,
        max_pause=args.max_pause,
        repin_gap=args.repin_gap,
    )
```

## What it does, in order

1. `CueRules` holds the style and refuses a rate that is not a whole number, fewer than 8 characters per line, a minimum above the maximum and a non-positive limit.
1. `break_lines` keeps one line when the text fits in `max_chars`. Otherwise it avoids one or two words alone on the top line, then takes the split with the narrowest widest line (a split after punctuation counts as 3 characters narrower), and on a tie puts the longer half below.
1. `finish` turns drafts (speech times in seconds) into whole-frame cues. The time shown is the longest of: the last word's end plus `tail_seconds` minus the start, `min_seconds`, and the characters divided by `max_cps`, capped at `max_seconds`. The end is rounded half up, then moved to `gap_frames` before the next cue when it would cross it, or when the remaining gap is under half a second and the longer cue still fits `max_seconds` (chaining).
1. `check_style` lists what still breaks a rule, worded for a person: a cue shorter than the minimum, faster than `max_cps`, with more than two lines or a line over `max_chars`, or too close to the next cue. It only reports; no cue is changed after `finish`. A cue shorter than one frame is an error.
1. `write_srt` writes UTF-8 without a BOM to a file that must not exist. The text is built first, so a refusal leaves no file.

## Not covered

- Positions, fonts, colours and speaker labels: an SRT carries none of them (`captions-style-is-ui-only`, `styled-captions.md`).
- Sound descriptions for the deaf and hard of hearing, music cues and the 17/20 SDH figures of the Russian guide.
- Line-break rules of other languages, right-to-left scripts, and a vertical-video width.
- Frame rates that are not whole numbers (23.976, 29.97): the kit refuses them and the Resolve scripts do the same (UNTESTED, `captions-srt-times-between-frames`).
