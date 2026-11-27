"""The price data loader refuses a file that breaks its format, naming the place and the reason."""

from __future__ import annotations

import pytest
from fal_model_docs import (
    MISSING,
    arabic_digits,
    document,
    fact_without,
    model_entry,
    table_of_depth,
    with_endpoints,
    with_fact,
    with_facts,
    without,
)
from falkit.errors import FalError
from falkit.models import ModelDataError, Models, UnpricedError

BROKEN = [
    pytest.param([], "price data: the file: must be an object, got []", id="a list"),
    pytest.param(None, "the file: must be an object, got None", id="null"),
    pytest.param(without(document(), "currency"), "the file: lacks currency", id="no currency"),
    pytest.param(without(document(), "models"), "the file: lacks models", id="no models"),
    pytest.param(
        without(document(), "schema_version"), "the file: lacks schema_version", id="no version"
    ),
    pytest.param(document(extra=1), "the file: has unexpected extra", id="extra key"),
    pytest.param(
        {"schema_version": 1, "currency": "USD", "models": {}, "x": 1, "y": 2},
        "the file: has unexpected x, y",
        id="two extra keys",
    ),
    pytest.param(
        {"currency": "USD", "x": 1},
        "the file: lacks schema_version, models; has unexpected x",
        id="missing and extra together",
    ),
    pytest.param(document(schema_version=2), "schema_version: must be 1, got 2", id="version 2"),
    pytest.param(document(schema_version=True), "schema_version: must be 1, got True", id="true"),
    pytest.param(document(schema_version="1"), "schema_version: must be 1, got '1'", id="text"),
    pytest.param(document(schema_version=1.0), "schema_version: must be 1, got 1.0", id="float"),
    pytest.param(document(currency="EUR"), "currency: must be 'USD', got 'EUR'", id="euro"),
    pytest.param(document(models={}), "models: must name at least one model", id="no model"),
    pytest.param(document(models=[]), "models: must be an object", id="models list"),
    pytest.param(document(models={"toy": []}), "models/toy: must be an object", id="model list"),
    pytest.param(
        document(models={"toy": without(model_entry(), "facts")}),
        "models/toy: lacks facts",
        id="model without facts",
    ),
    pytest.param(
        document(models={"toy": model_entry(color="red")}),
        "models/toy: has unexpected color",
        id="model extra key",
    ),
    pytest.param(
        document(models={"toy": model_entry(kind="audio")}),
        "models/toy/kind: must be one of video, image, speech, music, sound, mesh, got 'audio'",
        id="unknown kind",
    ),
    pytest.param(
        document(models={"toy": model_entry(pricing="per_pixel")}),
        "models/toy/pricing: must be one of seedance, h3, recast, image_tiers",
        id="unknown pricing",
    ),
    pytest.param(
        document(models={"toy": model_entry(kind=None)}),
        "models/toy/kind: must be one of",
        id="null kind",
    ),
    pytest.param(
        with_endpoints({}),
        "models/toy/endpoints: must name at least one endpoint",
        id="no endpoints",
    ),
    pytest.param(with_endpoints([]), "models/toy/endpoints: must be an object", id="endpoint list"),
    pytest.param(
        with_endpoints({"has space": {"sync_ok": True}}),
        "models/toy/endpoints/has space: is not a usable endpoint id",
        id="endpoint with a space",
    ),
    pytest.param(
        with_endpoints({"": {"sync_ok": True}}),
        "models/toy/endpoints/: is not a usable endpoint id",
        id="empty endpoint id",
    ),
    pytest.param(
        with_endpoints({"/lead": {"sync_ok": True}}),
        "models/toy/endpoints//lead: is not a usable endpoint id",
        id="endpoint with a leading slash",
    ),
    pytest.param(
        with_endpoints({"vendor/model_x": {"sync_ok": True}}),
        "models/toy/endpoints/vendor/model_x: is not a usable endpoint id",
        id="endpoint with an underscore",
    ),
    pytest.param(
        with_endpoints({"vendor//model": {"sync_ok": True}}),
        "models/toy/endpoints/vendor//model: is not a usable endpoint id",
        id="endpoint with an empty part",
    ),
    pytest.param(
        with_endpoints({"vendor/model/": {"sync_ok": True}}),
        "models/toy/endpoints/vendor/model/: is not a usable endpoint id",
        id="endpoint with a trailing slash",
    ),
    pytest.param(
        with_endpoints({"a/b": True}), "models/toy/endpoints/a/b: must be an object", id="flag only"
    ),
    pytest.param(
        with_endpoints({"a/b": {}}), "models/toy/endpoints/a/b: lacks sync_ok", id="no sync_ok"
    ),
    pytest.param(
        with_endpoints({"a/b": {"sync_ok": "yes"}}),
        "models/toy/endpoints/a/b/sync_ok: must be true or false, got 'yes'",
        id="sync_ok text",
    ),
    pytest.param(
        with_endpoints({"a/b": {"sync_ok": 1}}),
        "models/toy/endpoints/a/b/sync_ok: must be true or false, got 1",
        id="sync_ok number",
    ),
    pytest.param(
        with_endpoints({"a/b": {"sync_ok": True, "fast": True}}),
        "models/toy/endpoints/a/b: has unexpected fast",
        id="endpoint extra key",
    ),
    pytest.param(with_facts({}), "models/toy/facts: must hold at least one fact", id="no facts"),
    pytest.param(with_facts([]), "models/toy/facts: must be an object", id="facts list"),
    pytest.param(with_facts({"f": 3}), "models/toy/facts/f: must be an object", id="fact number"),
    pytest.param(
        with_facts({"f": fact_without("value")}), "models/toy/facts/f: lacks value", id="no value"
    ),
    pytest.param(
        with_facts({"f": fact_without("unit")}), "models/toy/facts/f: lacks unit", id="no unit"
    ),
    pytest.param(
        with_facts({"f": fact_without("population")}),
        "models/toy/facts/f: lacks population",
        id="no population",
    ),
    pytest.param(
        with_facts({"f": fact_without("source_url")}),
        "models/toy/facts/f: lacks source_url",
        id="no source",
    ),
    pytest.param(
        with_facts({"f": fact_without("verified_on")}),
        "models/toy/facts/f: lacks verified_on",
        id="no date",
    ),
    pytest.param(
        with_facts({"f": fact_without("basis")}), "models/toy/facts/f: lacks basis", id="no basis"
    ),
    pytest.param(
        with_fact(valeu=1), "models/toy/facts/f: has unexpected valeu", id="fact extra key"
    ),
    pytest.param(
        with_fact(value=None), "models/toy/facts/f/value: must be a text, a number", id="null value"
    ),
    pytest.param(
        with_fact(value=True), "models/toy/facts/f/value: must be a text, a number", id="true value"
    ),
    pytest.param(
        with_fact(value=-0.01), "models/toy/facts/f/value: must be a text, a number", id="negative"
    ),
    pytest.param(
        with_fact(value=float("nan")),
        "models/toy/facts/f/value: must be a text, a number",
        id="nan",
    ),
    pytest.param(
        with_fact(value=float("inf")),
        "models/toy/facts/f/value: must be a text, a number",
        id="infinity",
    ),
    pytest.param(
        with_fact(value=""), "models/toy/facts/f/value: must be a text, a number", id="empty text"
    ),
    pytest.param(
        with_fact(value="  "), "models/toy/facts/f/value: must be a text, a number", id="blank text"
    ),
    pytest.param(
        with_fact(value=[1]), "models/toy/facts/f/value: must be a text, a number", id="list value"
    ),
    pytest.param(
        with_fact(value={}), "models/toy/facts/f/value: must be a text, a number", id="empty table"
    ),
    pytest.param(
        with_fact(value=table_of_depth(3)),
        "models/toy/facts/f/value/k/k: must be a text, a number",
        id="table nested three deep",
    ),
    pytest.param(
        with_fact(value={"a": {"b": [1]}}),
        "models/toy/facts/f/value/a/b: must be a text, a number",
        id="list inside a table",
    ),
    pytest.param(
        with_fact(value={" ": 1}),
        "models/toy/facts/f/value: has a table key that is blank",
        id="blank key",
    ),
    pytest.param(
        with_fact(value={"a": -1}),
        "models/toy/facts/f/value/a: must be a text, a number",
        id="negative in a table",
    ),
    pytest.param(
        with_fact(unit=" "), "models/toy/facts/f/unit: must be a non-empty text", id="blank unit"
    ),
    pytest.param(
        with_fact(unit=5), "models/toy/facts/f/unit: must be a non-empty text", id="number unit"
    ),
    pytest.param(
        with_fact(population=""),
        "models/toy/facts/f/population: must be a non-empty text",
        id="empty population",
    ),
    pytest.param(
        with_fact(basis="guess"),
        "models/toy/facts/f/basis: must be one of page, derived, assumed, got 'guess'",
        id="unknown basis",
    ),
    pytest.param(
        with_fact(quote=MISSING),
        "models/toy/facts/f: a fact read from a page must carry the quote",
        id="page without quote",
    ),
    pytest.param(
        with_fact(quote=" "), "models/toy/facts/f/quote: must be a non-empty text", id="blank quote"
    ),
    pytest.param(
        with_fact(basis="derived", quote="q"),
        "models/toy/facts/f: a fact with basis derived must carry a note that says how",
        id="derived without note",
    ),
    pytest.param(
        with_fact(basis="assumed", quote="q"),
        "models/toy/facts/f: a fact with basis assumed must carry a note that says how",
        id="assumed without note",
    ),
    pytest.param(
        with_fact(note=""), "models/toy/facts/f/note: must be a non-empty text", id="empty note"
    ),
    pytest.param(
        with_fact(source_url="http://fal.ai/x"),
        "models/toy/facts/f/source_url: must be an https address without spaces",
        id="plain http",
    ),
    pytest.param(
        with_fact(source_url="https://"),
        "models/toy/facts/f/source_url: must be an https",
        id="no host",
    ),
    pytest.param(
        with_fact(source_url="https://fal.ai/a b"),
        "models/toy/facts/f/source_url: must be an https",
        id="space in the address",
    ),
    pytest.param(
        with_fact(source_url="https://fal.ai/a\nb"),
        "models/toy/facts/f/source_url: must be an https",
        id="newline in the address",
    ),
    pytest.param(
        with_fact(source_url="ftp://fal.ai/x"),
        "models/toy/facts/f/source_url: must be an https",
        id="ftp",
    ),
    pytest.param(
        with_fact(source_url="https://[::1/x"),
        "models/toy/facts/f/source_url: must be an https",
        id="bad host",
    ),
    pytest.param(
        with_fact(source_url=None),
        "models/toy/facts/f/source_url: must be an https",
        id="null address",
    ),
    pytest.param(
        with_fact(verified_on="2026-13-01"),
        "models/toy/facts/f/verified_on: must be a date written YYYY-MM-DD, got '2026-13-01'",
        id="month 13",
    ),
    pytest.param(
        with_fact(verified_on="2026-02-30"),
        "verified_on: must be a date written YYYY-MM-DD",
        id="30 February",
    ),
    pytest.param(
        with_fact(verified_on="2026-10-24T00:00:00"),
        "verified_on: must be a date written YYYY-MM-DD",
        id="date with a time",
    ),
    pytest.param(
        with_fact(verified_on="20261024"),
        "verified_on: must be a date written YYYY-MM-DD",
        id="compact",
    ),
    pytest.param(
        with_fact(verified_on="2026-1-5"),
        "verified_on: must be a date written YYYY-MM-DD",
        id="no zeros",
    ),
    pytest.param(
        with_fact(verified_on="2026-1-24"),
        "verified_on: must be a date written YYYY-MM-DD",
        id="month without a zero",
    ),
    pytest.param(
        with_fact(verified_on="2026-10-4"),
        "verified_on: must be a date written YYYY-MM-DD",
        id="day without a zero",
    ),
    pytest.param(
        with_fact(verified_on="202-10-24"),
        "verified_on: must be a date written YYYY-MM-DD",
        id="year of three digits",
    ),
    pytest.param(
        with_fact(verified_on="12026-10-24"),
        "verified_on: must be a date written YYYY-MM-DD",
        id="year of five digits",
    ),
    pytest.param(
        with_fact(verified_on="2026-10-24 "),
        "verified_on: must be a date written YYYY-MM-DD",
        id="trailing space",
    ),
    pytest.param(
        with_fact(verified_on=20261024),
        "verified_on: must be a date written YYYY-MM-DD",
        id="number date",
    ),
    pytest.param(
        with_fact(verified_on=arabic_digits("2026-10-24")),
        "verified_on: must be a date written YYYY-MM-DD",
        id="arabic digits",
    ),
]


class TestRefusals:
    @pytest.mark.parametrize(("source", "problem"), BROKEN)
    def test_a_broken_file_is_refused_with_the_place_and_the_reason(
        self, source: object, problem: str
    ) -> None:
        with pytest.raises(ModelDataError) as caught:
            Models.parse(source)

        assert problem in str(caught.value)
        assert str(caught.value).startswith("price data: ")

    def test_the_origin_is_named_first(self) -> None:
        with pytest.raises(ModelDataError) as caught:
            Models.parse({}, origin="/tmp/models.json")

        assert str(caught.value).startswith("/tmp/models.json: the file: lacks ")

    def test_the_same_endpoint_in_two_models_is_refused(self) -> None:
        both = document(models={"a": model_entry(), "b": model_entry()})

        with pytest.raises(
            ModelDataError, match="the endpoint 'vendor/model' is priced by both a and b"
        ):
            Models.parse(both)

    def test_a_model_data_error_is_an_error_of_the_plugin(self) -> None:
        assert issubclass(ModelDataError, FalError)
        assert not issubclass(ModelDataError, UnpricedError)
