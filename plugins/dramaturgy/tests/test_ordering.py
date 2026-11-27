"""The order of findings: where a reader meets them, and the rule id between equal places."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from document_edits import Json
from dramakit.findings import Finding
from dramakit.ordering import Layout, in_reading_order
from dramakit.package_places import positional_path

MakeFinding = Callable[..., Finding]

LAYOUT: Layout = {
    "brief": ("mode", "runtime_s", "language"),
    "script": ("file", "words"),
    "scenes": ("id", "duration_s"),
    "shots": ("id", "planned_s", "camera", "risks"),
    "tail": ("findings",),
}


@pytest.fixture
def order(make_finding: MakeFinding) -> Callable[..., list[str]]:
    """The paths of findings made from `paths`, in the order of reading."""

    def run(paths: list[str], layout: Layout | None = None) -> list[str]:
        findings = [make_finding(path=path) for path in paths]
        return [str(finding.path) for finding in in_reading_order(findings, layout)]

    return run


class TestAScript:
    def test_findings_come_down_the_lines(self, make_finding: MakeFinding) -> None:
        findings = [make_finding(path=f"pier.fountain:{line}") for line in (10, 2, 33, 1)]

        paths = [f.path for f in in_reading_order(findings)]

        assert paths == [
            "pier.fountain:1",
            "pier.fountain:2",
            "pier.fountain:10",
            "pier.fountain:33",
        ]

    def test_the_rule_id_breaks_a_tie_on_one_line(self, make_finding: MakeFinding) -> None:
        findings = [
            make_finding(rule=rule, path="pier.fountain:3")
            for rule in ("SCR-004", "DLG-012", "SCR-003")
        ]

        assert [f.rule for f in in_reading_order(findings)] == ["DLG-012", "SCR-003", "SCR-004"]

    def test_a_finding_about_the_whole_file_comes_before_its_lines(
        self, make_finding: MakeFinding
    ) -> None:
        findings = [make_finding(path="pier.fountain:1"), make_finding(path="pier.fountain")]

        assert [f.path for f in in_reading_order(findings)] == ["pier.fountain", "pier.fountain:1"]

    def test_a_finding_with_no_place_comes_first(self, make_finding: MakeFinding) -> None:
        findings = [make_finding(path="pier.fountain:1"), make_finding(path=None)]

        assert [f.path for f in in_reading_order(findings)] == [None, "pier.fountain:1"]

    def test_equal_findings_keep_the_order_the_check_gave_them(
        self, make_finding: MakeFinding
    ) -> None:
        findings = [make_finding(message=text, path="pier.fountain:3") for text in ("b", "a", "c")]

        assert [f.message for f in in_reading_order(findings)] == ["b", "a", "c"]

    def test_a_file_name_with_a_colon_is_still_split_at_the_last_one(
        self, make_finding: MakeFinding
    ) -> None:
        findings = [make_finding(path="a:b.fountain:10"), make_finding(path="a:b.fountain:9")]

        assert [f.path for f in in_reading_order(findings)] == ["a:b.fountain:9", "a:b.fountain:10"]


class TestAPackage:
    def test_sections_come_in_the_order_of_the_layout(
        self, order: Callable[..., list[str]]
    ) -> None:
        specs = ["tail.findings[0]", "shots[0].id", "brief.mode", "scenes[0].id", "script.words"]

        assert order(specs, LAYOUT) == [
            "brief.mode",
            "script.words",
            "scenes[0].id",
            "shots[0].id",
            "tail.findings[0]",
        ]

    def test_items_come_by_index_as_numbers(self, order: Callable[..., list[str]]) -> None:
        assert order(["shots[10].id", "shots[2].id", "shots[0].id"], LAYOUT) == [
            "shots[0].id",
            "shots[2].id",
            "shots[10].id",
        ]

    def test_fields_of_an_item_come_in_the_order_of_the_layout(
        self, order: Callable[..., list[str]]
    ) -> None:
        specs = ["shots[1].risks[0]", "shots[1].camera.size", "shots[1].planned_s", "shots[1].id"]

        assert order(specs, LAYOUT) == [
            "shots[1].id",
            "shots[1].planned_s",
            "shots[1].camera.size",
            "shots[1].risks[0]",
        ]

    def test_the_fields_of_a_section_without_items_come_in_the_order_of_the_layout(
        self, order: Callable[..., list[str]]
    ) -> None:
        assert order(["brief.language", "brief.mode", "brief.runtime_s"], LAYOUT) == [
            "brief.mode",
            "brief.runtime_s",
            "brief.language",
        ]

    def test_a_whole_section_comes_before_its_items_and_an_item_before_its_fields(
        self, order: Callable[..., list[str]]
    ) -> None:
        assert order(["shots[0].id", "shots[0]", "shots"], LAYOUT) == [
            "shots",
            "shots[0]",
            "shots[0].id",
        ]

    def test_a_field_the_layout_does_not_know_comes_after_the_known_ones(
        self, order: Callable[..., list[str]]
    ) -> None:
        assert order(["shots[0].extra", "shots[0].risks", "shots[0].id"], LAYOUT) == [
            "shots[0].id",
            "shots[0].risks",
            "shots[0].extra",
        ]

    def test_deeper_numbers_are_numbers_too(self, order: Callable[..., list[str]]) -> None:
        assert order(["shots[0].risks[10]", "shots[0].risks[9]", "shots[0].risks[2]"], LAYOUT) == [
            "shots[0].risks[2]",
            "shots[0].risks[9]",
            "shots[0].risks[10]",
        ]

    def test_the_rule_id_breaks_a_tie_on_one_path(self, make_finding: MakeFinding) -> None:
        findings = [
            make_finding(rule="TIM-002", path="shots[1].planned_s"),
            make_finding(rule="SHT-003", path="shots[1].planned_s"),
            make_finding(rule="TIM-001", path="shots[1].id"),
        ]

        ordered = in_reading_order(findings, LAYOUT)

        assert [(f.rule, f.path) for f in ordered] == [
            ("TIM-001", "shots[1].id"),
            ("SHT-003", "shots[1].planned_s"),
            ("TIM-002", "shots[1].planned_s"),
        ]


class TestAPackageWithItsScript:
    def test_the_lines_of_the_script_file_come_at_the_script_section(
        self, order: Callable[..., list[str]]
    ) -> None:
        specs = ["shots[0].id", "pier.fountain:7", "scenes[0].id", "brief.mode", "pier.fountain:2"]

        assert order(specs, LAYOUT) == [
            "brief.mode",
            "pier.fountain:2",
            "pier.fountain:7",
            "scenes[0].id",
            "shots[0].id",
        ]

    def test_the_fields_of_the_script_object_come_before_the_lines_of_its_file(
        self, order: Callable[..., list[str]]
    ) -> None:
        assert order(["pier.fountain:1", "script.words"], LAYOUT) == [
            "script.words",
            "pier.fountain:1",
        ]

    def test_a_finding_with_no_place_comes_before_every_section(
        self, make_finding: MakeFinding
    ) -> None:
        findings = [make_finding(path="brief.mode"), make_finding(path=None)]

        assert [f.path for f in in_reading_order(findings, LAYOUT)] == [None, "brief.mode"]

    def test_script_lines_follow_the_last_section_when_the_layout_has_no_script(
        self, order: Callable[..., list[str]]
    ) -> None:
        layout: Layout = {"brief": ("mode",), "shots": ("id",)}

        assert order(["pier.fountain:1", "shots[0].id", "brief.mode"], layout) == [
            "brief.mode",
            "shots[0].id",
            "pier.fountain:1",
        ]

    def test_a_file_named_like_a_section_is_still_a_file_when_it_has_a_line(
        self, order: Callable[..., list[str]]
    ) -> None:
        assert order(["shots:3", "brief.mode"], LAYOUT) == ["brief.mode", "shots:3"]

    def test_without_a_layout_every_path_is_a_script_place(
        self, order: Callable[..., list[str]]
    ) -> None:
        assert order(["pier.fountain:2", "shots[1].id", "pier.fountain:1"]) == [
            "shots[1].id",
            "pier.fountain:1",
            "pier.fountain:2",
        ]


class TestItemsNamedById:
    @pytest.fixture
    def order_in_harbour(
        self, make_finding: MakeFinding, harbour: Json
    ) -> Callable[..., list[str]]:
        """The paths in reading order, with the harbour example to tell where an id lies."""

        def run(paths: list[str], *, known: bool = True) -> list[str]:
            findings = [make_finding(path=path) for path in paths]
            where = (lambda path: positional_path(path, harbour)) if known else None
            return [str(each.path) for each in in_reading_order(findings, LAYOUT, where)]

        return run

    def test_an_id_ranks_at_the_position_of_its_item(
        self, order_in_harbour: Callable[..., list[str]]
    ) -> None:
        specs = ["shots[s03].id", "shots[0].id", "shots[s02].planned_s", "shots[3].id"]

        assert order_in_harbour(specs) == [
            "shots[0].id",
            "shots[s02].planned_s",
            "shots[s03].id",
            "shots[3].id",
        ]

    def test_an_id_and_a_position_of_one_item_are_one_place(
        self, make_finding: MakeFinding, harbour: Json
    ) -> None:
        findings = [
            make_finding(rule="TIM-002", path="shots[s02].id"),
            make_finding(rule="TIM-001", path="shots[1].id"),
        ]

        ordered = in_reading_order(findings, LAYOUT, lambda path: positional_path(path, harbour))

        assert [each.rule for each in ordered] == ["TIM-001", "TIM-002"]

    def test_an_id_that_names_no_item_ranks_after_every_position(
        self, order_in_harbour: Callable[..., list[str]]
    ) -> None:
        specs = ["shots[s99].id", "shots[40].id", "shots[s02].id", "scenes[0].id"]

        assert order_in_harbour(specs) == [
            "scenes[0].id",
            "shots[s02].id",
            "shots[40].id",
            "shots[s99].id",
        ]

    def test_ids_nobody_can_place_come_after_the_positions_in_the_order_given(
        self, order_in_harbour: Callable[..., list[str]]
    ) -> None:
        specs = ["shots[s03].id", "shots[s01].id", "shots[2].id"]

        assert order_in_harbour(specs, known=False) == [
            "shots[2].id",
            "shots[s03].id",
            "shots[s01].id",
        ]

    def test_an_id_deeper_in_the_path_comes_after_the_numbers_beside_it(
        self, order_in_harbour: Callable[..., list[str]]
    ) -> None:
        specs = ["shots[s02].risks[gone]", "shots[1].risks[2]", "shots[s02].risks[10]"]

        assert order_in_harbour(specs) == [
            "shots[1].risks[2]",
            "shots[s02].risks[10]",
            "shots[s02].risks[gone]",
        ]

    def test_an_id_with_a_dot_or_a_colon_is_one_step(
        self, order_in_harbour: Callable[..., list[str]]
    ) -> None:
        specs = ["shots[a.b:c].id", "shots[1].id", "shots[a.b:c].planned_s"]

        assert order_in_harbour(specs) == [
            "shots[1].id",
            "shots[a.b:c].id",
            "shots[a.b:c].planned_s",
        ]
