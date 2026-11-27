from __future__ import annotations

import json
from dataclasses import replace

from ffkit.colour import Rgb
from ffkit.scopes import SAME_TAKE_S, ShotScope, clip_percentages, measure_shot, scope_notices
from ffkit.verify import Finding, Level, report_json

GREY: Rgb = (0.5, 0.5, 0.5)


def scope(shot: str, scene: str = "s", **fields: float) -> ShotScope:
    base = {"highs_pct": 0.0, "lows_pct": 0.0, "brng_pct": 0.0, "satavg": 40.0}
    base.update(fields)
    lab = (50.0, 0.0, 0.0)
    return ShotScope(
        shot, scene, base["highs_pct"], base["lows_pct"], base["brng_pct"], base["satavg"], lab
    )


def codes(notices: list) -> list[str]:  # type: ignore[type-arg]
    return [each.code for each in notices]


class TestClipping:
    def test_the_share_of_white_and_black_pixels_is_counted(self) -> None:
        frame = [(1.0, 1.0, 1.0)] * 2 + [(0.0, 0.0, 0.0)] * 1 + [GREY] * 7
        assert clip_percentages([frame]) == (20.0, 10.0)

    def test_a_shot_is_measured_from_its_frames(self) -> None:
        shot = measure_shot("a", "s", [[GREY] * 4, [(1.0, 1.0, 1.0)] * 4], 0.2, 30.0)
        assert shot.highs_pct == 50.0
        assert shot.mean_lab[0] > 50


class TestNotices:
    def test_a_clean_scene_has_nothing_to_say(self) -> None:
        assert scope_notices([scope("a"), scope("b")]) == []

    def test_each_limit_names_the_shot_and_only_warns(self) -> None:
        notices = scope_notices([scope("a", highs_pct=3.0, lows_pct=2.0, brng_pct=0.5)])
        assert codes(notices) == ["clipped_highs", "crushed_lows", "brng"]
        assert {each.severity for each in notices} == {"warn"}
        assert "shot a" in notices[0].message

    def test_a_saturation_jump_inside_a_scene_is_flagged_but_not_across_scenes(self) -> None:
        jump = [scope("a", satavg=40.0), scope("b", satavg=60.0)]
        assert codes(scope_notices(jump)) == ["saturation_jump"]
        other_scene = [scope("a", "s1", satavg=40.0), scope("b", "s2", satavg=60.0)]
        assert scope_notices(other_scene) == []

    def test_grey_shots_are_not_compared_for_saturation(self) -> None:
        assert scope_notices([scope("a", satavg=0.0), scope("b", satavg=30.0)]) == []

    def test_the_colour_distance_passes_drifts_or_warns_by_its_size(self) -> None:
        def at(shot: str, lightness: float) -> ShotScope:
            return ShotScope(shot, "s", 0, 0, 0, 40.0, (lightness, 0.0, 0.0))

        assert scope_notices([at("a", 50), at("b", 52)]) == []
        drift = scope_notices([at("a", 50), at("b", 54)])
        assert [(n.code, n.severity) for n in drift] == [("colour_drift", "info")]
        jump = scope_notices([at("a", 50), at("b", 58)])
        assert [(n.code, n.severity) for n in jump] == [("colour_jump", "warn")]
        assert jump[0].data["delta_e"] == 8.0


class TestSameTake:
    def jumpy(self, shot: str, source: str, at: float, satavg: float = 40.0) -> ShotScope:
        lab = (50.0 + at, 0.0, 0.0)
        return replace(scope(shot, satavg=satavg), mean_lab=lab, source=source, source_s=at)

    def test_jump_cuts_of_one_take_raise_no_jump(self) -> None:
        a = self.jumpy("a", "one.mp4", 1.0, satavg=40.0)
        b = self.jumpy("b", "one.mp4", 4.0, satavg=60.0)
        assert scope_notices([a, b]) == []

    def test_two_sources_still_raise_the_jump(self) -> None:
        a = self.jumpy("a", "one.mp4", 1.0, satavg=40.0)
        b = self.jumpy("b", "two.mp4", 4.0, satavg=60.0)
        assert "saturation_jump" in codes(scope_notices([a, b]))

    def test_one_file_far_apart_in_time_is_two_takes(self) -> None:
        a = self.jumpy("a", "one.mp4", 1.0)
        b = self.jumpy("b", "one.mp4", 1.0 + SAME_TAKE_S + 3)
        assert "colour_jump" in codes(scope_notices([a, b]))


class TestBrngAsShot:
    def test_a_source_that_measures_the_same_makes_it_a_note(self) -> None:
        [notice] = scope_notices([replace(scope("a", brng_pct=0.3), source_brng_pct=0.28)])
        assert (notice.code, notice.severity) == ("brng", "info")
        assert "as shot" in notice.message
        assert notice.data["source_pct"] == 0.28

    def test_a_clean_source_leaves_the_warning(self) -> None:
        [notice] = scope_notices([replace(scope("a", brng_pct=0.3), source_brng_pct=0.02)])
        assert notice.severity == "warn"
        assert "as shot" not in notice.message

    def test_an_unmeasured_source_leaves_the_warning(self) -> None:
        assert scope_notices([scope("a", brng_pct=0.3)])[0].severity == "warn"


class TestJson:
    def test_findings_and_their_data_come_out_as_json(self) -> None:
        text = report_json(
            [
                Finding(Level.WARN, "clipped_highs", "shot a", {"pct": 3.0}),
                Finding(Level.INFO, "loudness", "x"),
            ]
        )
        found = json.loads(text)
        assert found["verdict"] == "passed"
        assert found["findings"][0]["data"] == {"pct": 3.0}
        assert "data" not in found["findings"][1]
