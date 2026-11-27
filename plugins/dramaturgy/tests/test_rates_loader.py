"""Loading the rates file: what is accepted, and how each fault of the file is reported."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.errors import DataFileError, DramaError
from dramakit.evidence import Binds, EvidenceKind
from dramakit.rates import RatePack, Unit
from dramakit.rates_loader import DEFAULT_PATH, load_rates, parse_rates

Pack = dict[str, object]
MakeJson = Callable[[], Pack]
Edit = Callable[[Pack], object]

SOURCE = "en.json"


def rate_at(data: Pack, index: int) -> dict[str, object]:
    rates = data["rates"]
    assert isinstance(rates, list)
    rate = rates[index]
    assert isinstance(rate, dict)
    return rate


def first_rate(data: Pack) -> dict[str, object]:
    return rate_at(data, 0)


def first_evidence(data: Pack) -> dict[str, object]:
    evidence = first_rate(data)["evidence"]
    assert isinstance(evidence, list)
    entry = evidence[0]
    assert isinstance(entry, dict)
    return entry


def refused(data: object) -> str:
    with pytest.raises(DataFileError) as caught:
        parse_rates(data, SOURCE)
    return str(caught.value)


class TestParseValid:
    def test_a_valid_file_becomes_a_pack(self, rates_json: MakeJson) -> None:
        pack = parse_rates(rates_json(), SOURCE)

        assert isinstance(pack, RatePack)
        assert pack.language == "en"
        assert [rate.id for rate in pack.rates] == ["density.doctrine", "tempo.eleven_v3"]

    def test_every_field_of_a_full_rate_is_read(self, rates_json: MakeJson) -> None:
        rate = parse_rates(rates_json(), SOURCE).get("tempo.eleven_v3")

        assert rate.what == "Words the voice says per second of sound, pauses included."
        assert rate.unit is Unit.WORDS_PER_SECOND
        assert (rate.value, rate.low, rate.high) == (2.5, 1.8, 4.2)
        assert rate.binds == Binds(voice="eleven_v3")

    def test_a_band_may_leave_the_value_out(self, rates_json: MakeJson) -> None:
        rate = parse_rates(rates_json(), SOURCE).get("density.doctrine")

        assert (rate.value, rate.band) == (None, (60.0, 75.0))

    def test_a_single_value_may_leave_the_band_out(self, rates_json: MakeJson) -> None:
        data = rates_json()
        del rate_at(data, 1)["low"], rate_at(data, 1)["high"]

        assert parse_rates(data, SOURCE).get("tempo.eleven_v3").number == 2.5

    def test_a_null_value_is_a_band_without_a_typical_value(self, rates_json: MakeJson) -> None:
        data = rates_json()
        rate_at(data, 1)["value"] = None

        rate = parse_rates(data, SOURCE).get("tempo.eleven_v3")

        assert (rate.value, rate.band) == (None, (1.8, 4.2))

    def test_null_ends_are_a_single_value(self, rates_json: MakeJson) -> None:
        data = rates_json()
        rate_at(data, 1).update(low=None, high=None)

        rate = parse_rates(data, SOURCE).get("tempo.eleven_v3")

        assert (rate.number, rate.low, rate.high) == (2.5, None, None)

    def test_whole_numbers_are_read_as_floats(self, rates_json: MakeJson) -> None:
        data = rates_json()
        first_rate(data).update(low=60, high=75)

        band = parse_rates(data, SOURCE).get("density.doctrine").band

        assert [type(end) for end in band] == [float, float]

    def test_every_field_of_an_evidence_entry_is_read(self, rates_json: MakeJson) -> None:
        entry = parse_rates(rates_json(), SOURCE).get("tempo.eleven_v3").evidence[0]

        assert entry.kind is EvidenceKind.MEASURED
        assert (entry.source, entry.population, entry.n) == (
            "voice benchmark",
            "14 English lines",
            14,
        )
        assert (entry.verified_on, entry.note) == (None, "pooled over all lines")

    @pytest.mark.parametrize(
        ("binds", "expected"),
        [
            ({}, Binds()),
            (None, Binds()),
            ({"voice": "eleven_v3"}, Binds(voice="eleven_v3")),
            ({"model": None, "language": "en"}, Binds(language="en")),
        ],
    )
    def test_a_binding_may_be_partial_empty_or_null(
        self, rates_json: MakeJson, binds: object, expected: Binds
    ) -> None:
        data = rates_json()
        first_rate(data)["binds"] = binds

        assert parse_rates(data, SOURCE).get("density.doctrine").binds == expected

    def test_a_binding_left_out_binds_nothing(self, rates_json: MakeJson) -> None:
        data = rates_json()
        del first_rate(data)["binds"]

        assert parse_rates(data, SOURCE).get("density.doctrine").binds == Binds()


class TestRoundTrip:
    def test_a_parsed_pack_is_written_back_as_the_file_it_came_from(
        self, rates_json: MakeJson
    ) -> None:
        data = rates_json()

        assert parse_rates(data, SOURCE).as_dict() == data

    def test_a_written_pack_reads_back_as_the_same_pack(self, rates_json: MakeJson) -> None:
        pack = parse_rates(rates_json(), SOURCE)

        assert parse_rates(pack.as_dict(), SOURCE) == pack


TOP_LEVEL_FAULTS = [
    pytest.param(
        lambda d: d.pop("language"), "the file is missing ['language']", id="missing language"
    ),
    pytest.param(lambda d: d.pop("rates"), "the file is missing ['rates']", id="missing rates"),
    pytest.param(
        lambda d: d.update(extra=1), "the file has unknown keys ['extra']", id="unknown key"
    ),
    pytest.param(
        lambda d: d.update(language=3), "language must be text, got a number", id="number"
    ),
    pytest.param(
        lambda d: d.update(language="english"),
        "the language of a rate pack is a two letter lower case code such as 'en', got 'english'",
        id="language spelling",
    ),
    pytest.param(
        lambda d: d.update(rates="all"), "rates must be a list, got text", id="rates text"
    ),
    pytest.param(
        lambda d: d.update(rates=[]), "a rate pack needs at least one rate", id="no rates"
    ),
]

RATE_FAULTS = [
    pytest.param(lambda r: r.pop("id"), "the rate is missing ['id']", id="missing id"),
    pytest.param(lambda r: r.pop("what"), "the rate is missing ['what']", id="missing what"),
    pytest.param(lambda r: r.pop("unit"), "the rate is missing ['unit']", id="missing unit"),
    pytest.param(
        lambda r: r.pop("evidence"), "the rate is missing ['evidence']", id="missing evidence"
    ),
    pytest.param(
        lambda r: r.update(tempo=2), "the rate has unknown keys ['tempo']", id="unknown key"
    ),
    pytest.param(
        lambda r: r.update(note="why"),
        "the rate has unknown keys ['note']",
        id="a note belongs to an evidence entry",
    ),
    pytest.param(lambda r: r.update(id=7), "id must be text, got a number", id="id number"),
    pytest.param(
        lambda r: r.update(id="Density.doctrine"),
        "'Density.doctrine' is not a rate id",
        id="id spelling",
    ),
    pytest.param(lambda r: r.update(what=None), "what must be text, got null", id="what null"),
    pytest.param(
        lambda r: r.update(what=" "),
        "what density.doctrine measures must be a non-empty",
        id="what",
    ),
    pytest.param(
        lambda r: r.update(unit="wpm"), "unit must be one of ['words per minute'", id="unit word"
    ),
    pytest.param(
        lambda r: r.update(unit="lines"),
        "density.doctrine is in lines, but the density group is in ['words per minute']",
        id="unit of another group",
    ),
    pytest.param(
        lambda r: r.update(low="60"),
        "the rate.low must be a finite number, got text",
        id="low text",
    ),
    pytest.param(
        lambda r: r.update(high=0), "high of density.doctrine must be a positive number", id="zero"
    ),
    pytest.param(
        lambda r: r.update(high=True),
        "the rate.high must be a finite number, got true or false",
        id="boolean",
    ),
    pytest.param(
        lambda r: r.pop("high"), "gives one end of a band; low and high come together", id="one end"
    ),
    pytest.param(
        lambda r: r.update(low=80.0), "has a low of 80.0 above its high of 75.0", id="low above"
    ),
    pytest.param(
        lambda r: r.update(value=99.0),
        "has a value of 99.0 outside its band 60.0 to 75.0",
        id="value",
    ),
    pytest.param(
        lambda r: r.update(low=None, high=None),
        "density.doctrine gives no number: set a value, or a low and a high",
        id="no number",
    ),
    pytest.param(
        lambda r: r.update(evidence="none"), "evidence must be a list, got text", id="evidence text"
    ),
    pytest.param(
        lambda r: r.update(evidence=[]),
        "density.doctrine needs at least one evidence entry",
        id="no evidence",
    ),
    pytest.param(
        lambda r: r.update(binds=3), "binds must be an object, got a number", id="binds number"
    ),
    pytest.param(
        lambda r: r.update(binds={"colour": "red"}),
        "binds has unknown keys ['colour']",
        id="binds key",
    ),
]

EVIDENCE_FAULTS = [
    pytest.param(lambda e: e.update(kind="rumour"), "evidence[0].kind must be one of", id="kind"),
    pytest.param(lambda e: e.pop("source"), "evidence[0] is missing ['source']", id="no source"),
    pytest.param(
        lambda e: e.update(n=1.5),
        "evidence[0].n must be a whole number or null, got 1.5",
        id="fractional n",
    ),
    pytest.param(
        lambda e: e.update(verified_on="24 October"),
        "evidence[0].verified_on must be a day written YYYY-MM-DD",
        id="day",
    ),
]


class TestParseFaults:
    def test_the_top_level_must_be_an_object(self) -> None:
        assert refused([]) == (
            f"{SOURCE} breaks its own rules (1 problem(s)): the file must be an object, got a list"
        )

    @pytest.mark.parametrize(("edit", "fragment"), TOP_LEVEL_FAULTS)
    def test_a_fault_of_the_top_level_is_named(
        self, rates_json: MakeJson, edit: Edit, fragment: str
    ) -> None:
        data = rates_json()
        edit(data)

        assert fragment in refused(data)

    @pytest.mark.parametrize(("edit", "fragment"), RATE_FAULTS)
    def test_a_fault_of_a_rate_is_named_with_the_rate(
        self, rates_json: MakeJson, edit: Edit, fragment: str
    ) -> None:
        data = rates_json()
        edit(first_rate(data))

        message = refused(data)

        assert fragment in message
        assert "rates[0]" in message

    @pytest.mark.parametrize(("edit", "fragment"), EVIDENCE_FAULTS)
    def test_a_fault_of_an_evidence_entry_is_named_with_its_place(
        self, rates_json: MakeJson, edit: Edit, fragment: str
    ) -> None:
        data = rates_json()
        edit(first_evidence(data))

        assert fragment in refused(data)

    def test_the_rate_is_named_by_id_when_the_id_is_readable(self, rates_json: MakeJson) -> None:
        data = rates_json()
        first_rate(data).pop("what")

        assert "rates[0] (density.doctrine): the rate is missing ['what']" in refused(data)

    def test_the_rate_is_named_by_place_alone_when_the_id_is_not_text(
        self, rates_json: MakeJson
    ) -> None:
        data = rates_json()
        first_rate(data)["id"] = 7

        assert "rates[0]: id must be text, got a number" in refused(data)

    def test_every_faulty_rate_is_reported_not_only_the_first(self, rates_json: MakeJson) -> None:
        data = rates_json()
        first_rate(data)["unit"] = "wpm"
        rate_at(data, 1)["value"] = "fast"

        message = refused(data)

        assert "(2 problem(s))" in message
        assert "rates[0] (density.doctrine): unit must be one of" in message
        assert "rates[1] (tempo.eleven_v3): the rate.value must be a finite number" in message

    def test_a_long_list_of_faults_is_cut_and_says_how_many_more(
        self, rates_json: MakeJson
    ) -> None:
        data = rates_json()
        data["rates"] = [{"id": f"tempo.v{number}"} for number in range(15)]

        message = refused(data)

        assert "(15 problem(s))" in message
        assert message.count("is missing") == 12
        assert message.endswith("; and 3 more")

    @pytest.mark.parametrize(
        ("edit", "fragment"),
        [
            pytest.param(
                lambda d: d["rates"].reverse(),
                "rates must be listed in id order; density.doctrine comes after tempo.eleven_v3",
                id="order",
            ),
            pytest.param(
                lambda d: d["rates"].append(d["rates"][1]),
                "rate ids must be unique; tempo.eleven_v3 appears twice",
                id="repeated rate",
            ),
            pytest.param(
                lambda d: d["rates"][0].update(binds={"language": "ru"}),
                "density.doctrine is bound to the language 'ru', but the pack is 'en'",
                id="rate of another language",
            ),
        ],
    )
    def test_faults_across_rates_are_found_once_every_rate_reads(
        self, rates_json: MakeJson, edit: Edit, fragment: str
    ) -> None:
        data = rates_json()
        edit(data)

        message = refused(data)

        assert fragment in message
        assert f"{SOURCE} breaks its own rules (1 problem(s))" in message

    def test_the_refusal_is_a_data_file_error_of_the_tools(self, rates_json: MakeJson) -> None:
        data = rates_json()
        data.pop("rates")

        with pytest.raises(DramaError):
            parse_rates(data, SOURCE)


class TestLoadFile:
    def test_a_file_is_read_and_parsed(self, tmp_path: Path, rates_json: MakeJson) -> None:
        path = tmp_path / "en.json"
        path.write_text(json.dumps(rates_json()), encoding="utf-8")

        assert [rate.id for rate in load_rates(path).rates] == [
            "density.doctrine",
            "tempo.eleven_v3",
        ]

    def test_the_count_and_the_file_are_logged(
        self, tmp_path: Path, rates_json: MakeJson, caplog: pytest.LogCaptureFixture
    ) -> None:
        data = rates_json()
        data["language"] = "ru"
        del first_rate(data)["binds"]
        path = tmp_path / "ru.json"
        path.write_text(json.dumps(data), encoding="utf-8")

        with caplog.at_level(logging.INFO, logger="dramakit.rates_loader"):
            load_rates(path)

        assert [record.getMessage() for record in caplog.records] == [
            f"loaded 2 rates for ru from {path}"
        ]

    def test_the_shipped_path_sits_in_the_rates_folder_beside_the_package(self) -> None:
        assert [DEFAULT_PATH.parent.parent.name, DEFAULT_PATH.parent.name, DEFAULT_PATH.name] == [
            "data",
            "rates",
            "en.json",
        ]
        assert (DEFAULT_PATH.parents[2] / "src" / "dramakit" / "rates_loader.py").is_file()

    def test_without_a_path_the_shipped_file_is_read(
        self, tmp_path: Path, rates_json: MakeJson, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        shipped = tmp_path / "shipped.json"
        shipped.write_text(json.dumps(rates_json()), encoding="utf-8")
        monkeypatch.setattr("dramakit.rates_loader.DEFAULT_PATH", shipped)

        assert load_rates().language == "en"

    def test_a_missing_file_is_a_data_file_error_naming_it(self, tmp_path: Path) -> None:
        path = tmp_path / "gone.json"

        with pytest.raises(DataFileError, match=re.escape(f"the rates file not found: {path}")):
            load_rates(path)

    def test_a_file_that_is_not_json_is_a_data_file_error(self, tmp_path: Path) -> None:
        path = tmp_path / "en.json"
        path.write_text("{not json", encoding="utf-8")

        with pytest.raises(DataFileError, match="is not valid JSON"):
            load_rates(path)

    def test_a_repeated_key_is_refused_rather_than_silently_merged(self, tmp_path: Path) -> None:
        path = tmp_path / "en.json"
        path.write_text('{"language": "en", "language": "ru"}', encoding="utf-8")

        with pytest.raises(DataFileError, match="the key 'language' appears twice"):
            load_rates(path)

    def test_a_file_with_faulty_rates_is_refused_with_its_path(
        self, tmp_path: Path, rates_json: MakeJson
    ) -> None:
        data = rates_json()
        first_rate(data)["unit"] = "wpm"
        path = tmp_path / "en.json"
        path.write_text(json.dumps(data), encoding="utf-8")

        with pytest.raises(DataFileError, match=re.escape(f"{path} breaks its own rules")):
            load_rates(path)
