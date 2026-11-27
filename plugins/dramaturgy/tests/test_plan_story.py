"""The story of the script map: setups paid off (SCR-013) and a motif that returns (SCR-023)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from dramakit.findings import FixKind
from dramakit.plan_story import in_time_order, motif_appearances, setup_payoff
from dramakit.subject import Subject, Unavailable
from issue_docs import one, paths
from plan_docs import (
    BeatSpec,
    ShotSpec,
    checks_run,
    finding_of,
    functioned,
    plan,
    rules_found,
    script_beats,
    story,
)

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]

BOAT = ("boat",)
NONE: tuple[str, ...] = ()
ROPE = ("a wet rope",)
LAMP = ("a lamp that flickers",)
B1, B2 = ("b1",), ("b2",)
NOTHING_PLANTED = "no beat of the script map plants or pays off anything"
PLANTS_AT_0 = ["script.beats[0].plants"]
PAYOFFS_AT_1 = ["script.beats[1].pays_off[0]"]
SWAPPED_TIMES = {
    "script.beats[0].start_s": 4,
    "script.beats[0].end_s": 8,
    "script.beats[1].start_s": 0,
    "script.beats[1].end_s": 4,
}


def function_at(*positions: int) -> list[str]:
    return [f"script.beats[{position}].function" for position in positions]


class TestInTimeOrder:
    def test_beats_come_in_the_order_they_start_with_their_place_in_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = functioned("a", "b", "c") | {
            "script.beats[0].start_s": 8,
            "script.beats[1].start_s": 0,
            "script.beats[2].start_s": 4,
        }

        placed = in_time_order(make_subject(edits).package)

        assert [(each.position, each.beat.id) for each in placed] == [
            (1, "b2"),
            (2, "b3"),
            (0, "b1"),
        ]

    def test_beats_that_start_together_keep_the_order_of_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = functioned("a", "b") | {"script.beats[0].start_s": 4, "script.beats[1].start_s": 4}

        placed = in_time_order(make_subject(edits).package)

        assert [each.position for each in placed] == [0, 1]

    def test_a_script_map_without_beats_has_none(self, make_subject: MakeSubject) -> None:
        assert in_time_order(make_subject({"script.beats": []}).package) == []


class TestSetupPayoff:
    @pytest.mark.parametrize(
        "beats",
        [
            pytest.param((BeatSpec(plants=ROPE), BeatSpec(pays_off=B1)), id="a plant, its payoff"),
            pytest.param(
                (BeatSpec(plants=ROPE), BeatSpec(), BeatSpec(pays_off=B1)), id="a payoff later on"
            ),
            pytest.param(
                (BeatSpec(plants=ROPE), BeatSpec(plants=LAMP), BeatSpec(pays_off=("b1", "b2"))),
                id="one payoff for two plants",
            ),
            pytest.param(
                (BeatSpec(plants=ROPE), BeatSpec(pays_off=B1), BeatSpec(pays_off=B1)),
                id="one plant, two payoffs",
            ),
            pytest.param(
                (BeatSpec(plants=ROPE), BeatSpec(plants=LAMP, pays_off=B1), BeatSpec(pays_off=B2)),
                id="a payoff that plants again",
            ),
            pytest.param(
                (BeatSpec(plants=ROPE), BeatSpec(pays_off=("b1", "b9"))),
                id="a name that is no beat beside a good one",
            ),
        ],
    )
    def test_every_plant_paid_off_later_and_every_payoff_of_an_earlier_plant_holds(
        self, make_subject: MakeSubject, beats: tuple[BeatSpec, ...]
    ) -> None:
        assert setup_payoff(make_subject(script_beats(*beats))) == []

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param(script_beats(BeatSpec(), BeatSpec()), id="no plant and no payoff"),
            pytest.param({"script.beats": []}, id="no beat"),
        ],
    )
    def test_a_script_map_that_plants_and_pays_off_nothing_is_skipped_not_passed(
        self, make_subject: MakeSubject, edits: dict[str, Any]
    ) -> None:
        with pytest.raises(Unavailable, match=NOTHING_PLANTED):
            setup_payoff(make_subject(edits))

    @pytest.mark.parametrize(
        ("beats", "found"),
        [
            pytest.param(
                (BeatSpec(plants=ROPE), BeatSpec()), PLANTS_AT_0, id="a plant not paid off"
            ),
            pytest.param(
                (BeatSpec(), BeatSpec(pays_off=B1)),
                PAYOFFS_AT_1,
                id="a payoff of a beat with no plant",
            ),
            pytest.param(
                (BeatSpec(pays_off=B2), BeatSpec(plants=ROPE)),
                ["script.beats[0].pays_off[0]", "script.beats[1].plants"],
                id="a payoff of a later beat, which is then not paid off either",
            ),
            pytest.param(
                (BeatSpec(plants=ROPE, pays_off=B1),),
                ["script.beats[0].pays_off[0]", "script.beats[0].plants"],
                id="a beat that pays off itself",
            ),
            pytest.param(
                (BeatSpec(plants=ROPE), BeatSpec(pays_off=("b9",))),
                PLANTS_AT_0,
                id="a name that is no beat pays nothing off",
            ),
            pytest.param(
                (BeatSpec(plants=ROPE), BeatSpec(pays_off=B1), BeatSpec(plants=LAMP)),
                ["script.beats[2].plants"],
                id="a late plant",
            ),
            pytest.param(
                (BeatSpec(plants=ROPE), BeatSpec(pays_off=B1), BeatSpec(pays_off=("b2",))),
                ["script.beats[2].pays_off[0]"],
                id="a payoff of a payoff",
            ),
        ],
    )
    def test_a_plant_unpaid_and_a_payoff_without_a_plant_are_flagged_where_they_are_written(
        self, make_subject: MakeSubject, beats: tuple[BeatSpec, ...], found: list[str]
    ) -> None:
        assert paths(setup_payoff(make_subject(script_beats(*beats)))) == found

    def test_the_beats_are_taken_in_the_order_they_happen_not_the_order_they_are_listed(
        self, make_subject: MakeSubject
    ) -> None:
        edits = script_beats(BeatSpec(pays_off=("b2",)), BeatSpec(plants=ROPE)) | SWAPPED_TIMES

        assert setup_payoff(make_subject(edits)) == []

    def test_a_payoff_that_happens_first_is_flagged_though_it_is_listed_last(
        self, make_subject: MakeSubject
    ) -> None:
        edits = script_beats(BeatSpec(plants=ROPE), BeatSpec(pays_off=B1)) | SWAPPED_TIMES

        assert paths(setup_payoff(make_subject(edits))) == [
            "script.beats[1].pays_off[0]",
            "script.beats[0].plants",
        ]

    def test_the_function_of_a_beat_is_no_longer_read(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match=NOTHING_PLANTED):
            setup_payoff(make_subject(functioned("plant", "hook", "payoff")))

    def test_a_plant_nobody_pays_off_is_told_with_its_place_and_a_fix(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(setup_payoff(make_subject(script_beats(BeatSpec(plants=ROPE), BeatSpec()))))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Beat 'b1' plants 'a wet rope', and no later beat pays it off.",
            "script.beats[0].plants lists 1 plant at 0 s, and no later beat names 'b1' in pays_off",
            FixKind.CREATIVE,
            "Pay it off in a later beat that names 'b1' in pays_off, "
            "or take the plant out of 'b1'.",
        )

    def test_a_payoff_of_a_beat_that_plants_nothing_is_told_with_its_place_and_a_fix(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(setup_payoff(make_subject(script_beats(BeatSpec(), BeatSpec(pays_off=B1)))))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Beat 'b2' pays off 'b1', which plants nothing.",
            "script.beats[1].pays_off[0] is 'b1', and script.beats[0].plants lists none",
            FixKind.CREATIVE,
            "Plant something in 'b1', or name the beat that planted it.",
        )

    def test_a_payoff_of_a_later_beat_is_told_with_both_start_times_and_a_fix(
        self, make_subject: MakeSubject
    ) -> None:
        edits = script_beats(BeatSpec(pays_off=B2), BeatSpec(plants=ROPE))

        issue = setup_payoff(make_subject(edits))[0]

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "Beat 'b1' pays off 'b2', which does not come before it.",
            "script.beats[0].pays_off[0] is 'b2', which starts at 4 s; 'b1' starts at 0 s",
            "Name a beat that starts earlier, or move the payoff after 'b2'.",
        )

    @pytest.mark.parametrize(
        ("plants", "listed"),
        [
            pytest.param(("a", "b"), "'a' and 'b'", id="two"),
            pytest.param(("a", "b", "c"), "'a', 'b' and 'c'", id="three"),
            pytest.param(("a", "b", "c", "d", "e"), "'a', 'b', 'c' and 2 more", id="five"),
        ],
    )
    def test_a_beat_that_plants_several_things_lists_the_first_three(
        self, make_subject: MakeSubject, plants: tuple[str, ...], listed: str
    ) -> None:
        issue = one(setup_payoff(make_subject(script_beats(BeatSpec(plants=plants), BeatSpec()))))

        assert issue.message == f"Beat 'b1' plants {listed}, and no later beat pays it off."

    def test_a_long_plant_is_cut_short_in_the_message(self, make_subject: MakeSubject) -> None:
        plant = "a very long promise " * 10

        issue = one(setup_payoff(make_subject(script_beats(BeatSpec(plants=(plant,)), BeatSpec()))))

        assert len(issue.message) < 120

    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_plant_nothing_and_are_skipped(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        with pytest.raises(Unavailable, match=NOTHING_PLANTED):
            setup_payoff(make_subject(base=base))


class TestMotifAppearances:
    @pytest.mark.parametrize(
        "props",
        [
            pytest.param((BOAT, BOAT, BOAT), id="in all three beats"),
            pytest.param((BOAT, NONE, BOAT, BOAT), id="one middle beat is enough"),
            pytest.param((BOAT, NONE, NONE, BOAT, BOAT), id="a later middle beat"),
            pytest.param((("a", "b"), ("b",), ("a", "b")), id="the second prop returns"),
            pytest.param(
                (("boat", "lamp"), ("lamp",), ("boat", "lamp")), id="two props, one returns"
            ),
        ],
    )
    def test_a_prop_in_the_first_beat_a_middle_beat_and_the_last_holds(
        self, make_subject: MakeSubject, props: tuple[tuple[str, ...], ...]
    ) -> None:
        assert motif_appearances(make_subject(story(*props))) == []

    @pytest.mark.parametrize(
        ("props", "message", "fix"),
        [
            pytest.param(
                (BOAT, NONE, BOAT),
                "seen in the first beat and the last beat.",
                "Show 'boat' in a middle beat too,",
                id="no middle beat",
            ),
            pytest.param(
                (BOAT, BOAT, NONE),
                "seen in the first beat and a middle beat.",
                "Show 'boat' in the last beat too,",
                id="no last beat",
            ),
            pytest.param(
                (NONE, BOAT, BOAT),
                "seen in a middle beat and the last beat.",
                "Show 'boat' in the first beat too,",
                id="no first beat",
            ),
            pytest.param(
                (BOAT, NONE, NONE),
                "seen in the first beat.",
                "Show 'boat' in a middle beat and the last beat too,",
                id="the first beat only",
            ),
            pytest.param(
                (("a",), ("b",), ("c",)),
                "the closest is 'a', seen in the first beat.",
                "Show 'a' in a middle beat and the last beat too,",
                id="a different prop in each beat, the first to show is the closest",
            ),
            pytest.param(
                (NONE, ("lamp",), ("lamp",), BOAT, NONE),
                "the closest is 'lamp', seen in a middle beat.",
                "Show 'lamp' in the first beat and the last beat too,",
                id="two middle beats count as one place",
            ),
        ],
    )
    def test_a_piece_with_no_prop_in_all_three_places_is_flagged_with_the_closest(
        self, make_subject: MakeSubject, props: tuple[tuple[str, ...], ...], message: str, fix: str
    ) -> None:
        issue = one(motif_appearances(make_subject(story(*props))))

        assert (issue.path, message in issue.message, fix in (issue.suggested_fix or "")) == (
            "script.beats",
            True,
            True,
        )

    def test_the_issue_names_the_three_beats_and_offers_two_ways_out(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(motif_appearances(make_subject(story(BOAT, NONE, BOAT))))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "No prop is in the first beat, in a middle beat and in the last beat; "
            "the closest is 'boat', seen in the first beat and the last beat.",
            "shots[].props lists no single prop id in the shots of 'b1', of a middle beat "
            "and of 'b3'",
            FixKind.CREATIVE,
            "Show 'boat' in a middle beat too, or choose another object to come back in all three.",
        )

    def test_a_prop_listed_in_a_shot_of_no_known_beat_is_seen_in_none_of_them(
        self, make_subject: MakeSubject
    ) -> None:
        edits = script_beats(*(BeatSpec(),) * 3) | plan(ShotSpec(beat="b9", props=BOAT))

        issue = one(motif_appearances(make_subject(edits)))

        assert (issue.message.endswith("seen in none of them."), issue.suggested_fix) == (
            True,
            "Show 'boat' in the first beat, a middle beat and the last beat too, "
            "or choose another object to come back in all three.",
        )

    def test_of_props_that_tie_the_one_that_shows_first_in_play_order_is_the_closest(
        self, make_subject: MakeSubject
    ) -> None:
        orders = {"shots[0].order": 3, "shots[1].order": 2, "shots[2].order": 1}

        issue = one(motif_appearances(make_subject(story(("a",), ("b",), ("c",)) | orders)))

        assert "the closest is 'c'," in issue.message

    def test_the_first_and_last_beats_are_those_of_the_clock_not_of_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        later = {
            "script.beats[3].start_s": 0,
            "script.beats[3].end_s": 4,
            "script.beats[0].start_s": 4,
            "script.beats[0].end_s": 8,
            "script.beats[1].start_s": 8,
            "script.beats[1].end_s": 12,
            "script.beats[2].start_s": 12,
            "script.beats[2].end_s": 16,
        }

        issue = one(motif_appearances(make_subject(story(BOAT, BOAT, NONE, BOAT) | later)))

        assert issue.message.endswith("seen in the first beat and a middle beat.")

    @pytest.mark.parametrize(
        ("edits", "reason"),
        [
            pytest.param({}, "the script map has 2 beats; a motif needs", id="the example has two"),
            pytest.param(
                script_beats(BeatSpec()), "the script map has 1 beat; a motif needs", id="one beat"
            ),
            pytest.param(
                {"script.beats": []}, "the script map has 0 beats; a motif needs", id="no beat"
            ),
            pytest.param(
                story(NONE, NONE, NONE),
                "no shot of a beat lists a prop, so no returning object can be seen",
                id="no prop in any shot",
            ),
            pytest.param(
                script_beats(*(BeatSpec(),) * 3) | plan(ShotSpec(beat=None, props=BOAT)),
                "no shot of a beat lists a prop, so no returning object can be seen",
                id="a prop in a shot of no beat",
            ),
        ],
    )
    def test_a_piece_where_a_motif_cannot_be_seen_is_skipped_with_the_reason(
        self, make_subject: MakeSubject, edits: dict[str, object], reason: str
    ) -> None:
        with pytest.raises(Unavailable, match=reason):
            motif_appearances(make_subject(edits))

    def test_the_footage_example_has_no_prop_to_see(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match="the script map has 2 beats"):
            motif_appearances(make_subject(base="kitchen"))


class TestThroughTheCommand:
    def test_a_payoff_with_no_plant_is_a_warning_that_stands(
        self, check_package: CheckPackage
    ) -> None:
        _, report, _ = check_package(script_beats(BeatSpec(), BeatSpec(pays_off=B1)))

        finding = finding_of(report, "SCR-013")
        assert (finding["severity"], finding["tier"], finding["path"], "waiver" in finding) == (
            "warning",
            "craft_default",
            "script.beats[1].pays_off[0]",
            False,
        )

    def test_a_motif_that_does_not_return_is_information(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(story(BOAT, NONE, BOAT))

        finding = finding_of(report, "SCR-023")
        assert (finding["severity"], finding["tier"], finding["path"]) == (
            "info",
            "taste_option",
            "script.beats",
        )

    def test_a_returning_prop_removes_the_finding(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(story(BOAT, BOAT, BOAT))

        assert "SCR-023" not in rules_found(report)

    def test_both_examples_skip_the_setup_check_and_the_motif_check(
        self, check_package: CheckPackage
    ) -> None:
        reports = [check_package(base=base)[1] for base in ("harbour", "kitchen")]

        assert [
            ("plan.setup_payoff" in checks_run(each), "plan.motif_appearances" in checks_run(each))
            for each in reports
        ] == [(False, False), (False, False)]
        assert {each["check"]: each["reason"] for each in reports[0]["skipped"]}[
            "plan.setup_payoff"
        ] == NOTHING_PLANTED
