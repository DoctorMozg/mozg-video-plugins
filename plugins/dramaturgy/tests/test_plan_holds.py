"""TIM-018: each shot holds within the band of its register, a key shot at least the base.

The harbour example plays four shots of 4 s; the urgent register holds a shot 0.5 to 2.5 s with a
base of 1.2 s, the elegiac one 2.5 to 7 s with a base of 4 s.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.plan_holds import hold_bands
from dramakit.subject import Subject, Unavailable
from issue_docs import one, paths
from plan_docs import Json

MakeSubject = Callable[..., Subject]

# Every shot of the example inside the urgent band, so a test moves one shot out of it.
URGENT: Json = {"brief.register": "urgent", **{f"shots[{i}].planned_s": 2 for i in range(4)}}


def found(make_subject: MakeSubject, edits: Json) -> list[str]:
    return paths(hold_bands(make_subject(edits)))


class TestWhatTheCheckNeeds:
    def test_a_brief_without_a_register_has_nothing_to_check(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match=r"the brief names no register in brief\.register"):
            hold_bands(make_subject())

    def test_a_family_table_without_hold_bands_has_nothing_to_check_against(
        self,
        make_subject: MakeSubject,
        make_catalog: Callable[..., Catalog],
        shipped_catalog: Catalog,
    ) -> None:
        catalog = make_catalog(families=replace(shipped_catalog.families, registers=None))

        with pytest.raises(Unavailable, match="the family table has no hold bands"):
            hold_bands(make_subject({"brief.register": "urgent"}, catalog=catalog))

    def test_shots_inside_the_band_hold(self, make_subject: MakeSubject) -> None:
        assert (
            found(make_subject, URGENT),
            found(make_subject, {"brief.register": "elegiac"}),
        ) == (
            [],
            [],
        )


class TestTheBandOfTheRegister:
    @pytest.mark.parametrize(
        ("planned", "flagged"),
        [
            pytest.param(3, True, id="above the longest"),
            pytest.param(2.5, False, id="at the longest"),
            pytest.param(0.5, False, id="at the shortest"),
            pytest.param(0.4, True, id="below the shortest"),
        ],
    )
    def test_a_shot_holds_from_the_shortest_to_the_longest(
        self, make_subject: MakeSubject, planned: float, flagged: bool
    ) -> None:
        edits = {**URGENT, "shots[2].planned_s": planned}

        assert found(make_subject, edits) == (["shots[2].planned_s"] if flagged else [])

    def test_the_band_is_the_one_of_the_register_of_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(make_subject, {**URGENT, "brief.register": "elegiac"}) == [
            f"shots[{i}].planned_s" for i in range(4)
        ]

    def test_a_long_shot_is_told_the_longest_hold(self, make_subject: MakeSubject) -> None:
        issue = one(hold_bands(make_subject({**URGENT, "shots[0].planned_s": 3})))

        assert (issue.message, issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "Shot 's01' lasts 3 s, and the urgent register holds a shot 2.5 s at most.",
            "shots[].planned_s of 's01' is 3; brief.register is 'urgent', whose shots hold 0.5 to "
            "2.5 s with a base of 1.2 s",
            FixKind.CREATIVE,
            "Cut 's01' to 2.5 s or less, or split it into two shots.",
        )

    def test_a_short_shot_is_told_the_shortest_hold(self, make_subject: MakeSubject) -> None:
        issue = one(hold_bands(make_subject({**URGENT, "shots[1].planned_s": 0.4})))

        assert (issue.message, issue.suggested_fix) == (
            "Shot 's02' lasts 0.4 s, and the urgent register holds a shot 0.5 s at least.",
            "Hold 's02' for 0.5 s or more, or fold it into a shot beside it.",
        )

    def test_an_insert_takes_its_length_from_what_it_covers(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **URGENT,
            "shots[0].insert_over": "s02",
            "shots[0].at_s": 0.5,
            "shots[0].order": 3,
            "shots[1].order": 1,
            "shots[0].planned_s": 0.3,
        }

        assert found(make_subject, edits) == []


class TestTheHoldOfAKeyShot:
    @pytest.mark.parametrize(
        ("planned", "flagged"),
        [
            pytest.param(1.0, True, id="below the base"),
            pytest.param(1.2, False, id="at the base"),
        ],
    )
    def test_a_key_shot_holds_at_least_the_base(
        self, make_subject: MakeSubject, planned: float, flagged: bool
    ) -> None:
        edits = {**URGENT, "shots[1].key": "turn", "shots[1].planned_s": planned}

        assert found(make_subject, edits) == (["shots[1].planned_s"] if flagged else [])

    def test_a_shot_that_is_not_a_key_may_hold_below_the_base(
        self, make_subject: MakeSubject
    ) -> None:
        assert found(make_subject, {**URGENT, "shots[1].planned_s": 1.0}) == []

    def test_a_key_shot_too_short_for_the_band_is_told_the_base(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**URGENT, "shots[1].key": "turn", "shots[1].planned_s": 0.4}

        issue = one(hold_bands(make_subject(edits)))

        assert (issue.message, issue.quote, issue.suggested_fix) == (
            "Key shot 's02' (turn) lasts 0.4 s, below the base hold of 1.2 s of the urgent "
            "register.",
            "shots[].planned_s of 's02' is 0.4; brief.register is 'urgent', whose shots hold 0.5 "
            "to 2.5 s with a base of 1.2 s; a key shot holds at least the base",
            "Hold 's02' for 1.2 s or more.",
        )

    def test_a_key_shot_holds_no_longer_than_the_band(self, make_subject: MakeSubject) -> None:
        edits = {**URGENT, "shots[1].key": "turn", "shots[1].planned_s": 3}

        assert one(hold_bands(make_subject(edits))).message == (
            "Shot 's02' lasts 3 s, and the urgent register holds a shot 2.5 s at most."
        )


# s01 plays 0 to 4 s and the urgent band holds 2.5 s at most; an insert over s01 cuts it.
LONG: Json = {**URGENT, "shots[0].planned_s": 4}


class TestInsertsCutTheHold:
    @staticmethod
    def insert(at_s: float, planned_s: float) -> Json:
        return {
            "shots[3].insert_over": "s01",
            "shots[3].at_s": at_s,
            "shots[3].planned_s": planned_s,
            "shots[3].order": 5,
        }

    def test_a_long_shot_cut_in_two_by_an_insert_holds(self, make_subject: MakeSubject) -> None:
        edits = {**LONG, **self.insert(1.5, 1)}

        assert found(make_subject, edits) == []

    def test_a_stretch_the_insert_leaves_is_flagged_and_named(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**LONG, **self.insert(0.5, 0.5)}

        issue = one(hold_bands(make_subject(edits)))

        assert issue.message == (
            "Shot 's01' plays 3 s with no insert over it, from 1 to 4 s of the piece, and the "
            "urgent register holds a shot 2.5 s at most."
        )
        assert "the longest stretch with no insert over it is 3 s" in (issue.quote or "")

    def test_the_minimum_still_reads_the_planned_length(self, make_subject: MakeSubject) -> None:
        edits = {**URGENT, "shots[1].planned_s": 0.4, **self.insert(2.5, 1.5)}

        assert found(make_subject, edits) == ["shots[1].planned_s"]
