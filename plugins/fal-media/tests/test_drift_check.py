"""Each saved schema against the pinned one of its endpoint: the differences, or why none."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from fal_drift_docs import FIELDS, OTHER, PINNED_DAY, PROMPT, TODAY, TOY, pin, save_schema
from fal_inputs_docs import PRICED, SHIPPED
from fal_ledger_docs import FakeClock
from fal_seen_docs import SCHEMA
from falkit.drift_check import Drift, SchemaDrift
from falkit.schemas_diff import SchemaChange
from falkit.schemas_index import file_name
from falkit.seen_schemas import SavedSchemas
from falkit.seen_store import SeenStore

SEED = {"type": "integer"}
DAY = 86_400.0


@pytest.fixture
def pins(tmp_path: Path) -> Path:
    return tmp_path / "pins"


def drift_for(
    seen_store: SeenStore, pins: Path, documents: dict[str, dict[str, object]]
) -> SchemaDrift:
    return SchemaDrift(SavedSchemas(seen_store, lambda: TODAY), pin(pins, documents))


class TestWhatDiffers:
    def test_the_same_schema_has_no_difference(self, seen_store: SeenStore, pins: Path) -> None:
        save_schema(seen_store, TOY, FIELDS)

        found = drift_for(seen_store, pins, {TOY: FIELDS}).check(TOY)

        assert (found.compared, found.drifted, found.changes) == (True, False, ())
        assert (found.saved_on, found.pinned_on, found.reason) == (TODAY, PINNED_DAY, "")

    def test_a_field_that_fal_added_is_a_row(self, seen_store: SeenStore, pins: Path) -> None:
        save_schema(seen_store, TOY, FIELDS)

        found = drift_for(seen_store, pins, {TOY: {"prompt": PROMPT}}).check(TOY)

        assert found.drifted
        assert found.changes == (SchemaChange("seed", "field_added", (), ("integer",)),)

    def test_a_field_that_fal_dropped_is_a_row(self, seen_store: SeenStore, pins: Path) -> None:
        save_schema(seen_store, TOY, {"prompt": PROMPT})

        found = drift_for(seen_store, pins, {TOY: FIELDS}).check(TOY)

        assert found.changes == (SchemaChange("seed", "field_removed", ("integer",), ()),)

    def test_a_limit_that_fal_moved_names_its_keyword(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, TOY, {"prompt": {**PROMPT, "minLength": 5}})

        found = drift_for(seen_store, pins, {TOY: {"prompt": PROMPT}}).check(TOY)

        assert found.changes == (SchemaChange("prompt", "limit_changed", (1,), (5,), "minLength"),)

    def test_only_the_newest_saved_answer_counts(
        self, seen_store: SeenStore, pins: Path, clock: FakeClock
    ) -> None:
        save_schema(seen_store, TOY, {"prompt": PROMPT})
        clock.now += DAY
        save_schema(seen_store, TOY, FIELDS)

        found = drift_for(seen_store, pins, {TOY: FIELDS}).check(TOY)

        assert (found.drifted, found.saved_on) == (False, date(2026, 10, 25))


class TestWhatIsNotCompared:
    def test_an_endpoint_that_is_not_pinned_says_so(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, OTHER, FIELDS)

        found = drift_for(seen_store, pins, {TOY: FIELDS}).check(OTHER)

        assert (found.compared, found.drifted, found.changes) == (False, False, ())
        assert found.reason.startswith("no schema is pinned for 'toy/other'")
        assert (found.saved_on, found.pinned_on) == (TODAY, None)

    def test_a_pinned_file_that_is_not_as_recorded_says_so(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        source = pin(pins, {TOY: FIELDS})
        (pins / file_name(TOY)).write_text("{}\n", encoding="utf-8")
        save_schema(seen_store, TOY, FIELDS)

        found = SchemaDrift(SavedSchemas(seen_store, lambda: TODAY), source).check(TOY)

        assert found.compared is False
        assert "is not what index.json recorded" in found.reason

    def test_a_saved_answer_that_cannot_be_read_says_so(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        seen_store.save(SCHEMA, TOY, None, "an apology", "a throttle")

        found = drift_for(seen_store, pins, {TOY: FIELDS}).check(TOY)

        assert found.compared is False
        assert "the answer was kept as text" in found.reason
        assert (found.saved_on, found.pinned_on) == (None, None)

    def test_an_answer_older_than_the_pin_is_not_compared(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, TOY, {"prompt": PROMPT})
        source = pin(pins, {TOY: FIELDS}, date(2026, 10, 25))

        found = SchemaDrift(SavedSchemas(seen_store, lambda: TODAY), source).check(TOY)

        assert found.compared is False
        assert found.changes == ()
        assert found.reason == "seen 2026-10-24, before the schema was pinned on 2026-10-25"

    def test_an_answer_of_the_day_of_the_pin_is_compared(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, TOY, {"prompt": PROMPT})
        source = pin(pins, {TOY: FIELDS}, TODAY)

        found = SchemaDrift(SavedSchemas(seen_store, lambda: TODAY), source).check(TOY)

        assert (found.compared, found.drifted) == (True, True)


class TestDrift:
    def test_a_schema_that_was_not_compared_cannot_carry_differences(self) -> None:
        row = SchemaChange("seed", "field_added", (), ("integer",))

        with pytest.raises(ValueError, match=r"cannot have differences"):
            Drift(TOY, changes=(row,), reason="not pinned")

    def test_the_endpoints_are_those_with_a_saved_schema_in_order(
        self, seen_store: SeenStore, pins: Path
    ) -> None:
        save_schema(seen_store, OTHER, FIELDS)
        save_schema(seen_store, TOY, FIELDS)

        assert drift_for(seen_store, pins, {TOY: FIELDS}).endpoints() == (TOY, OTHER)


class TestShippedDocuments:
    @pytest.mark.parametrize("endpoint", PRICED)
    def test_a_pinned_document_sent_back_by_fal_is_no_drift(
        self, seen_store: SeenStore, clock: FakeClock, endpoint: str
    ) -> None:
        # A year on, so that no pin of the shipped data can be younger than the answer.
        clock.now += 365 * DAY
        seen_store.save(SCHEMA, endpoint, SHIPPED.document(endpoint))
        report = SchemaDrift(SavedSchemas(seen_store, lambda: TODAY), SHIPPED)

        found = report.check(endpoint)

        assert (found.compared, found.drifted, found.changes) == (True, False, ())
