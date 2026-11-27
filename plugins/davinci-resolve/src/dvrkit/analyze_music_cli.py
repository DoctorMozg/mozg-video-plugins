"""The dvr-analyze-music command line: maps where a song's voice sings and carries over the beats
that `ffkit beats` wrote. The check of a bed against its plan is `ffkit music check-plan`."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from dvrkit.cli import configure_logging, refuse
from dvrkit.errors import ResolveError
from dvrkit.plugin_info import writer_name
from dvrkit.song_analysis import (
    BeatGrid,
    HitMap,
    SongAnalysis,
    Tool,
    VocalMap,
    read_beats_file,
    write_song_analysis,
)
from dvrkit.transcribe import require_media, require_new_file
from dvrkit.vocal_activity import (
    BELOW_LOUD_DB,
    FLOOR_DBFS,
    LOCAL_BELOW_DB,
    LOCAL_REACH_S,
    MERGE_GAP_S,
    MIN_SPAN_S,
)
from dvrkit.vocals import (
    REFUSED_MODELS,
    SEPARATION_MODEL,
    DemucsSeparator,
    SeparatorFactory,
    StereoDecoder,
    Vocals,
    separated_vocals,
    supplied_vocals,
)

logger = logging.getLogger(__name__)

PROG = "dvr-analyze-music"
VOCAL_RULE = "dvrkit vocal intervals"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Maps where the voice of one song sings, heard in the vocal stem given "
        f"with --stem, or in one that {SEPARATION_MODEL} draws from the song with --separate "
        f"into the new WAV --vocal-out. A span of voice is within {BELOW_LOUD_DB:g} dB of the "
        f"95th percentile of the stem's level, within {LOCAL_BELOW_DB:g} dB of that of the "
        f"{LOCAL_REACH_S:g} s either side and above {FLOOR_DBFS:g} dBFS; pauses up to "
        f"{MERGE_GAP_S:g} s are joined and spans under {MIN_SPAN_S:g} s dropped (measured on one "
        "song, UNTESTED beyond it). "
        "With --beats FILE it adds the beats, downbeats and hits that `ffkit beats` wrote for "
        "that song (the ffmpeg-render plugin measures them; nothing here does). "
        "--out writes what --vocals and --beats hold as a song analysis, checked against "
        "its contract first. A bed measured against its composition plan is "
        "`ffkit music check-plan`. "
        "Nothing is overwritten. "
        "Exit status: 0 the song was mapped, 2 the call failed and nothing was reported.",
    )
    parser.add_argument("song", type=Path, help="the song to map")
    parser.add_argument(
        "--vocals", action="store_true", help="map where the voice of the one song given sings"
    )
    parser.add_argument("--stem", type=Path, help="the song's vocal stem, which --vocals hears")
    parser.add_argument(
        "--separate",
        nargs="?",
        const=SEPARATION_MODEL,
        metavar="MODEL",
        help=f"draw the vocal from the song with {SEPARATION_MODEL}, from the weights cache, "
        f"when no stem is given; {', '.join(REFUSED_MODELS)} is refused",
    )
    parser.add_argument(
        "--vocal-out", type=Path, help="the separated vocal WAV to write; must not exist"
    )
    parser.add_argument(
        "--beats",
        type=Path,
        metavar="FILE",
        help="the beats file `ffkit beats SONG --out FILE` wrote for the one song given; it must "
        "have been made from that song",
    )
    parser.add_argument(
        "--out",
        type=Path,
        metavar="FILE",
        help="write the song analysis of --vocals and --beats here; must not exist",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step to stderr")
    return parser


def _usage_problem(args: argparse.Namespace) -> str | None:
    vocal_options = (args.stem, args.separate, args.vocal_out)
    if not args.vocals and any(option is not None for option in vocal_options):
        return "--stem, --separate and --vocal-out go with --vocals"
    named = [path for path in (args.vocal_out, args.out) if path is not None]
    if len(set(named)) < len(named):
        return "--vocal-out and --out must name different files"
    if not (args.vocals or args.beats is not None):
        return "name what to map: --vocals, or --beats FILE"
    if not args.vocals:
        return None
    if (args.stem is None) == (args.separate is None):
        return (
            "--vocals needs one vocal: the song's stem with --stem FILE, or --separate to draw "
            f"one from the song with {SEPARATION_MODEL}"
        )
    if args.stem is not None and args.vocal_out is not None:
        return "--vocal-out names the WAV of a separation; a --stem is not written"
    if args.separate is not None and args.vocal_out is None:
        return "--separate writes the vocal it draws: name the new WAV with --vocal-out"
    return None


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """The arguments, with a combination that cannot run refused as a usage mistake."""
    parser = build_parser()
    args = parser.parse_args(argv)
    problem = _usage_problem(args)
    if problem is not None:
        parser.error(problem)
    return args


def _check_call(args: argparse.Namespace) -> None:
    """Every refusal that needs no analysis, which takes seconds, comes first."""
    for new in (args.vocal_out, args.out):
        if new is not None:
            require_new_file(new)
    for path in [args.song, *([] if args.stem is None else [args.stem])]:
        require_media(path)


def _measure_song(
    args: argparse.Namespace, separator: SeparatorFactory
) -> tuple[Vocals | None, BeatGrid | None, HitMap | None]:
    """The voice of the one song, and its bars and hits from the file `ffkit beats` wrote; the
    separation model is ready before the first thing runs."""
    separating = None if args.separate is None else separator(args.separate)
    decoder = StereoDecoder()
    song = args.song
    vocals = None
    if separating is not None:
        vocals = separated_vocals(song, args.vocal_out, decoder, separating)
    elif args.vocals:
        vocals = supplied_vocals(args.stem, decoder)
    grid, hits = (None, None) if args.beats is None else read_beats_file(args.beats, song)
    return vocals, grid, hits


def _own_rule(name: str) -> Tool:
    writer = writer_name()
    if writer is None:
        raise ValueError(
            f"the plugin version cannot be read, so --out cannot name the rule {name!r}"
        )
    return Tool(name, writer.rpartition(" ")[2])


def write_song(
    path: Path,
    song: Path,
    vocals: Vocals | None,
    grid: BeatGrid | None,
    hits: HitMap | None = None,
) -> None:
    """Writes what was found in `song` as a new song-analysis file, checked against its contract."""
    vocal_map = None
    if vocals is not None:
        spans = tuple((span.from_s, span.to_s) for span in vocals.activity.spans)
        vocal_map = VocalMap(vocals.source, spans, _own_rule(VOCAL_RULE), vocals.separation)
    write_song_analysis(SongAnalysis.of_song(song, vocal_map, grid, hits), path)


def format_vocals(song: Path, vocals: Vocals) -> str:
    """Where the voice sings, the file it was heard in, and the two levels that decided."""
    found = vocals.activity
    spans = ", ".join(f"{span.from_s:.3f}-{span.to_s:.3f}" for span in found.spans) or "none"
    heard = "the stem" if vocals.source == "stem" else f"a separation by {SEPARATION_MODEL}"
    return (
        f"{song}: vocal activity heard in {vocals.stem} ({heard})\n"
        f"  spans     {len(found.spans)}: {spans} s\n"
        f"  levels    loud voice {found.loud_db:.1f} dB, threshold {found.threshold_db:.1f} dB "
        f"and {LOCAL_BELOW_DB:g} dB under the loud voice of the {LOCAL_REACH_S:g} s either side "
        "(rule measured on one song)"
    )


def format_beats(song: Path, grid: BeatGrid, hits: HitMap | None) -> str:
    """The beats and downbeats that were read, the tool that found them, and the hits."""
    beats, bars = grid.beats_s, grid.downbeats_s
    chosen = "none" if hits is None else f"{len(hits.hits_s)} of {len(bars)} bars"
    return (
        f"{song}: beats read from {grid.model.name} {grid.model.version}\n"
        f"  beats     {len(beats)}, from {beats[0]:.3f} to {beats[-1]:.3f} s\n"
        f"  downbeats {len(bars)}: {', '.join(f'{time:.3f}' for time in bars)} s\n"
        f"  hits      {chosen}"
    )


def execute(
    args: argparse.Namespace,
    out: TextIO,
    err: TextIO,
    separator: SeparatorFactory = DemucsSeparator.cached,
) -> int:
    """Maps the song; the report goes to `out`, the reason the call failed to `err`.
    `separator` builds its model only when --separate asks."""
    try:
        _check_call(args)
        vocals, grid, hits = _measure_song(args, separator)
        # Written before anything is printed, so status 2 always means an empty stdout.
        if args.out is not None:
            write_song(args.out, args.song, vocals, grid, hits)
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)
    reports = [] if vocals is None else [format_vocals(args.song, vocals)]
    reports += [] if grid is None else [format_beats(args.song, grid, hits)]
    reports += [] if args.out is None else [f"wrote the song analysis to {args.out}"]
    out.write("\n\n".join(reports) + "\n")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging(args.verbose)
    return execute(args, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
