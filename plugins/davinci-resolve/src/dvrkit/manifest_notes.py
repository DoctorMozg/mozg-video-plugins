"""dvr-manifest notes: viewer notes on a master, turned into the shots they may mean. A note at
second t lists every shot of the conform plan that overlaps [t - 1 s, t + 2 s), with a frame of
the master at the note and at each shot's cut, so the label is chosen from pictures."""

from __future__ import annotations

import argparse
import logging
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Protocol, TextIO

from dvrkit.cli import EXIT_FAILED, refuse
from dvrkit.cli_io import json_text, read_bounded_text, write_new_text
from dvrkit.conform_apply import load_plan
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_report import PlanRef
from dvrkit.deliver import VERTICAL_1080X1920_30
from dvrkit.deliver_run import Deliverer
from dvrkit.errors import ResolveError
from dvrkit.probe import MediaFacts, MediaProber, Rate
from dvrkit.report import clipped

LOG = logging.getLogger(__name__)

# On one film (2026-11-02) two of 13 notes at whole seconds fell one shot early, each on a cut
# 0.4-0.6 s after the stated second: a note may mean anywhere in its second, or just after it.
BEFORE_S = 1
AFTER_S = 2
NOTES_VERSION = 1
MAX_NOTES_BYTES = 1024 * 1024
REPORT_NAME = "notes.json"
# Read as exact fractions, so 4.1 s at 30 fps is frame 123 and not 122.999...; bounded digits
# keep every time small: 999 hours at most, to the microsecond.
_STAMP = re.compile(r"(?:(?:([0-9]{1,3}):)?([0-9]{1,2}):)?([0-9]{1,6}(?:\.[0-9]{1,6})?)")
_MINUTE = 60
_VERBOSE_HELP = "log every step to stderr"


class NotesError(ResolveError):
    """The notes, the plan or the master cannot be mapped, or the folder cannot be made."""


@dataclass(frozen=True)
class Note:
    line: int
    stamp: str
    at: Fraction
    text: str

    @property
    def at_s(self) -> float:
        return float(self.at)


def parse_stamp(stamp: str) -> Fraction:
    """Seconds from `SS`, `M:SS` or `H:MM:SS`; the seconds may carry a fraction."""
    match = _STAMP.fullmatch(stamp)
    if match is None:
        raise ValueError(f"{clipped(repr(stamp), 40)} is no time: write SS, M:SS or H:MM:SS")
    hours, minutes, seconds = match.groups()
    value = Fraction(seconds)
    if minutes is not None and value >= _MINUTE:
        raise ValueError(f"{stamp!r} has {seconds} seconds, more than a minute holds")
    if hours is not None and int(minutes) >= _MINUTE:
        raise ValueError(f"{stamp!r} has {minutes} minutes, more than an hour holds")
    return int(hours or 0) * 3600 + int(minutes or 0) * _MINUTE + value


def parse_notes(text: str) -> tuple[Note, ...]:
    """One note per line, a time and then what the viewer said; blank and `#` lines are skipped."""
    notes: list[Note] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        stamp, *said = line.split(maxsplit=1)
        try:
            notes.append(Note(number, stamp, parse_stamp(stamp), said[0] if said else ""))
        except ValueError as error:
            raise NotesError(f"line {number} of the notes: {error}") from error
    if not notes:
        raise NotesError("the notes hold no note: write one per line, such as `0:42 text`")
    return tuple(notes)


@dataclass(frozen=True)
class Placed:
    """A shot where the plan lays it in the master, in frames from its start with the end
    exclusive. Track 1 holds the shots and the gaps, black where a shot is missing."""

    shot_id: str
    scene_id: str
    track: int
    start_frame: int
    end_frame: int
    gap: bool = False


def placements(plan: ConformPlan) -> tuple[Placed, ...]:
    """Every segment and insert of the plan, by start and then by track."""
    main = [
        Placed(s.shot_id, s.scene_id, 1, s.start_frame, s.end_frame, s.kind == "gap")
        for s in plan.segments
    ]
    over = [
        Placed(i.shot_id, i.scene_id, i.track, i.start_frame, i.end_frame) for i in plan.inserts
    ]
    return tuple(sorted([*main, *over], key=lambda p: (p.start_frame, p.track)))


@dataclass(frozen=True)
class Master:
    path: Path
    fps: int
    frames: int


@dataclass(frozen=True)
class Mapped:
    """One note, the master frame it names, its window [first, end) and the shots that meet it."""

    note: Note
    frame: int
    first: int
    end: int
    candidates: tuple[Placed, ...]


def map_note(note: Note, master: Master, shots: Sequence[Placed]) -> Mapped:
    """The frame on screen at the note, and the frames shown in its window; a note at or past
    the master's end is refused."""
    fps = master.fps
    frame = math.floor(note.at * fps)
    if frame >= master.frames:
        last = master.frames - 1
        raise NotesError(
            f"line {note.line} of the notes: {note.stamp} is frame {frame}, past the master's "
            f"last frame {last} ({last / fps:.2f} s)"
        )
    first = max(0, math.floor((note.at - BEFORE_S) * fps))
    end = min(master.frames, math.ceil((note.at + AFTER_S) * fps))
    found = tuple(shot for shot in shots if shot.start_frame < end and shot.end_frame > first)
    LOG.info("note on line %d at frame %d: %d shot(s)", note.line, frame, len(found))
    return Mapped(note, frame, first, end, found)


class MasterProber(Protocol):
    def probe(self, path: Path) -> MediaFacts: ...


class FrameGrabber(Protocol):
    def grab(self, master: Master, frame: int, out: Path) -> None: ...


class FfmpegFrames:
    """Writes one frame of a master as a picture, the way a delivery writes its cover."""

    def __init__(self, deliverer: Deliverer | None = None) -> None:
        # The spec lends only its Rec. 709 matrix and range, which a conform master has.
        self._deliverer = deliverer or Deliverer(VERTICAL_1080X1920_30)

    def grab(self, master: Master, frame: int, out: Path) -> None:
        # Measured 2026-11-02, ffmpeg 6.1.1, 50 frames at 30 fps: k/fps printed to 3 decimals
        # landed one frame late every third frame, half a frame early landed on k every time.
        at = max(0.0, (frame - 0.5) / master.fps)
        self._deliverer.grab_cover(master.path, at, out)


def read_master(path: Path, fps: int, prober: MasterProber) -> Master:
    """The master's length in frames; its rate must be the plan's, or no frame would match."""
    facts = prober.probe(path)
    video = facts.video
    if facts.kind != "video" or video is None or video.r_frame_rate is None:
        raise NotesError(f"the master {path.name} is no video with a frame rate")
    rate = video.r_frame_rate
    if rate != Rate(fps, 1):
        raise NotesError(
            f"the master {path.name} runs at {rate.text} fps and the plan at {fps}: "
            "it was not rendered from this plan's timeline"
        )
    frames = video.frames
    if frames is None and facts.duration_s is not None:
        frames = round(facts.duration_s * fps)
    if not frames:
        raise NotesError(f"the master {path.name} does not say how many frames it holds")
    return Master(path, fps, frames)


@dataclass(frozen=True)
class NotesRequest:
    plan: Path
    master: Path
    notes: Path

    def __post_init__(self) -> None:
        for name in ("plan", "master", "notes"):
            if not isinstance(getattr(self, name), Path):
                raise ValueError(f"{name} must be a Path, got {getattr(self, name)!r}")


@dataclass(frozen=True)
class NotesResult:
    mapped: tuple[Mapped, ...]
    master: Master
    plan: PlanRef
    plan_frames: int

    @property
    def frames(self) -> tuple[int, ...]:
        """Every master frame to show, once each: the notes' and the candidates' cuts."""
        at_notes = {m.frame for m in self.mapped}
        at_cuts = {shot.start_frame for m in self.mapped for shot in m.candidates}
        return tuple(sorted(at_notes | at_cuts))

    @property
    def warnings(self) -> tuple[str, ...]:
        if self.master.frames == self.plan_frames:
            return ()
        # A master of part of the timeline, or a timeline changed by hand, moves the cuts.
        return (
            f"the master holds {self.master.frames} frames and the plan {self.plan_frames}: "
            "the cuts are where the plan lays them, so check them on the frames",
        )


def frame_name(frame: int) -> str:
    return f"f{frame:06d}.png"


class NoteMapper:
    """Maps the notes of a file onto a plan and its master, then writes what a person checks."""

    def __init__(self, prober: MasterProber, grabber: FrameGrabber) -> None:
        self._prober = prober
        self._grabber = grabber

    @classmethod
    def system(cls) -> NoteMapper:
        return cls(MediaProber(), FfmpegFrames())

    def read(self, request: NotesRequest) -> NotesResult:
        """Reads the three inputs and maps every note; nothing is written."""
        notes = parse_notes(read_bounded_text(request.notes, "the notes", MAX_NOTES_BYTES))
        loaded = load_plan(request.plan)
        plan = loaded.plan
        master = read_master(request.master, plan.project.timeline_fps, self._prober)
        shots = placements(plan)
        mapped = tuple(map_note(note, master, shots) for note in notes)
        return NotesResult(mapped, master, loaded.ref, plan.totals.frames)

    def write(self, result: NotesResult, folder: Path) -> None:
        """The frames, then notes.json, into a folder that exists and is empty."""
        for frame in result.frames:
            self._grabber.grab(result.master, frame, folder / frame_name(frame))
        write_new_text(folder / REPORT_NAME, json_text(document(result)))
        LOG.info("%d note(s), %d frame(s) in %s", len(result.mapped), len(result.frames), folder)


def make_folder(folder: Path) -> None:
    """A new folder in one that exists: frames are never mixed with an earlier run's."""
    try:
        folder.mkdir()
    except FileExistsError:
        raise NotesError(f"{folder} exists already: name a new folder") from None
    except OSError as error:
        raise NotesError(f"{folder} cannot be made ({error.strerror or error})") from error


def _seconds(frame: int, fps: int) -> float:
    return round(frame / fps, 3)


def _candidate(shot: Placed, fps: int) -> dict[str, object]:
    return {
        "shot_id": shot.shot_id,
        "scene_id": shot.scene_id,
        "track": f"V{shot.track}",
        "gap": shot.gap,
        "start_frame": shot.start_frame,
        "end_frame": shot.end_frame,
        "start_s": _seconds(shot.start_frame, fps),
        "end_s": _seconds(shot.end_frame, fps),
        "cut_frame": frame_name(shot.start_frame),
    }


def document(result: NotesResult) -> dict[str, object]:
    """notes.json: each note with its master frame (the label keeps it) and its candidates."""
    master = result.master
    return {
        "notes_version": NOTES_VERSION,
        "plan": {
            "path": result.plan.path,
            "sha256": result.plan.sha256,
            "frames": result.plan_frames,
        },
        "master": {"path": str(master.path), "fps": master.fps, "frames": master.frames},
        "window_s": {"before": BEFORE_S, "after": AFTER_S},
        "warnings": list(result.warnings),
        "notes": [
            {
                "line": m.note.line,
                "stamp": m.note.stamp,
                "at_s": m.note.at_s,
                "text": m.note.text,
                "master_frame": m.frame,
                "frame": frame_name(m.frame),
                "window_frames": [m.first, m.end],
                "candidates": [_candidate(shot, master.fps) for shot in m.candidates],
            }
            for m in result.mapped
        ],
    }


def describe(result: NotesResult, folder: Path) -> str:
    """The text a person reads: each note, its frame and the shots it may mean."""
    fps = result.master.fps
    lines = [f"warn: {warning}" for warning in result.warnings]
    for m in result.mapped:
        said = f": {clipped(m.note.text)}" if m.note.text else ""
        lines.append(
            f"line {m.note.line} at {m.note.stamp} (master frame {m.frame}){said}; "
            f"{len(m.candidates)} shot(s) in {m.first / fps:.2f}-{m.end / fps:.2f} s"
        )
        lines += [
            f"  {shot.shot_id}{' (gap)' if shot.gap else ''} on V{shot.track}, "
            f"{shot.start_frame / fps:.2f}-{shot.end_frame / fps:.2f} s, cut at frame "
            f"{shot.start_frame}"
            for shot in m.candidates
        ]
    lines.append(f"frames and {REPORT_NAME}: {folder}")
    return "\n".join(lines) + "\n"


def add_notes_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Adds `notes` to the commands of dvr-manifest."""
    summary = "map viewer notes on a master to the shots of its conform plan around each note"
    notes = commands.add_parser(
        "notes",
        help=summary,
        description=summary.capitalize() + f". A note at t lists every shot that overlaps "
        f"[t - {BEFORE_S} s, t + {AFTER_S} s), and the new folder gets a frame at each note "
        f"and at each listed shot's cut, plus {REPORT_NAME}. Exit status: 0 all was written, 1 a "
        "frame or the report failed (what was written stays), 2 the command could not run "
        "(nothing was written).",
    )
    notes.add_argument(
        "--plan", type=Path, required=True, metavar="PLAN", help="conform plan of the master"
    )
    notes.add_argument(
        "--master", type=Path, required=True, metavar="FILE", help="master the notes were taken on"
    )
    notes.add_argument(
        "--notes",
        type=Path,
        required=True,
        metavar="FILE",
        help="one note per line: a time as SS, M:SS or H:MM:SS, then the text",
    )
    notes.add_argument(
        "--out", type=Path, required=True, metavar="DIR", help="new folder for frames and report"
    )
    # SUPPRESS keeps a -v given before the command, which the default here would overwrite.
    notes.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )


def execute_notes(
    args: argparse.Namespace, out: TextIO, err: TextIO, prog: str, mapper: NoteMapper | None = None
) -> int:
    """Maps the notes and writes the folder; `out` gets the summary, `err` what went wrong."""
    try:
        request = NotesRequest(args.plan, args.master, args.notes)
        mapper = mapper or NoteMapper.system()
        result = mapper.read(request)
        make_folder(args.out)
    except (ResolveError, ValueError, OSError) as error:
        return refuse(prog, err, error)
    try:
        mapper.write(result, args.out)
    except (ResolveError, OSError) as error:
        LOG.warning("notes stopped part way: %s", error)
        err.write(f"{prog}: {error}; what was written stays in {args.out}\n")
        return EXIT_FAILED
    out.write(describe(result, args.out))
    return 0
