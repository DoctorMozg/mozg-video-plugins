from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from builders import FakeProber, Write, document, facts, shot
from ffkit.effects import (
    AppliedEffect,
    Catalogue,
    Joint,
    Selections,
    expand,
    load_selections,
)
from ffkit.errors import ManifestError, PlanError
from ffkit.graph import compile_plan
from ffkit.montage import describe_lengths
from ffkit.plan import Planner, RenderPlan

GOLDEN = Path(__file__).parent / "golden" / "effects.graphs.txt"
UPDATE = "FFKIT_UPDATE_GOLDEN"
CATALOGUE = Catalogue.load()


@pytest.fixture
def choose(tmp_path: Path) -> Callable[[dict[str, object]], Selections]:
    def make(selections: dict[str, object]) -> Selections:
        file = tmp_path / "effects.json"
        file.write_text(json.dumps(selections), encoding="utf-8")
        return load_selections(file, CATALOGUE)

    return make


Choose = Callable[[dict[str, object]], Selections]


def film(
    write_manifest: Write, choose: Choose, selections: dict[str, object], into: str = "cut"
) -> RenderPlan:
    """Two shots read from the middle of long takes, so both have frames to lend a transition."""
    doc = document(
        [
            shot("a", 1, in_s=1, out_s=2, planned_s=1),
            shot("b", 2, in_s=1, out_s=2, planned_s=1, transition_in=into),
        ]
    )
    known = FakeProber(facts("/media/a.mp4"), facts("/media/b.mp4"))
    planner = Planner(known, selections=choose(selections), catalogue=CATALOGUE)
    return planner.plan(write_manifest(doc))


def selection_for(effect_id: str) -> dict[str, object]:
    kind = CATALOGUE.get(effect_id, "test").kind
    return {"a>b": effect_id} if kind == "transition" else {"a": effect_id}


class TestCatalogue:
    def test_every_entry_expands_all_its_templates(self) -> None:
        values: dict[str, object] = {
            name: 1
            for name in [
                "W",
                "H",
                "FPS",
                "FRAMES",
                "LEAD",
                "EXT",
                "DUR",
                "T0",
                "T1",
                "LAYER_S",
                "RGB_IN",
                "RGB_OUT",
            ]
        }
        values |= {"AT_FRAME": 5, "REST_S": 1.0}
        for effect in CATALOGUE:
            templates = [*effect.video, *effect.video_post]
            if effect.layer:
                templates += [effect.layer.source, *effect.layer.chain]
            for template in templates:
                expand(template, {**values, **effect.params}, effect.effect_id)

    def test_an_unknown_name_in_a_template_is_an_error(self) -> None:
        with pytest.raises(ManifestError, match=r"unknown \{nope\}"):
            expand("crop={nope}", {}, "effect x")

    def test_the_kinds_cover_transitions_shots_and_sounds(self) -> None:
        assert {each.kind for each in CATALOGUE} == {"transition", "shot", "audio"}

    def test_the_xfade_family_named_by_the_research_is_there(self) -> None:
        ids = {each.effect_id for each in CATALOGUE}
        assert {"dissolve", "fadeblack", "fadewhite", "wipeleft", "slideup", "circleopen"} <= ids
        assert {"pixelize", "radial", "smoothleft", "whip-left", "flash"} <= ids

    def test_the_written_out_3d_expressions_match_their_builder(self) -> None:
        builder = Path(__file__).parents[1] / "scripts" / "build_dve.py"
        done = subprocess.run([sys.executable, str(builder)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr

    def test_no_entry_uses_zoompan(self) -> None:
        text = (Path(__file__).parents[1] / "data" / "effects.json").read_text(encoding="utf-8")
        assert "zoompan" not in text


class TestSideFile:
    def write(self, tmp_path: Path, document: object) -> Path:
        path = tmp_path / "effects.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_a_joint_and_a_stack_of_shot_effects_are_read(self, tmp_path: Path) -> None:
        path = self.write(
            tmp_path,
            {"a>b": {"effect": "wipeleft", "duration_s": 0.25}, "a": ["shake", "glow"]},
        )
        found = load_selections(path, CATALOGUE)
        assert found.joints[("a", "b")].duration_s == 0.25
        assert [each.effect.effect_id for each in found.shots["a"]] == ["shake", "glow"]

    @pytest.mark.parametrize(
        ("entry", "message"),
        [
            ({"a": "nope"}, "unknown effect 'nope'"),
            ({"a>b": "shake"}, "is a shot effect, not a transition one"),
            ({"a": {"effect": "shake", "params": {"speed": 1}}}, "no param 'speed'"),
            ({"a": {"effect": "shake", "extra": 1}}, "unknown key"),
            ({"a>b": {"effect": "wipeleft", "duration_s": 0}}, "must be positive"),
        ],
    )
    def test_a_bad_entry_is_refused_with_its_key(
        self, tmp_path: Path, entry: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ManifestError, match=message):
            load_selections(self.write(tmp_path, entry), CATALOGUE)

    def test_a_shot_or_joint_the_film_lacks_stops_the_plan(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        with pytest.raises(PlanError, match="shot 'zz' is not in the film"):
            film(write_manifest, choose, {"zz": "shake"})
        with pytest.raises(PlanError, match="two neighbours"):
            film(write_manifest, choose, {"b>a": "dissolve"})


class TestJoints:
    def test_a_manifest_dissolve_is_half_a_second_centred_on_the_cut(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        plan = film(write_manifest, choose, {}, into="dissolve")
        joint = plan.pieces[1].joint
        assert joint is not None
        assert (joint.frames, joint.head, joint.tail) == (12, 6, 6)
        assert plan.length == 48

    def test_the_joint_is_laid_as_xfade_and_acrossfade_and_the_length_is_unchanged(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        plan = film(write_manifest, choose, {}, into="dissolve")
        script = compile_plan(plan).script
        # a plays 6 frames past its window, b starts 6 frames early; the overlap is 12 frames.
        assert "xfade=transition=fade:duration=0.500000:offset=0.750000" in script
        assert "acrossfade=d=0.50000000:c1=qsin:c2=qsin" in script
        assert script.count("trim=end_frame=30") == 2
        assert "-ss" not in script

    def test_a_joint_is_shortened_to_the_frames_the_takes_hold(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        doc = document(
            [
                shot("a", 1, in_s=0, out_s=1, planned_s=1),
                shot("b", 2, in_s=0.25, out_s=1.25, planned_s=1, transition_in="dissolve"),
            ]
        )
        known = FakeProber(facts("/media/a.mp4", seconds=1.125), facts("/media/b.mp4"))
        plan = Planner(known, catalogue=CATALOGUE).plan(write_manifest(doc))
        joint = plan.pieces[1].joint
        assert joint is not None
        assert joint.frames == 6

    def test_a_take_without_handles_makes_a_cut(
        self, write_manifest: Write, caplog: pytest.LogCaptureFixture
    ) -> None:
        doc = document(
            [shot("a", 1, planned_s=1), shot("b", 2, planned_s=1, transition_in="dissolve")]
        )
        known = FakeProber(facts("/media/a.mp4", seconds=1), facts("/media/b.mp4", seconds=1))
        plan = Planner(known, catalogue=CATALOGUE).plan(write_manifest(doc))
        assert plan.pieces[1].joint is None
        assert "a cut" in caplog.text

    def test_the_side_file_wins_over_the_manifest(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        plan = film(write_manifest, choose, {"a>b": "wipeleft"}, into="dissolve")
        joint = plan.pieces[1].joint
        assert joint is not None
        assert joint.applied.effect.effect_id == "wipeleft"

    def test_a_whip_blurs_only_the_overlap_and_a_whoosh_comes_before_it(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        script = compile_plan(film(write_manifest, choose, {"a>b": "whip-left"})).script
        assert "xfade=transition=slideleft" in script
        assert (
            "gblur=sigma=40.000000:sigmaV=0:steps=2:enable='between(t,0.875000,1.125000)'" in script
        )
        assert "anoisesrc=d=0.400000" in script
        # the transition starts 3 frames before the cut at 1 s, and the whoosh 80 ms before that
        assert "adelay=delays=" in script


class TestShotEffects:
    def test_the_graph_of_every_entry_is_unchanged(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        text = ""
        for effect in CATALOGUE:
            plan = film(write_manifest, choose, selection_for(effect.effect_id))
            text += f"## {effect.effect_id}\n{compile_plan(plan).script}"
        if os.environ.get(UPDATE):
            GOLDEN.write_text(text, encoding="utf-8")
        assert text == GOLDEN.read_text(encoding="utf-8")

    def test_a_speed_ramp_keeps_the_length_and_reads_more_source(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        plan = film(write_manifest, choose, {"a": "speed-ramp"})
        graph = compile_plan(plan)
        first = graph.inputs[0]
        # 0.4 s at 1x, 0.3 s at 0.4x and 0.3 s at 1x of a 1 s shot read 0.82 s of source
        assert float(first.options[3]) == pytest.approx(0.82 + 2 / 24, abs=1e-5)
        assert "atempo=0.5,atempo=0.800000" in graph.script
        assert plan.length == 48

    def test_a_use_of_speed_ramp_can_state_one_constant_speed(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        stated: dict[str, object] = {"a": {"effect": "speed-ramp", "retime": [[1.0, 0.9]]}}
        plan = film(write_manifest, choose, stated)
        graph = compile_plan(plan)
        # 1 s of the shot at 0.9x reads 0.9 s of source, and the shot keeps its length
        assert float(graph.inputs[0].options[3]) == pytest.approx(0.9 + 2 / 24, abs=1e-5)
        assert "atempo=0.900000" in graph.script
        assert plan.length == 48

    @pytest.mark.parametrize(
        ("stated", "message"),
        [
            ({"a": {"effect": "shake", "retime": [[1, 1.1]]}}, "has no retime to state"),
            ({"a": {"effect": "speed-ramp", "retime": [[1, 9]]}}, "speed within 0.25 to 4"),
            ({"a": {"effect": "speed-ramp", "retime": [[0, 1.1]]}}, "share must be positive"),
            ({"a": {"effect": "speed-ramp", "retime": [1.1]}}, r"is \[share, speed\]"),
        ],
    )
    def test_a_stated_retime_is_checked(
        self, choose: Choose, stated: dict[str, object], message: str
    ) -> None:
        with pytest.raises(ManifestError, match=message):
            choose(stated)

    def test_a_joint_on_a_retimed_shot_is_a_cut(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        plan = film(write_manifest, choose, {"a": "speed-ramp", "a>b": "dissolve"})
        assert plan.pieces[1].joint is None

    def test_an_effect_on_an_insert_is_applied_to_its_picture(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        doc = document(
            [shot("a", 1, planned_s=2), shot("i", 2, insert_over="a", at_s=0.5, planned_s=1)]
        )
        known = FakeProber(facts("/media/a.mp4"), facts("/media/i.mp4"))
        plan = Planner(known, selections=choose({"i": "vhs"}), catalogue=CATALOGUE).plan(
            write_manifest(doc)
        )
        script = compile_plan(plan).script
        assert script.index("noise=alls=14") < script.index("[o0]setpts")


class TestMontage:
    def test_a_near_uniform_cut_is_flagged_as_a_heuristic(self) -> None:
        text = describe_lengths([2.0, 2.1, 1.9, 2.0, 2.05])
        assert "average shot length 2.01 s" in text
        assert "near-uniform" in text
        assert "heuristic" in text

    def test_a_varied_cut_is_not_flagged(self) -> None:
        text = describe_lengths([0.8, 4.0, 1.5, 0.6, 3.2, 1.1])
        assert "near-uniform" not in text
        assert "average shot length 1.87 s" in text

    def test_one_shot_has_no_variation_to_judge(self) -> None:
        assert "near-uniform" not in describe_lengths([3.0])


class TestPeakPlacement:
    """The visual peak of a transition lands on the cut frame, at most half a frame after it."""

    @pytest.mark.parametrize("frames", [2, 3, 5, 6, 7, 8, 9, 12, 18])
    def test_every_transition_peaks_on_the_cut_or_just_before_it(self, frames: int) -> None:
        for effect in CATALOGUE:
            if effect.kind != "transition":
                continue
            joint = Joint(frames, AppliedEffect(effect, {}, frames / 24))
            assert joint.head + joint.tail == frames
            assert -0.5 <= joint.peak_lead <= 2, (effect.effect_id, frames, joint.peak_lead)

    def test_an_effect_that_peaks_late_starts_earlier_in_front_of_the_cut(self) -> None:
        late = CATALOGUE.get("zoom-punch", "test", "transition")
        assert late.peak_at > 0.5
        joint = Joint(12, AppliedEffect(late, {}, 0.5))
        assert joint.head == 7
        assert joint.tail == 5

    def test_a_peak_outside_the_transition_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "effects.json"
        entry = {"id": "x", "kind": "transition", "transition": "fade", "peak_at": 1.5}
        path.write_text(json.dumps({"effects": [entry]}), encoding="utf-8")
        with pytest.raises(ManifestError, match="peak_at"):
            Catalogue.load(path)

    def test_the_planner_lays_a_late_peak_on_the_cut(
        self, write_manifest: Write, choose: Choose
    ) -> None:
        plan = film(write_manifest, choose, {"a>b": "zoom-punch"})
        joint = plan.pieces[1].joint
        assert joint is not None
        assert joint.head > joint.tail
        assert -0.5 <= joint.peak_lead <= 2

    def test_a_late_peak_is_shortened_by_the_handles_it_needs_in_front_of_the_cut(
        self, write_manifest: Write
    ) -> None:
        doc = document(
            [
                shot("a", 1, in_s=0, out_s=1, planned_s=1),
                shot("b", 2, in_s=0.125, out_s=1.125, planned_s=1),
            ]
        )
        known = FakeProber(facts("/media/a.mp4"), facts("/media/b.mp4"))
        selections = Selections({}, {("a", "b"): CATALOGUE.apply("zoom-punch", "t", "transition")})
        plan = Planner(known, selections=selections, catalogue=CATALOGUE).plan(write_manifest(doc))
        joint = plan.pieces[1].joint
        assert joint is not None
        assert joint.head <= 3
        assert -0.5 <= joint.peak_lead <= 2
