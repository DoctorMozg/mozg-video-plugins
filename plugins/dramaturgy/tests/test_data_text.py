"""The lines of text that `data` makes of numbers, bands, lists and the members of a record."""

from __future__ import annotations

import pytest
from dramakit.data_text import number_text, value_text

NUMBERS = [
    pytest.param(42.7, "42.7", id="a decimal"),
    pytest.param(60.0, "60", id="a whole number kept as a float"),
    pytest.param(0.1 + 0.2, "0.3", id="float noise"),
    pytest.param(1234567.0, "1234567", id="a number that :g would write with an exponent"),
    pytest.param(9999999999, "9999999999", id="ten digits, the most that are kept"),
    pytest.param(0.000001, "1e-06", id="a very small number"),
    pytest.param(-2.5, "-2.5", id="a negative number"),
]

BAND = {"low": 4, "high": 30}

VALUES = [
    pytest.param(None, "none", id="nothing"),
    pytest.param(True, "yes", id="true"),
    pytest.param(False, "no", id="false"),
    pytest.param(3, "3", id="a whole number"),
    pytest.param(30.2, "30.2", id="a decimal"),
    pytest.param("text", "text", id="a word"),
    pytest.param("two\nlines\tand  gaps", "two lines and gaps", id="a text on one line"),
    pytest.param(BAND, "4 to 30", id="a band"),
    pytest.param({"high": 30, "low": 4}, "4 to 30", id="a band written the other way round"),
    pytest.param({"low": 4, "high": 30, "step": 1}, "low 4, high 30, step 1", id="not a band"),
    pytest.param({"low": 4}, "low 4", id="half a band"),
    pytest.param({"seconds": 3, "share": 0.1}, "seconds 3, share 0.1", id="a record"),
    pytest.param({"seconds": 3, "share": None}, "seconds 3", id="a member that is unset"),
    pytest.param({"seconds": None}, "none", id="a record with nothing set"),
    pytest.param({}, "none", id="an empty record"),
    pytest.param({"speech_audio": True}, "speech_audio yes", id="a flag in a record"),
    pytest.param(
        {"visual_first": BAND, "balanced": BAND},
        "visual_first 4 to 30, balanced 4 to 30",
        id="bands in a record",
    ),
    pytest.param(["plant", "payoff"], "plant, payoff", id="a list of words"),
    pytest.param([], "none", id="an empty list"),
    pytest.param([1, 2.5], "1, 2.5", id="a list of numbers"),
    pytest.param([BAND, {"low": 1, "high": 2}], "4 to 30; 1 to 2", id="a list of bands"),
    pytest.param(
        [{"up_to_s": 120, "speakers": 2}, {"up_to_s": 300, "speakers": 3}],
        "up_to_s 120, speakers 2; up_to_s 300, speakers 3",
        id="a list of records",
    ),
    pytest.param(
        {"given": ["Elias", "Mara"], "family": ["Voss"]},
        "given Elias, Mara; family Voss",
        id="a record that holds lists",
    ),
    pytest.param(("a", "b"), "a, b", id="a tuple"),
    pytest.param([["a", "b"], ["c"]], "a, b; c", id="a list of lists"),
]


class TestNumberText:
    @pytest.mark.parametrize(("number", "text"), NUMBERS)
    def test_a_number_is_written_without_noise_or_an_exponent(
        self, number: float, text: str
    ) -> None:
        assert number_text(number) == text


class TestValueText:
    @pytest.mark.parametrize(("value", "text"), VALUES)
    def test_a_value_reads_as_one_line(self, value: object, text: str) -> None:
        assert value_text(value) == text

    @pytest.mark.parametrize("value", [{1, 2}, object(), b"bytes", 1 + 2j])
    def test_a_value_that_is_not_json_is_refused_with_its_kind(self, value: object) -> None:
        with pytest.raises(ValueError, match=r"is not JSON data, so it cannot be shown"):
            value_text(value)

    def test_a_value_deep_in_a_record_is_refused_too(self) -> None:
        with pytest.raises(ValueError, match="set is not JSON data"):
            value_text({"stages": {"hook"}})
