"""CHR-024: the style line of the brief names no character, location or prop of the package."""

from __future__ import annotations

import pytest
from dramakit.check_ledger import EVALUATORS
from dramakit.findings import FixKind, Issue
from dramakit.ledger_style import style_subjects
from issue_docs import one, skipped
from package_docs import MakeSubject, dropping

NO_STYLE = "the brief has no style line"
NO_RECORD = "the package lists no character, location or prop"


def judged(make_subject: MakeSubject, line: str) -> list[Issue]:
    return style_subjects(make_subject({"brief.style_line": line}))


class TestAStyleLineOfLightAndColour:
    def test_the_harbour_example_names_no_subject(self, make_subject: MakeSubject) -> None:
        assert style_subjects(make_subject()) == []

    @pytest.mark.parametrize(
        "line",
        [
            pytest.param("Boatyard greys under soft light.", id="a word inside a longer word"),
            pytest.param("Small blue accents in the shadows.", id="the first words of a prop"),
            pytest.param("Wet fishing nets and grey water.", id="one word of a place's name"),
        ],
    )
    def test_part_of_a_name_is_no_name(self, make_subject: MakeSubject, line: str) -> None:
        assert judged(make_subject, line) == []


class TestASubjectInTheStyleLine:
    def test_a_prop_is_told_with_its_record_and_left_to_the_writer(
        self, make_subject: MakeSubject
    ) -> None:
        line = "Soft light on the small blue boat, muted blues."

        issue = one(judged(make_subject, line))

        assert (issue.path, issue.message, issue.quote) == (
            "brief.style_line",
            "The style line names the prop 'boat', and the plan adds the line to every plate and "
            "shot prompt, so it would be drawn into every picture.",
            f"brief.style_line is '{line}' and it holds 'boat' (props[0])",
        )
        assert (issue.fix_kind, issue.suggested_fix) == (
            FixKind.CREATIVE,
            "Keep the style line to medium, light, palette and texture, and stage 'boat' in the "
            "shots that show it.",
        )

    @pytest.mark.parametrize(
        ("line", "held"),
        [
            pytest.param("Gleaming boats at dawn.", "'boats' (props[0])", id="a prop in plural"),
            pytest.param(
                "The FISHERMAN-grey of old oilskin.",
                "'fisherman' (characters[0])",
                id="a character in capitals",
            ),
            pytest.param(
                "Fishing harbour greys.", "'harbour' (locations[0])", id="a location by its id"
            ),
        ],
    )
    def test_a_subject_is_found_by_its_id_its_name_or_the_thing_a_prop_is(
        self, make_subject: MakeSubject, line: str, held: str
    ) -> None:
        assert one(judged(make_subject, line)).quote.endswith(f"it holds {held}")

    def test_a_location_is_found_by_its_whole_name(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {"brief.style_line": "Cold light on the fishing harbour.", "locations[0].id": "quay"}
        )

        assert one(style_subjects(subject)).quote.endswith("holds 'fishing harbour' (locations[0])")

    def test_every_subject_named_is_told_in_one_finding_in_record_order(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(judged(make_subject, "A small blue boat and the fisherman in low mist."))

        assert (issue.message, issue.suggested_fix) == (
            "The style line names the character 'fisherman' and the prop 'boat', and the plan "
            "adds the line to every plate and shot prompt, so they would be drawn into every "
            "picture.",
            "Keep the style line to medium, light, palette and texture, and stage 'fisherman' "
            "and 'boat' in the shots that show them.",
        )


class TestNothingToRead:
    def test_a_brief_with_no_style_line_is_skipped(self, make_subject: MakeSubject) -> None:
        subject = make_subject(dropping("brief", "style_line"))

        assert skipped(lambda: style_subjects(subject)) == NO_STYLE

    def test_a_style_line_of_blanks_is_no_style_line(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: judged(make_subject, " . ")) == NO_STYLE

    def test_a_package_with_no_subject_is_skipped(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"characters": [], "locations": [], "props": []})

        assert skipped(lambda: style_subjects(subject)) == NO_RECORD

    def test_it_is_the_check_the_registry_names(self) -> None:
        assert EVALUATORS["ledger.style_subjects"] is style_subjects
