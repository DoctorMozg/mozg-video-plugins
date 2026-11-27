"""The generated ambience bed of a location: one sound request as long as the bed plays, and the
beds that make none."""

from __future__ import annotations

import pytest
from cue_docs import Edits, adding, cue_doc
from dramakit.band import Band
from dramakit.catalog import Catalog
from dramakit.export_refs import Folders
from export_docs import (
    MakeSubject,
    ids,
    left_out_paths,
    plan_of,
    problems_at,
    request,
    requests,
    with_profile,
)

QUAY = {"id": "quay", "name": "Fish quay", "spec": "concrete quay with crates of ice"}
# The second scene of the harbour example moved to the quay, so the cut goes harbour, quay.
AT_THE_QUAY: Edits = {**adding("locations", QUAY), "scenes[1].location_id": "quay"}
# A third scene back at the harbour for the last shot, so the cut goes harbour, quay, harbour.
BACK_AGAIN: Edits = {
    **AT_THE_QUAY,
    **adding("scenes", {"id": "sc3", "location_id": "harbour", "beat_ids": ["b2"]}),
    "shots[3].scene_id": "sc3",
}


def bed(place: str = "harbour", source: str | None = "generate", **more: object) -> Edits:
    """The edit that adds the bed `bed_<place>` after the music cue of the harbour example."""
    cue = cue_doc(f"bed_{place}", "ambience", source=source, intent="gulls and lapping water")
    return adding("audio_cues", {**cue, "bed": place, **more})


def seconds_of(make_subject: MakeSubject, edits: Edits, place: str = "harbour") -> object:
    return request(plan_of(make_subject, edits), f"bed_{place}")["input"]["seconds_total"]


class TestTheRequestOfABed:
    def test_a_generated_bed_is_one_sound_request_after_the_music(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, bed(), folders=Folders())

        assert request(plan, "bed_harbour") == {
            "id": "bed_harbour",
            "kind": "sound",
            "endpoint": "fal-ai/stable-audio-25/text-to-audio",
            "input": {
                "prompt": "Fishing harbour, dawn. Gulls and lapping water. No voices, no music.",
                "seconds_total": 16,
            },
            "expect": {"duration_s": 16, "has_audio": True},
            "links": {"cue_id": "bed_harbour"},
            "out": "media/audio/ambience",
            "priority": 2,
        }
        assert ids(plan).index("bed_harbour") == ids(plan).index("cue_bed") + 1
        assert plan.ok

    def test_the_plan_counts_the_sound(self, make_subject: MakeSubject) -> None:
        assert plan_of(make_subject, bed()).counts["sound"] == 1

    def test_a_bed_without_an_hour_names_its_place_alone(self, make_subject: MakeSubject) -> None:
        edits = {**bed(), "locations[0].time_of_day": None}

        prompt = request(plan_of(make_subject, edits), "bed_harbour")["input"]["prompt"]

        assert prompt.startswith("Fishing harbour. Gulls")


class TestHowLongABedPlays:
    def test_a_bed_under_the_whole_cut_is_as_long_as_the_cut(
        self, make_subject: MakeSubject
    ) -> None:
        assert seconds_of(make_subject, bed()) == 16

    @pytest.mark.parametrize(
        ("place", "seconds"),
        [("harbour", 9), ("quay", 9)],
        ids=["left for the quay: a tail", "entered from the harbour: a lead"],
    )
    def test_a_change_of_place_adds_the_lead_or_the_tail_of_the_family(
        self, make_subject: MakeSubject, place: str, seconds: int
    ) -> None:
        # Two shots of 4 s, and half a second either way for a social piece, rounded up.
        assert seconds_of(make_subject, {**AT_THE_QUAY, **bed(place)}, place) == seconds

    def test_a_place_the_cut_returns_to_needs_both_runs_and_their_crossings(
        self, make_subject: MakeSubject
    ) -> None:
        # 8 s and a tail, then 4 s and a lead.
        assert seconds_of(make_subject, {**BACK_AGAIN, **bed()}) == 13


class TestABedThatMakesNoRequest:
    @pytest.mark.parametrize("source", ["user", "library"])
    def test_a_supplied_bed_is_left_out(self, make_subject: MakeSubject, source: str) -> None:
        plan = plan_of(make_subject, bed(source=source, file="audio/harbour.wav"))

        assert "bed_harbour" not in ids(plan)
        assert "audio_cues[1]" in left_out_paths(plan)

    def test_a_bed_with_no_source_asks_for_nothing_paid(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, bed(source=None))

        assert ("bed_harbour" in ids(plan), "audio_cues[1]" in left_out_paths(plan)) == (
            False,
            True,
        )

    def test_a_bed_longer_than_one_call_is_refused_with_the_supplied_route(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        short = with_profile(shipped_catalog, "sounds", length_s=Band(1, 10))

        plan = plan_of(make_subject, bed(), catalog=short)

        assert problems_at(plan, "audio_cues[1].source") == [
            "audio_cues[1].source: the bed of harbour plays 16 s, and stable_audio_2.5 makes 1 to "
            "10 s in one call; supply it as a file, with source user or library"
        ]

    @pytest.mark.parametrize(
        ("edits", "message"),
        [
            (
                bed("quay"),
                "no scene is at quay, so the bed has nowhere to play",
            ),
            (
                bed(shot_id="s01"),
                "a bed plays under every scene of its location, so it takes no shot_id or range_s",
            ),
        ],
        ids=["a place with no scene", "a bed on one shot"],
    )
    def test_a_bed_with_no_place_on_the_cut_is_a_problem(
        self, make_subject: MakeSubject, edits: Edits, message: str
    ) -> None:
        plan = plan_of(make_subject, edits)

        assert problems_at(plan, "audio_cues[1].bed") == [f"audio_cues[1].bed: {message}"]
        assert [each["kind"] for each in requests(plan)].count("sound") == 0
