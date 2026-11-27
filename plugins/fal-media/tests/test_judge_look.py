"""The medium question: the shipped signs of each family, the words of the question, a bad file."""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import get_args

import pytest
from falkit.judge_look import (
    MEDIUM_SIGNALS_PATH,
    MediumSignals,
    MediumSignalsError,
    shipped_medium_signals,
)
from falkit.plan_shows import FAMILIES, Family, ShownMedium
from falkit.strict_json import read_json_file

Json = dict[str, object]
SOURCE: Json = {"url": "https://example.org/a", "fetched_on": "2026-11-04", "quote": "said"}
SIGNS = ["pores", "bokeh", "grain"]
GOOD: Json = {
    "schema_version": 1,
    "decided_on": "2026-11-04",
    "what": "signs of another medium",
    "needed": 2,
    "conjunction": {"source": "a validator", "quote": "said"},
    "definitions": [{"name": "bokeh", **SOURCE}],
    "families": [
        {"family": family, "made_as": family, "other": "photographed", "signs": SIGNS}
        for family in FAMILIES
        if family != "mixed"
    ],
}


def changed(path: str, value: object) -> Json:
    """The good document with the value at `families.N.key` (or a top key) replaced."""
    document = copy.deepcopy(GOOD)
    keys = path.split(".")
    target: object = document
    for key in keys[:-1]:
        target = target[int(key)] if isinstance(target, list) else target[key]  # type: ignore[index]
    target[keys[-1]] = value  # type: ignore[index]
    return document


def without_family(family: str) -> Json:
    document = copy.deepcopy(GOOD)
    listed = document["families"]
    assert isinstance(listed, list)
    document["families"] = [each for each in listed if each["family"] != family]
    return document


@pytest.fixture
def signals() -> MediumSignals:
    return MediumSignals.parse(GOOD)


class TestTheShippedSigns:
    def test_it_reads_with_three_needed_and_every_source_fetched_on_the_day(self) -> None:
        document = read_json_file(MEDIUM_SIGNALS_PATH, "medium signals data")
        definitions = document["definitions"]  # type: ignore[index]

        found = shipped_medium_signals()

        assert (found.decided_on, found.needed) == (date(2026, 11, 4), 3)
        assert {each["fetched_on"] for each in definitions} == {"2026-11-04"}
        assert "UNTESTED" in document["what"]  # type: ignore[index]

    def test_each_family_but_the_mixed_one_lists_more_signs_than_are_needed(self) -> None:
        found = shipped_medium_signals()

        assert set(found.families) == set(FAMILIES) - {"mixed"}
        assert {len(each.signs) > found.needed for each in found.families.values()} == {True}

    @pytest.mark.parametrize(
        ("family", "sign"),
        [
            ("animation_2d", "skin pores"),
            ("animation_3d", "bokeh"),
            ("painterly", "film or sensor grain"),
            ("live_action", "flat cel shading"),
        ],
    )
    def test_the_signs_the_plan_names_are_listed_for_their_family(
        self, family: Family, sign: str
    ) -> None:
        look = shipped_medium_signals().look(ShownMedium(family))

        assert look is not None
        assert sign in look.look_for


class TestTheQuestion:
    def test_it_names_the_medium_the_other_look_and_each_sign_by_number(
        self, signals: MediumSignals
    ) -> None:
        look = signals.look(ShownMedium("animation_2d"))

        assert look is not None
        assert look.ask == (
            "Is the picture made as animation_2d throughout, with nothing in it that "
            "looks photographed?"
        )
        assert look.look_for.startswith(
            "Look for these signs of a picture that looks photographed: (1) pores; (2) bokeh; "
            "(3) grain. Fail only when at least 2 of them show together"
        )

    def test_the_repeated_pattern_clause_is_asked_of_live_action_alone(
        self, signals: MediumSignals
    ) -> None:
        clause = "a crack, scratch or damage pattern that repeats one stamp"
        asked = {
            family: look.look_for
            for family in get_args(Family)
            if (look := signals.look(ShownMedium(family))) is not None
        }

        assert [family for family, said in asked.items() if clause in said] == ["live_action"]
        assert "a smooth CG figure" in asked["live_action"]

    def test_a_mixed_medium_gets_no_question(self, signals: MediumSignals) -> None:
        assert signals.look(ShownMedium("mixed")) is None

    def test_what_is_no_medium_is_refused(self, signals: MediumSignals) -> None:
        with pytest.raises(ValueError, match="medium must be a ShownMedium"):
            signals.look("live_action")  # type: ignore[arg-type]


class TestABadFile:
    @pytest.mark.parametrize(
        ("document", "problem"),
        [
            (changed("schema_version", 2), "schema_version: must be 1, got 2"),
            (changed("needed", 1), "needed: must be a whole number from 2 to 3, got 1"),
            (changed("needed", 4), "needed: must be a whole number from 2 to 3, got 4"),
            (changed("conjunction.quote", " "), "conjunction/quote: must be a non-empty text"),
            (changed("definitions.0.url", "http://example.org"), "definitions[0]/url: must be an"),
            (changed("definitions", []), "definitions: must be a list"),
            (changed("definitions.0.fetched_on", "4 Nov"), "definitions[0]/fetched_on: must be"),
            (changed("families.0.family", "mixed"), "families[0]/family: must be one of"),
            (changed("families.1.family", "live_action"), "families[1]: live_action is listed"),
            (changed("families.0.signs", ["pores", " "]), "families[0]/signs: must be a list"),
            (without_family("painterly"), "families: lacks painterly"),
        ],
        ids=[
            "another version",
            "one sign is enough",
            "more than a family lists",
            "no quote of the rule",
            "a plain http address",
            "no definition",
            "a day not written YYYY-MM-DD",
            "the mixed family",
            "a family twice",
            "a blank sign",
            "a family left out",
        ],
    )
    def test_it_is_refused_with_the_place_named(self, document: Json, problem: str) -> None:
        with pytest.raises(MediumSignalsError, match="medium signals data: ") as caught:
            MediumSignals.parse(document)

        assert problem in str(caught.value)

    def test_a_file_that_is_missing_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(MediumSignalsError):
            MediumSignals.load(tmp_path / "medium_signals.json")
