"""The `ffkit music` command: search, get, add, used, fit and check-plan."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from ffkit import music_openverse as openverse
from ffkit.errors import MusicError
from ffkit.music_licence import LICENCES, USES, MusicShelf, TrackSource
from ffkit.probe import FfprobeProber
from ffkit.songgrid import load_song_grid
from ffkit.weights import file_sha256

EXIT_OK = 0
EXIT_FAILED = 1
DEFAULT_FOLDER = Path("music")


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    music = commands.add_parser("music", help="find, add and check a background track")
    actions = music.add_subparsers(dest="music_command", required=True)

    def with_use(command: argparse.ArgumentParser) -> None:
        command.add_argument(
            "--use",
            choices=USES,
            required=True,
            help="commercial: a monetised or brand account; personal: also allows NC",
        )

    def with_folder(command: argparse.ArgumentParser) -> None:
        command.add_argument(
            "--music-dir", type=Path, default=DEFAULT_FOLDER, help="folder of tracks and licence "
            "records (default: %(default)s)"
        )  # fmt: skip

    search = actions.add_parser("search", help="search Openverse anonymously")
    search.add_argument(
        "--mood",
        help="mood words, e.g. 'upbeat bright': up to three, each asked on its own and merged",
    )
    search.add_argument("--query", help="any other search words")
    with_use(search)
    search.add_argument("--min-seconds", type=float, default=30.0, help="shortest track")
    search.add_argument("--max-seconds", type=float, help="longest track")
    search.add_argument("--instrumental", action="store_true", help="only tracks tagged so")
    search.add_argument(
        "--category", default="music", help="Openverse category, or any (default: %(default)s)"
    )
    search.add_argument("--limit", type=int, default=20, help="tracks to keep (default: 20)")
    search.add_argument("--out", type=Path, required=True, help="the results file to write (new)")

    get = actions.add_parser("get", help="download an Openverse result and write its record")
    get.add_argument("result_id", help="the id from a search")
    with_use(get)
    with_folder(get)

    add = actions.add_parser("add", help="record a track downloaded by hand")
    add.add_argument("file", type=Path, help="the downloaded track; it is copied, not moved")
    add.add_argument("--source-url", required=True, help="the page the track was taken from")
    add.add_argument("--licence", choices=LICENCES, required=True)
    with_use(add)
    with_folder(add)
    add.add_argument("--licence-version", default="", help="e.g. 4.0")
    add.add_argument("--licence-url", default="", help="the licence text or terms page")
    add.add_argument("--credit", default="", help="the exact credit line the provider asks for")
    add.add_argument("--certificate", type=Path, help="licence certificate, AdKey or credit code")
    add.add_argument("--track-id", default="", help="the provider's id of the track")
    add.add_argument("--provider", default="", help="e.g. mixkit, incompetech")
    add.add_argument("--title", help="default: the file name")
    add.add_argument("--artist", default="")
    add.add_argument("--content-id", choices=("yes", "no"), help="registered for Content ID?")

    used = actions.add_parser("used", help="note a video and platform the track went into")
    used.add_argument("record", type=Path, help="the NAME.licence.json file")
    used.add_argument("--video", required=True)
    used.add_argument("--platform", required=True)

    fit = actions.add_parser("fit", help="check a track against the length of the cut")
    fit.add_argument("file", type=Path)
    fit.add_argument("--length", type=float, required=True, help="seconds of the cut")
    fit.add_argument("--beats", type=Path, help="song analysis from `ffkit beats`")
    fit.add_argument(
        "--drop-at",
        type=float,
        help="reel second the track's main drop should land on: proposes the bed's in point",
    )

    check = actions.add_parser(
        "check-plan",
        help="measure generated beds against the composition plan they were made from",
        description="Measures each bed against the request that dvr-music-plan writes: tempo "
        "against --bpm, how steady the beat is, the level of every section, the strongest hit at "
        "each section start and the loudness. A bed that is silent, too short for four beats, "
        "without a steady beat or shorter than the plan by more than 0.125 s is reported and "
        "skipped; the others are still measured. Every threshold is a heuristic. Exit status: "
        "0 every file measured, 1 some file could not be.",
    )
    check.add_argument("files", nargs="+", type=Path, help="music files to measure")
    check.add_argument(
        "--plan", type=Path, required=True, help="request JSON with composition_plan"
    )
    check.add_argument("--bpm", type=float, required=True, help="tempo asked for, beats a minute")
    check.add_argument(
        "--beats",
        type=Path,
        help="song analysis from `ffkit beats` of the one file given; its downbeats place the bars",
    )
    check.add_argument("--json", type=Path, help="also write the raw numbers here (new file)")


def _search(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    if not (args.mood or args.query):
        raise MusicError("name what to look for with --mood or --query")
    query = openverse.SearchQuery(
        text=args.query or "",
        mood=args.mood or "",
        use=args.use,
        min_s=args.min_seconds,
        max_s=args.max_seconds,
        instrumental=args.instrumental,
        category=args.category,
        limit=args.limit,
    )
    tracks = openverse.Openverse().search(query)
    openverse.write_results(args.out, query, tracks)
    for track in tracks:
        rate = f"{track.bit_rate // 1000} kbps" if track.bit_rate else "bit rate unknown"
        out.write(
            f"{track.track_id}  {track.duration_s:5.0f} s  {track.licence} {track.licence_version}"
            f"  {track.provider}  {rate}  get: {track.get_note}  {track.title} - {track.creator}\n"
        )
    err.write(f"ffkit: {len(tracks)} track(s) for {args.use} use\n")
    out.write(f"{args.out}\nNote: {openverse.NOTE}\n")
    return EXIT_OK


def _get(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    shelf = MusicShelf(args.music_dir, FfprobeProber())
    record = openverse.Openverse().get(args.result_id, args.use, shelf)
    out.write(f"{record}\nNote: {openverse.NOTE}\n")
    return EXIT_OK


def _add(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    source = TrackSource(
        provider=args.provider,
        page_url=args.source_url,
        track_id=args.track_id,
        provider_id=args.track_id,
        title=args.title or args.file.stem,
        artist=args.artist,
        licence=args.licence,
        licence_version=args.licence_version,
        licence_url=args.licence_url,
        credit=args.credit,
        certificate=args.certificate,
        content_id=None if args.content_id is None else args.content_id == "yes",
    )
    record = MusicShelf(args.music_dir, FfprobeProber()).admit(args.file, source, args.use)
    out.write(f"{record}\n")
    return EXIT_OK


def _used(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    MusicShelf(args.record.parent, FfprobeProber()).note_use(args.record, args.video, args.platform)
    out.write(f"{args.record}\n")
    return EXIT_OK


def _fit(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    from ffkit.music_fit import MusicFit  # numpy is only needed by this subcommand

    for line in MusicFit(FfprobeProber()).check(args.file, args.length, args.beats, args.drop_at):
        out.write(line + "\n")
    return EXIT_OK


def _beats_of(beats_file: Path, song: Path) -> tuple[float, ...]:
    grid = load_song_grid(beats_file)
    if grid.song_sha256 != file_sha256(song):
        raise MusicError(f"{beats_file} was made from another song than {song}: the sha256 differs")
    return grid.downbeats_s


def _check_plan(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    from ffkit import musiccheck as checking  # numpy is only needed by this subcommand

    if args.beats is not None and len(args.files) != 1:
        raise MusicError(f"--beats belongs to one song, got {len(args.files)} files")
    if args.json is not None and args.json.exists():
        raise MusicError(f"{args.json} exists; ffkit never overwrites, name a new file")
    bpm = checking.require_bpm(args.bpm)
    spans = checking.read_plan(args.plan)
    downbeats = None if args.beats is None else _beats_of(args.beats, args.files[0])
    reports: list[checking.Analysis] = []
    skipped = 0
    for path in args.files:
        try:
            reports.append(checking.check_file(path, spans, bpm, downbeats))
        except checking.PlanCheckError as error:
            # This file is at fault, not the call, so the other files are still measured.
            err.write(f"ffkit: {error}\n")
            skipped += 1
    if reports and args.json is not None:
        checking.write_json(args.json, reports)
    if reports:
        out.write("\n\n".join(checking.format_report(each) for each in reports) + "\n")
    return EXIT_FAILED if skipped else EXIT_OK


ACTIONS = {
    "search": _search,
    "get": _get,
    "add": _add,
    "used": _used,
    "fit": _fit,
    "check-plan": _check_plan,
}


def run(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    return ACTIONS[args.music_command](args, out, err)
