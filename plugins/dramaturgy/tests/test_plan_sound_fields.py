"""SND-015 and SND-016: a bed's place and source, and the second of a sync event."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from cue_docs import Edits, adding, cue_doc
from dramakit.findings import FixKind
from dramakit.plan_sound_fields import beds_placed, event_seconds
from dramakit.subject import Subject
from issue_docs import one, paths, skipped

MakeSubject = Callable[..., Subject]

QUAY = {"id": "quay", "name": "Fish quay", "spec": "concrete quay with crates of ice"}


def beds(*places: str, source: str | None = "generate") -> Edits:
    """Edits that add one bed for each place named, after the music cue of the harbour example."""
    added = [
        cue_doc(f"bed{number}", "ambience", source=source, intent="gulls") | {"bed": place}
        for number, place in enumerate(places, start=1)
    ]
    return adding("audio_cues", *added)


def sync_at(event_s: float, shot: int = 2, content: str = "sync_sfx") -> Edits:
    """Edits that give a shot of the harbour example an event second and a kind of sound."""
    return {f"shots[{shot}].audio_content": content, f"shots[{shot}].event_s": event_s}


class TestBedsPlaced:
    @pytest.mark.parametrize("source", ["generate", "user", "library"])
    def test_one_bed_of_a_declared_place_with_a_source_passes(
        self, make_subject: MakeSubject, source: str
    ) -> None:
        assert beds_placed(make_subject(beds("harbour", source=source))) == []

    def test_one_bed_for_each_of_two_places_passes(self, make_subject: MakeSubject) -> None:
        edits = {**adding("locations", QUAY), **beds("harbour", "quay")}

        assert beds_placed(make_subject(edits)) == []

    def test_a_bed_of_a_place_the_package_does_not_declare_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(beds_placed(make_subject(beds("quay"))))

        assert (issue.path, issue.message, issue.quote) == (
            "audio_cues[1].bed",
            "The bed bed1 is the bed of quay, a location the package does not declare, so no "
            "scene plays it.",
            "audio_cues[1].bed is quay; the declared locations: harbour",
        )

    def test_a_second_bed_of_one_place_is_flagged_at_the_second(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(beds_placed(make_subject(beds("harbour", "harbour"))))

        assert (issue.path, issue.quote) == (
            "audio_cues[2].bed",
            "audio_cues[2].bed and audio_cues[1].bed are both harbour",
        )
        assert issue.message.endswith(
            "so the two would play over each other under every scene there."
        )

    def test_a_bed_without_a_source_is_flagged_at_the_source(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(beds_placed(make_subject(beds("harbour", source=None))))

        assert (issue.path, issue.fix_kind) == ("audio_cues[1].source", FixKind.CREATIVE)
        assert issue.suggested_fix is not None
        assert issue.suggested_fix.startswith("Set the source: generate to have the bed made")

    def test_a_package_without_a_bed_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: beds_placed(make_subject())) == "the package has no ambience bed"


class TestEventSeconds:
    @pytest.mark.parametrize("event_s", [0, 2.5, 4], ids=["first frame", "inside", "last frame"])
    def test_an_event_inside_the_take_of_a_sync_shot_passes(
        self, make_subject: MakeSubject, event_s: float
    ) -> None:
        assert event_seconds(make_subject(sync_at(event_s))) == []

    @pytest.mark.parametrize("content", ["ambience", "none", "speech_lipsync"])
    def test_an_event_second_on_a_shot_not_written_for_sync_sound_is_flagged(
        self, make_subject: MakeSubject, content: str
    ) -> None:
        issue = one(event_seconds(make_subject(sync_at(1.5, content=content))))

        assert (issue.path, issue.message) == (
            "shots[2].event_s",
            f"Shot s03 sets event_s but is written {content}, so no sound of an event is asked "
            "for at that second.",
        )

    def test_an_event_past_the_end_of_the_take_is_flagged(self, make_subject: MakeSubject) -> None:
        issue = one(event_seconds(make_subject(sync_at(4.5))))

        assert (issue.path, issue.message, issue.quote) == (
            "shots[2].event_s",
            "Shot s03 sets its event at 4.5 s of the take, outside the 0 to 4 s it shows, so the "
            "cut leaves the event out.",
            "shots[2].event_s is 4.5; the shot shows 0 to 4 s of the take of s03",
        )

    def test_an_event_in_the_part_of_a_longer_take_the_shot_leaves_out_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        window = {"shots[2].take_s": 6, "shots[2].in_s": 2, "shots[2].out_s": 6}

        found = event_seconds(make_subject({**sync_at(1.0), **window}))

        assert paths(found) == ["shots[2].event_s"]

    def test_a_sync_shot_without_an_event_second_is_left_alone(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[2].audio_content": "sync_sfx", **sync_at(1.0, shot=1)}

        assert event_seconds(make_subject(edits)) == []

    def test_a_package_without_an_event_second_is_skipped(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: event_seconds(make_subject())) == "no shot sets event_s"
