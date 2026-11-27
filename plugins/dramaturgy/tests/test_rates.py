"""The rate model: ids and units, values and bands, and the pack that keeps them in order."""

from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import AbstractContextManager

import pytest
from dramakit.evidence import Binds, Evidence
from dramakit.rates import GROUPS, Rate, RatePack, Unit

MakeRate = Callable[..., Rate]
MakePack = Callable[..., RatePack]
MakeEvidence = Callable[..., Evidence]

Refusal = AbstractContextManager[pytest.ExceptionInfo[ValueError]]

BAD_NUMBERS = [0, -1, -0.5, True, "2", float("nan"), float("inf")]


def refused(fragment: str) -> Refusal:
    return pytest.raises(ValueError, match=re.escape(fragment))


class Printing:
    """Prints like a valid text but is none."""

    def __init__(self, text: str) -> None:
        self.text = text

    def __str__(self) -> str:
        return self.text

    def __repr__(self) -> str:
        return f"Printing({self.text!r})"


class TestUnitsAndGroups:
    def test_every_unit_is_read_in_some_group(self) -> None:
        assert {unit for units in GROUPS.values() for unit in units} == set(Unit)

    def test_each_group_is_read_in_these_units_and_no_others(self) -> None:
        assert list(GROUPS) == [
            "density",
            "tempo",
            "speed",
            "lipsync",
            "script",
            "subtitles",
            "supers",
        ]
        expected = {
            "density": {Unit.WORDS_PER_MINUTE},
            "tempo": {Unit.WORDS_PER_SECOND},
            "speed": {Unit.TIMES_NATURAL},
            "lipsync": {Unit.WORDS_PER_15_S},
            "script": {Unit.WORDS_PER_MINUTE},
            "subtitles": {Unit.CHARACTERS_PER_LINE, Unit.LINES, Unit.CHARACTERS_PER_SECOND},
            "supers": {Unit.SECONDS_PER_WORD, Unit.SECONDS},
        }

        assert expected == GROUPS

    def test_the_words_of_the_units(self) -> None:
        assert [unit.value for unit in Unit] == [
            "words per minute",
            "words per second",
            "words per 15 s",
            "times the natural tempo",
            "characters per line",
            "lines",
            "characters per second",
            "seconds per word",
            "seconds",
        ]


class TestRateId:
    @pytest.mark.parametrize(
        ("rate_id", "unit"),
        [
            ("tempo.eleven_v3", Unit.WORDS_PER_SECOND),
            ("density.screenwriter_doctrine", Unit.WORDS_PER_MINUTE),
            ("script.fixtures_300s", Unit.WORDS_PER_MINUTE),
            ("speed.x1", Unit.TIMES_NATURAL),
            ("tempo.11labs_v3", Unit.WORDS_PER_SECOND),
            ("lipsync.words_per_15s", Unit.WORDS_PER_15_S),
            ("subtitles.cps_adult", Unit.CHARACTERS_PER_SECOND),
        ],
    )
    def test_a_group_a_dot_and_a_snake_case_name_is_an_id(
        self, make_rate: MakeRate, rate_id: str, unit: Unit
    ) -> None:
        assert make_rate(id=rate_id, unit=unit).id == rate_id

    @pytest.mark.parametrize(
        "rate_id",
        [
            "tempo",
            "tempo.",
            ".eleven_v3",
            "Tempo.eleven_v3",
            "tempo.Eleven_v3",
            "tempo.eleven-v3",
            "tempo.eleven__v3",
            "tempo._eleven",
            "tempo.eleven_",
            "tempo.eleven v3",
            "tempo.eleven.v3",
            "unknown.eleven_v3",
            "",
            " tempo.eleven_v3",
            "tempo.eleven_v3\n",
        ],
    )
    def test_anything_else_is_refused(self, make_rate: MakeRate, rate_id: str) -> None:
        with refused("is not a rate id"):
            make_rate(id=rate_id)

    @pytest.mark.parametrize("rate_id", [5, None, Printing("tempo.eleven_v3")], ids=repr)
    def test_an_id_that_is_no_text_is_refused(self, make_rate: MakeRate, rate_id: object) -> None:
        with refused("is not a rate id"):
            make_rate(id=rate_id)

    def test_the_group_is_the_part_before_the_dot(self, make_rate: MakeRate) -> None:
        assert make_rate().group == "tempo"

    def test_the_message_says_what_an_id_is(self, make_rate: MakeRate) -> None:
        with refused(
            "'tempo' is not a rate id: a group from "
            "['density', 'tempo', 'speed', 'lipsync', 'script', 'subtitles', 'supers'], "
            "a dot and a lower case name"
        ):
            make_rate(id="tempo")


class TestRateUnit:
    @pytest.mark.parametrize(
        "unit", [Unit.CHARACTERS_PER_LINE, Unit.LINES, Unit.CHARACTERS_PER_SECOND]
    )
    def test_the_subtitle_group_takes_each_of_its_units(
        self, make_rate: MakeRate, unit: Unit
    ) -> None:
        assert make_rate(id="subtitles.limit", unit=unit, value=2).unit is unit

    @pytest.mark.parametrize(
        ("rate_id", "unit"),
        [
            ("tempo.eleven_v3", Unit.WORDS_PER_MINUTE),
            ("density.doctrine", Unit.WORDS_PER_SECOND),
            ("script.shorts", Unit.WORDS_PER_15_S),
            ("speed.setting", Unit.WORDS_PER_SECOND),
            ("lipsync.budget", Unit.WORDS_PER_MINUTE),
            ("subtitles.limit", Unit.WORDS_PER_MINUTE),
        ],
    )
    def test_a_unit_that_does_not_suit_the_group_is_refused(
        self, make_rate: MakeRate, rate_id: str, unit: Unit
    ) -> None:
        with pytest.raises(ValueError, match=rf"{rate_id} is in {unit.value}, but the "):
            make_rate(id=rate_id, unit=unit)

    def test_the_message_names_what_the_group_is_read_in(self, make_rate: MakeRate) -> None:
        with pytest.raises(ValueError, match=r"tempo group is in \['words per second'\]"):
            make_rate(unit=Unit.LINES)


class TestRateText:
    @pytest.mark.parametrize("what", ["", "  ", "\n"])
    def test_what_a_rate_measures_cannot_be_blank(self, make_rate: MakeRate, what: str) -> None:
        with refused("what tempo.eleven_v3 measures must be a non-empty"):
            make_rate(what=what)

    @pytest.mark.parametrize(
        "what",
        ["two\nlines", "double  space", " padded", "padded ", "tab\there", "escape\x1b[31m"],
        ids=["newline", "double space", "leading", "trailing", "tab", "control character"],
    )
    def test_what_a_rate_measures_is_one_clean_line(self, make_rate: MakeRate, what: str) -> None:
        with refused("what tempo.eleven_v3 measures must be a single clean line"):
            make_rate(what=what)


class TestRateNumbers:
    def test_a_single_value_is_the_number(self, make_rate: MakeRate) -> None:
        rate = make_rate(value=2.584)

        assert (rate.number, rate.low, rate.high) == (2.584, None, None)

    def test_a_band_has_its_two_ends(self, make_rate: MakeRate) -> None:
        rate = make_rate(
            id="density.doctrine", unit=Unit.WORDS_PER_MINUTE, value=None, low=60, high=75
        )

        assert (rate.band, rate.value) == ((60.0, 75.0), None)

    def test_a_typical_value_may_sit_inside_a_band(self, make_rate: MakeRate) -> None:
        rate = make_rate(value=2.584, low=1.81, high=4.17)

        assert (rate.number, rate.band) == (2.584, (1.81, 4.17))

    @pytest.mark.parametrize("value", [1.81, 4.17])
    def test_a_value_may_sit_on_an_end_of_its_band(self, make_rate: MakeRate, value: float) -> None:
        assert make_rate(value=value, low=1.81, high=4.17).number == value

    def test_a_band_may_be_one_point(self, make_rate: MakeRate) -> None:
        assert make_rate(value=None, low=3, high=3).band == (3.0, 3.0)

    def test_whole_numbers_are_kept_as_floats(self, make_rate: MakeRate) -> None:
        rate = make_rate(value=2, low=1, high=3)

        assert [type(number) for number in (rate.value, rate.low, rate.high)] == [float] * 3

    @pytest.mark.parametrize("field", ["value", "low", "high"])
    @pytest.mark.parametrize("bad", BAD_NUMBERS, ids=repr)
    def test_a_number_that_is_not_positive_and_finite_is_refused(
        self, make_rate: MakeRate, field: str, bad: object
    ) -> None:
        changes: dict[str, object] = {"value": 2.0, "low": 1.0, "high": 3.0, field: bad}

        with pytest.raises(
            ValueError, match=rf"{field} of tempo.eleven_v3 must be a positive number"
        ):
            make_rate(**changes)

    def test_a_rate_without_any_number_is_refused(self, make_rate: MakeRate) -> None:
        with refused("gives no number: set a value, or a low and a high"):
            make_rate(value=None)

    @pytest.mark.parametrize("ends", [{"low": 1.0}, {"high": 3.0}])
    def test_one_end_of_a_band_alone_is_refused(
        self, make_rate: MakeRate, ends: dict[str, float]
    ) -> None:
        with refused("gives one end of a band; low and high come together"):
            make_rate(**ends)

    def test_a_low_above_the_high_is_refused(self, make_rate: MakeRate) -> None:
        with refused("has a low of 4.0 above its high of 3.0"):
            make_rate(value=None, low=4, high=3)

    @pytest.mark.parametrize("value", [0.9, 3.1])
    def test_a_value_outside_its_band_is_refused(self, make_rate: MakeRate, value: float) -> None:
        with refused("outside its band 1.0 to 3.0"):
            make_rate(value=value, low=1, high=3)

    def test_asking_a_band_for_its_number_names_the_band(self, make_rate: MakeRate) -> None:
        rate = make_rate(value=None, low=60, high=75)

        with refused("is a band from 60.0 to 75.0, not one value"):
            rate.number  # noqa: B018

    def test_asking_a_single_value_for_its_band_names_the_value(self, make_rate: MakeRate) -> None:
        with refused("is the single value 2.5, not a band"):
            make_rate().band  # noqa: B018


class TestRateEvidence:
    def test_a_rate_needs_evidence(self, make_rate: MakeRate) -> None:
        with refused("tempo.eleven_v3 needs at least one evidence entry"):
            make_rate(evidence=())

    def test_a_list_of_entries_becomes_a_tuple(
        self, make_rate: MakeRate, make_evidence: MakeEvidence
    ) -> None:
        entries = [make_evidence(), make_evidence(source="another page")]

        assert make_rate(evidence=entries).evidence == tuple(entries)


class TestRateAsDict:
    def test_a_rate_is_written_as_the_rates_file_writes_it(
        self, make_rate: MakeRate, make_evidence: MakeEvidence
    ) -> None:
        rate = make_rate(
            value=2.584, low=1.81, high=4.17, binds=Binds(voice="eleven_v3", language="en")
        )

        data = rate.as_dict()

        assert list(data) == ["id", "what", "unit", "value", "low", "high", "binds", "evidence"]
        assert data["unit"] == "words per second"
        assert data["binds"] == {"language": "en", "voice": "eleven_v3"}
        assert data["evidence"] == [make_evidence().as_dict()]

    def test_what_is_not_set_is_left_out(self, make_rate: MakeRate) -> None:
        assert list(make_rate().as_dict()) == ["id", "what", "unit", "value", "evidence"]

    def test_a_band_without_a_value_leaves_the_value_out(self, make_rate: MakeRate) -> None:
        data = make_rate(value=None, low=1, high=3).as_dict()

        assert (data["low"], data["high"], "value" in data) == (1.0, 3.0, False)


class TestPack:
    def test_a_pack_keeps_its_language_and_its_rates(self, make_rate: MakeRate) -> None:
        rates = [make_rate(id="tempo.a_voice"), make_rate(id="tempo.b_voice")]

        pack = RatePack(language="en", rates=rates)  # type: ignore[arg-type]

        assert (pack.language, pack.rates) == ("en", tuple(rates))

    @pytest.mark.parametrize("language", ["en", "ru", "de"])
    def test_a_language_is_two_lower_case_letters(self, make_pack: MakePack, language: str) -> None:
        assert make_pack(language=language).language == language

    @pytest.mark.parametrize(
        "language", ["EN", "eng", "e", "", "e1", "en ", None, 5, Printing("en")], ids=repr
    )
    def test_any_other_language_is_refused(self, make_pack: MakePack, language: object) -> None:
        with refused("the language of a rate pack is a two letter"):
            make_pack(language=language)

    def test_a_pack_needs_a_rate(self, make_pack: MakePack) -> None:
        with refused("a rate pack needs at least one rate"):
            make_pack(rates=())

    def test_an_id_twice_is_refused(self, make_pack: MakePack, make_rate: MakeRate) -> None:
        with refused("rate ids must be unique; tempo.a_voice appears twice"):
            make_pack(rates=(make_rate(id="tempo.a_voice"), make_rate(id="tempo.a_voice")))

    def test_ids_out_of_order_are_refused(self, make_pack: MakePack, make_rate: MakeRate) -> None:
        with refused("rates must be listed in id order; tempo.a_voice comes after tempo.b_voice"):
            make_pack(rates=(make_rate(id="tempo.b_voice"), make_rate(id="tempo.a_voice")))

    def test_ids_of_different_groups_are_ordered_by_the_whole_id(
        self, make_pack: MakePack, make_rate: MakeRate
    ) -> None:
        density = make_rate(id="density.x", unit=Unit.WORDS_PER_MINUTE)

        assert make_pack(rates=(density, make_rate())).rates[0] is density

    def test_a_rate_bound_to_another_language_is_refused(
        self, make_pack: MakePack, make_rate: MakeRate
    ) -> None:
        with refused("tempo.eleven_v3 is bound to the language 'ru'"):
            make_pack(rates=(make_rate(binds=Binds(language="ru")),))

    @pytest.mark.parametrize("binds", [Binds(), Binds(language="en"), Binds(voice="eleven_v3")])
    def test_a_rate_bound_to_the_packs_language_or_to_none_is_fine(
        self, make_pack: MakePack, make_rate: MakeRate, binds: Binds
    ) -> None:
        assert len(make_pack(rates=(make_rate(binds=binds),)).rates) == 1


class TestPackQueries:
    @staticmethod
    def three(make_pack: MakePack, make_rate: MakeRate) -> RatePack:
        return make_pack(
            rates=(
                make_rate(id="density.doctrine", unit=Unit.WORDS_PER_MINUTE),
                make_rate(id="tempo.a_voice"),
                make_rate(id="tempo.b_voice"),
            )
        )

    def test_a_rate_is_found_by_its_id(self, make_pack: MakePack, make_rate: MakeRate) -> None:
        assert self.three(make_pack, make_rate).get("tempo.b_voice").id == "tempo.b_voice"

    def test_an_unknown_id_is_refused_and_the_ids_are_listed(
        self, make_pack: MakePack, make_rate: MakeRate
    ) -> None:
        with refused(
            "there is no rate 'tempo.c_voice'; "
            "the ids are ['density.doctrine', 'tempo.a_voice', 'tempo.b_voice']"
        ):
            self.three(make_pack, make_rate).get("tempo.c_voice")

    def test_without_a_group_every_rate_is_selected_in_order(
        self, make_pack: MakePack, make_rate: MakeRate
    ) -> None:
        pack = self.three(make_pack, make_rate)

        assert pack.select() == pack.rates

    def test_a_group_selects_its_rates_in_order(
        self, make_pack: MakePack, make_rate: MakeRate
    ) -> None:
        pack = self.three(make_pack, make_rate)

        assert [rate.id for rate in pack.select("tempo")] == ["tempo.a_voice", "tempo.b_voice"]

    def test_a_group_without_rates_selects_nothing(
        self, make_pack: MakePack, make_rate: MakeRate
    ) -> None:
        assert self.three(make_pack, make_rate).select("subtitles") == ()

    def test_an_unknown_group_is_refused(self, make_pack: MakePack, make_rate: MakeRate) -> None:
        with refused(
            "unknown group 'tempos'; "
            "choose from ['density', 'tempo', 'speed', 'lipsync', 'script', 'subtitles', 'supers']"
        ):
            self.three(make_pack, make_rate).select("tempos")

    def test_evidence_comes_with_the_rate_it_belongs_to(
        self, make_pack: MakePack, make_rate: MakeRate, make_evidence: MakeEvidence
    ) -> None:
        first, second = make_evidence(), make_evidence(source="another page")
        pack = make_pack(
            rates=(
                make_rate(id="tempo.a_voice", evidence=(first, second)),
                make_rate(id="tempo.b_voice", evidence=(first,)),
            )
        )

        assert [(rate.id, entry.source) for rate, entry in pack.evidence_entries()] == [
            ("tempo.a_voice", first.source),
            ("tempo.a_voice", "another page"),
            ("tempo.b_voice", first.source),
        ]

    def test_the_rows_are_the_rates_with_their_evidence(
        self, make_pack: MakePack, make_rate: MakeRate, make_evidence: MakeEvidence
    ) -> None:
        first, second = make_evidence(), make_evidence(source="another page")
        pack = make_pack(
            rates=(
                make_rate(id="tempo.a_voice", evidence=(first, second)),
                make_rate(id="tempo.b_voice", evidence=(first,)),
            )
        )

        assert list(pack.rows()) == [
            ("tempo.a_voice", (first, second)),
            ("tempo.b_voice", (first,)),
        ]

    def test_the_pack_is_written_as_the_rates_file_writes_it(
        self, make_pack: MakePack, make_rate: MakeRate
    ) -> None:
        rates = (make_rate(id="tempo.a_voice"), make_rate(id="tempo.b_voice"))

        assert make_pack(language="ru", rates=rates).as_dict() == {
            "language": "ru",
            "rates": [rate.as_dict() for rate in rates],
        }
