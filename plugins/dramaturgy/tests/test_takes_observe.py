"""What the kept takes show at their out points against the plan of each shot, and the one change
the differences of a take lead to: a new start state, a carried sentence or a retake."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.take_record import read_take_record
from dramakit.takes_observe import (
    Difference,
    ObservedTake,
    Proposal,
    ProposalKind,
    TakesObserved,
    Unobserved,
    observe_takes,
)
from fixtures_package import MakePackage, SuiteExample

# In the harbour-morning export these are what the kept takes of s02 and s03 show at 3.96 s, the
# last frame of each; the package plays s01 to s04, each a whole take of 4 s.
S02_SEEN = "entries[5].files[0].observed[0]"
S03_SEEN = "entries[7].files[0].observed[0]"
FISHERMAN_02 = f"{S02_SEEN}.subjects[0]"
FISHERMAN_03 = f"{S03_SEEN}.subjects[0]"
OUTFIT = "yellow oilskin coat, dark trousers, rubber boots"
S03_START = (
    "The fisherman: seated in the stern, at screen center, facing right, an oar in the right "
    "hand. Small blue boat: afloat, the coiled rope in the bow, half a body length from the pier."
)
LANTERN = {f"{FISHERMAN_02}.holds.right": "a lantern"}
RED_COAT = {f"{FISHERMAN_02}.wears": "a red rain jacket and jeans"}
# s04 shows the second half of an 8 s take of s02.
SHARED_TAKE = {
    "shots[1].take_s": 8,
    "shots[3].take_from": "s02",
    "shots[3].in_s": 4.0,
    "shots[3].out_s": 8.0,
}
EMPTY_FRAME: Json = {"subjects": [], "props": []}


def without(key: str) -> object:
    """The edit that drops one key from an object of the export."""
    return lambda found: {name: value for name, value in found.items() if name != key}


def seen_at(at_s: float, frame: Json) -> object:
    """The edit that adds what a kept take shows at one more out point."""
    return lambda found: [*(found or []), {"at_s": at_s, **frame}]


class Observer:
    def __init__(
        self, make_package: MakePackage, suite_example: SuiteExample, folder: Path
    ) -> None:
        self._make_package = make_package
        self._suite_example = suite_example
        self._folder = folder

    def __call__(
        self,
        package: Mapping[str, object] | None = None,
        export: Mapping[str, object] | None = None,
    ) -> TakesObserved:
        document = edited(self._suite_example("generation-ledger", "harbour-morning"), export or {})
        path = self._folder / "ledger-export.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return observe_takes(self._make_package(package), read_take_record(path))


@pytest.fixture
def observed(make_package: MakePackage, suite_example: SuiteExample, tmp_path: Path) -> Observer:
    """The harbour package held against its export, each edited by paths."""
    return Observer(make_package, suite_example, tmp_path)


def row(found: TakesObserved, shot_id: str) -> ObservedTake:
    matches = [each for each in found.takes if each.shot_id == shot_id]
    assert len(matches) == 1
    return matches[0]


def abouts(found: TakesObserved, shot_id: str) -> list[str]:
    return [each.about for each in row(found, shot_id).differences]


class TestTheHarbourTakes:
    def test_only_the_take_that_differs_is_listed(self, observed: Observer) -> None:
        assert [each.shot_id for each in observed().takes] == ["s03"]

    def test_the_seat_on_screen_and_a_held_oar_differ(self, observed: Observer) -> None:
        assert row(observed(), "s03").differences == (
            Difference("The fisherman: screen", "left", "center", ProposalKind.START_STATE),
            Difference(
                "The fisherman: right hand",
                "nothing named",
                "an oar",
                ProposalKind.CARRIED_SENTENCE,
            ),
        )

    def test_mixed_differences_start_the_next_shot_from_the_frame(self, observed: Observer) -> None:
        assert row(observed(), "s03").proposal == Proposal(
            ProposalKind.START_STATE, S03_START, "s04"
        )

    def test_the_frame_compared_is_the_last_one_of_the_window(self, observed: Observer) -> None:
        found = row(observed(), "s03")
        assert (found.owner_id, found.at_s) == ("s03", 3.96)

    def test_a_take_with_no_observation_says_so(self, observed: Observer) -> None:
        assert observed().unobserved == (
            Unobserved("s01", "the kept take of s01 has no observation at 4 s"),
            Unobserved("s04", "the kept take of s04 has no observation at 4 s"),
        )

    def test_a_shot_with_no_kept_take_says_so(self, observed: Observer) -> None:
        found = observed(export={"entries[5].files[0].kept": False})
        assert Unobserved("s02", "the export keeps no take of s02") in found.unobserved


class TestWhereASubjectStands:
    def test_a_screen_side_starts_the_next_shot_from_the_frame(self, observed: Observer) -> None:
        found = row(observed(export={f"{FISHERMAN_02}.position.screen": "right"}), "s02")
        assert found.proposal == Proposal(
            ProposalKind.START_STATE,
            "The fisherman: upright, turning toward the boat, at screen right, facing right, "
            "the coiled rope in the left hand.",
            "s03",
        )

    def test_a_facing_compares_word_for_word(self, observed: Observer) -> None:
        found = row(observed(export={f"{FISHERMAN_02}.position.facing": "camera"}), "s02")
        assert found.differences == (
            Difference("The fisherman: facing", "right", "camera", ProposalKind.START_STATE),
        )
        assert "facing the camera" in found.proposal.text

    def test_a_position_the_judge_left_out_is_not_compared(self, observed: Observer) -> None:
        found = observed(export={FISHERMAN_03: without("position")})
        assert abouts(found, "s03") == ["The fisherman: right hand"]


class TestWhatAHandHolds:
    def test_an_object_the_shot_never_names_is_carried(self, observed: Observer) -> None:
        assert row(observed(export=LANTERN), "s02").proposal == Proposal(
            ProposalKind.CARRIED_SENTENCE, "The fisherman holds a lantern in the right hand.", "s03"
        )

    def test_carried_objects_go_together_in_one_proposal(self, observed: Observer) -> None:
        found = observed(export={FISHERMAN_03: without("position")})
        assert row(found, "s03").proposal == Proposal(
            ProposalKind.CARRIED_SENTENCE, "The fisherman holds an oar in the right hand.", "s04"
        )

    def test_an_object_the_shot_names_in_other_words_is_planned(self, observed: Observer) -> None:
        found = observed(export={f"{FISHERMAN_02}.holds.left": "a coil of wet ropes"})
        assert [each.shot_id for each in found.takes] == ["s03"]

    @pytest.mark.parametrize("empty", ["Nothing", "empty", "none"])
    def test_an_empty_hand_holds_no_object(self, observed: Observer, empty: str) -> None:
        found = observed(export={f"{FISHERMAN_02}.holds.left": empty})
        assert [each.shot_id for each in found.takes] == ["s03"]


class TestWhatOnlyARetakeMends:
    def test_another_outfit_redraws_the_take(self, observed: Observer) -> None:
        assert row(observed(export=RED_COAT), "s02").proposal == Proposal(
            ProposalKind.RETAKE,
            f"Draw the take of s02 again to the plan: The fisherman: wears: {OUTFIT}.",
            "s02",
        )

    def test_an_outfit_in_other_words_is_the_same(self, observed: Observer) -> None:
        reworded = {f"{FISHERMAN_02}.wears": "a yellow oilskin, dark trousers and boots"}
        assert [each.shot_id for each in observed(export=reworded).takes] == ["s03"]

    def test_the_look_a_shot_names_is_its_outfit(self, observed: Observer) -> None:
        wet = {
            "characters[0].looks": [{"id": "fisherman-wet", "outfit": "a soaked grey jumper"}],
            "shots[1].looks": ["fisherman-wet"],
        }
        found = row(observed(package=wet), "s02").differences
        assert [(each.about, each.planned) for each in found] == [
            ("The fisherman: wears", "a soaked grey jumper")
        ]

    def test_another_time_of_day_redraws_the_take(self, observed: Observer) -> None:
        found = row(observed(export={f"{S02_SEEN}.time_of_day": "dusk"}), "s02")
        assert found.differences == (
            Difference("time of day", "dawn", "dusk", ProposalKind.RETAKE),
        )

    def test_other_light_redraws_the_take(self, observed: Observer) -> None:
        found = observed(export={f"{S02_SEEN}.light": "harsh midday sun overhead"})
        assert abouts(found, "s02") == ["light"]

    def test_a_retake_wins_over_a_carried_object(self, observed: Observer) -> None:
        found = row(observed(export={**LANTERN, **RED_COAT}), "s02")
        assert (found.proposal.kind, found.proposal.target) == (ProposalKind.RETAKE, "s02")


class TestTrackedStates:
    def test_a_level_the_frame_does_not_name_is_redrawn(self, observed: Observer) -> None:
        found = row(observed(package={"shots[2].tracked[0].level": 2}), "s03")
        assert found.differences[-1] == Difference(
            "Small blue boat: condition",
            "condition at level 2",
            "afloat, the coiled rope in the bow",
            ProposalKind.RETAKE,
        )
        assert found.proposal.kind is ProposalKind.RETAKE

    def test_a_level_the_frame_names_in_other_words_holds(self, observed: Observer) -> None:
        found = observed(
            package={"shots[1].tracked": [{"id": "fisherman", "state": "wetness", "level": 1}]},
            export={f"{FISHERMAN_02}.state": "upright and wet, turning toward the boat"},
        )
        assert [each.shot_id for each in found.takes] == ["s03"]

    def test_a_subject_whose_state_is_not_described(self, observed: Observer) -> None:
        found = observed(
            package={"shots[1].tracked": [{"id": "fisherman", "state": "wet", "level": 1}]},
            export={FISHERMAN_02: without("state")},
        )
        assert (
            Difference("The fisherman: wet", "wet at level 1", "not described", ProposalKind.RETAKE)
            in row(found, "s02").differences
        )


class TestPropsAndTheEndState:
    def test_a_prop_the_frame_does_not_show(self, observed: Observer) -> None:
        found = observed(export={f"{S03_SEEN}.props": []})
        assert "Small blue boat: in frame" in abouts(found, "s03")

    def test_a_frame_that_lists_no_props_is_not_compared(self, observed: Observer) -> None:
        found = observed(export={S03_SEEN: without("props")})
        assert "Small blue boat: in frame" not in abouts(found, "s03")

    def test_an_end_state_the_frame_does_not_show(self, observed: Observer) -> None:
        pipe = "the fisherman sits on an upturned crate and lights a pipe"
        found = row(observed(package={"shots[1].end_state": pipe}), "s02")
        assert [(each.about, each.planned) for each in found.differences] == [("end state", pipe)]
        assert (found.proposal.kind, found.proposal.target) == (ProposalKind.START_STATE, "s03")

    def test_a_frame_with_nothing_to_start_from_is_redrawn(self, observed: Observer) -> None:
        found = row(observed(export={f"{S02_SEEN}.subjects": []}), "s02")
        assert found.differences[0].observed == "nothing described"
        assert found.proposal.kind is ProposalKind.RETAKE


class TestWhereTheChangeGoes:
    def test_the_last_shot_of_the_film_is_redrawn(self, observed: Observer) -> None:
        found = observed(export={"entries[9].files[0].observed": seen_at(3.96, EMPTY_FRAME)})
        assert row(found, "s04").proposal == Proposal(
            ProposalKind.RETAKE,
            "Draw the take of s04 again to the plan: Small blue boat: in frame: in frame; "
            "end state: the boat is a small shape in the mist.",
            "s04",
        )

    def test_a_shot_that_ends_its_scene_unfollowed_is_redrawn(self, observed: Observer) -> None:
        found = observed(package={"shots[2].continuity_from": None}, export=LANTERN)
        assert row(found, "s02").proposal.kind is ProposalKind.RETAKE

    def test_a_next_shot_that_makes_no_request_takes_nothing(self, observed: Observer) -> None:
        found = observed(package={"shots[2].take_from": "s01"}, export=LANTERN)
        assert row(found, "s02").proposal.target == "s02"

    def test_an_insert_is_redrawn_since_its_base_plays_on(self, observed: Observer) -> None:
        def add(shots: list[Json]) -> list[Json]:
            made = {**shots[3], "id": "i01", "order": 5, "planned_s": 1, "insert_over": "s02"}
            return [*shots, {**made, "at_s": 1.0}]

        found = observed(
            package={"shots": add},
            export={
                "entries[9].links.shot_id": "i01",
                "entries[9].files[0].observed": seen_at(1.0, EMPTY_FRAME),
            },
        )
        assert (row(found, "i01").proposal.kind, row(found, "i01").proposal.target) == (
            ProposalKind.RETAKE,
            "i01",
        )


class TestWindowsOfOneTake:
    def test_a_later_window_reads_the_take_it_shows(self, observed: Observer) -> None:
        found = observed(
            package=SHARED_TAKE,
            export={"entries[5].files[0].observed": seen_at(7.96, EMPTY_FRAME)},
        )
        assert (row(found, "s04").owner_id, row(found, "s04").at_s) == ("s02", 7.96)

    def test_a_later_window_with_no_frame_seen_says_so(self, observed: Observer) -> None:
        found = observed(package=SHARED_TAKE)
        assert Unobserved("s04", "the kept take of s02 has no observation at 8 s") in (
            found.unobserved
        )


class TestTheInputs:
    def test_a_package_is_required(self, observed: Observer) -> None:
        with pytest.raises(ValueError, match="package must be a Package"):
            observe_takes(object(), object())  # type: ignore[arg-type]

    def test_a_take_record_is_required(self, make_package: MakePackage) -> None:
        with pytest.raises(ValueError, match="record must be a TakeRecord"):
            observe_takes(make_package(), object())  # type: ignore[arg-type]
