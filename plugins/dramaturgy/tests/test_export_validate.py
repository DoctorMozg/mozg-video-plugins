"""The last step of an export: the document is held to the contract of the plugin that reads it."""

from __future__ import annotations

import pytest
from dramakit.export_model import WHOLE_PACKAGE, ExportKind, JsonObject, Tally, contract_version
from dramakit.export_validate import fit_to_contract

REQUEST: JsonObject = {
    "id": "s01",
    "kind": "video",
    "endpoint": "bytedance/seedance-2.5/text-to-video",
    "input": {"prompt": "A harbour."},
}


def plan_with(request: JsonObject) -> JsonObject:
    return {
        "contract_version": contract_version(ExportKind.GENERATION_PLAN),
        "plan_id": "p-plan",
        "project": "p",
        "requests": [request],
    }


def lines_of(document: JsonObject, origins: dict[str, str]) -> list[str]:
    tally = Tally()
    fit_to_contract(ExportKind.GENERATION_PLAN, document, origins, tally)
    return [problem.line for problem in tally.problems]


class TestFitToContract:
    def test_a_document_that_fits_has_no_problem(self) -> None:
        assert lines_of(plan_with(REQUEST), {"requests[0]": "shots[0]"}) == []

    def test_a_break_inside_an_entry_is_told_at_the_part_of_the_package_it_came_from(self) -> None:
        document = plan_with({**REQUEST, "id": "bad id"})
        (line,) = lines_of(document, {"requests[0]": "shots[2]"})
        assert line.startswith("shots[2]: the generation-plan export breaks its contract at ")
        assert "requests[0].id" in line

    def test_a_break_in_an_entry_with_no_known_origin_is_told_of_the_whole_package(self) -> None:
        document = plan_with({**REQUEST, "stray": 1})
        (line,) = lines_of(document, {})
        assert line.startswith(f"{WHOLE_PACKAGE}: ")

    def test_a_break_outside_the_entries_is_told_of_the_whole_package(self) -> None:
        document = {**plan_with(REQUEST), "plan_id": ""}
        (line,) = lines_of(document, {"requests[0]": "shots[0]"})
        assert line.startswith(f"{WHOLE_PACKAGE}: ")
        assert "plan_id" in line

    @pytest.mark.parametrize(
        ("stray", "origin"), [({"stray": 1}, "shots[0]"), ({"id": "no way"}, "shots[0]")]
    )
    def test_every_break_is_told_not_only_the_first(self, stray: JsonObject, origin: str) -> None:
        document = plan_with({**REQUEST, **stray, "kind": "film"})
        assert len(lines_of(document, {"requests[0]": origin})) == 2

    def test_the_manifest_is_held_to_the_manifest_contract(self) -> None:
        tally = Tally()
        fit_to_contract(ExportKind.ASSEMBLY_MANIFEST, {"contract_version": "0.1.0"}, {}, tally)
        assert tally.problem_count > 0
        assert all("assembly-manifest export" in problem.message for problem in tally.problems)
