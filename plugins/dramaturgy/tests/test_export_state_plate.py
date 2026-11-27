"""The shots of a started state: the plate of the state replaces the plate of the old look from the
shot after `at`, and the shot at `at` says the change as its ending."""

from __future__ import annotations

from export_docs import Json, MakeSubject, plan_of, request
from insert_docs import insert_of, with_inserts
from test_state_plate import CHANGED, with_state

ANCHOR_OUTFIT = "yellow oilskin coat, dark trousers, rubber boots"
INSERTS = with_inserts(
    insert_of("s02", characters=["fisherman"], planned_s=4),
    insert_of("s03", characters=["fisherman"], planned_s=4),
)


def images(make_subject: MakeSubject, edits: Json, shot_id: str) -> list[str]:
    take = request(plan_of(make_subject, edits), shot_id)
    return list(take["input"]["image_urls"])


def prompt(make_subject: MakeSubject, edits: Json, shot_id: str) -> str:
    return str(request(plan_of(make_subject, edits), shot_id)["input"]["prompt"])


class TestTheShotThatStartsTheState:
    def test_it_keeps_the_plate_of_the_old_look(self, make_subject: MakeSubject) -> None:
        sent = images(make_subject, with_state(), "s02")

        assert "@ref:fisherman-ref" in sent
        assert "@ref:fisherman-soaked" not in sent

    def test_it_says_the_change_as_its_ending(self, make_subject: MakeSubject) -> None:
        text = prompt(make_subject, with_state(), "s02")

        assert ANCHOR_OUTFIT in text
        assert "Ending state: the rope is coiled and he turns toward the boat. " in text
        assert f"By the end of the shot, the fisherman is shown as: {CHANGED}." in text


class TestTheShotsAfterIt:
    def test_they_are_sent_the_plate_of_the_state_alone(self, make_subject: MakeSubject) -> None:
        sent = images(make_subject, with_state(), "s03")

        assert "@ref:fisherman-soaked" in sent
        assert "@ref:fisherman-ref" not in sent

    def test_they_describe_the_character_from_the_changes(self, make_subject: MakeSubject) -> None:
        text = prompt(make_subject, with_state(), "s03")

        assert (
            f"The fisherman: male, late 50s, short grey hair under a dark wool cap, {CHANGED},"
            in text
        )
        assert ANCHOR_OUTFIT not in text

    def test_a_shot_before_it_is_untouched(self, make_subject: MakeSubject) -> None:
        later = {
            **with_state(),
            **{
                "series_delta": {
                    "states_started": [
                        {**with_state()["series_delta"]["states_started"][0], "at": "s03"}
                    ]
                }
            },
        }

        sent = images(make_subject, later, "s02")

        assert "@ref:fisherman-soaked" not in sent
        assert "@ref:fisherman-ref" in sent

    def test_an_insert_over_a_later_shot_is_sent_the_state_plate(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**with_state(), **INSERTS}

        assert "@ref:fisherman-soaked" in images(make_subject, edits, "i2")

    def test_an_insert_over_the_starting_shot_keeps_the_old_plate(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**with_state(), **INSERTS}

        sent = images(make_subject, edits, "i1")

        assert "@ref:fisherman-ref" in sent
        assert "@ref:fisherman-soaked" not in sent


class TestAnEpisodeWithNoState:
    def test_the_plates_are_sent_as_before(self, make_subject: MakeSubject) -> None:
        assert images(make_subject, {}, "s03") == ["@ref:harbour-plate", "@ref:fisherman-ref"]
