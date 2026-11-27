"""dvr-manifest bind, the judge: windows of a generated take and shots that play such a take."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from bind_docs import FakeProber, folder_claim, stand_in, take_facts
from dvrkit.manifest_bind_io import StreamingHasher
from dvrkit.manifest_bind_judge import (
    Evidence,
    JudgeTools,
    Outcome,
    ShotJudge,
    ShotSpec,
    Timeline,
    Verdict,
    VerdictKind,
)
from dvrkit.probe import MediaFacts

TAKE = ShotSpec("a", "generated", planned_s=2.0, clip_range=(1.0, 3.0))


def reuse_of(shot_id: str, window: tuple[float, float], take: str = "a") -> ShotSpec:
    return ShotSpec(
        shot_id, "generated", planned_s=window[1] - window[0], clip_range=window, take_from=take
    )


@pytest.fixture
def clips(tmp_path: Path) -> Path:
    folder = tmp_path / "clips"
    folder.mkdir()
    return folder


class Studio:
    """A judge over stand-in takes: every file probes as the facts it was given."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.prober = FakeProber()
        self.judge = ShotJudge(JudgeTools(self.prober, StreamingHasher()))

    def take(self, name: str, facts: MediaFacts, attempt: int = 1) -> Evidence:
        """The evidence of one attempt: a file in the folder that probes as `facts`."""
        self.prober.answer(name, facts)
        return Evidence((folder_claim(stand_in(self.folder, name), attempt),))

    @staticmethod
    def several(*found: Evidence) -> Evidence:
        return Evidence(tuple(claim for evidence in found for claim in evidence.claims))

    def judge_all(self, *shots: tuple[ShotSpec, Evidence]) -> dict[str, Outcome | None]:
        outcomes = self.judge.judge_all(list(shots))
        return {spec.shot_id: outcome for (spec, _), outcome in zip(shots, outcomes, strict=True)}


@pytest.fixture
def studio(clips: Path) -> Studio:
    return Studio(clips)


def chosen_of(outcome: Outcome | None) -> Verdict:
    """The verdict that counts; an outcome that is missing is a test mistake."""
    assert outcome is not None
    return outcome.chosen


def frames_of(outcome: Outcome | None) -> tuple[int, int] | None:
    return chosen_of(outcome).frames


class TestShotSpecOfATake:
    def test_a_generated_shot_brings_the_window_of_its_take(self) -> None:
        shot = {"shot_id": "a", "origin": "generated", "planned_s": 2, "in_s": 1, "out_s": 3}

        assert ShotSpec.from_shot(shot) == TAKE

    def test_a_shot_that_takes_from_another_brings_the_shot_it_names(self) -> None:
        shot = {
            "shot_id": "b",
            "origin": "generated",
            "planned_s": 1,
            "in_s": 0,
            "out_s": 1,
            "take_from": "a",
        }

        spec = ShotSpec.from_shot(shot)

        assert (spec.take_from, spec.clip_range) == ("a", (0.0, 1.0))

    @pytest.mark.parametrize("take", [None, "", 5, ["a"]])
    def test_a_name_that_is_no_text_is_no_take(self, take: object) -> None:
        shot = {"shot_id": "b", "origin": "generated", "in_s": 0, "out_s": 1, "take_from": take}

        assert ShotSpec.from_shot(shot).take_from is None

    @pytest.mark.parametrize("origin", ["footage", "title", "still"])
    def test_only_a_generated_shot_takes_from_another(self, origin: str) -> None:
        clip_range = (0.0, 1.0) if origin == "footage" else None
        with pytest.raises(ValueError, match="take_from belongs to generated shots"):
            ShotSpec("b", origin, take_from="a", clip_range=clip_range)  # type: ignore[arg-type]

    def test_a_shot_cannot_take_from_itself(self) -> None:
        with pytest.raises(ValueError, match="shot 'b' cannot take its window from itself"):
            ShotSpec("b", "generated", take_from="b", clip_range=(0.0, 1.0))

    def test_a_shot_that_takes_from_another_needs_its_window(self) -> None:
        with pytest.raises(ValueError, match="shot 'b' takes from another and needs its window"):
            ShotSpec("b", "generated", take_from="a")

    def test_a_window_frees_the_file_from_the_planned_length(self) -> None:
        assert TAKE.expected_s is None
        assert ShotSpec("a", "generated", planned_s=2.0).expected_s == 2.0


class TestWindowOfAnOwnTake:
    def test_a_window_inside_the_take_is_placed_in_frames_of_the_file(self, studio: Studio) -> None:
        evidence = studio.take("a.mp4", take_facts(240))

        verdict = chosen_of(studio.judge.judge(TAKE, evidence))

        assert (verdict.status, verdict.frames) == ("ok", (24, 72))

    def test_a_take_longer_than_the_plan_is_no_fault_when_the_shot_has_a_window(
        self, studio: Studio
    ) -> None:
        verdict = chosen_of(studio.judge.judge(TAKE, studio.take("a.mp4", take_facts(240))))

        assert studio.judge.qc(TAKE, verdict, Timeline(24, (1920, 1080))) == ()

    def test_without_a_window_the_file_is_still_held_to_the_plan(self, studio: Studio) -> None:
        spec = ShotSpec("a", "generated", planned_s=2.0)

        verdict = chosen_of(studio.judge.judge(spec, studio.take("a.mp4", take_facts(240))))

        assert verdict.kind is VerdictKind.PROBE_FAILED
        assert "frames_off_plan" in verdict.reason

    def test_a_window_that_ends_on_the_last_frame_is_inside(self, studio: Studio) -> None:
        spec = ShotSpec("a", "generated", clip_range=(1.0, 5.0))

        outcome = studio.judge.judge(spec, studio.take("a.mp4", take_facts(120)))

        assert frames_of(outcome) == (24, 120)

    def test_a_window_one_frame_past_the_end_is_refused_with_the_frames_named(
        self, studio: Studio
    ) -> None:
        spec = ShotSpec("a", "generated", clip_range=(1.0, 5.0))

        verdict = chosen_of(studio.judge.judge(spec, studio.take("a.mp4", take_facts(119))))

        assert (verdict.kind, verdict.status) == (VerdictKind.RANGE_INVALID, "refused")
        assert verdict.reason == "the range ends at frame 120 and the clip has 119 frames"
        assert verdict.claim is not None
        assert verdict.sha256 == hashlib.sha256(b"a.mp4").hexdigest()

    @pytest.mark.parametrize(
        ("fps", "window", "frames"),
        [
            (24, (0.4, 2.82), (10, 68)),
            (30, (0.4, 2.82), (12, 85)),
            (30, (0.25, 0.75), (8, 23)),
            (25, (0.02, 0.06), (1, 2)),
            (24, (0.0, 0.5), (0, 12)),
        ],
    )
    def test_a_window_in_fractions_of_a_second_falls_on_whole_frames_halves_up(
        self, studio: Studio, fps: int, window: tuple[float, float], frames: tuple[int, int]
    ) -> None:
        spec = ShotSpec("a", "generated", clip_range=window)

        outcome = studio.judge.judge(spec, studio.take("a.mp4", take_facts(10 * fps, fps)))

        assert frames_of(outcome) == frames

    def test_the_cut_between_two_windows_of_a_take_falls_on_one_frame(self, studio: Studio) -> None:
        evidence = studio.take("a.mp4", take_facts(300, 30))
        first = ShotSpec("a", "generated", clip_range=(0.0, 0.45))
        second = ShotSpec("a", "generated", clip_range=(0.45, 1.0))

        ends = frames_of(studio.judge.judge(first, evidence))
        starts = frames_of(studio.judge.judge(second, evidence))

        assert ends is not None
        assert starts is not None
        assert ends[1] == starts[0]

    def test_a_window_that_runs_backwards_refuses_the_shot_before_any_file_is_read(
        self, studio: Studio
    ) -> None:
        spec = ShotSpec("a", "generated", clip_range=(2.0, 1.0))

        verdict = chosen_of(studio.judge.judge(spec, studio.take("a.mp4", take_facts(240))))

        assert verdict.kind is VerdictKind.RANGE_INVALID
        assert studio.prober.calls == []


class TestAWindowFollowsTheTakeThatCounts:
    def test_a_retaken_take_is_the_one_the_window_is_placed_on(self, studio: Studio) -> None:
        both = studio.several(
            studio.take("a_a1.mp4", take_facts(240), attempt=1),
            studio.take("a_a2.mp4", take_facts(240), attempt=2),
        )

        verdict = chosen_of(studio.judge.judge(TAKE, both))

        assert (verdict.attempt, verdict.frames) == (2, (24, 72))

    def test_a_window_that_does_not_fit_the_new_take_does_not_fall_back_to_the_old_one(
        self, studio: Studio
    ) -> None:
        both = studio.several(
            studio.take("a_a1.mp4", take_facts(240), attempt=1),
            studio.take("a_a2.mp4", take_facts(60), attempt=2),
        )

        outcome = studio.judge.judge(TAKE, both)

        verdict = chosen_of(outcome)
        assert (verdict.attempt, verdict.kind) == (2, VerdictKind.RANGE_INVALID)
        assert outcome is not None
        assert outcome.passed_over == ()

    def test_a_new_take_the_probe_fails_gives_way_to_the_old_one_and_the_window_follows(
        self, studio: Studio
    ) -> None:
        broken = take_facts(0)
        both = studio.several(
            studio.take("a_a1.mp4", take_facts(240), attempt=1),
            studio.take("a_a2.mp4", broken, attempt=2),
        )

        outcome = studio.judge.judge(TAKE, both)

        verdict = chosen_of(outcome)
        assert (verdict.attempt, verdict.frames) == (1, (24, 72))
        assert outcome is not None
        assert [passed.attempt for passed in outcome.passed_over] == [2]


class TestShotsThatPlayATake:
    def test_a_shot_follows_the_attempt_the_file_and_the_hash_of_its_take(
        self, studio: Studio
    ) -> None:
        both = studio.several(
            studio.take("a_a1.mp4", take_facts(240), attempt=1),
            studio.take("a_a2.mp4", take_facts(240), attempt=2),
        )

        found = studio.judge_all((TAKE, both), (reuse_of("b", (4.0, 5.5)), Evidence()))

        own, reused = chosen_of(found["a"]), chosen_of(found["b"])
        assert (reused.attempt, reused.sha256, reused.claim) == (2, own.sha256, own.claim)
        assert (own.frames, reused.frames) == ((24, 72), (96, 132))

    def test_the_take_is_probed_once_for_all_the_shots_that_play_it(self, studio: Studio) -> None:
        evidence = studio.take("a.mp4", take_facts(240))

        studio.judge_all(
            (TAKE, evidence),
            (reuse_of("b", (0.0, 1.0)), Evidence()),
            (reuse_of("c", (4.0, 5.0)), Evidence()),
        )

        assert studio.prober.names == ["a.mp4"]

    def test_two_shots_of_one_take_get_each_their_own_frames(self, studio: Studio) -> None:
        found = studio.judge_all(
            (
                ShotSpec("a", "generated", planned_s=1.0, clip_range=(0.0, 1.0)),
                studio.take("a.mp4", take_facts(240)),
            ),
            (reuse_of("b", (2.0, 3.0)), Evidence()),
            (reuse_of("c", (2.0, 3.5)), Evidence()),
        )

        assert [frames_of(found[name]) for name in ("a", "b", "c")] == [
            (0, 24),
            (48, 72),
            (48, 84),
        ]

    def test_a_shot_may_come_before_its_take_in_the_list(self, studio: Studio) -> None:
        found = studio.judge_all(
            (reuse_of("b", (2.0, 3.0)), Evidence()),
            (TAKE, studio.take("a.mp4", take_facts(240))),
        )

        assert frames_of(found["b"]) == (48, 72)

    def test_a_window_past_the_end_of_the_take_refuses_that_shot_only(self, studio: Studio) -> None:
        found = studio.judge_all(
            (TAKE, studio.take("a.mp4", take_facts(100))),
            (reuse_of("b", (3.0, 4.0)), Evidence()),
            (reuse_of("c", (4.0, 4.5)), Evidence()),
        )

        assert chosen_of(found["a"]).status == "ok"
        assert chosen_of(found["b"]).status == "ok"
        refused = chosen_of(found["c"])
        assert (refused.kind, refused.status) == (VerdictKind.RANGE_INVALID, "refused")
        assert refused.reason == "the range ends at frame 108 and the clip has 100 frames"

    def test_a_window_that_fits_only_the_old_take_still_follows_the_take_that_counts(
        self, studio: Studio
    ) -> None:
        both = studio.several(
            studio.take("a_a1.mp4", take_facts(240), attempt=1),
            studio.take("a_a2.mp4", take_facts(100), attempt=2),
        )
        spec = ShotSpec("a", "generated", planned_s=1.0, clip_range=(0.0, 1.0))

        found = studio.judge_all((spec, both), (reuse_of("b", (5.0, 6.0)), Evidence()))

        reused = chosen_of(found["b"])
        assert (reused.attempt, reused.kind) == (2, VerdictKind.RANGE_INVALID)

    def test_a_shot_whose_take_is_no_use_is_refused_with_the_reason_of_the_take(
        self, studio: Studio
    ) -> None:
        found = studio.judge_all(
            (TAKE, studio.take("a.mp4", take_facts(0))),
            (reuse_of("b", (0.0, 1.0)), Evidence()),
        )

        own, reused = chosen_of(found["a"]), chosen_of(found["b"])
        assert reused.kind is own.kind is VerdictKind.PROBE_FAILED
        assert reused.status == "refused"
        assert reused.reason.startswith("the take of shot 'a' is no use: the probe fails")

    def test_a_shot_whose_take_has_nothing_found_has_nothing_found_either(
        self, studio: Studio
    ) -> None:
        found = studio.judge_all((TAKE, Evidence()), (reuse_of("b", (0.0, 1.0)), Evidence()))

        assert found == {"a": None, "b": None}

    def test_a_shot_with_a_window_of_a_take_that_has_a_window_of_its_own_is_unaffected(
        self, studio: Studio
    ) -> None:
        evidence = studio.take("a.mp4", take_facts(60))
        found = studio.judge_all((TAKE, evidence), (reuse_of("b", (0.0, 1.0)), Evidence()))

        assert chosen_of(found["a"]).kind is VerdictKind.RANGE_INVALID
        assert frames_of(found["b"]) == (0, 24)

    def test_shots_of_other_kinds_are_judged_as_before(self, studio: Studio) -> None:
        footage = ShotSpec("f", "footage", clip_range=(1.0, 2.0))
        plain = ShotSpec("p", "generated", planned_s=5.0)

        found = studio.judge_all(
            (footage, studio.take("f.mp4", take_facts(240))),
            (plain, studio.take("p.mp4", take_facts(120))),
            (reuse_of("b", (0.0, 1.0)), Evidence()),
        )

        assert frames_of(found["f"]) == (24, 48)
        assert frames_of(found["p"]) is None
        assert found["b"] is None

    def test_the_outcomes_come_in_the_order_of_the_shots(self, studio: Studio) -> None:
        evidence = studio.take("a.mp4", take_facts(240))
        shots = [
            (reuse_of("c", (4.0, 5.0)), Evidence()),
            (TAKE, evidence),
            (reuse_of("b", (0.0, 1.0)), Evidence()),
        ]

        outcomes = studio.judge.judge_all(shots)

        assert [outcome and outcome.chosen.frames for outcome in outcomes] == [
            (96, 120),
            (24, 72),
            (0, 24),
        ]


class TestTheStepsAreChecked:
    def test_a_reuse_needs_a_spec_that_takes_from_a_shot(self, studio: Studio) -> None:
        with pytest.raises(ValueError, match="spec must be a ShotSpec that takes from a shot"):
            studio.judge.reuse(TAKE, None)

    def test_a_reuse_needs_the_outcome_of_a_take(self, studio: Studio) -> None:
        with pytest.raises(ValueError, match="take must be an Outcome or None"):
            studio.judge.reuse(reuse_of("b", (0.0, 1.0)), "ok")  # type: ignore[arg-type]

    def test_a_window_needs_a_spec_and_an_outcome(self, studio: Studio) -> None:
        outcome = studio.judge.judge(TAKE, studio.take("a.mp4", take_facts(240)))
        assert outcome is not None

        with pytest.raises(ValueError, match="spec must be a ShotSpec"):
            studio.judge.window("a", outcome)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="outcome must be an Outcome"):
            studio.judge.window(TAKE, "ok")  # type: ignore[arg-type]
