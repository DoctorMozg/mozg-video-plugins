"""The catalog of showable endpoints: which have a price rule and a schema, and the refusals."""

from __future__ import annotations

import pytest
from fal_inputs_docs import PRICED, MemorySource, toy_for
from falkit.inputs_catalog import Described, SchemaCatalog, load_catalog
from falkit.models import Kind, Models, UnknownEndpointError
from falkit.schemas import PinnedSchemas
from falkit.schemas_index import NotPinnedError

ONE = toy_for("vendor/one")
TWO = toy_for("vendor/two")
PINNED_ONLY = toy_for("vendor/pinned-only")
KINDS: dict[str, Kind] = {
    "vendor/one": "image",
    "vendor/two": "video",
    "vendor/priced-only": "speech",
}


def catalog(source: MemorySource | None = None) -> SchemaCatalog:
    return SchemaCatalog(KINDS, source or MemorySource([ONE, TWO, PINNED_ONLY]))


class TestEndpoints:
    def test_only_the_endpoints_with_both_a_price_rule_and_a_schema_are_listed(self) -> None:
        assert catalog().endpoints() == ("vendor/one", "vendor/two")

    def test_they_are_sorted(self) -> None:
        kinds: dict[str, Kind] = {"b/model": "image", "a/model": "image", "c/model": "image"}
        source = MemorySource([toy_for("c/model"), toy_for("a/model"), toy_for("b/model")])

        assert SchemaCatalog(kinds, source).endpoints() == ("a/model", "b/model", "c/model")

    def test_nothing_in_common_gives_an_empty_list(self) -> None:
        assert (
            SchemaCatalog({"vendor/a": "image"}, MemorySource([toy_for("vendor/b")])).endpoints()
            == ()
        )

    def test_the_kinds_are_copied_so_later_edits_do_not_change_the_catalog(self) -> None:
        kinds: dict[str, Kind] = {"vendor/one": "image"}
        made = SchemaCatalog(kinds, MemorySource([ONE]))
        kinds.clear()

        assert made.endpoints() == ("vendor/one",)


class TestDescribe:
    def test_an_endpoint_with_both_gives_its_kind_and_its_schema(self) -> None:
        assert catalog().describe("vendor/two") == Described("video", TWO)

    def test_the_schema_is_read_only_for_the_endpoint_asked_about(self) -> None:
        source = MemorySource([ONE, TWO])

        catalog(source).describe("vendor/one")

        assert source.read == ["vendor/one"]

    def test_an_endpoint_that_is_refused_reads_no_schema(self) -> None:
        source = MemorySource([ONE, PINNED_ONLY])

        with pytest.raises(NotPinnedError):
            catalog(source).describe("vendor/priced-only")

        assert source.read == []

    @pytest.mark.parametrize("endpoint", ["", "bad id", "/x", "vendor/", None, 5, ["a/b"]])
    def test_something_that_is_not_an_endpoint_id_is_refused_as_a_mistake(
        self, endpoint: object
    ) -> None:
        with pytest.raises(ValueError, match="endpoint must be an id like vendor/model/name"):
            catalog().describe(endpoint)  # type: ignore[arg-type]


class TestRefusals:
    BOTH = "the endpoints that have both are vendor/one, vendor/two"

    def test_an_endpoint_known_to_neither_side_is_named_with_what_it_lacks(self) -> None:
        with pytest.raises(NotPinnedError) as refused:
            catalog().describe("vendor/ghost")

        assert (
            str(refused.value)
            == f"'vendor/ghost' has no pinned schema and no price rule; {self.BOTH}"
        )

    def test_a_priced_endpoint_without_a_schema_is_not_pinned(self) -> None:
        with pytest.raises(NotPinnedError) as refused:
            catalog().describe("vendor/priced-only")

        assert str(refused.value) == f"'vendor/priced-only' has no pinned schema; {self.BOTH}"

    def test_a_pinned_endpoint_without_a_price_rule_is_unknown_to_the_prices(self) -> None:
        with pytest.raises(UnknownEndpointError) as refused:
            catalog().describe("vendor/pinned-only")

        assert str(refused.value) == f"'vendor/pinned-only' has no price rule; {self.BOTH}"

    def test_with_nothing_in_common_the_list_says_none(self) -> None:
        empty = SchemaCatalog({}, MemorySource([]))

        with pytest.raises(NotPinnedError, match=r"the endpoints that have both are none$"):
            empty.describe("vendor/ghost")

    def test_the_refusal_is_logged_as_information(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level("INFO", logger="falkit.inputs_catalog"), pytest.raises(NotPinnedError):
            catalog().describe("vendor/ghost")

        assert (
            "vendor/ghost cannot be shown, it has no pinned schema and no price rule" in caplog.text
        )


class TestShippedData:
    def test_the_catalog_of_the_plugin_holds_every_priced_endpoint(self) -> None:
        assert load_catalog().endpoints() == PRICED

    def test_every_priced_endpoint_is_pinned_and_every_pinned_one_is_priced(self) -> None:
        assert set(PinnedSchemas().endpoints()) == set(Models.load().endpoints())

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_the_kind_is_the_one_of_the_price_rule(self, endpoint: str) -> None:
        described = load_catalog().describe(endpoint)

        assert described.kind == Models.load().model_for(endpoint).kind
        assert described.schema.endpoint == endpoint
