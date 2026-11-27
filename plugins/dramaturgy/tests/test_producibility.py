"""SHT-095: the class of each generated shot, from what it asks of the video models."""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.app import main
from dramakit.cli import EXIT_OK
from dramakit.findings import FixKind
from dramakit.producibility import ShotRisk, classify, producibility, summarize
from dramakit.producibility_data import Risk, shipped_producibility
from export_docs import MARA, MARA_PLATE, Json, MakeSubject, adding
from face_view_docs import combined
from frame_docs import ON_FRAME
from issue_docs import skipped

TABLE = shipped_producibility()
FACE_OUT: Json = {"shots[1].staging.subjects[0].face": "out_of_frame"}
NO_START: Json = {"shots[1].start_state": None}
# The pier shot with two people and the boat: three plates, a prop and two people.
CROWDED: Json = {
    **adding("characters", MARA),
    **adding("assets", MARA_PLATE),
    "shots[1].characters": ["fisherman", "mara"],
    "shots[1].props": ["boat"],
}


def risk_of(make_subject: MakeSubject, edits: Json | None = None, shot: str = "s02") -> ShotRisk:
    subject = make_subject(edits)
    return next(each for each in classify(subject.package, subject.catalog) if each.shot_id == shot)


def factors(found: ShotRisk) -> list[str]:
    return [reason.factor for reason in found.reasons]


class TestTheClassOfAShot:
    def test_a_plain_shot_of_one_person_is_low(self, make_subject: MakeSubject) -> None:
        found = risk_of(make_subject)

        assert (found.risk, found.reasons) == (Risk.LOW, ())

    def test_every_generated_shot_is_classed_in_play_order(self, make_subject: MakeSubject) -> None:
        subject = make_subject()

        assert [each.shot_id for each in classify(subject.package, subject.catalog)] == [
            "s01",
            "s02",
            "s03",
            "s04",
        ]

    def test_three_references_are_high_with_a_restaging_that_drops_to_two(
        self, make_subject: MakeSubject
    ) -> None:
        found = risk_of(make_subject, CROWDED)

        assert found.risk is Risk.HIGH
        assert "references" in factors(found)
        reason = next(each for each in found.reasons if each.factor == "references")
        assert reason.what == "3 references"
        assert reason.restage.startswith("Drop to two references")

    def test_a_first_frame_sends_no_reference(self, make_subject: MakeSubject) -> None:
        found = risk_of(make_subject, combined(ON_FRAME, CROWDED))

        assert "references" not in factors(found)

    def test_a_prop_is_medium_and_two_props_are_high(self, make_subject: MakeSubject) -> None:
        one_prop = risk_of(make_subject, {"shots[1].props": ["boat"]})
        two_props = risk_of(make_subject, {"shots[1].props": ["boat", "boat"]})

        assert (one_prop.risk, two_props.risk) == (Risk.MEDIUM, Risk.HIGH)
        assert next(r.risk for r in one_prop.reasons if r.factor == "props") is Risk.MEDIUM
        assert next(r.risk for r in two_props.reasons if r.factor == "props") is Risk.HIGH

    @pytest.mark.parametrize(
        ("action", "motion", "risk"),
        [
            ("The fisherman stands on the pier.", "simple move", Risk.LOW),
            ("The fisherman dances on the pier.", "complex action", Risk.MEDIUM),
            ("The fisherman spins on the pier.", "spin or fast body motion", Risk.HIGH),
        ],
    )
    def test_the_motion_of_the_action_sets_the_class(
        self, make_subject: MakeSubject, action: str, motion: str, risk: Risk
    ) -> None:
        found = risk_of(make_subject, {"shots[1].action": action})

        assert (found.motion, found.risk) == (motion, risk)

    def test_a_shot_with_no_movement_word_is_static(self, make_subject: MakeSubject) -> None:
        edits: Json = {
            "shots[1].action": "The fisherman waits.",
            "shots[1].start_state": None,
            "shots[1].end_state": None,
            "shots[1].causal_beats": [],
        }

        assert risk_of(make_subject, edits).motion == "static"

    def test_a_spin_names_a_cut_on_the_action_as_the_restaging(
        self, make_subject: MakeSubject
    ) -> None:
        found = risk_of(make_subject, {"shots[1].action": "The fisherman spins on the pier."})

        assert "Cut on the action" in found.reasons[0].restage

    @pytest.mark.parametrize(
        ("action", "factor"),
        [
            ("The fisherman hugs the harbourmaster.", "contact"),
            ("The fisherman hands over the rope.", "handling"),
            ("The fisherman reads the poster on the wall.", "text"),
        ],
    )
    def test_contact_handling_and_text_are_medium_reasons(
        self, make_subject: MakeSubject, action: str, factor: str
    ) -> None:
        found = risk_of(make_subject, {"shots[1].action": action})

        assert (found.risk, factors(found)) == (Risk.MEDIUM, [factor])

    def test_three_medium_reasons_make_a_shot_high(self, make_subject: MakeSubject) -> None:
        action = "The fisherman dances and hugs the harbourmaster beside a poster."

        found = risk_of(make_subject, {"shots[1].action": action})

        assert factors(found) == ["complex action", "contact", "text"]
        assert found.risk is Risk.HIGH

    @pytest.mark.parametrize(
        ("size_cm", "named"), [(100, False), (360, False), (10, True), (900, True)]
    )
    def test_a_prop_next_to_a_person_is_a_reason_only_far_from_their_size(
        self, make_subject: MakeSubject, size_cm: float, named: bool
    ) -> None:
        edits = {"shots[1].props": ["boat"], "props[0].size_cm": size_cm}

        found = risk_of(make_subject, edits)

        assert ("scale" in factors(found)) is named
        assert (found.risk is Risk.HIGH) is named

    def test_a_face_out_of_frame_on_references_is_high(self, make_subject: MakeSubject) -> None:
        found = risk_of(make_subject, combined(FACE_OUT, NO_START))

        assert found.risk is Risk.HIGH
        assert "first frame" in found.reasons[0].restage

    def test_a_face_out_of_frame_with_a_start_state_goes_to_a_frame_and_is_low(
        self, make_subject: MakeSubject
    ) -> None:
        assert risk_of(make_subject, FACE_OUT).risk is Risk.LOW

    def test_a_package_without_generated_shots_has_no_class(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({f"shots[{n}].origin": "title" for n in range(4)})

        assert "no shot" in skipped(lambda: classify(subject.package, subject.catalog))


class TestTheSummary:
    @staticmethod
    def shots(high: int, total: int) -> list[ShotRisk]:
        return [
            ShotRisk(f"s{n}", f"shots[{n}]", Risk.HIGH if n < high else Risk.LOW, "static", ())
            for n in range(total)
        ]

    @pytest.mark.parametrize(
        ("high", "total", "score"),
        [(0, 10, 2), (1, 10, 2), (2, 10, 1), (5, 10, 1), (6, 10, 0), (0, 0, 2)],
    )
    def test_the_share_of_high_shots_gives_the_score_of_the_rubric(
        self, high: int, total: int, score: int
    ) -> None:
        assert summarize(self.shots(high, total), TABLE).score == score

    def test_the_line_counts_the_classes(self, make_subject: MakeSubject) -> None:
        subject = make_subject(CROWDED)

        line = summarize(classify(subject.package, subject.catalog), TABLE).line()

        assert line == (
            "producibility: 4 generated shots, 1 low, 2 medium, 1 high (25% high); "
            "rubric criterion 11 reads 1 of 2"
        )


class TestTheCheck:
    def test_a_high_shot_is_a_creative_finding_that_names_the_restaging(
        self, make_subject: MakeSubject
    ) -> None:
        issue = next(
            each for each in producibility(make_subject(CROWDED)) if each.path == "shots[1]"
        )

        assert issue.path == "shots[1]"
        assert "s02" in issue.message
        assert "3 references" in issue.message
        assert issue.fix_kind is FixKind.CREATIVE
        assert "Drop to two references" in (issue.suggested_fix or "")

    def test_a_medium_shot_is_no_finding(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].action": "The fisherman dances on the pier."}

        assert "shots[1]" not in [each.path for each in producibility(make_subject(edits))]

    def test_a_package_without_generated_shots_is_skipped(self, make_subject: MakeSubject) -> None:
        subject = make_subject({f"shots[{n}].origin": "title" for n in range(4)})

        assert "no shot" in skipped(lambda: producibility(subject))


class TestTheCommand:
    def test_the_report_lists_the_shots_that_are_not_low_and_ends_with_the_summary(
        self, write_package: Callable[..., Path]
    ) -> None:
        out = io.StringIO()

        status = main(["producibility", str(write_package(CROWDED))], out, io.StringIO())

        lines = out.getvalue().splitlines()
        assert status == EXIT_OK
        assert lines[0] == "s02: high risk, motion simple move"
        assert lines[1].startswith("  - 3 references -> Drop to two references")
        assert lines[-1].startswith("producibility: 4 generated shots, 1 low, 2 medium, 1 high")
