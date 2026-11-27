"""SHT-094: a shot that changes how a subject looks, while later shots of the subject keep the
old look and no state starts at it."""

from __future__ import annotations

from document_edits import Json
from dramakit.findings import FixKind
from dramakit.vocab_look_change import look_change
from issue_docs import one, skipped
from look_docs import LOOKS, TOWN
from package_docs import MakeSubject

SLICES = "The fisherman slices the brim off his wool cap with a boat knife."
CUT_AT_S02: Json = {"shots[1].action": SLICES}
STARTS_AT_S02: Json = {
    "series_delta": {
        "states_started": [
            {
                "subject": "fisherman",
                "state": "capless",
                "parent": "base",
                "changes": {"outfit": "yellow oilskin coat, a wool cap with no brim"},
                "at": "s02",
            }
        ]
    }
}


def merged(*parts: Json) -> Json:
    found: Json = {}
    for part in parts:
        found.update(part)
    return found


class TestAShotThatChangesALookWhileLaterShotsKeepIt:
    def test_the_shot_is_named_with_the_subject_and_the_state_to_start(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(look_change(make_subject(CUT_AT_S02)))

        assert issue.path == "shots[1].action"
        assert "s02" in issue.message
        assert "fisherman" in issue.message
        assert "slices" in issue.message
        assert issue.fix_kind is FixKind.CREATIVE
        assert "look" in (issue.suggested_fix or "")

    def test_a_state_started_at_the_shot_silences_it(self, make_subject: MakeSubject) -> None:
        assert look_change(make_subject(merged(CUT_AT_S02, STARTS_AT_S02))) == []

    def test_a_state_started_at_the_scene_of_the_shot_silences_it(
        self, make_subject: MakeSubject
    ) -> None:
        at_scene = {
            "series_delta": {
                "states_started": [
                    {**STARTS_AT_S02["series_delta"]["states_started"][0], "at": "sc1"}
                ]
            }
        }

        assert look_change(make_subject(merged(CUT_AT_S02, at_scene))) == []

    def test_a_later_shot_in_a_look_of_its_own_silences_it(self, make_subject: MakeSubject) -> None:
        edits = merged(
            CUT_AT_S02, LOOKS, {"shots[1].looks": ["fisherman-dry"], "shots[2].looks": [TOWN["id"]]}
        )

        assert look_change(make_subject(edits)) == []

    def test_an_action_that_changes_nothing_worn_is_no_finding(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"shots[1].action": "The fisherman breaks into a grin and coils the rope."}

        assert look_change(make_subject(edits)) == []

    def test_a_package_where_nobody_is_shown_twice_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Json = {"shots[2].characters": []}

        assert "twice" in skipped(lambda: look_change(make_subject(edits)))


class TestTheFixNamesTheRouteOfTheFilm:
    def test_a_standalone_film_is_pointed_to_a_look(self, make_subject: MakeSubject) -> None:
        issue = one(look_change(make_subject(CUT_AT_S02)))

        assert "series_delta" not in (issue.suggested_fix or "")

    def test_an_episode_is_pointed_to_a_state_of_the_series_delta(
        self, make_subject: MakeSubject
    ) -> None:
        link = {
            "brief.series": {
                "series_id": "harbour-days",
                "episode": 1,
                "bible": "bible.json",
                "bible_sha": "0" * 64,
                "story_time": {"start": {"day": 1}, "end": {"day": 1}},
            }
        }

        issue = one(look_change(make_subject(merged(CUT_AT_S02, link))))

        assert "series_delta.states_started" in (issue.suggested_fix or "")
