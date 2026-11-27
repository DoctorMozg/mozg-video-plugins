"""The generation plan as a whole: its order, its dependencies, its contract and its refusals."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.contract_schema import bundled_contract, pinned_version
from dramakit.export_model import Export
from dramakit.export_refs import Folders
from dramakit.export_requests import Request, RequestKind
from export_docs import (
    IN_A_SERIES,
    LIP_SYNC,
    Json,
    MakeSubject,
    as_footage,
    expectation_keys,
    ids,
    left_out_paths,
    plan_of,
    problem_lines,
    problem_paths,
    problems_at,
    request,
    requests,
    waits_for_later,
    waits_wrongly,
)
from frame_docs import ON_FRAME

SuiteExample = Callable[[str, str], dict[str, object]]

HARBOUR_IDS = [
    "harbour-plate",
    "fisherman-ref",
    "narration_s01",
    "cue_bed",
    "s01",
    "s02",
    "s03",
    "s04",
]
ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")

EVERY_SHOT_FOOTAGE: Json = {
    "brief.mode": "mixed",
    "brief.generator_profile": None,
    **as_footage(0, 1, 2, 3),
}


@pytest.fixture
def harbour_plan(make_subject: MakeSubject) -> Export:
    return plan_of(make_subject)


class TestHarbourPlan:
    def test_it_has_no_problem_and_leaves_nothing_out(self, harbour_plan: Export) -> None:
        assert harbour_plan.ok
        assert harbour_plan.left_out == ()

    def test_it_is_named_after_the_package_and_carries_the_version_of_the_contract(
        self, harbour_plan: Export, suite_example: SuiteExample
    ) -> None:
        document = harbour_plan.document
        example = suite_example("generation-plan", "harbour-morning")
        assert document["contract_version"] == example["contract_version"]
        assert document["plan_id"] == "harbour-morning-plan"
        assert document["project"] == "harbour-morning"

    def test_it_is_written_as_a_plan_of_the_version_the_bundled_schema_pins(
        self, harbour_plan: Export
    ) -> None:
        assert harbour_plan.document["contract_version"] == pinned_version("generation-plan")

    def test_it_sets_no_defaults_no_output_dir_and_no_price(self, harbour_plan: Export) -> None:
        assert set(harbour_plan.document) == {
            "contract_version",
            "plan_id",
            "project",
            "film_folder",
            "requests",
        }
        assert "est_usd" not in {key for each in requests(harbour_plan) for key in each}

    def test_plates_come_first_then_speech_then_music_then_the_shots_in_play_order(
        self, harbour_plan: Export
    ) -> None:
        assert ids(harbour_plan) == HARBOUR_IDS

    def test_it_counts_what_it_made_by_kind(self, harbour_plan: Export) -> None:
        assert harbour_plan.counts == {
            "requests": 8,
            "video": 4,
            "image": 2,
            "speech": 1,
            "music": 1,
            "sound": 0,
        }
        assert not harbour_plan.is_empty

    def test_it_fits_the_contract_of_the_plugin_that_runs_it(self, harbour_plan: Export) -> None:
        assert bundled_contract("generation-plan").validate(harbour_plan.document) == []

    def test_it_is_the_same_every_time(self, make_subject: MakeSubject) -> None:
        assert plan_of(make_subject).document == plan_of(make_subject).document

    def test_the_expectations_leave_out_the_size_the_vendor_does_not_state(
        self, harbour_plan: Export
    ) -> None:
        assert expectation_keys(harbour_plan) == {"duration_s", "fps", "has_audio", "window"}


FILM = Path("/work/MyFilm")
NO_FILM_FOLDER: Json = {"brief.film_folder": None}
OUT_OF = {
    "harbour-plate": "media/plates",
    "fisherman-ref": "media/plates",
    "narration_s01": "media/audio/voice",
    "cue_bed": "media/audio/music",
    "s01": "media/takes/s01",
    "s02": "media/takes/s02",
    "s03": "media/takes/s03",
    "s04": "media/takes/s04",
}


def outs_of(export: Export) -> dict[str, object]:
    return {each["id"]: each.get("out") for each in requests(export)}


class TestTheFilmFolder:
    def test_a_package_that_names_the_film_folder_puts_each_request_in_a_folder_by_kind(
        self, harbour_plan: Export
    ) -> None:
        assert outs_of(harbour_plan) == OUT_OF

    def test_a_shot_has_a_folder_of_its_own_for_all_its_takes(self, harbour_plan: Export) -> None:
        folders = [each for name, each in outs_of(harbour_plan).items() if name.startswith("s0")]

        assert len(set(folders)) == len(folders) == 4

    def test_a_drawn_first_frame_goes_to_the_frames_folder_and_the_plates_stay_plates(
        self, make_subject: MakeSubject
    ) -> None:
        found = outs_of(plan_of(make_subject, ON_FRAME))

        assert found["frame-1"] == "media/frames"
        assert found["harbour-plate"] == found["fisherman-ref"] == "media/plates"

    def test_a_footage_package_puts_the_voice_it_asks_for_in_the_voice_folder(
        self, make_subject: MakeSubject
    ) -> None:
        assert outs_of(plan_of(make_subject, base="kitchen")) == {
            "narration_f03": "media/audio/voice"
        }

    @pytest.mark.parametrize(
        ("film", "output", "written"),
        [
            pytest.param(".", FILM / "drama/export/r1", "../..", id="a film at the package"),
            pytest.param("..", FILM / "drama/export/r1", "../../..", id="a package in drama"),
            pytest.param("..", FILM / "drama", "..", id="a plan beside the package"),
            pytest.param("..", Path("/elsewhere/out"), "../../work/MyFilm", id="a plan elsewhere"),
        ],
    )
    def test_the_folder_is_named_from_the_folder_the_plan_is_written_in(
        self, make_subject: MakeSubject, film: str, output: Path, written: str
    ) -> None:
        folders = Folders(FILM / "drama", output)

        export = plan_of(make_subject, {"brief.film_folder": film}, folders=folders)

        assert export.document["film_folder"] == written

    def test_without_the_folders_it_stays_as_the_package_says(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"brief.film_folder": ".."})

        assert export.document["film_folder"] == ".."

    def test_a_package_without_a_film_folder_gets_a_plan_with_neither_field(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, NO_FILM_FOLDER)

        assert "film_folder" not in export.document
        assert {key for each in requests(export) for key in each}.isdisjoint({"out"})

    def test_the_other_fields_of_a_request_do_not_depend_on_the_folder(
        self, make_subject: MakeSubject
    ) -> None:
        with_folder, without = plan_of(make_subject), plan_of(make_subject, NO_FILM_FOLDER)

        stripped = [{k: v for k, v in each.items() if k != "out"} for each in requests(with_folder)]

        assert stripped == requests(without)

    def test_the_plan_with_the_folders_fits_the_contract(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, ON_FRAME, folders=Folders(FILM / "drama", FILM / "drama"))

        assert export.ok
        assert bundled_contract("generation-plan").validate(export.document) == []

    def test_a_video_request_carries_its_context_shows_and_folder_between_links_and_priority(
        self, harbour_plan: Export
    ) -> None:
        keys = list(request(harbour_plan, "s01"))

        assert keys.index("links") + 1 == keys.index("context")
        assert keys.index("context") + 1 == keys.index("shows")
        assert keys.index("shows") + 1 == keys.index("out") == keys.index("priority") - 1


def join_ids(export: Export) -> dict[str, list[str]]:
    """The joint ids each request carries, for the requests that carry any."""
    return {
        each["id"]: [join["id"] for join in each["joins"]]
        for each in requests(export)
        if "joins" in each
    }


class TestTheSeries:
    @pytest.mark.parametrize(
        ("folders", "written"),
        [
            pytest.param(None, "series/bible.json", id="no folders"),
            pytest.param(
                Folders(FILM / "drama", FILM / "drama/export/r1"),
                "../../series/bible.json",
                id="a plan in the export folder",
            ),
        ],
    )
    def test_an_episode_names_its_series_and_bible_from_the_plan(
        self, make_subject: MakeSubject, folders: Folders | None, written: str
    ) -> None:
        export = plan_of(make_subject, IN_A_SERIES, folders=folders)

        assert export.document["series"] == {"series_id": "last-ferry", "bible": written}
        assert bundled_contract("generation-plan").validate(export.document) == []

    def test_a_package_of_no_series_gets_a_plan_without_one(self, harbour_plan: Export) -> None:
        assert "series" not in harbour_plan.document


class TestTheJoins:
    def test_each_take_carries_the_joints_of_its_shot_and_nothing_else_does(
        self, harbour_plan: Export
    ) -> None:
        assert join_ids(harbour_plan) == {
            "s01": ["s01-to-s02"],
            "s02": ["s01-to-s02", "s02-to-s03"],
            "s03": ["s02-to-s03", "s03-to-s04"],
            "s04": ["s03-to-s04"],
        }

    def test_the_joins_come_last_in_a_request(self, harbour_plan: Export) -> None:
        assert list(request(harbour_plan, "s02"))[-1] == "joins"

    def test_a_shot_whose_request_cannot_be_made_is_left_out_of_both_sides(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"shots[0].planned_s": 40})

        assert join_ids(export) == {
            "s02": ["s02-to-s03"],
            "s03": ["s02-to-s03", "s03-to-s04"],
            "s04": ["s03-to-s04"],
        }

    def test_a_footage_neighbour_joins_nothing(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {"brief.mode": "mixed", **as_footage(3)})

        assert join_ids(export)["s03"] == ["s02-to-s03"]
        assert bundled_contract("generation-plan").validate(export.document) == []

    def test_a_request_that_makes_no_take_takes_no_join(self) -> None:
        plate = Request(id="plate", kind=RequestKind.IMAGE, endpoint="e", input={}, origin="o")

        with pytest.raises(ValueError, match="request plate makes image, and only a take joins"):
            plate.with_joins([{"id": "s01-to-s02"}])


class TestDependencies:
    @pytest.mark.parametrize(
        "edits", [{}, {"assets": []}, {"brief.resolution": "1080x1920"}, LIP_SYNC]
    )
    def test_every_request_waits_for_exactly_the_requests_its_input_points_at(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert waits_wrongly(plan_of(make_subject, edits)) == []

    @pytest.mark.parametrize(
        "edits", [{}, {"assets": []}, {"assets": lambda old: [old[1], old[0]]}, LIP_SYNC]
    )
    def test_every_request_comes_after_the_requests_it_waits_for(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        assert waits_for_later(plan_of(make_subject, edits)) == []

    def test_ids_are_unique_and_written_the_way_the_contract_wants(
        self, harbour_plan: Export
    ) -> None:
        found = ids(harbour_plan)
        assert len(set(found)) == len(found)
        assert [each for each in found if not ID_PATTERN.fullmatch(each) or len(each) > 128] == []


class TestFootagePlan:
    def test_a_footage_package_asks_only_for_what_cannot_be_filmed_or_supplied(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, base="kitchen")
        assert export.ok
        assert ids(export) == ["narration_f03"]
        assert left_out_paths(export) == ["audio_cues[0]", "audio_cues[1]"]
        assert bundled_contract("generation-plan").validate(export.document) == []

    def test_a_package_that_asks_for_nothing_is_empty(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {"narration": []}, base="kitchen")
        assert export.is_empty
        assert export.ok
        assert export.document["requests"] == []
        assert left_out_paths(export) == ["audio_cues[0]", "audio_cues[1]"]


class TestMixedPlan:
    def test_a_footage_shot_among_generated_ones_has_no_video_request(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"brief.mode": "mixed", **as_footage(3)})
        assert export.ok
        assert ids(export) == HARBOUR_IDS[:-1]

    def test_a_shot_cannot_continue_from_a_footage_shot(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {"brief.mode": "mixed", **as_footage(1)})
        assert problem_lines(export) == [
            "shots[2].continuity_from: s02 has no generated clip before this shot to take the "
            "end of"
        ]

    def test_a_package_with_no_generated_shot_does_not_need_a_generator_profile(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, EVERY_SHOT_FOOTAGE)
        assert export.ok
        assert ids(export) == HARBOUR_IDS[:4]


class TestAllProblemsTogether:
    def test_independent_faults_are_all_listed_not_only_the_first(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(
            make_subject,
            {
                "shots[0].planned_s": 40,
                "characters[1].voice.voice_id": None,
                "audio_cues[0].range_s": None,
                "assets[1].depends_on": ["ghost"],
            },
        )
        assert problem_paths(export) == [
            "assets[1].depends_on[0]",
            "characters[1].voice.voice_id",
            "audio_cues[0]",
            "shots[0].planned_s",
        ]

    def test_a_package_with_problems_still_makes_the_requests_that_have_none(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"shots[0].planned_s": 40})
        assert not export.ok
        assert export.counts["video"] == 3
        assert problems_at(export, "shots[0]")


class TestMissingProfiles:
    FIELDS = ("image_profile", "voice_profile", "music_profile", "generator_profile")

    @pytest.mark.parametrize("field", FIELDS)
    def test_a_profile_the_plan_needs_and_the_brief_does_not_name_is_a_problem_at_the_brief(
        self, make_subject: MakeSubject, field: str
    ) -> None:
        export = plan_of(make_subject, {f"brief.{field}": None})
        assert problem_paths(export) == [f"brief.{field}"]

    def test_every_missing_profile_is_listed_at_once_in_the_order_the_plan_is_made(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {f"brief.{field}": None for field in self.FIELDS})
        assert problem_paths(export) == [f"brief.{field}" for field in self.FIELDS]

    def test_a_profile_the_shipped_data_lacks_is_a_problem_at_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"brief.music_profile": "ghost_music@1"})
        assert problem_lines(export) == [
            "brief.music_profile: there is no music profile 'ghost_music'; the music profiles "
            "are ['eleven_music_v2.5@1'], so the plan cannot compose 1 music cue"
        ]
