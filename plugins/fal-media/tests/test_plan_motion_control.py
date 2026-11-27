"""The motion control requests of a plan: the reference against its limit, the notice on sound."""

from __future__ import annotations

from pathlib import Path

import pytest
from fal_fetch_docs import audio_stream, probe_document, probed, video_stream
from fal_media_check_docs import A_PICTURE, ProbeByName, plan_in
from fal_plan_docs import Json, MakeFile, request, shipped_estimator, shipped_models
from falkit.plan_checks import PlanChecker
from falkit.plan_media import MediaChecker
from falkit.plan_motion_control import MotionControlChecks
from falkit.plan_schema import PlanSchemas
from falkit.schemas import PinnedSchemas

V3 = "fal-ai/kling-video/v3/pro/motion-control"
V26 = "fal-ai/kling-video/v2.6/standard/motion-control"
SILENT = "keep_original_sound"


def a_dance_of(seconds: float) -> object:
    stream = video_stream(duration=f"{seconds:f}")
    return probed(probe_document([stream, audio_stream()], duration=f"{seconds:f}"))


def motion(*, endpoint: str = V3, **fields: object) -> Json:
    body: dict[str, object] = {
        "image_url": "@file:still.png",
        "video_url": "@file:dance.mp4",
        "character_orientation": "video",
        **fields,
    }
    given = {key: value for key, value in body.items() if value is not None}
    return request(id="dance", endpoint=endpoint, input=given)


@pytest.fixture
def film(make_file: MakeFile) -> Path:
    make_file("film/dance.mp4", b"video")
    return make_file("film/still.png", b"picture").parent


def checks(dance: object) -> MotionControlChecks:
    probe = ProbeByName({"dance.mp4": dance, "still.png": A_PICTURE})  # type: ignore[dict-item]
    return MotionControlChecks(shipped_models(), MediaChecker(shipped_models(), probe))


class TestTheReference:
    @pytest.mark.parametrize(("orientation", "seconds"), [("video", 30), ("image", 10)])
    def test_a_reference_at_the_limit_of_its_orientation_is_no_problem(
        self, film: Path, orientation: str, seconds: float
    ) -> None:
        plan = plan_in(film, motion(character_orientation=orientation))

        assert checks(a_dance_of(seconds)).problems(plan, plan.steps[0]) == ()

    @pytest.mark.parametrize(("orientation", "limit"), [("video", 30), ("image", 10)])
    def test_a_longer_reference_is_a_problem_that_names_both_lengths(
        self, film: Path, orientation: str, limit: int
    ) -> None:
        plan = plan_in(film, motion(character_orientation=orientation))

        found = checks(a_dance_of(limit + 0.5)).problems(plan, plan.steps[0])

        assert len(found) == 1
        assert f"lasts {limit + 0.5:g} s" in found[0]
        assert f"orientation {orientation} takes at most {limit} s" in found[0]
        assert found[0].startswith("input/video_url")

    def test_an_endpoint_of_the_older_version_is_checked_too(self, film: Path) -> None:
        plan = plan_in(film, motion(endpoint=V26, character_orientation="image"))

        assert checks(a_dance_of(10.5)).problems(plan, plan.steps[0])

    def test_a_reference_that_is_not_a_local_file_is_left_to_the_price(self, film: Path) -> None:
        url = "https://v3.fal.media/files/zebra/dance.mp4"
        plan = plan_in(film, motion(video_url=url))

        assert checks(a_dance_of(99)).problems(plan, plan.steps[0]) == ()

    def test_a_file_that_cannot_be_measured_is_left_to_the_media_check(self, film: Path) -> None:
        plan = plan_in(film, motion())

        assert checks(probed("", 1, "Invalid data")).problems(plan, plan.steps[0]) == ()

    def test_an_orientation_that_is_missing_or_unknown_is_left_to_the_schema(
        self, film: Path
    ) -> None:
        for orientation in (None, "both"):
            plan = plan_in(film, motion(character_orientation=orientation))

            assert checks(a_dance_of(99)).problems(plan, plan.steps[0]) == ()

    def test_a_request_of_another_endpoint_is_not_looked_at(self, film: Path) -> None:
        other = request(id="dance", input={"video_url": "@file:dance.mp4", "duration": "4"})
        plan = plan_in(film, other)

        assert checks(a_dance_of(99)).problems(plan, plan.steps[0]) == ()


class TestFaceElements:
    def test_an_element_with_the_orientation_of_the_image_is_a_problem(self, film: Path) -> None:
        plan = plan_in(film, motion(character_orientation="image", elements=[{"x": 1}]))

        found = checks(a_dance_of(5)).problems(plan, plan.steps[0])

        assert found == (
            "input/elements is set with character_orientation image, and the endpoint binds "
            "an element only with the orientation video",
        )

    def test_an_element_with_the_orientation_of_the_video_is_no_problem(self, film: Path) -> None:
        plan = plan_in(film, motion(elements=[{"x": 1}]))

        assert checks(a_dance_of(5)).problems(plan, plan.steps[0]) == ()


class TestTheSoundOfTheReference:
    def test_a_request_that_keeps_the_sound_gets_a_notice_to_mute_licensed_music(
        self, film: Path
    ) -> None:
        for kept in (None, True):
            plan = plan_in(film, motion(keep_original_sound=kept))

            [note] = checks(a_dance_of(5)).notes(plan)

            assert note.startswith("dance: keep_original_sound is not false")
            assert "music" in note

    def test_a_muted_request_gets_none(self, film: Path) -> None:
        plan = plan_in(film, motion())
        muted = plan_in(film, motion(keep_original_sound=False))

        assert muted.steps[0].input[SILENT] is False
        assert checks(a_dance_of(5)).notes(muted) == ()
        assert checks(a_dance_of(5)).notes(plan)

    def test_a_request_of_another_endpoint_gets_none(self, film: Path) -> None:
        plan = plan_in(film, request(id="dance", input={"duration": "4"}))

        assert checks(a_dance_of(5)).notes(plan) == ()


class TestThePoseNotice:
    def test_a_request_with_the_video_orientation_is_told_it_opens_on_the_reference_pose(
        self, film: Path
    ) -> None:
        plan = plan_in(film, motion())

        [note] = checks(a_dance_of(5)).pose_notes(plan)

        assert note.startswith("dance: the take opens on the first pose of the reference video")
        assert "cut into it" in note
        assert "UNTESTED for elements and character_orientation image" in note

    def test_the_image_orientation_is_not_told(self, film: Path) -> None:
        plan = plan_in(film, motion(character_orientation="image"))

        assert checks(a_dance_of(5)).pose_notes(plan) == ()

    def test_a_request_of_another_endpoint_is_not_told(self, film: Path) -> None:
        plan = plan_in(film, request(id="dance", input={"duration": "4"}))

        assert checks(a_dance_of(5)).pose_notes(plan) == ()

    def test_a_plan_review_carries_it(self, film: Path) -> None:
        _, notes = TestInAPlanReview.review(film, a_dance_of(12), motion())

        assert [note for note in notes if "first pose of the reference video" in note]


class TestInAPlanReview:
    @staticmethod
    def review(
        film: Path, dance: object, document: Json
    ) -> tuple[tuple[str, ...], tuple[str, ...]]:
        probe = ProbeByName({"dance.mp4": dance, "still.png": A_PICTURE})  # type: ignore[dict-item]
        media = MediaChecker(shipped_models(), probe)
        checker = PlanChecker(
            shipped_models(), shipped_estimator(), PlanSchemas(PinnedSchemas()), media
        )
        found = checker.review(plan_in(film, document))
        return found.problems, found.notes

    def test_a_muted_request_has_no_problem_and_no_notice(self, film: Path) -> None:
        problems, notes = self.review(film, a_dance_of(12), motion(keep_original_sound=False))

        assert problems == ()
        assert not [note for note in notes if "keep_original_sound" in note]

    def test_a_request_that_keeps_the_sound_is_noted_and_still_passes(self, film: Path) -> None:
        problems, notes = self.review(film, a_dance_of(12), motion())

        assert problems == ()
        assert [note for note in notes if "keep_original_sound" in note]

    def test_a_reference_over_the_limit_is_a_problem_of_the_request(self, film: Path) -> None:
        problems, _ = self.review(film, a_dance_of(31), motion())

        assert len(problems) == 1
        assert problems[0].startswith("dance: input/video_url lasts 31 s")

    def test_a_request_with_no_orientation_is_a_problem_of_the_schema(self, film: Path) -> None:
        problems, _ = self.review(film, a_dance_of(12), motion(character_orientation=None))

        assert any("character_orientation" in problem for problem in problems)

    def test_a_post_endpoint_that_no_rule_prices_is_denied(self, film: Path) -> None:
        other = request(id="dance", endpoint="topaz/interpolate/video", input={"video_url": "x"})

        problems, _ = self.review(film, a_dance_of(12), other)

        assert any("no price rule" in problem for problem in problems)
