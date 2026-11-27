"""SHT-063: two figures of a generated shot stand apart, in its staging and in its words."""

from __future__ import annotations

import pytest
from dramakit.check_run import Checker, CheckInputs
from dramakit.check_vocab import EVALUATORS
from dramakit.findings import FixKind, Issue, Severity
from dramakit.rules import RuleRegistry
from dramakit.vocab_figures import figures_apart
from export_docs import WITH_MARA, Json, MakeSubject
from issue_docs import one, skipped

SCREENS = "shots[1].staging.subjects"


def staged(*places: tuple[str, str]) -> Json:
    """Mara cast into the second shot of the example, its subjects staged at these places."""
    subjects = [{"id": who, "screen": screen, "facing": "right"} for who, screen in places]
    return {**WITH_MARA, SCREENS: subjects}


def judged(make_subject: MakeSubject, edits: Json) -> list[Issue]:
    return figures_apart(make_subject(edits))


class TestFiguresApart:
    def test_the_example_stands_its_figures_apart(self, make_subject: MakeSubject) -> None:
        assert judged(make_subject, {}) == []

    @pytest.mark.parametrize(
        "places",
        [
            pytest.param((("fisherman", "left"), ("mara", "right")), id="two places"),
            pytest.param((("fisherman", "left"), ("boat", "left")), id="a character and a prop"),
        ],
    )
    def test_two_places_or_a_prop_beside_a_character_is_no_finding(
        self, make_subject: MakeSubject, places: tuple[tuple[str, str], ...]
    ) -> None:
        assert judged(make_subject, staged(*places)) == []


class TestOnePlaceForTwo:
    def test_the_second_character_at_a_place_is_told_with_the_first(
        self, make_subject: MakeSubject
    ) -> None:
        edits = staged(("fisherman", "center"), ("mara", "center"))

        issue = one(judged(make_subject, edits))

        assert (issue.path, issue.message, issue.quote) == (
            f"{SCREENS}[1].screen",
            "Shot 's02' stands 'fisherman' and 'mara' both at center, so its prompt gives two "
            "figures one place in the frame and a model can merge them or swap their looks.",
            f"{SCREENS}[1].screen is 'center', and so is {SCREENS}[0].screen",
        )
        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Give each figure a place of its own across the frame, and say in the action which "
            "one stands nearer the camera.",
        )

    def test_a_prop_between_them_changes_nothing(self, make_subject: MakeSubject) -> None:
        edits = staged(("fisherman", "right"), ("boat", "right"), ("mara", "right"))

        assert one(judged(make_subject, edits)).quote.endswith(f"so is {SCREENS}[0].screen")


class TestOneFigureInThePlaceOfAnother:
    @pytest.mark.parametrize(
        ("text", "phrase"),
        [
            ("In the glass, in place of his reflection, stands Mara.", "in place of"),
            ("Mara stands where his reflection should be.", "where his reflection"),
            ("She waits WHERE THE REFLECTION was.", "WHERE THE REFLECTION"),
        ],
    )
    def test_the_words_of_a_swap_are_found(
        self, make_subject: MakeSubject, text: str, phrase: str
    ) -> None:
        issue = one(judged(make_subject, {"shots[1].action": text}))

        assert (issue.path, issue.quote) == ("shots[1].action", f"shots[1].action holds {phrase!r}")
        assert issue.message == (
            f"Shot 's02' puts a figure where another should be ({phrase!r}), and a model can draw "
            "both figures or one figure with the other's face."
        )
        assert str(issue.suggested_fix).endswith(
            "keep the shot with a reason when the swap is the premise."
        )

    def test_a_swap_in_a_state_is_told_at_the_state(self, make_subject: MakeSubject) -> None:
        edits = {"shots[1].end_state": "Mara stands where her reflection should be."}

        assert one(judged(make_subject, edits)).path == "shots[1].end_state"

    @pytest.mark.parametrize(
        "text",
        [
            "Faint reflections of the street lie on the wet pier.",
            "His reflection shivers in the water.",
            "He holds the rope in place with one boot.",
        ],
    )
    def test_a_reflection_or_a_place_that_swaps_no_one_is_no_finding(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        assert judged(make_subject, {"shots[1].action": text}) == []


class TestNothingToRead:
    def test_a_package_with_no_generated_shot_is_skipped(self, make_subject: MakeSubject) -> None:
        subject = make_subject(base="kitchen")

        assert skipped(lambda: figures_apart(subject)) == "no shot of the package is generated"


class TestTheShippedRule:
    def test_it_is_the_check_the_registry_names(self) -> None:
        assert EVALUATORS["vocab.figures_apart"] is figures_apart

    def test_one_place_for_two_is_a_warning_of_the_shots(
        self, make_subject: MakeSubject, shipped_registry: RuleRegistry
    ) -> None:
        subject = make_subject(staged(("fisherman", "center"), ("mara", "center")))
        checker = Checker(shipped_registry, subject.catalog, EVALUATORS)

        run = checker.run(subject.package, CheckInputs(script=subject.script, groups={"vocab"}))

        assert [
            (each.rule, each.severity, each.skill)
            for each in run.findings
            if each.path == f"{SCREENS}[1].screen"
        ] == [("SHT-063", Severity.WARNING, "drama-shots")]
