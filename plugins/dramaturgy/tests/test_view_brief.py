"""The brief view: what the brief of a package holds, the risks earlier reviews accepted, and
nothing it does not."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import fields

import pytest
from dramakit.package import Brief
from dramakit.view_brief import brief_view
from dramakit.view_part import ViewPart
from fixtures_package import MakeDocument, MakePackage
from view_docs import sections

Render = Callable[..., str]

GAP = "[BRIEF GAP: audience - the user named none]"
# The waiver on record in the tail of the harbour example, which names nobody.
HARBOUR_RISK = (
    '- SHT-011, 1 place, waived by the agent: "A 16 second piece at the 4 second floor holds four '
    'shots, and no beat needs more than one."'
)
# The waiver the harbour example records for its continued take, which the user gave.
HARBOUR_TAKE_RISK = (
    '- TIM-020, 1 place, waived by the user: "The second and third shot are one continued take of '
    'the fisherman and the boat, and the quiet piece keeps it on screen as one moment."'
)


@pytest.fixture
def render(make_document: MakeDocument, make_package: MakePackage) -> Render:
    """The brief view of the example after edits to the document, harbour or kitchen."""

    def run(edits: Mapping[str, object] | None = None, *, base: str = "harbour") -> str:
        return brief_view(make_package(edits, base=base), make_document(edits, base=base)["brief"])

    return run


def field_lines(view: str) -> list[str]:
    """The lines between the heading Fields and the heading Gaps."""
    lines = view.splitlines()
    return lines[lines.index("## Fields") + 2 : lines.index("## Gaps") - 1]


def gap_lines(view: str) -> list[str]:
    return sections(view)["Gaps"]


def risk_lines(view: str) -> list[str]:
    return sections(view).get("Accepted risks", [])


def waived(rule: str, path: str, reason: str, by: str | None = None) -> Mapping[str, object]:
    """A finding of the tail with a waiver; one that names nobody reads as the agent's."""
    waiver: dict[str, object] = {"reason": reason, "on": "2026-11-01"}
    if by is not None:
        waiver["by"] = by
    return {
        "rule": rule,
        "message": f"The defect at {path}.",
        "quote": f'{path} reads "the quoted words of {path}"; the condition',
        "path": path,
        "waiver": waiver,
    }


def clip_lines(view: str) -> list[str]:
    """The lines under the heading Footage."""
    return sections(view)["Footage"]


class TestFields:
    def test_the_view_begins_with_its_mark_and_names_the_package(self, render: Render) -> None:
        assert render().splitlines()[:2] == [ViewPart.BRIEF.mark, "# harbour-morning: brief"]

    def test_each_answered_field_is_a_line_with_its_value(
        self, render: Render, make_document: MakeDocument
    ) -> None:
        lines = field_lines(render())

        assert lines[:5] == [
            "- mode: generated",
            "- family: social",
            "- runtime_s: 16",
            "- aspect_ratio: 9:16",
            "- resolution: 720p",
        ]
        assert f"- idea: {make_document()['brief']['idea']}" in lines

    def test_a_list_is_a_line_with_the_name_and_a_line_for_each_item(self, render: Render) -> None:
        lines = field_lines(render())

        start = lines.index("- constraints:")
        assert lines[start : start + 3] == [
            "- constraints:",
            "  - No face closer than a medium shot.",
            "  - One voice only: the narrator.",
        ]

    def test_the_fields_come_in_the_order_of_the_contract_whatever_the_file_does(
        self, make_package: MakePackage, make_document: MakeDocument
    ) -> None:
        held = make_document()["brief"]
        shuffled = dict(reversed(list(held.items())))

        view = brief_view(make_package(), shuffled)

        names = [line[2:].split(":")[0] for line in field_lines(view) if line.startswith("- ")]
        contract = [field.name for field in fields(Brief)]
        assert names == [name for name in contract if name in held]

    def test_a_field_the_file_leaves_out_is_not_given_the_default_of_the_model(
        self, render: Render
    ) -> None:
        shown = "\n".join(field_lines(render()))

        assert "wordless" not in shown
        assert "youngest_viewer_age" not in shown

    def test_a_no_and_a_zero_are_answers_and_are_shown(self, render: Render) -> None:
        lines = field_lines(render({"brief.wordless": False, "brief.youngest_viewer_age": 0}))

        assert "- wordless: false" in lines
        assert "- youngest_viewer_age: 0" in lines

    @pytest.mark.parametrize(
        ("name", "blank"), [("tone", ""), ("tone", "   "), ("constraints", [])]
    )
    def test_a_field_with_nothing_in_it_is_not_shown(
        self, render: Render, name: str, blank: object
    ) -> None:
        lines = field_lines(render({f"brief.{name}": blank}))

        assert not any(line.startswith(f"- {name}") for line in lines)

    def test_an_object_is_shown_as_json_on_one_line(self, render: Render) -> None:
        source = {"file": "script.txt", "sha256": "a" * 64}

        lines = field_lines(render({"brief.source_script": source}))

        assert f'- source_script: {{"file": "script.txt", "sha256": "{"a" * 64}"}}' in lines

    def test_a_key_the_contract_lacks_is_left_out(
        self, make_package: MakePackage, make_document: MakeDocument
    ) -> None:
        held = {**make_document()["brief"], "surprise": "an unknown key"}

        assert "surprise" not in brief_view(make_package(), held)

    def test_text_is_folded_to_one_line_whatever_the_file_holds(self, render: Render) -> None:
        lines = field_lines(render({"brief.idea": "a first line\nand \x1b[31m a second"}))

        assert "- idea: a first line and ?[31m a second" in lines

    def test_a_footage_brief_shows_its_mode(self, render: Render) -> None:
        assert "- mode: footage" in field_lines(render(base="kitchen"))


class TestGaps:
    def test_a_brief_with_no_gap_says_none(self, render: Render) -> None:
        assert gap_lines(render()) == ["None."]

    def test_a_marker_in_an_assumption_is_listed_as_it_is_written(self, render: Render) -> None:
        view = render({"brief.assumptions": [f"audience: {GAP}"]})

        assert gap_lines(view) == [f"- {GAP}"]

    def test_the_marker_is_found_among_other_words_and_listed_once(self, render: Render) -> None:
        view = render({"brief.assumptions": [f"noted {GAP} twice", f"{GAP}", "no marker here"]})

        assert gap_lines(view) == [f"- {GAP}"]

    def test_every_gap_has_a_line_in_the_order_of_the_assumptions(self, render: Render) -> None:
        other = "[BRIEF GAP: claims - no source for the figure]"

        view = render({"brief.assumptions": [other, GAP]})

        assert gap_lines(view) == [f"- {other}", f"- {GAP}"]

    def test_a_marker_is_also_one_of_the_assumptions_in_the_fields(self, render: Render) -> None:
        view = render({"brief.assumptions": [f"audience: {GAP}"]})

        assert f"  - audience: {GAP}" in field_lines(view)


class TestFootage:
    def test_a_footage_brief_lists_each_clip_with_what_is_known_of_it(self, render: Render) -> None:
        assert clip_lines(render(base="kitchen")) == [
            "| id | file | duration_s | fps | has_audio | transcript_ref | tags |",
            "| -- | -- | -- | -- | -- | -- | -- |",
            "| A001_C003 | A001_C003.mov | 41.2 | 30 | true | A001_C003.srt | demolition, wide |",
            "| A001_C007 | A001_C007.mov | 18.5 | 30 | false |  |  |",
        ]

    def test_the_section_stands_between_the_fields_and_the_gaps(self, render: Render) -> None:
        assert list(sections(render(base="kitchen"))) == [
            "Fields",
            "Footage",
            "Gaps",
            "Accepted risks",
        ]

    def test_a_column_that_no_clip_fills_is_left_out(self, render: Render) -> None:
        view = render({"footage[0].transcript_ref": None, "footage[0].tags": None}, base="kitchen")

        assert clip_lines(view)[0] == "| id | file | duration_s | fps | has_audio |"

    def test_the_clips_come_in_the_order_of_the_file(self, render: Render) -> None:
        view = render({"footage": lambda held: list(reversed(held))}, base="kitchen")

        assert [line.split(" | ")[0] for line in clip_lines(view)[2:]] == [
            "| A001_C007",
            "| A001_C003",
        ]

    def test_a_clip_that_repeats_an_id_is_shown_again(self, render: Render) -> None:
        view = render({"footage": lambda held: [*held, held[0]]}, base="kitchen")

        assert clip_lines(view)[2:].count(clip_lines(view)[2]) == 2

    def test_a_pipe_and_a_line_break_in_a_file_name_do_not_break_the_row(
        self, render: Render
    ) -> None:
        view = render({"footage[1].file": "кухня|1\n.mov"}, base="kitchen")

        assert clip_lines(view)[3].startswith("| A001_C007 | кухня\\|1 .mov | 18.5 |")

    @pytest.mark.parametrize("mode", ["footage", "mixed"])
    def test_a_filmed_brief_whose_list_is_empty_says_none(self, render: Render, mode: str) -> None:
        view = render({"footage": [], "brief.mode": mode}, base="kitchen")

        assert clip_lines(view) == ["None."]

    def test_a_generated_brief_has_no_section_for_clips(self, render: Render) -> None:
        assert "Footage" not in sections(render())

    def test_a_generated_brief_that_declares_clips_shows_them(self, render: Render) -> None:
        clip = {"id": "gull", "file": "gull.mov", "duration_s": 4}

        view = render({"footage": [clip]})

        assert clip_lines(view)[2:] == ["| gull | gull.mov | 4 |"]


LIKENESS = "The same reference pictures as before; the likeness risk is accepted."


class TestAcceptedRisks:
    def test_a_waiver_on_record_is_a_row_of_the_last_section(self, render: Render) -> None:
        view = render()

        assert list(sections(view))[-1] == "Accepted risks"
        assert risk_lines(view) == [HARBOUR_RISK, HARBOUR_TAKE_RISK]

    def test_57_waivers_of_one_rule_show_as_one_row(self, render: Render) -> None:
        findings = [waived("SHT-022", f"shots[{n}].action", LIKENESS, "user") for n in range(57)]

        view = render({"tail.findings": findings})

        assert risk_lines(view) == [f'- SHT-022, 57 places, waived by the user: "{LIKENESS}"']

    def test_each_reason_and_each_decider_is_named_once_in_the_order_of_the_tail(
        self, render: Render
    ) -> None:
        findings = [
            waived("SHT-022", "shots[0].action", LIKENESS, "user"),
            waived("SHT-022", "shots[1].action", "A face sheet was added at the user's request."),
            waived("SHT-022", "shots[2].action", LIKENESS, "user"),
        ]

        view = render({"tail.findings": findings})

        assert risk_lines(view) == [
            f'- SHT-022, 3 places, waived by the user and the agent: "{LIKENESS}"; '
            '"A face sheet was added at the user\'s request."'
        ]

    def test_rules_come_in_the_order_the_tail_first_names_them(self, render: Render) -> None:
        findings = [
            waived("SHT-027", "shots[0].action", "The edge stays out of the frame."),
            waived("SCR-030", "script.beats[0].stakes", "The song carries the cost."),
            waived("SHT-027", "shots[1].action", "The edge stays out of the frame."),
        ]

        rules = [line.split(",")[0] for line in risk_lines(render({"tail.findings": findings}))]

        assert rules == ["- SHT-027", "- SCR-030"]

    def test_the_findings_themselves_are_not_shown(self, render: Render) -> None:
        view = render({"tail.findings": [waived("SHT-022", "shots[3].action", LIKENESS)]})

        assert "The defect at" not in view
        assert "quoted words" not in view
        assert "shots[3]" not in view

    def test_a_finding_with_no_waiver_is_no_accepted_risk(self, render: Render) -> None:
        open_finding = {"rule": "SHT-022", "message": "Open.", "path": "shots[0].action"}

        view = render({"tail.findings": [open_finding]})

        assert "Accepted risks" not in sections(view)

    def test_a_package_with_no_waiver_has_no_section(self, render: Render) -> None:
        assert list(sections(render({"tail.findings": []}))) == ["Fields", "Gaps"]

    def test_a_reason_is_folded_to_one_line(self, render: Render) -> None:
        findings = [waived("SHT-022", "shots[0].action", "kept\nas \x1b[1m it is", "user")]

        assert risk_lines(render({"tail.findings": findings})) == [
            '- SHT-022, 1 place, waived by the user: "kept as ?[1m it is"'
        ]
