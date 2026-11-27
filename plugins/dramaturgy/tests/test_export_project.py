"""The project block of a manifest: the timeline rate, the frame and the disclosure."""

from __future__ import annotations

from typing import ClassVar

import pytest
from export_docs import Json, MakeSubject, as_footage, block, manifest_of, problem_lines

STILLS: Json = {f"shots[{place}].origin": "still" for place in range(4)}


def project_of(make_subject: MakeSubject, edits: Json | None = None, base: str = "harbour") -> Json:
    return block(manifest_of(make_subject, edits, base=base), "project")


class TestProject:
    def test_a_generated_package_runs_at_the_rate_of_the_generator(
        self, make_subject: MakeSubject
    ) -> None:
        assert project_of(make_subject) == {
            "name": "Harbour Morning",
            "timeline_fps": 24,
            "fps_reason": "the generator renders at 24 fps",
            "width": 720,
            "height": 1280,
            "language": "en",
            "disclosure": {"ai_generated": True},
        }

    def test_a_footage_package_runs_at_the_rate_of_its_camera(
        self, make_subject: MakeSubject
    ) -> None:
        assert project_of(make_subject, base="kitchen") == {
            "name": "Kitchen Recap",
            "timeline_fps": 30,
            "fps_reason": "the camera shot at 30 fps",
            "width": 1080,
            "height": 1920,
            "language": "en",
            "disclosure": {"ai_generated": False},
        }

    @pytest.mark.parametrize(
        ("package_id", "name"),
        [
            ("harbour-morning", "Harbour Morning"),
            ("kitchen_recap", "Kitchen Recap"),
            ("tv-spot.v2", "Tv Spot V2"),
            ("TV-spot", "TV Spot"),
            ("x", "X"),
            ("---", "---"),
        ],
    )
    def test_the_name_is_the_id_written_for_people(
        self, make_subject: MakeSubject, package_id: str, name: str
    ) -> None:
        assert project_of(make_subject, {"package_id": package_id})["name"] == name

    @pytest.mark.parametrize(
        ("resolution", "ratio", "width", "height"),
        [
            ("720p", "9:16", 720, 1280),
            ("1080p", "16:9", 1920, 1080),
            ("1080x1920", "9:16", 1080, 1920),
            ("720p", "1:1", 720, 720),
        ],
    )
    def test_the_frame_is_the_size_of_the_brief(
        self, make_subject: MakeSubject, resolution: str, ratio: str, width: int, height: int
    ) -> None:
        edits = {"brief.resolution": resolution, "brief.aspect_ratio": ratio}
        project = project_of(make_subject, edits)
        assert (project["width"], project["height"]) == (width, height)

    def test_a_package_with_no_generated_shot_is_not_disclosed_as_ai_generated(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"brief.mode": "footage", **as_footage(0, 1, 2, 3)}
        assert project_of(make_subject, edits)["disclosure"] == {"ai_generated": False}

    def test_one_generated_shot_among_footage_discloses_the_package_as_ai_generated(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"brief.mode": "mixed", **as_footage(0, 1, 2)}
        assert project_of(make_subject, edits)["disclosure"] == {"ai_generated": True}


class TestTheFrameOfAGeneratedTake:
    """A tier at an aspect ratio is a size the generator returns, which is not always the one
    worked out from the ratio: H3 Max gives 768x1344 at 9:16, not 768x1366."""

    PILOT: ClassVar[Json] = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p"}

    def test_the_frame_is_the_size_the_generator_was_measured_to_return(
        self, make_subject: MakeSubject
    ) -> None:
        project = project_of(make_subject, self.PILOT)

        assert (project["width"], project["height"]) == (768, 1344)

    def test_a_measured_size_needs_no_note(self, make_subject: MakeSubject) -> None:
        assert manifest_of(make_subject, self.PILOT).notes == ()

    def test_a_size_nothing_recorded_is_worked_out_and_the_export_says_so(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject)

        assert (block(export, "project")["width"], block(export, "project")["height"]) == (
            720,
            1280,
        )
        assert [note.line for note in export.notes] == [
            "brief.resolution: 720p at 9:16 is worked out as 720x1280, because seedance-2.5 "
            "records no measured size for it (UNTESTED)"
        ]

    def test_a_size_in_pixels_is_taken_as_it_stands_without_a_note(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {**self.PILOT, "brief.resolution": "768x1366"})

        assert (block(export, "project")["width"], block(export, "project")["height"]) == (
            768,
            1366,
        )
        assert export.notes == ()

    def test_a_package_without_a_generated_shot_has_nothing_to_say_of_a_generator(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, base="kitchen")

        assert export.notes == ()


class TestTimelineRate:
    @pytest.mark.parametrize(
        ("places", "fps", "reason"),
        [
            ((0, 1, 2), 30, "the camera shot at 30 fps for most of the picture"),
            ((3,), 24, "the generator renders at 24 fps for most of the picture"),
            ((2, 3), 24, "the generator renders at 24 fps for most of the picture"),
            ((0, 1), 30, "the camera shot at 30 fps for most of the picture"),
        ],
        ids=["mostly footage", "mostly generated", "tie, generated first", "tie, footage first"],
    )
    def test_the_rate_is_the_one_most_of_the_picture_runs_at_and_a_tie_goes_to_the_first_shot(
        self, make_subject: MakeSubject, places: tuple[int, ...], fps: int, reason: str
    ) -> None:
        project = project_of(make_subject, {"brief.mode": "mixed", **as_footage(*places)})
        assert (project["timeline_fps"], project["fps_reason"]) == (fps, reason)

    def test_a_camera_and_a_generator_at_the_same_rate_share_the_reason(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"brief.mode": "mixed", **as_footage(3, fps=24)}
        project = project_of(make_subject, edits)
        assert project["fps_reason"] == "the generator renders and the camera shot at 24 fps"

    def test_a_fractional_rate_is_kept(self, make_subject: MakeSubject) -> None:
        edits = {"brief.mode": "footage", **as_footage(0, 1, 2, 3, fps=29.97)}
        assert project_of(make_subject, edits)["timeline_fps"] == 29.97


class TestRefusals:
    def test_a_clip_without_a_rate_cannot_set_the_rate_of_the_timeline(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"brief.mode": "footage", **as_footage(0, 1, 2, 3, fps=None)}
        export = manifest_of(make_subject, edits)
        assert problem_lines(export) == [
            "footage[0].fps: A001_C001 names no fps, and the timeline rate comes from it"
        ]

    def test_generated_shots_need_the_generator_profile_to_set_the_rate(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"brief.generator_profile": None})
        assert problem_lines(export) == [
            "brief.generator_profile: the brief names no generator profile, "
            "so the rate of 4 generated shots is not known"
        ]

    def test_a_package_of_stills_and_titles_has_no_rate_to_set(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, STILLS)
        assert problem_lines(export) == [
            "shots: no generated or footage shot sets the rate of the timeline"
        ]

    def test_a_resolution_that_is_no_size_is_a_problem_at_the_resolution(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"brief.resolution": "4K"})
        assert problem_lines(export) == [
            "brief.resolution: the resolution '4K' is neither a size such as 1080x1920 "
            "nor a tier such as 720p"
        ]

    def test_an_aspect_ratio_that_gives_no_size_to_a_tier_is_a_problem_at_the_ratio(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"brief.aspect_ratio": "0:5"})
        assert problem_lines(export) == [
            "brief.aspect_ratio: the aspect ratio '0:5' is not two whole numbers such as 9:16, "
            "which the tier 720p needs to give the size"
        ]

    def test_a_manifest_with_a_problem_is_still_returned_without_a_project(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"brief.resolution": "4K"})
        assert not export.ok
        assert export.document["project"] == {}
