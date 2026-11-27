"""`falkit judge pair`: the sheet of a joint, drawn from the two takes' kept scans."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fal_judge_docs import a_clip_request
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_motion_docs import scan_of
from fal_pair_docs import Drawing
from fal_plan_docs import Json
from fal_recast_docs import Outcome
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_SETUP
from falkit.journal_rows import Head
from falkit.metrics_file import Method, record_metrics

MakeJudge = Callable[..., JudgeRig]
CALM = scan_of(72)
OUT: Json = {
    "id": "j1",
    "with": "next",
    "shot": "s1",
    "with_shot": "s2",
    "side": "before",
    "kind": "cut",
    "at_s": 1.5,
    "carried": ["the rope in his right hand"],
}
IN: Json = OUT | {"with": "shot", "shot": "s2", "with_shot": "s1", "side": "after", "at_s": 0.0}


@pytest.fixture
def rig(make_judge: MakeJudge) -> JudgeRig:
    """A cut from the take of `shot` into the take of `next`, both fetched and scanned."""
    laid = make_judge(
        a_clip_request("shot", joins=[OUT]),
        a_clip_request("next", joins=[IN], input={"duration": "4", "prompt": "a pier"}),
    )
    laid.lay(Laid("shot", kind="video"), Laid("next", kind="video"))
    laid.keep_scan("shot", CALM)
    laid.keep_scan("next", CALM)
    drawing = Drawing(laid.probe)
    laid.sources = replace(laid.sources, runner=lambda: drawing)
    return laid


def pair(rig: JudgeRig, *extra: str) -> Outcome:
    return rig.run("pair", str(rig.plan_path), "--join", "j1", *extra)


def pair_json(rig: JudgeRig, *extra: str) -> Json:
    done = pair(rig, "--json", *extra)
    assert done.status == EXIT_OK, done.err
    return json.loads(done.out)  # type: ignore[no-any-return]


class TestTheSheetOfAJoint:
    def test_it_shows_both_takes_at_the_joint_and_what_carries(self, rig: JudgeRig) -> None:
        done = pair(rig)

        assert done.status == EXIT_OK, done.err
        assert "pair sheet: joint j1 (cut), plan demo" in done.out
        assert "before the joint, take A: request shot, shot s1, out point 1.50 s" in done.out
        assert f"  file: {rig.files['shot#1']} (try 1)" in done.out
        assert "after the joint, take B: request next, shot s2, in point 0.00 s" in done.out
        assert "  prompt: a pier" in done.out
        assert "    - the rope in his right hand" in done.out
        assert "P1  [critical]  counts" in done.out

    def test_the_points_come_from_the_window_the_user_kept_of_each_take(
        self, rig: JudgeRig
    ) -> None:
        for step, span in (
            ("shot", {"from_s": 0.0, "to_s": 0.9}),
            ("next", {"from_s": 1.0, "to_s": 3.0}),
        ):
            take = rig.files[f"{step}#1"]
            fields = {"by": "user", "verdict": "pass", "file_sha256": digest_of(take.read_bytes())}
            rig.journal.add(
                "verdict", Head(f"call-{step}", "fal-ai/model"), fields | {"usable": [span]}
            )

        done = pair(rig)

        assert done.status == EXIT_OK, done.err
        assert "request shot, shot s1, out point 0.90 s" in done.out
        assert "request next, shot s2, in point 1.00 s" in done.out
        assert "out point 1.50 s" not in done.out

    def test_several_stretches_end_the_take_at_the_last_of_them(self, rig: JudgeRig) -> None:
        take = rig.files["shot#1"]
        fields = {"by": "user", "verdict": "pass", "file_sha256": digest_of(take.read_bytes())}
        spans = [{"from_s": 0.0, "to_s": 0.5}, {"from_s": 0.75, "to_s": 1.25}]
        rig.journal.add("verdict", Head("call-shot", "fal-ai/model"), fields | {"usable": spans})

        assert "out point 1.25 s" in pair(rig).out

    def test_a_point_inside_the_kept_window_stays_where_the_plan_put_it(
        self, rig: JudgeRig
    ) -> None:
        take = rig.files["shot#1"]
        fields = {"by": "user", "verdict": "pass", "file_sha256": digest_of(take.read_bytes())}
        span = {"from_s": 0.0, "to_s": 3.0}
        rig.journal.add("verdict", Head("call-shot", "fal-ai/model"), fields | {"usable": [span]})

        assert "out point 1.50 s" in pair(rig).out

    def test_the_window_the_measure_found_stands_in_for_a_stretch_nobody_chose(
        self, rig: JudgeRig
    ) -> None:
        take = rig.files["shot#1"]
        window = {"window": {"from_s": 0.0, "to_s": 0.75}}
        record_metrics(take, digest_of(take.read_bytes()), {"window": window}, [Method("w", "1")])

        assert "out point 0.75 s" in pair(rig).out

    def test_the_frames_go_into_the_folder_asked_for_one_pass_per_take(
        self, rig: JudgeRig, tmp_path: Path
    ) -> None:
        folder = tmp_path / "pair-j1"

        document = pair_json(rig, "--frames", str(folder))

        assert sorted(path.name for path in folder.iterdir()) == [
            "pair-A1-f025.png",
            "pair-A2-f037.png",
            "pair-B1-f001.png",
            "pair-B2-f013.png",
        ]
        later = document["later"]
        assert isinstance(later, dict)
        assert later["frames"][1]["path"] == str(folder / "pair-B2-f013.png")
        drawing = rig.sources.runner()
        assert isinstance(drawing, Drawing)
        assert drawing.decoded == ["shot-t1.mp4", "next-t1.mp4"]

    def test_a_side_drawn_again_is_shown_by_its_newest_redraw(self, make_judge: MakeJudge) -> None:
        laid = make_judge(
            a_clip_request("shot", joins=[OUT]),
            a_clip_request("next", joins=[IN]),
            a_clip_request("next-redraw1", redraws="next"),
        )
        laid.lay(Laid("shot", kind="video"), Laid("next-redraw1", kind="video"))
        laid.keep_scan("shot", CALM)
        laid.keep_scan("next-redraw1", CALM)
        laid.sources = replace(laid.sources, runner=lambda: Drawing(laid.probe))

        document = pair_json(laid)

        later = document["later"]
        assert isinstance(later, dict)
        assert (later["request"], later["joint_on"]) == ("next-redraw1", "next")
        assert later["file"] == str(laid.files["next-redraw1#1"])

    def test_the_json_carries_the_sheet_code_and_seven_questions(self, rig: JudgeRig) -> None:
        document = pair_json(rig)

        assert (document["plan_id"], document["joint"], document["kind"]) == ("demo", "j1", "cut")
        assert len(str(document["sheet"])) == 12
        questions = document["questions"]
        assert isinstance(questions, list)
        assert [q["id"] for q in questions] == [f"P{n}" for n in range(1, 8)]


class TestWhatIsRefused:
    def test_a_take_without_its_kept_scan_needs_its_own_sheet_first(self, rig: JudgeRig) -> None:
        rig.files["next#1"].with_name("next-t1.mp4.motion.json").unlink()

        done = pair(rig)

        assert done.status == EXIT_REFUSED
        assert "run `falkit judge sheet` for next-t1.mp4 first" in done.err

    def test_a_joint_the_plan_lacks_is_named_with_the_ones_it_has(self, rig: JudgeRig) -> None:
        done = rig.run("pair", str(rig.plan_path), "--join", "j9")

        assert done.status == EXIT_REFUSED
        assert "plan demo has no joint 'j9'; its joints: j1" in done.err

    def test_a_folder_that_exists_is_not_drawn_into(self, rig: JudgeRig, tmp_path: Path) -> None:
        done = pair(rig, "--frames", str(tmp_path))

        assert done.status == EXIT_REFUSED
        assert "already exists; the pictures go into a new folder" in done.err

    def test_a_missing_ffmpeg_is_a_setup_problem(self, rig: JudgeRig) -> None:
        rig.sources = replace(rig.sources, runner=lambda: Drawing(rig.probe, ffmpeg=False))

        done = pair(rig)

        assert done.status == EXIT_SETUP
        assert "ffmpeg is not installed" in done.err

    def test_a_side_with_no_fetched_take_is_refused(self, make_judge: MakeJudge) -> None:
        laid = make_judge(a_clip_request("shot", joins=[OUT]), a_clip_request("next", joins=[IN]))
        laid.lay(Laid("shot", kind="video"))
        laid.keep_scan("shot", CALM)
        laid.sources = replace(laid.sources, runner=lambda: Drawing(laid.probe))

        done = pair(laid)

        assert done.status == EXIT_REFUSED
        assert "next has no call in the ledger" in done.err
