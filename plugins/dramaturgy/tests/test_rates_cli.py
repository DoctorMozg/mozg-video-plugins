"""The `rates` command: what a skill reads to know a number, and what shows the evidence for it."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, timedelta

import pytest
from dramakit.cli import EXIT_OK, EXIT_USAGE
from dramakit.rates import Rate, RatePack
from dramakit.rates_loader import RatePackSource

Run = Callable[..., tuple[int, str, str]]
MakeRate = Callable[..., Rate]
MakePack = Callable[..., RatePack]

LISTING = """\
density.doctrine  words per minute  60 to 75
    Spoken words per minute of runtime that the doctrine asks for.
    (binds language=en)
tempo.eleven_v3  words per second  2.5 (1.8 to 4.2)
    Words the voice says per second of sound, pauses included.
    (binds voice=eleven_v3)
2 rates
"""

SHOWN_UNCHECKED = """\
tempo.eleven_v3  words per second
    Words the voice says per second of sound, pauses included.
value: 2.5
band: 1.8 to 4.2
binds: voice=eleven_v3
evidence: 1
1. measured, not checked (UNTESTED)
    source: voice benchmark
    population: 14 English lines
    n: 14
    note: pooled over all lines
"""

SHOWN_BAND_ONLY = """\
density.doctrine  words per minute
    Spoken words per minute of runtime that the doctrine asks for.
value: none
band: 60 to 75
binds: language=en
evidence: 1
1. theory, checked 2026-10-19 (fresh)
    source: prompt doctrine
    population: the project owner, a statement of intent
"""


def listed_ids(output: str) -> list[str]:
    return [rate["id"] for rate in json.loads(output)["rates"]]


class TestList:
    def test_every_rate_is_listed_in_id_order_with_its_figures(self, run_dramakit: Run) -> None:
        assert run_dramakit("rates", "list") == (EXIT_OK, LISTING, "")

    @pytest.mark.parametrize(
        ("group", "ids"),
        [
            ("density", ["density.doctrine"]),
            ("tempo", ["tempo.eleven_v3"]),
            ("lipsync", []),
            ("speed", []),
            ("script", []),
            ("subtitles", []),
        ],
    )
    def test_a_group_keeps_its_own_rates(
        self, run_dramakit: Run, group: str, ids: list[str]
    ) -> None:
        status, out, err = run_dramakit("rates", "list", "--group", group, "--json")

        assert (status, listed_ids(out), err) == (EXIT_OK, ids, "")

    def test_a_group_without_rates_is_an_empty_list_and_not_an_error(
        self, run_dramakit: Run
    ) -> None:
        assert run_dramakit("rates", "list", "--group", "lipsync") == (EXIT_OK, "0 rates\n", "")

    def test_one_rate_is_counted_in_the_singular(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit("rates", "list", "--group", "tempo")

        assert out.endswith("\n1 rate\n")

    @pytest.mark.parametrize(
        ("changes", "figures"),
        [
            ({"value": 42.7}, "42.7"),
            ({"value": 60}, "60"),
            ({"value": 0.1 + 0.2}, "0.3"),
            ({"value": 2.584}, "2.584"),
            ({"value": 1234567.0}, "1234567"),
            ({"value": None, "low": 60.0, "high": 75.0}, "60 to 75"),
            ({"value": 2.5, "low": 1.8, "high": 4.2}, "2.5 (1.8 to 4.2)"),
        ],
    )
    def test_a_value_a_band_or_both_are_shown_without_float_noise(
        self,
        run_dramakit: Run,
        make_pack: MakePack,
        make_rate: MakeRate,
        changes: dict[str, object],
        figures: str,
    ) -> None:
        pack = make_pack(rates=(make_rate(**changes),))

        _, out, _ = run_dramakit("rates", "list", pack=lambda: pack)

        assert out.splitlines()[0] == f"tempo.eleven_v3  words per second  {figures}"

    def test_a_rate_bound_to_nothing_shows_no_binding(
        self, run_dramakit: Run, make_pack: MakePack
    ) -> None:
        _, out, _ = run_dramakit("rates", "list", pack=lambda: make_pack())

        assert "binds" not in out

    def test_the_json_leaves_out_the_evidence_and_names_the_language(
        self, run_dramakit: Run
    ) -> None:
        _, out, _ = run_dramakit("rates", "list", "--json", "--group", "tempo")

        expected = {
            "language": "en",
            "rates": [
                {
                    "id": "tempo.eleven_v3",
                    "what": "Words the voice says per second of sound, pauses included.",
                    "unit": "words per second",
                    "value": 2.5,
                    "low": 1.8,
                    "high": 4.2,
                    "binds": {"voice": "eleven_v3"},
                }
            ],
        }
        assert out == json.dumps(expected, indent=2) + "\n"

    def test_the_json_names_the_language_of_the_pack(
        self, run_dramakit: Run, make_pack: MakePack
    ) -> None:
        pack = make_pack(language="ru")

        _, out, _ = run_dramakit("rates", "list", "--json", pack=lambda: pack)

        assert json.loads(out)["language"] == "ru"

    def test_a_group_outside_the_known_ones_is_a_usage_error(
        self, run_dramakit: Run, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_dramakit("rates", "list", "--group", "pitch")

        assert stop.value.code == EXIT_USAGE
        assert "invalid choice: 'pitch'" in capsys.readouterr().err

    def test_a_pack_that_does_not_load_is_a_refusal(
        self, run_dramakit: Run, broken_pack: RatePackSource
    ) -> None:
        status, out, err = run_dramakit("rates", "list", pack=broken_pack)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == "dramakit: the rates file is broken: rates[0] has no unit\n"


class TestShow:
    def test_a_measured_rate_that_was_never_checked(self, run_dramakit: Run) -> None:
        assert run_dramakit("rates", "show", "tempo.eleven_v3") == (
            EXIT_OK,
            SHOWN_UNCHECKED,
            "",
        )

    def test_a_band_without_a_value_says_none(self, run_dramakit: Run) -> None:
        assert run_dramakit("rates", "show", "density.doctrine") == (
            EXIT_OK,
            SHOWN_BAND_ONLY,
            "",
        )

    def test_a_value_without_a_band_or_a_binding_says_none_and_nothing(
        self, run_dramakit: Run, make_pack: MakePack
    ) -> None:
        _, out, _ = run_dramakit("rates", "show", "tempo.eleven_v3", pack=lambda: make_pack())

        assert (
            "\nvalue: 2.5\nband: none\nbinds: nothing, so the rate holds for any model and voice\n"
            in out
        )

    @pytest.mark.parametrize(
        ("days_later", "word"),
        [(0, "fresh"), (90, "fresh"), (91, "stale"), (-1, "future")],
    )
    def test_the_age_of_a_check_is_judged_on_the_day_of_the_run(
        self, run_dramakit: Run, today: date, days_later: int, word: str
    ) -> None:
        later = today + timedelta(days_later)

        _, out, _ = run_dramakit("rates", "show", "density.doctrine", today=later)

        assert f"checked 2026-10-19 ({word})" in out

    def test_the_json_adds_the_freshness_to_every_entry(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit(
            "rates", "show", "--json", "density.doctrine", today=date(2027, 6, 1)
        )

        expected = {
            "id": "density.doctrine",
            "what": "Spoken words per minute of runtime that the doctrine asks for.",
            "unit": "words per minute",
            "low": 60.0,
            "high": 75.0,
            "binds": {"language": "en"},
            "evidence": [
                {
                    "kind": "theory",
                    "source": "prompt doctrine",
                    "population": "the project owner, a statement of intent",
                    "n": None,
                    "verified_on": "2026-10-19",
                    "freshness": "stale",
                }
            ],
        }
        assert out == json.dumps(expected, indent=2) + "\n"

    def test_a_check_never_made_is_untested_in_the_json(self, run_dramakit: Run) -> None:
        _, out, _ = run_dramakit("rates", "show", "tempo.eleven_v3", "--json")

        assert [e["freshness"] for e in json.loads(out)["evidence"]] == ["UNTESTED"]

    @pytest.mark.parametrize("rate_id", ["tempo.gpt", "Tempo.eleven_v3", "tempo", ""])
    def test_an_id_that_is_not_in_the_pack_is_refused_with_the_ids(
        self, run_dramakit: Run, rate_id: str
    ) -> None:
        status, out, err = run_dramakit("rates", "show", rate_id)

        assert (status, out) == (EXIT_USAGE, "")
        assert err == (
            f"dramakit: there is no rate {rate_id!r}; "
            "the ids are ['density.doctrine', 'tempo.eleven_v3']\n"
        )

    def test_a_pack_that_does_not_load_is_a_refusal(
        self, run_dramakit: Run, broken_pack: RatePackSource
    ) -> None:
        status, _, err = run_dramakit("rates", "show", "tempo.eleven_v3", pack=broken_pack)

        assert (status, err.startswith("dramakit: the rates file is broken")) == (
            EXIT_USAGE,
            True,
        )


class TestUsage:
    def test_the_command_needs_an_action(
        self, run_dramakit: Run, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            run_dramakit("rates")

        assert stop.value.code == EXIT_USAGE
        assert "required: action" in capsys.readouterr().err

    def test_show_needs_an_id(self, run_dramakit: Run, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            run_dramakit("rates", "show")

        assert stop.value.code == EXIT_USAGE
        assert "rate_id" in capsys.readouterr().err
