"""The export of a plan that holds adoptions: an adopted call is the take of the new request."""

from __future__ import annotations

from fal_adopt_docs import (
    NEW_PLATE,
    NEW_PLATE_VALUES,
    NEW_SHOT,
    NEW_SHOT_VALUES,
    adopted_row,
    film_document,
    plate_call,
    shot_call,
)
from fal_ledger_cli_docs import objects_at
from fal_ledger_export_docs import contract_errors, entries_in, entry_in, export_of
from fal_plan_docs import Json, demo_marker, parsed, rows_of
from falkit.ledger_events import Event
from falkit.ledger_export import Export
from falkit.plan_model import Plan

PLATE_ROW = adopted_row("p1", "plate", NEW_PLATE_VALUES)
SHOT_ROW = adopted_row("s1", "shot", NEW_SHOT_VALUES)


def linked_plan() -> Plan:
    """The reworded film, its requests tied to an asset and a shot as a package ties them."""
    document: Json = film_document(NEW_PLATE, NEW_SHOT)
    plate, shot = objects_at(document, "requests")
    plate["links"] = {"asset_id": "pier-plate"}
    shot["links"] = {"shot_id": "s01"}
    return parsed(document)


def exported(*extra: Event) -> Export:
    rows = [*rows_of(plate_call(), shot_call()), *extra]
    return export_of(linked_plan(), *rows)


class TestAnAdoptedCallInTheExport:
    def test_it_carries_the_request_the_plan_and_the_links_of_the_new_plan(self) -> None:
        export = exported(PLATE_ROW, SHOT_ROW)

        assert entry_in(export, "p1")["step_id"] == "plate"
        assert entry_in(export, "p1")["plan_id"] == "demo"
        assert entry_in(export, "p1")["links"] == {"asset_id": "pier-plate"}
        assert entry_in(export, "s1")["links"] == {"shot_id": "s01"}

    def test_the_take_number_is_the_one_its_marker_names(self) -> None:
        entry = entry_in(exported(PLATE_ROW, SHOT_ROW), "s1")

        assert entry["attempt"] == 1
        assert entry["marker"] == demo_marker("shot", 1)

    def test_without_the_adoption_the_same_calls_belong_to_no_request(self) -> None:
        entries = entries_in(exported())

        assert all("step_id" not in each for each in entries)

    def test_a_request_adopted_alone_leaves_the_other_call_without_a_place(self) -> None:
        export = exported(PLATE_ROW)

        assert entry_in(export, "p1")["step_id"] == "plate"
        assert "step_id" not in entry_in(export, "s1")

    def test_the_document_still_fits_the_contract(self) -> None:
        assert contract_errors(exported(PLATE_ROW, SHOT_ROW)) == []

    def test_the_adoption_itself_is_not_part_of_the_document(self) -> None:
        export = exported(PLATE_ROW, SHOT_ROW)

        assert "adopted" not in str(export.document)
