"""The round reel: every shot in story order at its planned place, the song under it and the shot id
burnt in, cut by ffmpeg alone so a round of takes is watched before anything reaches Resolve."""

from __future__ import annotations

import itertools
import logging
import os
import shlex
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import get_args

from dvrkit.cli_io import claim, part_path, place, remove_own
from dvrkit.commands import BytesRunner, CommandError, run_captured
from dvrkit.conform_manifest import ManifestView, Shot, Status, Stem
from dvrkit.conform_values import TakeSound
from dvrkit.errors import ResolveError
from dvrkit.planned_layout import (
    OwnSound,
    PlannedLayout,
    Span,
    own_sound,
    planned_layout,
    stated_range,
)
from dvrkit.prepare_facts import picture_seconds, sound_seconds
from dvrkit.prepare_ffmpeg import FFMPEG, FfmpegError, timeout_for
from dvrkit.prepare_io import PrepareInputError, Prober
from dvrkit.prepare_model import shown
from dvrkit.prepare_select import Candidate, Selection
from dvrkit.prepare_title import TITLE_CODEC, TITLE_PIX_FMT, title_lines
from dvrkit.probe import MediaFacts, Rate
from dvrkit.report import capped, clipped
from dvrkit.testmedia_recipe import (
    DEFAULT_FONTS,
    MIN_FONT_PX,
    TITLE_COLOUR,
    FontPaths,
    TextLine,
    drawtext_filter,
)
from dvrkit.timecode import seconds_to_frames, to_timecode, whole_rate

LOG = logging.getLogger(__name__)

# Every status counts as placed, so no shot is skipped and an unbound one shows as a slate.
EVERY_STATUS: tuple[Status, ...] = get_args(Status)
REEL_STEM = "reel"
REEL_SUFFIX = ".mp4"
SONG_KIND = "music"
X264_PRESET = "veryfast"
X264_CRF = "23"
AUDIO_BITRATE = "192k"
SOUND_FORMAT = "aformat=sample_fmts=fltp:channel_layouts=stereo"
# The shot id sits at the top on a dark box, sized like a title on the shorter side, clear of
# captions; a box keeps it readable over a bright take.
BURN_EM = 0.06
BURN_TOP = 0.04
BURN_BOX = ":box=1:boxcolor=black@0.55:boxborderw={border}"
MAX_SHOWN = 3


@dataclass(frozen=True)
class Piece:
    """A stretch of the reel shown by one shot: its file from `start_s`, else a slate saying why;
    `muted` when its file has sound that the take-sound rule switches off, as the conform does."""

    shot_id: str
    span: Span
    file: Path | None = None
    start_s: float = 0.0
    sound: bool = False
    still: bool = False
    slate: str | None = None
    muted: bool = False


@dataclass(frozen=True)
class SongPart:
    """A music stem under the reel; `with_shot` names the shot it goes with, None for the song."""

    stem_id: str
    file: Path
    span: Span
    with_shot: str | None


@dataclass(frozen=True)
class Reel:
    """What the reel shows and plays, in frames counted at `fps` and played at `rate`."""

    fps: int
    rate: Rate
    size: tuple[int, int]
    audio_rate: int
    pieces: tuple[Piece, ...]
    music: tuple[SongPart, ...] = ()
    left_out: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.pieces:
            raise ValueError("a reel shows at least one piece")

    @property
    def length(self) -> int:
        return self.pieces[-1].span.end

    @property
    def has_song(self) -> bool:
        return any(part.with_shot is None for part in self.music)

    def seconds(self, frames: int) -> float:
        return frames * self.rate.den / self.rate.num

    def sample(self, frame: int) -> int:
        """The sample a frame starts on; pieces cut on these add up to the reel to the sample."""
        return round(frame * self.audio_rate * self.rate.den / self.rate.num)


def stretches(view: ManifestView, layout: PlannedLayout) -> list[tuple[str, Span]]:
    """Which shot shows where: the top insert over a frame, else the shot of the main line."""
    main = list(layout.shots.items())
    tops = [(shot.shot_id, layout.inserts[shot.shot_id]) for shot in view.inserts]
    edges = sorted({edge for _, span in main + tops for edge in (span.start, span.end)})
    found: list[tuple[str, Span]] = []
    for start, end in itertools.pairwise(edges):
        # Inserts are in stacking order, so the last one that covers the frame is on top.
        over = [shot_id for shot_id, span in tops if span.start <= start < span.end]
        owner = over[-1] if over else next(i for i, span in main if span.start <= start < span.end)
        if found and found[-1][0] == owner:
            found[-1] = (owner, Span(found[-1][1].start, end))
        else:
            found.append((owner, Span(start, end)))
    return found


@dataclass(frozen=True)
class _Round:
    """The bound files of one reel, the rates its frames are counted and played at, and which
    takes keep their own sound."""

    chosen: Mapping[str, Candidate]
    fps: int
    rate: Rate
    take_sound: TakeSound


class ReelPlanner:
    """Reads a checked manifest into the pieces and music of the reel; files are only probed."""

    def __init__(self, prober: Prober) -> None:
        self._prober = prober

    def plan(self, selection: Selection) -> Reel:
        view, rate = selection.view, selection.fps
        if view is None or rate is None:
            failed = [f"{each.code} at {each.path or '/'}" for each in selection.manifest_findings]
            reason = capped(failed, MAX_SHOWN) if failed else "nothing was read"
            raise PrepareInputError(f"the manifest fails its checks ({reason}), so no reel is cut")
        fps = whole_rate(view.project.timeline_fps)
        layout = planned_layout(view, fps, EVERY_STATUS)
        if layout.length == 0:
            raise PrepareInputError("the manifest has no shot on its main line, so no reel is cut")
        chosen = {each.key: each for each in selection.candidates if each.kind == "shot"}
        here = _Round(chosen, fps, rate, view.project.take_sound)
        shots = {shot.shot_id: shot for shot in view.shots}
        placed = {**layout.shots, **layout.inserts}
        pieces = tuple(
            self._piece(here, shots[owner], stretch, stretch.start - placed[owner].start)
            for owner, stretch in stretches(view, layout)
        )
        stems = {each.key: each.path for each in selection.candidates if each.kind == "stem"}
        music, left_out = self._music(view, layout, stems)
        LOG.info("reel: %d piece(s), %d music stem(s) under them", len(pieces), len(music))
        size = (view.project.width, view.project.height)
        return Reel(fps, rate, size, view.project.audio_rate, pieces, music, left_out)

    def _facts(self, path: Path) -> MediaFacts | str:
        try:
            return self._prober.probe(path)
        except (ResolveError, OSError) as error:
            return f"its file cannot be read ({error})"

    def _piece(self, here: _Round, shot: Shot, stretch: Span, into: int) -> Piece:
        """The piece of `shot` over `stretch`, which lies `into` frames after the shot starts."""
        candidate = here.chosen.get(shot.shot_id)
        # A held frame or a drawn card stands in for a take that is not there: a slate says so.
        if candidate is None or (candidate.made is not None and candidate.made.kind != "loop"):
            return Piece(shot.shot_id, stretch, slate=f"not bound: status {shot.status}")
        if candidate.made is not None:
            return Piece(shot.shot_id, stretch, file=candidate.path, still=True)
        facts = self._facts(candidate.path)
        if not isinstance(facts, str) and facts.kind != "video":
            facts = f"its file holds no picture ({facts.kind})"
        if isinstance(facts, str):
            LOG.warning("shot %s shows a slate: %s", shown(shot.shot_id), facts)
            return Piece(shot.shot_id, stretch, slate=facts)
        stated = stated_range(shot, here.fps)
        first = (0 if stated is None else stated[0]) + into
        start_s = first * here.rate.den / here.rate.num
        held = picture_seconds(facts)
        # A seek past the end gives no frame to hold, so the piece is a slate instead.
        if held is not None and start_s >= held:
            ends = f"its take ends at {held:.3f} s, before this piece starts at {start_s:.3f} s"
            LOG.warning("shot %s shows a slate: %s", shown(shot.shot_id), ends)
            return Piece(shot.shot_id, stretch, slate=ends)
        # The conform mutes main-line takes only; an insert's sound follows its insert_sound.
        own = OwnSound() if shot.is_insert else own_sound(shot, here.take_sound)
        heard = facts.audio is not None
        return Piece(
            shot.shot_id,
            stretch,
            file=candidate.path,
            start_s=start_s,
            sound=heard and not own.muted,
            muted=heard and own.muted,
        )

    def _music(
        self, view: ManifestView, layout: PlannedLayout, files: Mapping[str, Path]
    ) -> tuple[tuple[SongPart, ...], tuple[str, ...]]:
        """Every usable music stem at its planned place; one that cannot play is named."""
        parts: list[SongPart] = []
        left_out: list[str] = []
        for stem in view.stems:
            path = files.get(stem.stem_id)
            if stem.kind != SONG_KIND or path is None:
                continue
            span = self._music_span(stem, path, layout)
            if isinstance(span, str):
                LOG.warning("music %s is left out of the reel: %s", shown(stem.stem_id), span)
                left_out.append(f"music {stem.stem_id}: {span}")
                continue
            parts.append(SongPart(stem.stem_id, path, span, stem.shot_id))
        return tuple(parts), tuple(left_out)

    def _music_span(self, stem: Stem, path: Path, layout: PlannedLayout) -> Span | str:
        """Where a music stem sounds on the reel, else why it does not."""
        facts = self._facts(path)
        if isinstance(facts, str):
            return facts
        seconds = sound_seconds(facts)
        if facts.audio is None or seconds is None:
            return "its file has no sound"
        laid = layout.stem_pieces(stem, max(1, seconds_to_frames(seconds, layout.fps)))
        if not laid:
            return "it starts past the end of the reel"
        # The reel plays a song from the start of its file, in one piece.
        if len(laid) > 1:
            return f"it is laid in {len(laid)} runs of its scenes, and the reel plays it in one"
        if laid[0].source_in:
            return "its lead is cut at frame 0, and the reel plays it from the start of its file"
        return Span(laid[0].start, laid[0].end)


def _burn(shot_id: str, size: tuple[int, int], fonts: FontPaths) -> str:
    width, height = size
    font_px = max(MIN_FONT_PX, round(BURN_EM * min(width, 1.3 * height)))
    line = TextLine(shot_id, True, font_px, round(BURN_TOP * height), TITLE_COLOUR, 1.0)
    return drawtext_filter(line, fonts) + BURN_BOX.format(border=max(1, font_px // 4))


def _picture(reel: Reel, piece: Piece, source: str, fonts: FontPaths) -> str:
    """The chain from `source` to exactly the frames of the piece in the reel's size and rate."""
    width, height = reel.size
    frames = piece.span.end - piece.span.start
    exact = f"trim=end_frame={frames},setpts=PTS-STARTPTS"
    if piece.slate is not None:
        lines = title_lines(f"{piece.shot_id}\n{piece.slate}", reel.size)
        return ",".join([f"{source}setsar=1", exact, *(drawtext_filter(x, fonts) for x in lines)])
    fit = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    )
    # A take shorter than its window holds its last frame, so a piece is as long as planned.
    held = f"tpad=stop_mode=clone:stop_duration={reel.seconds(frames):.6f}"
    timed = f"{source}setpts=PTS-STARTPTS,fps={reel.rate.text}"
    return ",".join([timed, fit, held, exact, _burn(piece.shot_id, reel.size, fonts)])


class _Command:
    """The inputs and filter chains of one ffmpeg run, numbered in the order they are added."""

    def __init__(self) -> None:
        self.inputs: list[str] = []
        self.chains: list[str] = []
        self._count = 0

    def add_input(self, path: Path, *options: str) -> int:
        self.inputs += [*options, "-i", str(path)]
        self._count += 1
        return self._count - 1


def _add_piece(command: _Command, reel: Reel, index: int, fonts: FontPaths) -> None:
    piece = reel.pieces[index]
    # One frame more than the piece, so a seek that lands late never leaves it short.
    seconds = f"{reel.seconds(piece.span.end - piece.span.start + 1):.6f}"
    number: int | None = None
    if piece.file is None:
        width, height = reel.size
        source = f"color=c=black:s={width}x{height}:r={reel.rate.text}:d={seconds},"
    elif piece.still:
        looped = ("-loop", "1", "-framerate", reel.rate.text, "-t", seconds)
        number = command.add_input(piece.file, *looped)
        source = f"[{number}:v:0]"
    else:
        number = command.add_input(piece.file, "-ss", f"{piece.start_s:.6f}", "-t", seconds)
        source = f"[{number}:v:0]"
    command.chains.append(
        f"{_picture(reel, piece, source, fonts)},format={TITLE_PIX_FMT}[v{index}]"
    )
    samples = reel.sample(piece.span.end) - reel.sample(piece.span.start)
    if piece.sound and number is not None:
        sound = f"[{number}:a:0]asetpts=PTS-STARTPTS,aresample={reel.audio_rate}"
    else:
        sound = f"anullsrc=r={reel.audio_rate}:cl=stereo"
    exact = f"apad=whole_len={samples},atrim=end_sample={samples}"
    command.chains.append(f"{sound},{SOUND_FORMAT},{exact}[a{index}]")


def _add_music(command: _Command, reel: Reel) -> str:
    """Lays the music under the sound of the takes; the label of what the reel plays."""
    if not reel.music:
        return "[takes]"
    labels: list[str] = []
    for index, part in enumerate(reel.music):
        number = command.add_input(part.file)
        start = reel.sample(part.span.start)
        length = reel.sample(part.span.end) - start
        fitted = f"aresample={reel.audio_rate},{SOUND_FORMAT},atrim=end_sample={length}"
        command.chains.append(f"[{number}:a:0]{fitted},adelay=delays={start}S:all=1[m{index}]")
        labels.append(f"[m{index}]")
    # normalize=0 sums the sounds as they are; amix would otherwise lower each by the count.
    mixed = f"amix=inputs={len(labels) + 1}:duration=first:normalize=0"
    command.chains.append(f"[takes]{''.join(labels)}{mixed}[mix]")
    return "[mix]"


def reel_argv(
    reel: Reel, out: Path, fonts: FontPaths = DEFAULT_FONTS, program: str = FFMPEG
) -> list[str]:
    """The one ffmpeg command that cuts the reel into `out`, an MP4 of H.264 and AAC."""
    command = _Command()
    for index in range(len(reel.pieces)):
        _add_piece(command, reel, index, fonts)
    pairs = "".join(f"[v{index}][a{index}]" for index in range(len(reel.pieces)))
    command.chains.append(f"{pairs}concat=n={len(reel.pieces)}:v=1:a=1[picture][takes]")
    sound = _add_music(command, reel)
    video = ["-c:v", TITLE_CODEC, "-preset", X264_PRESET, "-crf", X264_CRF]
    audio = ["-c:a", "aac", "-b:a", AUDIO_BITRATE, "-ar", str(reel.audio_rate)]
    # Phone footage carries its place in its tags, and a reel is passed around: none are kept.
    tags = ["-map_metadata", "-1", "-movflags", "+faststart"]
    # The `.part` was claimed by this run, so -y overwrites only what the run made itself.
    head = [program, "-nostdin", "-hide_banner", "-v", "error", "-y", *command.inputs]
    graph = ["-filter_complex", ";".join(command.chains), "-map", "[picture]", "-map", sound]
    encode = [*video, "-pix_fmt", TITLE_PIX_FMT, *audio, *tags, "-f", "mp4", str(out)]
    return [*head, *graph, *encode]


def write_reel(
    reel: Reel, target: Path, run: BytesRunner = subprocess.run, fonts: FontPaths = DEFAULT_FONTS
) -> None:
    """Cuts the reel into a `.part` this run claims and gives it the name `target` only when whole;
    a file already at `target` is never replaced."""
    if not isinstance(reel, Reel):
        raise ValueError(f"reel must be a Reel, got {type(reel).__name__}")
    if target.suffix != REEL_SUFFIX:
        raise PrepareInputError(f"the reel is an MP4, so its name ends in .mp4: {shown(target)}")
    if os.path.lexists(target):
        raise PrepareInputError(
            f"{shown(target)} already exists; dvr-prepare never overwrites a file"
        )
    # The resolve/ folder of a film is made by the first tool that writes into it.
    target.parent.mkdir(parents=True, exist_ok=True)
    part = part_path(target)
    try:
        claim(part)
    except FileExistsError:
        raise PrepareInputError(
            f"{shown(part)} exists: another run may be cutting this reel"
        ) from None
    argv = reel_argv(reel, part, fonts)
    limit = timeout_for(reel.seconds(reel.length))
    LOG.info("cutting the reel into %s (time limit %g s)", shown(target), limit)
    LOG.debug("running %s", shlex.join(argv))
    try:
        run_captured(argv, limit, run)
    except CommandError as error:
        remove_own(part)
        LOG.warning("the reel was not cut: %s", error)
        raise FfmpegError(clipped(f"ffmpeg could not cut the reel ({error})")) from error
    place(part, target)


def _what(piece: Piece) -> str:
    if piece.slate is not None or piece.file is None:
        return f"slate: {piece.slate}"
    if piece.still:
        return f"{shown(piece.file.name)}, a still"
    sound = "" if piece.sound else ", own sound muted" if piece.muted else ", no sound"
    return f"{shown(piece.file.name)} from {piece.start_s:.3f} s{sound}"


def reel_text(reel: Reel, target: Path) -> str:
    """The result as a person reads it; the first line names the reel."""
    fps = reel.fps
    lines = [f"reel: {shown(target)}"]
    for piece in reel.pieces:
        frames = piece.span.end - piece.span.start
        at = to_timecode(piece.span.start, fps)
        lines.append(f"  {at}  {piece.shot_id}  {frames} frames  {_what(piece)}")
    for part in reel.music:
        role = "song" if part.with_shot is None else f"music with {part.with_shot}"
        at = to_timecode(part.span.start, fps)
        lines.append(f"  {at}  {role} {part.stem_id}  {part.span.end - part.span.start} frames")
    lines += [f"  left out {each}" for each in reel.left_out]
    if not reel.has_song:
        lines.append(
            "no song: the manifest has no usable music stem outside a shot, so the reel plays "
            "the sound of the takes"
        )
    slates = sum(piece.slate is not None for piece in reel.pieces)
    rate = str(reel.rate.num) if reel.rate.den == 1 else reel.rate.text
    length = f"{to_timecode(reel.length, fps)} ({reel.length} frames at {rate} fps)"
    lines.append(f"pieces: {len(reel.pieces)}, slates: {slates}, length: {length}")
    return "\n".join(lines) + "\n"
