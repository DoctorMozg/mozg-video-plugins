"""Shot matching: for each scene, the colour of every ungraded take is moved towards a hero shot's
by a Reinhard transfer, baked into one .cube per shot, and a grades file that `ffkit render
--grades` reads lays the match first and the look after it."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ffkit.colour import DEFAULT_STRENGTH, LabStats, ReinhardTransfer, delta_e, lab_stats
from ffkit.cube import DEFAULT_SIZE, cube_text, write_cube
from ffkit.errors import FfkitError
from ffkit.manifest import Manifest
from ffkit.plan import Piece, RenderPlan
from ffkit.sampling import FrameSampler

LOG = logging.getLogger(__name__)

# Frames sampled across each take's window.
SAMPLE_FRAMES = 5
MATCH_FOLDER = "match"
GRADES_FILE = "grades.json"


@dataclass(frozen=True)
class ShotMatch:
    """What was done for one shot: the file written for it, and the distance of its mean colour
    from the hero's before and as the transfer predicts it afterwards (CIE76)."""

    shot_id: str
    scene_id: str
    hero_id: str
    cube: Path | None
    delta_before: float
    delta_after: float


def choose_heroes(scenes: Mapping[str, Sequence[str]], hero: str | None) -> dict[str, str]:
    """The hero of each scene: its first shot, or `hero` in the scene that holds it."""
    if hero is not None and not any(hero in shots for shots in scenes.values()):
        raise FfkitError(f"hero {hero} is not an ungraded take of the film")
    chosen: dict[str, str] = {}
    for scene, shots in scenes.items():
        if shots:
            chosen[scene] = hero if hero is not None and hero in shots else shots[0]
    return chosen


def plan_transfers(
    stats: Mapping[str, LabStats], hero_id: str, shots: Sequence[str], strength: float
) -> dict[str, ReinhardTransfer]:
    """A transfer from each shot but the hero to the hero's colour."""
    return {
        shot: ReinhardTransfer.between(stats[shot], stats[hero_id], strength)
        for shot in shots
        if shot != hero_id
    }


def _candidates(plan: RenderPlan, manifest: Manifest) -> list[Piece]:
    graded = {shot.shot_id for shot in manifest.shots if shot.graded}
    pieces = [*plan.pieces, *(overlay.piece for overlay in plan.overlays)]
    found: dict[str, Piece] = {}
    for piece in pieces:
        usable = piece.kind in ("take", "still") and not piece.freeze and piece.source is not None
        if usable and piece.shot_id not in graded:
            found.setdefault(piece.shot_id, piece)
    return list(found.values())


class ShotMatcher:
    """Samples the takes of a plan, matches each scene to its hero, writes cubes and grades."""

    def __init__(
        self,
        sampler: FrameSampler,
        strength: float = DEFAULT_STRENGTH,
        size: int = DEFAULT_SIZE,
    ) -> None:
        self._sampler = sampler
        self._strength = strength
        self._size = size

    def _stats(self, plan: RenderPlan, piece: Piece) -> LabStats:
        assert piece.source is not None
        length = float(piece.frames / plan.rate)
        known = piece.source.duration_s
        if known is not None and not piece.source.is_image:
            length = max(1 / float(plan.rate), min(length, known - piece.seek_s))
        frames = self._sampler.take_frames(piece.source, piece.seek_s, length, SAMPLE_FRAMES)
        stats = lab_stats(pixel for frame in frames for pixel in frame)
        if not stats.skin_excluded:
            LOG.warning("shot %s is nearly all skin tones: its statistics keep them", piece.shot_id)
        return stats

    def match(
        self,
        plan: RenderPlan,
        manifest: Manifest,
        out: Path,
        *,
        hero: str | None,
        look: Path | None,
    ) -> list[ShotMatch]:
        """Writes `out/match/<shot>.cube` and `out/grades.json`; nothing existing is replaced."""
        pieces = _candidates(plan, manifest)
        scenes: dict[str, list[str]] = {}
        for piece in pieces:
            scenes.setdefault(piece.scene_id, []).append(piece.shot_id)
        heroes = choose_heroes(scenes, hero)
        stats = {piece.shot_id: self._stats(plan, piece) for piece in pieces}
        look = look or (
            manifest.project.look.file
            if manifest.project.look and manifest.project.look.kind == "lut"
            else None
        )
        grades: dict[str, dict[str, list[str]]] = {}
        report: list[ShotMatch] = []
        for scene, shots in scenes.items():
            hero_id = heroes[scene]
            transfers = plan_transfers(stats, hero_id, shots, self._strength)
            for shot in shots:
                transfer = transfers.get(shot)
                cube = None
                cubes: list[str] = []
                if transfer is not None:
                    cube = out / MATCH_FOLDER / f"{shot}.cube"
                    text = cube_text(f"match {shot} to {hero_id}", transfer.rgb, self._size)
                    write_cube(cube, text)
                    cubes.append(f"{MATCH_FOLDER}/{shot}.cube")
                if look is not None:
                    cubes.append(str(look))
                if cubes:
                    grades[shot] = {"cube": cubes}
                before = delta_e(stats[shot].mean, stats[hero_id].mean)
                after = (
                    before
                    if transfer is None
                    else delta_e(transfer.lab(stats[shot].mean), stats[hero_id].mean)
                )
                report.append(ShotMatch(shot, scene, hero_id, cube, before, after))
        self._write_grades(out / GRADES_FILE, grades)
        return report

    @staticmethod
    def _write_grades(path: Path, grades: Mapping[str, object]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("x", encoding="utf-8") as handle:
                json.dump(grades, handle, indent=2)
                handle.write("\n")
        except FileExistsError as error:
            raise FfkitError(f"{path} exists already and is never overwritten") from error
        LOG.info("wrote %s with %d grade(s)", path, len(grades))


def report_text(report: Sequence[ShotMatch]) -> str:
    lines = []
    for each in report:
        if each.cube is None:
            lines.append(f"{each.scene_id}: {each.shot_id} is the hero")
        else:
            lines.append(
                f"{each.scene_id}: {each.shot_id} to {each.hero_id}, mean dE "
                f"{each.delta_before:.1f} -> {each.delta_after:.1f} (predicted)"
            )
    return "\n".join(lines) + "\n"
