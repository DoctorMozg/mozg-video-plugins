"""The documents shipped in data/schemas: complete against the price data, intact, readable."""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta

import pytest
from falkit.config import SCHEMAS_DIR, STALE_AFTER_DAYS
from falkit.models import Models
from falkit.schemas import PinnedSchemas, check_document
from falkit.schemas_index import (
    INDEX_NAME,
    canonical_text,
    endpoint_of,
    file_name,
    index_text,
    read_index,
    schema_url,
)

PRICED = Models.load().endpoints()
ENTRIES = read_index(SCHEMAS_DIR / INDEX_NAME)
OLDEST = min(entry.fetched_on for entry in ENTRIES.values())


def shipped(today: date) -> PinnedSchemas:
    """The shipped folder read as of a given day, so no test depends on the real calendar."""
    return PinnedSchemas(SCHEMAS_DIR, today=lambda: today)


class TestTheSetOfDocuments:
    def test_every_priced_endpoint_is_pinned_and_nothing_else(self) -> None:
        missing = sorted(set(PRICED) - set(ENTRIES))
        unpriced = sorted(set(ENTRIES) - set(PRICED))

        assert (missing, unpriced) == ([], [])

    def test_the_loader_reads_the_same_folder_by_default(self) -> None:
        assert PinnedSchemas().endpoints() == PRICED

    def test_the_folder_holds_the_index_and_one_file_per_endpoint(self) -> None:
        names = sorted(path.name for path in SCHEMAS_DIR.iterdir())

        assert names == sorted([INDEX_NAME, *(file_name(endpoint) for endpoint in ENTRIES)])

    def test_every_file_name_leads_back_to_its_endpoint(self) -> None:
        found = {endpoint_of(path.name) for path in SCHEMAS_DIR.glob("*.openapi.json")}

        assert found == set(ENTRIES)

    def test_the_index_is_in_the_form_the_hooks_leave_it(self) -> None:
        text = (SCHEMAS_DIR / INDEX_NAME).read_text(encoding="utf-8")

        assert index_text(ENTRIES.values()) == text


class TestEachDocument:
    @pytest.mark.parametrize("endpoint", PRICED)
    def test_the_file_is_the_one_the_index_recorded(self, endpoint: str) -> None:
        pinned = shipped(OLDEST).document(endpoint)

        raw = (SCHEMAS_DIR / file_name(endpoint)).read_text(encoding="utf-8")
        assert pinned == json.loads(raw)

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_the_file_is_in_the_form_the_hooks_leave_it(self, endpoint: str) -> None:
        raw = (SCHEMAS_DIR / file_name(endpoint)).read_text(encoding="utf-8")

        assert canonical_text(json.loads(raw)) == raw

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_the_address_is_the_documentation_address_of_the_endpoint(self, endpoint: str) -> None:
        assert shipped(OLDEST).entry(endpoint).url == schema_url(endpoint)

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_the_document_is_the_queue_api_of_its_endpoint(self, endpoint: str) -> None:
        check_document(endpoint, shipped(OLDEST).document(endpoint))

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_every_required_field_of_the_input_is_declared(self, endpoint: str) -> None:
        schema = shipped(OLDEST).input_schema(endpoint)

        assert set(schema.required) <= set(schema.properties)

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_the_input_has_fields_to_price(self, endpoint: str) -> None:
        assert shipped(OLDEST).input_schema(endpoint).properties


class TestAge:
    def test_on_the_day_of_the_oldest_pin_nothing_is_stale(self) -> None:
        assert shipped(OLDEST).stale() == ()

    def test_after_ninety_days_nothing_is_stale_yet(self) -> None:
        assert shipped(OLDEST + timedelta(days=STALE_AFTER_DAYS)).stale() == ()

    def test_the_day_after_that_the_oldest_pins_are_stale(self) -> None:
        stale = shipped(OLDEST + timedelta(days=STALE_AFTER_DAYS + 1)).stale()

        oldest = {entry.endpoint for entry in ENTRIES.values() if entry.fetched_on == OLDEST}
        assert {entry.endpoint for entry in stale} >= oldest

    def test_a_read_a_day_past_ninety_warns_with_the_age(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        endpoint = PRICED[0]
        today = ENTRIES[endpoint].fetched_on + timedelta(days=STALE_AFTER_DAYS + 1)

        with caplog.at_level(logging.WARNING):
            shipped(today).input_schema(endpoint)

        assert f"the pinned schema of {endpoint} is {STALE_AFTER_DAYS + 1} days old" in caplog.text

    def test_a_read_on_the_ninetieth_day_does_not(self, caplog: pytest.LogCaptureFixture) -> None:
        endpoint = PRICED[0]
        today = ENTRIES[endpoint].fetched_on + timedelta(days=STALE_AFTER_DAYS)

        with caplog.at_level(logging.WARNING):
            shipped(today).input_schema(endpoint)

        assert caplog.text == ""
