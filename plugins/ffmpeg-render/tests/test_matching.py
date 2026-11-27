from __future__ import annotations

import json
from pathlib import Path

import pytest
from builders import FakeProber, Write, document, facts, shot
from ffkit.colour import Rgb, lab_stats
from ffkit.cube import cube_text
from ffkit.errors import FfkitError
from ffkit.manifest import Manifest
from ffkit.matching import ShotMatcher, choose_heroes, plan_transfers, report_text
from ffkit.plan import Planner, RenderPlan
from ffkit.probe import MediaFacts

COLOURS: dict[str, Rgb] = {"a": (0.50, 0.50, 0.50), "b": (0.40, 0.50, 0.62), "c": (0.62, 0.5, 0.4)}


class FlatSampler:
    """Stands in for ffmpeg: each file is a flat picture of one colour with a little texture."""

    def take_frames(
        self, source: MediaFacts, start_s: float, length_s: float, count: int
    ) -> list[list[Rgb]]:
        base = COLOURS[source.path.stem]
        frame = [(base[0] + d, base[1] + d, base[2] - d) for d in (-0.08, -0.04, 0.0, 0.04, 0.08)]
        return [frame] * count


def film(write_manifest: Write, *, c_graded: bool = False) -> tuple[RenderPlan, Manifest]:
    entries = [shot("a", 1, scene_id="x"), shot("b", 2, scene_id="x"), shot("c", 3, scene_id="y")]
    entries[2]["graded"] = c_graded
    manifest = write_manifest(document(entries))
    known = FakeProber(*(facts(f"/media/{n}.mp4") for n in "abc"))
    return Planner(known).plan(manifest), manifest


class TestPlanning:
    def test_the_first_shot_of_a_scene_is_its_hero_unless_one_is_named(self) -> None:
        scenes = {"x": ["a", "b"], "y": ["c"]}
        assert choose_heroes(scenes, None) == {"x": "a", "y": "c"}
        assert choose_heroes(scenes, "b") == {"x": "b", "y": "c"}

    def test_a_hero_that_is_not_in_the_film_is_refused(self) -> None:
        with pytest.raises(FfkitError, match="hero z"):
            choose_heroes({"x": ["a"]}, "z")

    def test_every_shot_but_the_hero_gets_a_transfer_to_the_hero(self) -> None:
        stats = {
            n: lab_stats(FlatSampler().take_frames(facts(f"/media/{n}.mp4"), 0, 1, 1)[0])
            for n in "ab"
        }
        moves = plan_transfers(stats, "a", ["a", "b"], 0.6)
        assert list(moves) == ["b"]
        assert moves["b"].strength == 0.6


class TestMatcher:
    def run(self, write_manifest: Write, tmp_path: Path, **kwargs: object) -> list:  # type: ignore[type-arg]
        plan, manifest = film(write_manifest)
        matcher = ShotMatcher(FlatSampler(), size=5)  # type: ignore[arg-type]
        return matcher.match(plan, manifest, tmp_path, hero=None, look=kwargs.get("look"))  # type: ignore[arg-type]

    def test_a_cube_is_written_for_each_shot_but_the_hero_and_the_distance_shrinks(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        report = self.run(write_manifest, tmp_path)
        assert sorted(p.name for p in (tmp_path / "match").iterdir()) == ["b.cube"]
        by = {each.shot_id: each for each in report}
        assert (by["a"].cube, by["c"].cube) == (None, None)
        assert by["b"].delta_after < by["b"].delta_before
        assert "b to a" in report_text(report)

    def test_the_grades_file_puts_the_match_before_the_look(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        look = tmp_path / "look.cube"
        look.write_text(cube_text("l", lambda c: c, 2))
        self.run(write_manifest, tmp_path, look=look)
        grades = json.loads((tmp_path / "grades.json").read_text())
        assert grades["b"]["cube"] == ["match/b.cube", str(look)]
        assert grades["a"]["cube"] == [str(look)]

    def test_a_graded_shot_is_left_alone(self, write_manifest: Write, tmp_path: Path) -> None:
        plan, manifest = film(write_manifest, c_graded=True)
        report = ShotMatcher(FlatSampler(), size=3).match(  # type: ignore[arg-type]
            plan, manifest, tmp_path, hero=None, look=None
        )
        assert {each.shot_id for each in report} == {"a", "b"}

    def test_a_second_run_into_the_same_folder_overwrites_nothing(
        self, write_manifest: Write, tmp_path: Path
    ) -> None:
        self.run(write_manifest, tmp_path)
        with pytest.raises(FfkitError, match="never overwritten"):
            self.run(write_manifest, tmp_path)
