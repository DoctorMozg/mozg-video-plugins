"""TIM-020: no stretch of picture plays longer than the family's uncut limit without a cut."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from catalog_edits import with_params
from dramakit.findings import FixKind
from dramakit.plan_uncut import uncut_stretch
from dramakit.subject import Subject
from dramakit.tolerance import EPSILON
from insert_docs import covered, insert_of, with_inserts
from issue_docs import one, paths, skipped
from plan_docs import ShotSpec, checks_run, finding_of, plan, rules_found

MakeSubject = Callable[..., Subject]
CheckPackage = Callable[..., tuple[int, dict[str, Any], str]]
Edits = dict[str, object]


def master(*lengths: float, joined: tuple[int, ...] = ()) -> Edits:
    """Main-line shots of these lengths in one scene; the shots at `joined` continue the one
    before them, the others come in on a cut.
    """
    edits = plan(*(ShotSpec(length=length, beat=None) for length in lengths))  # type: ignore[arg-type]
    shots = edits["shots"]
    assert isinstance(shots, list)
    for place, shot in enumerate(shots):
        shot["transition"] = "continuous" if place in joined else "cut"
    return edits


class TestTheStretchPredicate:
    def test_a_master_of_six_seconds_with_no_insert_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(uncut_stretch(make_subject(master(6))))

        assert issue.path == "shots[0].planned_s"
        assert issue.fix_kind is FixKind.CREATIVE

    def test_an_insert_inside_the_master_breaks_it(self, make_subject: MakeSubject) -> None:
        edits = covered(master(6), insert_of("s01", 2, planned_s=1.5))

        assert uncut_stretch(make_subject(edits)) == []

    @pytest.mark.parametrize(
        ("at_s", "length"),
        [
            pytest.param(0.5, 1, id="a stretch of 4.5 s after the insert"),
            pytest.param(4.5, 1, id="a stretch of 4.5 s before the insert"),
        ],
    )
    def test_an_insert_near_an_edge_leaves_the_long_side_flagged(
        self, make_subject: MakeSubject, at_s: float, length: float
    ) -> None:
        edits = covered(master(6), insert_of("s01", at_s, planned_s=length))

        assert len(uncut_stretch(make_subject(edits))) == 1

    @pytest.mark.parametrize(
        ("length", "flagged"),
        [
            pytest.param(4, False, id="exactly 4 s is allowed"),
            pytest.param(4.01, True, id="past 4 s is a stretch"),
        ],
    )
    def test_the_limit_itself_is_allowed(
        self, make_subject: MakeSubject, length: float, flagged: bool
    ) -> None:
        assert bool(uncut_stretch(make_subject(master(length)))) is flagged

    def test_two_shots_joined_continuously_are_one_stretch(self, make_subject: MakeSubject) -> None:
        issue = one(uncut_stretch(make_subject(master(2.5, 2.5, joined=(1,)))))

        assert "s01 at 0 s" in issue.message
        assert "s02 at 5 s" in issue.message

    def test_a_stretch_longer_by_the_tolerance_alone_is_no_stretch(
        self, make_subject: MakeSubject
    ) -> None:
        assert uncut_stretch(make_subject(master(4 + EPSILON))) == []

    def test_float_noise_past_the_limit_is_no_stretch(self, make_subject: MakeSubject) -> None:
        # These lengths sum to 4.000000000000001 s.
        assert uncut_stretch(make_subject(master(0.8, 1.6, 0.7, 0.9, joined=(1, 2, 3)))) == []

    def test_a_stretch_is_flagged_at_its_first_shot(self, make_subject: MakeSubject) -> None:
        issue = one(uncut_stretch(make_subject(master(2, 2, 2, joined=(1, 2)))))

        assert issue.path == "shots[0].planned_s"

    def test_an_insert_with_no_anchor_in_the_package_is_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(master(6), insert_of("s01", 2, planned_s=1.5))
        shots = edits["shots"]
        assert isinstance(shots, list)
        shots[1]["insert_over"] = "nowhere"

        assert len(uncut_stretch(make_subject(edits))) == 1

    def test_an_insert_that_runs_past_the_end_of_the_piece_is_cut_at_the_end(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(master(6), insert_of("s01", 1, planned_s=11))

        issue = one(uncut_stretch(make_subject(edits)))

        assert "i1 at 1 s to i1 at 6 s" in issue.message

    def test_an_insert_that_starts_after_the_end_of_the_piece_is_left_out(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(master(3), insert_of("s01", 9, planned_s=1))

        assert uncut_stretch(make_subject(edits)) == []

    def test_the_same_shots_on_a_cut_are_two_stretches(self, make_subject: MakeSubject) -> None:
        assert uncut_stretch(make_subject(master(2.5, 2.5))) == []

    def test_a_chain_of_continuations_adds_up(self, make_subject: MakeSubject) -> None:
        issue = one(uncut_stretch(make_subject(master(1.5, 1.5, 1.5, joined=(1, 2)))))

        assert "4.5 s" in issue.message

    def test_the_cut_after_a_continuation_starts_a_new_stretch(
        self, make_subject: MakeSubject
    ) -> None:
        edits = master(2, 2, 3, joined=(1,))

        assert uncut_stretch(make_subject(edits)) == []

    def test_the_end_of_an_insert_is_a_cut_too(self, make_subject: MakeSubject) -> None:
        # Cuts at 4 and 5 leave 4, 1 and 3 s of picture.
        edits = covered(master(8), insert_of("s01", 4, planned_s=1))

        assert uncut_stretch(make_subject(edits)) == []

    def test_an_insert_that_plays_past_the_limit_is_a_stretch_of_its_own(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(master(3, 3, 3), insert_of("s02", 0.5, planned_s=4.5))

        issue = one(uncut_stretch(make_subject(edits)))

        assert "i1 at 3.5 s" in issue.message
        assert issue.path == "shots[2].planned_s"

    def test_a_cut_of_the_master_hidden_under_an_insert_is_no_cut(
        self, make_subject: MakeSubject
    ) -> None:
        # The change of shot at 3 s lies under the insert, which plays 2 to 7 s without a cut.
        edits = covered(master(3, 5), insert_of("s01", 2, planned_s=5))

        assert len(uncut_stretch(make_subject(edits))) == 1

    def test_every_long_stretch_is_flagged_where_it_starts(self, make_subject: MakeSubject) -> None:
        issues = uncut_stretch(make_subject(master(5, 2, 6)))

        assert paths(issues) == ["shots[0].planned_s", "shots[2].planned_s"]

    def test_the_issue_tells_the_stretch_its_length_and_the_fix(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(uncut_stretch(make_subject(master(6))))

        assert issue.message.startswith("From s01 at 0 s to s01 at 6 s")
        assert "6 s" in issue.message
        assert "4 s" in issue.message
        assert "shots[].planned_s" in issue.quote
        fix = issue.suggested_fix or ""
        assert "insert over s01" in fix
        assert "two" in fix

    def test_a_stretch_joined_by_continuation_offers_the_cut_too(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(uncut_stretch(make_subject(master(2.5, 3, joined=(1,)))))

        fix = issue.suggested_fix or ""
        assert "s02" in fix
        assert "transition" in fix

    def test_an_insert_placed_at_the_start_of_a_later_shot_counts_on_the_piece_clock(
        self, make_subject: MakeSubject
    ) -> None:
        # The second master starts at 2 s; an insert 1.5 s into it breaks 2 to 7 s at 3.5 and 5.
        edits = covered(master(2, 5), insert_of("s02", 1.5, planned_s=1.5))

        assert uncut_stretch(make_subject(edits)) == []


class TestTheLimit:
    def test_the_limit_is_the_one_of_the_family_table(self, make_subject: MakeSubject) -> None:
        subject = make_subject(master(6))
        looser = replace(subject, catalog=with_params(subject.catalog, "social", max_uncut_s=6))

        assert uncut_stretch(looser) == []

    def test_every_family_has_the_same_limit(self, make_subject: MakeSubject) -> None:
        families = make_subject(master(6)).catalog.families
        limits = {families.params_of(name).max_uncut_s for name in families.names}

        assert limits == {4.0}

    def test_a_table_without_the_row_cannot_be_checked(self, make_subject: MakeSubject) -> None:
        subject = make_subject(master(6))
        bare = replace(subject, catalog=with_params(subject.catalog, "social", max_uncut_s=None))

        assert skipped(lambda: uncut_stretch(bare)) == "the family table holds no uncut limit"

    def test_a_package_without_a_main_line_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        edits: Edits = {"shots": []}

        assert "no shot on the main line" in skipped(lambda: uncut_stretch(make_subject(edits)))


class TestFootage:
    """The kitchen recap: footage shots with ranges, and a still and a title card."""

    def test_footage_shots_are_held_to_the_limit(self, make_subject: MakeSubject) -> None:
        issues = uncut_stretch(make_subject(base="kitchen"))

        assert paths(issues) == ["shots[0].planned_s", "shots[1].planned_s"]

    def test_footage_shots_of_the_limit_pass(self, make_subject: MakeSubject) -> None:
        edits: Edits = {
            "shots[0].planned_s": 4,
            "shots[1].planned_s": 4,
            "shots[1].out_s": 4,
        }

        assert uncut_stretch(make_subject(edits, base="kitchen")) == []

    def test_a_long_footage_shot_with_an_insert_in_the_middle_passes(
        self, make_subject: MakeSubject
    ) -> None:
        edits = with_inserts(insert_of("f01", 1.5, planned_s=1.5), insert_of("f02", 1.5))

        assert uncut_stretch(make_subject(edits, base="kitchen")) == []


class TestThroughTheCommand:
    def test_a_long_stretch_is_an_error_a_reason_can_waive(
        self, check_package: CheckPackage
    ) -> None:
        status, report, _ = check_package(master(6))

        found = finding_of(report, "TIM-020")
        assert (found["severity"], found["tier"], found["path"]) == (
            "error",
            "reviewed_invariant",
            "shots[0].planned_s",
        )
        assert status == 1
        assert "plan.uncut_stretch" in checks_run(report)

    def test_a_piece_with_its_cuts_has_no_finding(self, check_package: CheckPackage) -> None:
        _, report, _ = check_package(master(3, 3))

        assert "TIM-020" not in rules_found(report)
