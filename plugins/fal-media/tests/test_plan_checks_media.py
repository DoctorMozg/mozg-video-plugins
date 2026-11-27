"""The review of a plan with local media: whose problem each fault is, and the notice."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fal_media_check_docs import A_PICTURE, A_SONG, ProbeByName, holding, plan_in, song_take
from fal_plan_docs import (
    IMAGE_TO_VIDEO,
    Json,
    MakeFile,
    loose_schemas,
    plan_of,
    plate,
    request,
    shipped_estimator,
    shipped_models,
)
from falkit.inputs_catalog import SchemaSource
from falkit.plan_checks import PlanChecker
from falkit.plan_loader import ParsedPlan
from falkit.plan_media import PUBLIC_NOTICE, VOICE_NOTICE, MediaChecker
from falkit.plan_schema import PlanSchemas
from falkit.schemas import PinnedSchemas

CLIP = request()
SEEDANCE = "bytedance/seedance-2.5/reference-to-video"


@pytest.fixture
def film(make_file: MakeFile) -> Path:
    return make_file("film/plate.png", b"picture").parent


@pytest.fixture
def probe() -> ProbeByName:
    return ProbeByName({"plate.png": A_PICTURE})


def checker_on(schemas: SchemaSource, probe: ProbeByName) -> PlanChecker:
    media = MediaChecker(shipped_models(), probe)
    return PlanChecker(shipped_models(), shipped_estimator(), PlanSchemas(schemas), media)


@pytest.fixture
def loose(probe: ProbeByName) -> PlanChecker:
    return checker_on(loose_schemas(), probe)


@pytest.fixture
def pinned(probe: ProbeByName) -> PlanChecker:
    return checker_on(PinnedSchemas(), probe)


def after_clip(*fields: tuple[str, object], step_id: str = "shot") -> Json:
    """A request that waits for `clip`, as a tail or a reference needs."""
    return {**holding(step_id, **dict(fields)), "depends_on": ["clip"]}


class TestWhoseProblemAFaultIs:
    def test_a_missing_file_is_a_problem_of_its_request_alone(
        self, loose: PlanChecker, film: Path
    ) -> None:
        gone = holding("shot", image_urls=["@file:gone.png"])

        found = loose.review(plan_in(film, plate(), gone))

        text = f'input/image_urls[0] holds "@file:gone.png", but {film / "gone.png"} does not exist'
        assert dict(found.input_problems) == {"shot": (text,)}
        assert found.problems == (f"shot: {text}",)
        assert found.plan_problems == ()

    def test_every_request_with_a_faulty_file_gets_its_own_problem(
        self, loose: PlanChecker, film: Path
    ) -> None:
        both = plan_in(
            film,
            holding("one", image_urls=["@file:gone.png"]),
            holding("two", image_urls=["@file:plate.png"]),
            holding("three", image_urls=["@file:lost.png"]),
        )

        found = loose.review(both)

        assert list(found.input_problems) == ["one", "three"]

    def test_the_problems_of_the_schema_come_before_those_of_the_media(
        self, pinned: PlanChecker, film: Path
    ) -> None:
        wrong = holding("shot", prompt="x", duration="forever", image_urls=["@file:gone.png"])

        found = pinned.review(plan_in(film, plate(), wrong))

        assert [problem.split(" ")[1] for problem in found.problems] == [
            "duration",
            "input/duration",
            "input/image_urls[0]",
        ]

    def test_a_request_with_a_wrong_endpoint_shows_nothing_of_its_files(
        self, loose: PlanChecker, probe: ProbeByName, film: Path
    ) -> None:
        unknown = request(
            id="shot", endpoint="vendor/unknown", input={"image_urls": ["@file:gone.png"]}
        )

        found = loose.review(plan_in(film, unknown))

        assert found.problems == (
            "shot: no price rule for the endpoint 'vendor/unknown'; "
            "the guard denies a call it cannot price",
        )
        assert probe.asked == []

    def test_a_good_file_leaves_the_review_clean(self, loose: PlanChecker, film: Path) -> None:
        found = loose.review(
            plan_in(film, plate(), holding("shot", image_urls=["@file:plate.png"]))
        )

        assert (found.problems, dict(found.input_problems), found.plan_problems) == ((), {}, ())


class TestTailsInTheReview:
    def test_a_tail_waits_for_its_request_like_a_reference_does(self, loose: PlanChecker) -> None:
        unlisted = holding("shot", video_urls=["@tail:clip:3"])

        found = loose.review(plan_in(None, CLIP, unlisted))

        assert found.problems == (
            "shot: input/video_urls[0] refers to clip, but depends_on does not list clip",
        )
        assert found.plan_problems == found.problems

    def test_a_tail_of_a_later_request_is_a_fault_of_the_order_alone(
        self, loose: PlanChecker
    ) -> None:
        early = {**holding("shot", video_urls=["@tail:clip:3"]), "depends_on": ["clip"]}

        found = loose.review(plan_in(None, early, CLIP))

        assert found.problems == found.plan_problems
        assert ["comes later in the plan" in problem for problem in found.problems] == [True, True]
        assert dict(found.input_problems) == {}

    def test_seconds_outside_the_window_are_a_problem_of_the_request_alone(
        self, loose: PlanChecker
    ) -> None:
        long = after_clip(("video_urls", ["@tail:clip:99"]))

        found = loose.review(plan_in(None, CLIP, long))

        assert dict(found.input_problems) == {
            "shot": (
                'input/video_urls[0] holds "@tail:clip:99", but a video reference of '
                f"{SEEDANCE} lasts 1.8 to 30.2 s, and this tail asks for 99 s",
            )
        }
        assert found.plan_problems == ()

    def test_a_tail_of_a_request_that_makes_a_picture_is_a_problem_of_the_request(
        self, loose: PlanChecker
    ) -> None:
        pictured = {**holding("shot", video_urls=["@tail:plate:3"]), "depends_on": ["plate"]}

        found = loose.review(plan_in(None, plate(), pictured))

        assert found.problems == (
            'shot: input/video_urls[0] holds "@tail:plate:3", '
            "but plate makes image, and only a video has an end to cut",
        )

    def test_a_good_tail_needs_no_process(self, loose: PlanChecker, probe: ProbeByName) -> None:
        found = loose.review(plan_in(None, CLIP, after_clip(("video_urls", ["@tail:clip:3"]))))

        assert (found.problems, probe.asked) == ((), [])


class TestPartsInTheReview:
    @staticmethod
    def part_after_clip(window: str = "0:3", *, depends: bool = True) -> Json:
        listed = {"depends_on": ["clip"]} if depends else {}
        return {**song_take(f"@part:clip:{window}"), **listed}

    def test_a_part_waits_for_its_request_like_a_tail_does(self, loose: PlanChecker) -> None:
        found = loose.review(plan_in(None, CLIP, self.part_after_clip(depends=False)))

        assert found.problems == (
            "take: input/target_audio_url refers to clip, but depends_on does not list clip",
        )
        assert found.plan_problems == found.problems

    def test_a_part_of_a_later_request_is_a_fault_of_the_order_alone(
        self, loose: PlanChecker
    ) -> None:
        found = loose.review(plan_in(None, self.part_after_clip(), CLIP))

        assert found.problems == found.plan_problems
        assert ["comes later in the plan" in problem for problem in found.problems] == [True, True]
        assert dict(found.input_problems) == {}

    def test_a_part_of_a_request_that_makes_a_picture_is_a_problem_of_the_request(
        self, loose: PlanChecker
    ) -> None:
        pictured = {**song_take("@part:plate:0:3"), "depends_on": ["plate"]}

        found = loose.review(plan_in(None, plate(), pictured))

        assert found.problems == (
            'take: input/target_audio_url holds "@part:plate:0:3", but plate makes image, '
            "and only a video, speech, music or sound has a sound to cut",
        )
        assert found.plan_problems == ()

    def test_a_default_that_asks_for_silent_videos_leaves_a_part_of_one_without_sound(
        self, loose: PlanChecker
    ) -> None:
        document = plan_of(CLIP, self.part_after_clip(), defaults={"generate_audio": False})

        found = loose.review(replace(document, folder=None))

        assert found.problems == (
            'take: input/target_audio_url holds "@part:clip:0:3", but clip sets generate_audio '
            "to false, so its video has no sound to cut",
        )

    def test_a_good_part_needs_no_process_and_carries_the_notices_of_a_voice(
        self, loose: PlanChecker, probe: ProbeByName
    ) -> None:
        found = loose.review(plan_in(None, CLIP, self.part_after_clip()))

        assert (found.problems, probe.asked) == ((), [])
        assert found.notes == (PUBLIC_NOTICE, VOICE_NOTICE)


class TestTheNoticeThatUploadsArePublic:
    def test_a_plan_with_a_file_carries_it(self, loose: PlanChecker, film: Path) -> None:
        found = loose.review(plan_in(film, holding("shot", image_urls=["@file:plate.png"])))

        assert found.notes == (PUBLIC_NOTICE,)

    def test_a_plan_with_a_tail_carries_it(self, loose: PlanChecker) -> None:
        found = loose.review(plan_in(None, CLIP, after_clip(("video_urls", ["@tail:clip:3"]))))

        assert found.notes == (PUBLIC_NOTICE,)

    def test_a_plan_with_a_slice_carries_it_and_the_notice_about_the_voice(
        self, make_file: MakeFile
    ) -> None:
        folder = make_file("film/song.wav", b"a song").parent
        checker = checker_on(loose_schemas(), ProbeByName({"song.wav": A_SONG}))

        found = checker.review(plan_in(folder, song_take("@slice:song.wav:12:20")))

        assert found.problems == ()
        assert found.notes == (PUBLIC_NOTICE, VOICE_NOTICE)

    def test_a_plan_without_either_does_not(self, loose: PlanChecker) -> None:
        found = loose.review(plan_in(None, plate(), holding("shot", image_urls=["@ref:plate"])))

        assert found.notes == ()

    def test_it_comes_after_the_notes_of_the_defaults(
        self, pinned: PlanChecker, film: Path
    ) -> None:
        shot = request(
            id="shot",
            endpoint=IMAGE_TO_VIDEO,
            input={"image_url": "@file:plate.png", "prompt": "waves"},
        )
        document = plan_of(plate(), shot, defaults={"aspect_ratio": "9:16"})

        found = pinned.review(replace(document, folder=film))

        assert found.problems == ()
        assert found.notes == (
            'shot: the plan default aspect_ratio "9:16" is left out; '
            'bytedance/seedance-2.5/image-to-video allows only "auto"',
            PUBLIC_NOTICE,
        )

    def test_a_plan_that_could_not_be_read_has_none(self, loose: PlanChecker) -> None:
        found = loose.check(ParsedPlan(None, ("the file is not JSON",)))

        assert found.notes == ()
