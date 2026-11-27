"""The `ffkit beatfit` run: reads the files, fits, and writes the new manifest and effects file
without touching the old ones."""

from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ffkit import beatfit as fitting
from ffkit import beats as beating
from ffkit.beatdefaults import FitOptions
from ffkit.errors import FfkitError
from ffkit.manifest import load_manifest
from ffkit.probe import Prober
from ffkit.songgrid import MAKE_BEATS, GridError, Scan, SongGrid, load_scan, load_song_grid
from ffkit.timecode import whole_rate

LOG = logging.getLogger(__name__)


def _write_new(path: Path, document: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(document, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    except FileExistsError as error:
        raise FfkitError(f"{path} exists; ffkit never overwrites, name a new file") from error


def _grid(paths: list[Path] | None, lines: list[str]) -> SongGrid:
    if not paths:
        raise GridError(
            f"beatfit needs the beats of the song: make a file with `{MAKE_BEATS}` and pass "
            "it with --beats"
        )
    grids = [load_song_grid(path) for path in paths]
    lines.append(f"beats from {grids[0].path} ({grids[0].tool})")
    for extra in grids[1:]:
        lines.append(f"also given, not used: {extra.path} ({extra.tool})")
    return grids[0]


def _scans(paths: list[Path]) -> dict[Path, Scan]:
    found: dict[Path, Scan] = {}
    for path in paths:
        scan = load_scan(path)
        found[scan.source.resolve()] = scan
    return found


def _energy(grid: SongGrid, song: Path | None, lines: list[str]) -> fitting.Energy | None:
    audio = song or grid.song_file
    if audio is None or not audio.is_file():
        return None
    try:
        sound = beating.decode(audio)
        return fitting.bar_energy(sound, beating.RATE, grid.downbeats_s)
    except FfkitError as error:
        lines.append(f"the song's energy could not be read: {error}")
        return None


def _restate_paths(document: dict[str, Any], source: Path, out: Path) -> None:
    """Keeps relative file paths pointing at the same media when the new manifest lies in
    another folder: media_root and film_folder are restated from there."""
    if source.parent.resolve() == out.parent.resolve():
        return
    project = document.setdefault("project", {})
    root = project.get("media_root")
    base = (source.parent / root).resolve() if root else source.parent.resolve()
    project["media_root"] = os.path.relpath(base, out.parent.resolve())
    if "film_folder" in document:
        film = (source.parent / str(document["film_folder"])).resolve()
        document["film_folder"] = os.path.relpath(film, out.parent.resolve())


def run_beatfit(args: argparse.Namespace, prober: Prober) -> list[str]:
    """Fits the manifest and writes the new files; the lines to tell the person."""
    lines: list[str] = []
    grid = _grid(args.beats, lines)
    manifest = load_manifest(args.manifest)
    fps = whole_rate(manifest.project.fps)
    if args.out.exists() or (args.effects_out and args.effects_out.exists()):
        raise FfkitError("an output file exists; ffkit never overwrites, name a new file")
    clips = fitting.clips_of(manifest, prober)
    if args.offset is None:
        offset, why = fitting.song_offset(manifest)
    else:
        offset, why = args.offset, "from --offset"
    lines.append(f"the song starts {offset:.3f} s into the film ({why})")
    energy = None if args.no_pace else _energy(grid, args.song, lines)
    fitter = fitting.BeatFitter(
        fps,
        grid,
        offset,
        _scans(args.scan),
        energy,
        FitOptions(within_frames=args.within, land_frames=args.land_within, pace=not args.no_pace),
    )
    fitted = fitter.fit(clips)
    document = json.loads(args.manifest.read_text(encoding="utf-8"))
    changed = fitting.rewrite_document(document, clips, list(fitted.clips), fps)
    document["manifest_id"] = f"{document['manifest_id']}-beatfit"
    document["created_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    _restate_paths(document, args.manifest, args.out)
    _write_new(args.out, document)
    if args.effects_out:
        _write_new(args.effects_out, fitting.retime_selection(fitted.ramps))
    snapped = sum(1 for move in fitted.report.moves if move.kind == "snap")
    lines += fitted.report.lines()
    lines.append(
        f"{snapped} cut(s) on a beat, {len(changed)} window(s) changed, "
        f"{len(fitted.ramps)} ramp(s); "
        f"wrote {args.out}"
    )
    return lines
