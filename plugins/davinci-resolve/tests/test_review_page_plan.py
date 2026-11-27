"""The timeline of the review page when a conform plan is given: its tracks, gaps and needs."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from conform_model_docs import (
    finding,
    gap_segment,
    insert_lane,
    insert_placement,
    manifest_ref,
    music_track,
    picture_file,
)
from dvrkit.manifest_checks import Finding
from dvrkit.review_page_build import SectionBuilder, SectionInputError, SectionSources
from dvrkit.review_page_io import ReviewFolder
from review_page_docs import (
    Film,
    document_of,
    plan_for,
    plan_with_insert,
    section_of,
    track_names,
    track_of,
)


def clip_named(track: dict[str, Any], label: str) -> dict[str, Any]:
    clips: list[dict[str, Any]] = track["clips"]
    (found,) = [clip for clip in clips if clip["label"] == label]
    return found


class TestPicturesOfThePlan:
    def test_the_timeline_has_the_name_rate_and_length_of_the_plan(self, review_film: Film) -> None:
        section = section_of(review_film, plan_for(review_film))

        timeline = document_of(section)["timeline"]
        assert (timeline["name"], timeline["fps"], timeline["duration_s"]) == ("Harbour", 24, 8)

    def test_a_shot_is_a_placed_clip_that_links_its_file_from_review(
        self, review_film: Film
    ) -> None:
        section = section_of(review_film, plan_for(review_film))

        assert clip_named(track_of(section, "V1"), "s01") == {
            "label": "s01",
            "shot": "s01",
            "start_s": 0,
            "end_s": 4,
            "file": "../media/s01.mov",
            "in_s": 0,
            "state": "placed",
        }

    def test_a_gap_is_a_clip_in_the_state_gap_with_no_file(self, review_film: Film) -> None:
        section = section_of(review_film, plan_for(review_film))

        assert clip_named(track_of(section, "V1"), "s02 gap") == {
            "label": "s02 gap",
            "shot": "s02",
            "start_s": 4,
            "end_s": 8,
            "state": "gap",
        }

    def test_a_plan_of_only_gaps_still_has_its_timeline(self, review_film: Film) -> None:
        plan = plan_for(
            review_film,
            segments=(gap_segment(start_frame=0),),
            media=(),
            stems=(),
            audio_tracks=(),
            captions=(),
            markers=(),
            findings=(),
        )

        section = section_of(review_film, plan)

        assert [clip["state"] for clip in track_of(section, "V1")["clips"]] == ["gap"]
        assert track_names(section) == ["V1"]

    def test_the_name_falls_back_to_the_manifest_id_when_the_project_has_none(
        self, review_film: Film
    ) -> None:
        plan = plan_for(review_film)
        unnamed = replace(plan, project=replace(plan.project, name=None))

        section = section_of(review_film, unnamed)

        assert document_of(section)["timeline"]["name"] == "demo"


class TestInsertsAndSound:
    def test_an_insert_is_a_clip_on_the_track_above_the_pictures(self, review_film: Film) -> None:
        section = section_of(review_film, plan_with_insert(review_film))

        assert track_names(section)[:2] == ["V2", "V1"]
        assert track_of(section, "V2")["clips"] == [
            {
                "label": "i01",
                "shot": "i01",
                "start_s": 1,
                "end_s": 3,
                "file": "../media/i01.mov",
                "in_s": 0,
                "state": "placed",
            }
        ]

    def test_inserts_on_two_tracks_are_listed_highest_first(self, review_film: Film) -> None:
        plan = plan_with_insert(
            review_film,
            inserts=(insert_placement(), insert_placement(shot_id="i02", track=3)),
        )

        assert track_names(section_of(review_film, plan))[:3] == ["V3", "V2", "V1"]

    def test_the_sound_of_a_picture_is_on_a1_and_a_stem_on_the_track_of_the_plan(
        self, review_film: Film
    ) -> None:
        section = section_of(review_film, plan_for(review_film))

        assert track_names(section) == ["V1", "A1", "A2"]
        assert [clip["label"] for clip in track_of(section, "A1")["clips"]] == ["s01"]
        assert track_of(section, "A2")["clips"] == [
            {
                "label": "bed",
                "start_s": 0,
                "end_s": 8,
                "file": "../media/bed.wav",
                "in_s": 0,
                "state": "placed",
            }
        ]

    def test_the_sound_of_a_muted_take_is_on_a1_and_says_it_is_switched_off(
        self, review_film: Film
    ) -> None:
        plan = plan_for(review_film)
        muted = replace(plan.segments[0], muted=True)

        section = section_of(review_film, replace(plan, segments=(muted, *plan.segments[1:])))

        clips = track_of(section, "A1")["clips"]
        assert [(clip["label"], clip["shot"]) for clip in clips] == [
            ("s01 (own sound muted)", "s01")
        ]

    def test_a_picture_without_sound_leaves_a1_out(self, review_film: Film) -> None:
        mute = picture_file(path=str(review_film.media("s01.mov")), has_audio=False)
        plan = plan_for(review_film)

        section = section_of(review_film, replace(plan, media=(mute, plan.media[1])))

        assert "A1" not in track_names(section)

    @pytest.mark.parametrize("mode", ["add", "duck"])
    def test_the_sound_that_an_insert_adds_goes_on_its_lane_beside_the_stems(
        self, review_film: Film, mode: str
    ) -> None:
        plan = plan_with_insert(
            review_film,
            inserts=(insert_placement(sound=mode, sound_track=3),),
            audio_tracks=(music_track(), insert_lane()),
        )

        section = section_of(review_film, plan)

        assert [clip["label"] for clip in track_of(section, "A3")["clips"]] == ["i01"]
        assert track_of(section, "A3")["clips"][0]["shot"] == "i01"

    def test_an_insert_that_speaks_for_itself_cuts_the_picture_sound_around_its_own(
        self, review_film: Film
    ) -> None:
        plan = plan_with_insert(
            review_film, inserts=(insert_placement(sound="own", sound_track=1),)
        )

        clips = track_of(section_of(review_film, plan), "A1")["clips"]

        assert [(c["shot"], c["start_s"], c["end_s"], c["in_s"]) for c in clips] == [
            ("s01", 0, 1, 0),
            ("i01", 1, 3, 0),
            ("s01", 3, 4, 3),
        ]


class TestNeedsOfThePlan:
    def test_a_finding_of_the_plan_is_a_need_that_names_its_shot(self, review_film: Film) -> None:
        section = section_of(review_film, plan_for(review_film))

        assert document_of(section)["needs"] == [
            {
                "level": "warning",
                "text": "shot s02 has no file",
                "rule": "status_missing",
                "shot": "s02",
                "where": "/shots/1",
            }
        ]

    def test_a_failure_is_an_error_and_comes_before_the_warnings(self, review_film: Film) -> None:
        plan = plan_for(
            review_film,
            findings=(finding("warn"), finding("fail", code="must_missing", path="/shots/0")),
        )

        levels = [need["level"] for need in document_of(section_of(review_film, plan))["needs"]]

        assert levels == ["error", "warning"]

    def test_a_finding_outside_the_shots_names_no_shot(self, review_film: Film) -> None:
        plan = plan_for(review_film, findings=(finding(code="stem_missing", path="/stems/0"),))

        (need,) = document_of(section_of(review_film, plan))["needs"]

        assert "shot" not in need
        assert need["where"] == "/stems/0"

    def test_a_pointer_past_the_shots_of_the_manifest_names_no_shot(
        self, review_film: Film
    ) -> None:
        plan = plan_for(review_film, findings=(finding(path="/shots/9"),))

        (need,) = document_of(section_of(review_film, plan))["needs"]

        assert "shot" not in need

    def test_a_plan_with_no_findings_has_no_needs(self, review_film: Film) -> None:
        section = section_of(review_film, plan_for(review_film, findings=()))

        assert document_of(section)["needs"] == []


def needs_of(film: Film, *findings: Finding) -> list[dict[str, Any]]:
    section = section_of(film, plan_for(film, findings=findings))
    needs: list[dict[str, Any]] = document_of(section)["needs"]
    return needs


def at(*paths: str) -> tuple[Finding, ...]:
    return tuple(finding(code="colour_untagged", path=path, message="untagged") for path in paths)


class TestFoldedNeeds:
    def test_findings_of_one_code_are_one_need_that_names_their_places(
        self, review_film: Film
    ) -> None:
        assert needs_of(review_film, *at("/shots/0", "/shots/1/file", "/stems/0", "")) == [
            {
                "level": "warning",
                "text": "untagged (4 in all, at s01, s02, /stems/0, (plan))",
                "rule": "colour_untagged",
            }
        ]

    def test_past_five_places_the_rest_are_counted_and_a_place_is_named_once(
        self, review_film: Film
    ) -> None:
        paths = ("/shots/0", "/shots/0", *(f"/stems/{n}" for n in range(6)))

        (need,) = needs_of(review_film, *at(*paths))

        assert need["text"] == (
            "untagged (8 in all, at s01, /stems/0, /stems/1, /stems/2, /stems/3 and 2 more)"
        )

    def test_codes_and_levels_stay_apart_in_the_order_they_came(self, review_film: Film) -> None:
        stop = finding("fail", code="colour_untagged", path="/shots/1", message="stops")
        other = finding(code="stem_trimmed", path="/stems/0", message="cut")

        needs = needs_of(review_film, *at("/shots/0"), other, stop, *at("/shots/1"))

        assert [(need["level"], need["rule"], need["text"]) for need in needs] == [
            ("error", "colour_untagged", "stops"),
            ("warning", "colour_untagged", "untagged (2 in all, at s01, s02)"),
            ("warning", "stem_trimmed", "cut"),
        ]


class TestFilesThatAreGone:
    def test_a_missing_file_leaves_the_clip_without_a_link_and_raises_one_need(
        self, review_film: Film
    ) -> None:
        plan = plan_for(review_film, findings=())
        review_film.media("s01.mov").unlink()

        section = section_of(review_film, plan)

        assert "file" not in clip_named(track_of(section, "V1"), "s01")
        # The picture is on V1 and its sound on A1: the file is one, so is the need.
        (need,) = document_of(section)["needs"]
        assert need["level"] == "error"
        assert need["shot"] == "s01"
        assert "s01.mov" in need["text"]

    def test_a_missing_stem_file_raises_a_need_with_no_shot(self, review_film: Film) -> None:
        plan = plan_for(review_film, findings=())
        review_film.media("bed.wav").unlink()

        (need,) = document_of(section_of(review_film, plan))["needs"]

        assert "shot" not in need
        assert "bed.wav" in need["text"]

    def test_a_directory_in_place_of_a_file_is_not_linked(self, review_film: Film) -> None:
        plan = plan_for(review_film, findings=())
        review_film.media("bed.wav").unlink()
        review_film.media("bed.wav").mkdir()

        section = section_of(review_film, plan)

        assert "file" not in track_of(section, "A2")["clips"][0]


class TestPlanOfAnotherManifest:
    def test_it_is_refused_with_both_ids(self, review_film: Film) -> None:
        plan = plan_for(review_film, manifest=manifest_ref(manifest_id="other"))

        with pytest.raises(SectionInputError, match=r"'other'.*'demo'"):
            section_of(review_film, plan)

    def test_a_plan_that_cannot_be_read_is_refused_with_its_path(self, review_film: Film) -> None:
        plan_file = review_film.media("junk.json")
        plan_file.write_text("{}", encoding="utf-8")
        builder = SectionBuilder(ReviewFolder.of_film(review_film.folder), lambda: 0.0)

        with pytest.raises(SectionInputError, match=r"junk\.json"):
            builder.build(SectionSources(review_film.manifest, plan_file))
