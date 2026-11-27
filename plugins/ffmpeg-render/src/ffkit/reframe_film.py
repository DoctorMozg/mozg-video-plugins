"""Crop paths for every take of a film's manifest at another aspect: what `render --reframe` reads
to make an aspect version from the master's takes."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ffkit.errors import FfkitError
from ffkit.manifest import Manifest, Shot
from ffkit.reframe import write_new
from ffkit.reframe_track import Box, parse_box

LOG = logging.getLogger(__name__)

MAP_NAME = "reframe.json"
PRODUCT = "product"

# One take's crop path, from the take's file between two seconds, following the boxes if any.
Analyse = Callable[[Path, float, float | None, Sequence[Box]], dict[str, object]]


@dataclass(frozen=True)
class FilmReframeReport:
    paths: dict[str, Path]
    warnings: tuple[str, ...]


def parse_shot_box(text: str) -> tuple[str, Box]:
    """SHOT=T:X,Y,W,H: the box to follow in the take of one shot, at T seconds of its file."""
    shot_id, sep, box = text.partition("=")
    if not sep or not shot_id:
        raise FfkitError(f"a shot box is SHOT=T:X,Y,W,H, got {text!r}")
    return shot_id, parse_box(box)


class FilmReframer:
    """Analyses the take of every shot a manifest shows, over the stretch it shows."""

    def __init__(self, analyse: Analyse, boxes: Sequence[tuple[str, Box]] = ()) -> None:
        self._analyse = analyse
        self._boxes: dict[str, list[Box]] = {}
        for shot_id, box in boxes:
            self._boxes.setdefault(shot_id, []).append(box)

    def run(self, manifest: Manifest, out_dir: Path) -> FilmReframeReport:
        """Writes a crop path for each shot and the map of them into `out_dir`, never over a
        file; a box for a shot the manifest does not show is refused before any analysis."""
        shots = [shot for shot in manifest.shots if shot.usable]
        known = {shot.shot_id for shot in shots}
        stray = sorted(set(self._boxes) - known)
        if stray:
            raise FfkitError(f"--box names {', '.join(stray)}, no shot with a take in the manifest")
        target = out_dir / MAP_NAME
        if target.exists():
            raise FfkitError(f"{target} exists; ffkit never overwrites a file")
        out_dir.mkdir(parents=True, exist_ok=True)
        paths: dict[str, Path] = {}
        warnings = [warning for shot in shots if (warning := self._warning(shot)) is not None]
        for shot in shots:
            paths[shot.shot_id] = self._write(shot, out_dir)
        mapping: dict[str, object] = {shot_id: path.name for shot_id, path in paths.items()}
        write_new(target, mapping)
        LOG.info("reframe-film: %d crop paths in %s", len(paths), out_dir)
        return FilmReframeReport(paths, tuple(warnings))

    def _write(self, shot: Shot, out_dir: Path) -> Path:
        assert shot.file is not None
        start, end = shot.source_seconds or (0.0, None)
        document = self._analyse(shot.file, start, end, self._boxes.get(shot.shot_id, ()))
        path = out_dir / f"{shot.shot_id}.json"
        write_new(path, document)
        LOG.debug("shot %s: crop path of %s from %g s", shot.shot_id, shot.file.name, start)
        return path

    def _warning(self, shot: Shot) -> str | None:
        if PRODUCT not in shot.keep_in_frame or shot.shot_id in self._boxes:
            return None
        # No detector finds a product, so without a box the crop follows faces or motion.
        return (
            f"shot {shot.shot_id} keeps the product in frame and no --box names it; its crop "
            f"follows faces or motion; check it, or give --box {shot.shot_id}=T:X,Y,W,H"
        )
