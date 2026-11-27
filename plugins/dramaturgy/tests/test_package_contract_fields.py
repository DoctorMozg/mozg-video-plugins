"""The schema on the brief and beat fields: the idea, a supplied script, a song."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import pytest

Json = dict[str, Any]
PackageErrors = Callable[[object], list[str]]

HASH = "ab" * 32
SONG: Json = {
    "file": "song.wav",
    "length_s": 150.5,
    "sections": [{"name": "intro", "start_s": 0}, {"name": "verse 1", "start_s": 12.5}],
}
BAD_TEXTS = [
    pytest.param("", "minLength", id="empty"),
    pytest.param(3, "type", id="a number"),
    pytest.param(None, "type", id="null"),
    pytest.param(["a"], "type", id="a list"),
]


def song() -> Json:
    return copy.deepcopy(SONG)


class TestIdeaAndOutcome:
    @pytest.mark.parametrize("member", ["idea", "outcome"])
    def test_each_is_a_text_in_the_words_of_the_user(
        self, harbour: Json, package_errors: PackageErrors, member: str
    ) -> None:
        harbour["brief"][member] = "A fisherman leaves a misty harbour. Nobody sees him go."

        assert package_errors(harbour) == []

    @pytest.mark.parametrize("member", ["idea", "outcome"])
    def test_a_brief_may_leave_each_out(
        self, harbour: Json, package_errors: PackageErrors, member: str
    ) -> None:
        harbour["brief"].pop(member, None)

        assert package_errors(harbour) == []

    @pytest.mark.parametrize("member", ["idea", "outcome"])
    @pytest.mark.parametrize(("value", "keyword"), BAD_TEXTS)
    def test_anything_but_a_text_is_refused(
        self, harbour: Json, package_errors: PackageErrors, member: str, value: object, keyword: str
    ) -> None:
        harbour["brief"][member] = value

        assert package_errors(harbour) == [f"brief/{member}:{keyword}"]


class TestSourceScript:
    def test_a_supplied_script_is_a_file_and_the_hash_of_its_bytes(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["brief"]["source_script"] = {"file": "source_script.txt", "sha256": HASH}

        assert package_errors(harbour) == []

    @pytest.mark.parametrize("member", ["file", "sha256"])
    def test_both_members_are_needed(
        self, harbour: Json, package_errors: PackageErrors, member: str
    ) -> None:
        source = {"file": "source_script.txt", "sha256": HASH}
        del source[member]
        harbour["brief"]["source_script"] = source

        assert package_errors(harbour) == ["brief/source_script:required"]

    @pytest.mark.parametrize(
        "digest",
        [
            pytest.param("", id="empty"),
            pytest.param(HASH[:-1], id="a digit short"),
            pytest.param(HASH + "0", id="a digit long"),
            pytest.param(HASH.upper(), id="upper case"),
            pytest.param("z" * 64, id="not hex"),
        ],
    )
    def test_the_hash_is_sixty_four_lower_case_hex_digits(
        self, harbour: Json, package_errors: PackageErrors, digest: str
    ) -> None:
        harbour["brief"]["source_script"] = {"file": "source_script.txt", "sha256": digest}

        assert package_errors(harbour) == ["brief/source_script/sha256:pattern"]

    def test_the_file_is_not_empty(self, harbour: Json, package_errors: PackageErrors) -> None:
        harbour["brief"]["source_script"] = {"file": "", "sha256": HASH}

        assert package_errors(harbour) == ["brief/source_script/file:minLength"]

    def test_nothing_else_is_kept_beside_them(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["brief"]["source_script"] = {"file": "s.txt", "sha256": HASH, "words": 81}

        assert package_errors(harbour) == ["brief/source_script:additionalProperties"]

    @pytest.mark.parametrize("value", ["source_script.txt", None, [], 3])
    def test_it_is_an_object(
        self, harbour: Json, package_errors: PackageErrors, value: object
    ) -> None:
        harbour["brief"]["source_script"] = value

        assert package_errors(harbour) == ["brief/source_script:type"]


class TestSong:
    def test_a_song_is_a_file_its_length_and_its_sections(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["brief"]["song"] = song()

        assert package_errors(harbour) == []

    def test_a_song_may_wait_for_its_sections(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        without = song()
        del without["sections"]
        harbour["brief"]["song"] = without

        assert package_errors(harbour) == []

    @pytest.mark.parametrize("member", ["file", "length_s"])
    def test_the_file_and_the_length_are_needed(
        self, harbour: Json, package_errors: PackageErrors, member: str
    ) -> None:
        without = song()
        del without[member]
        harbour["brief"]["song"] = without

        assert package_errors(harbour) == ["brief/song:required"]

    @pytest.mark.parametrize(
        ("length", "keyword"),
        [
            pytest.param(0, "exclusiveMinimum", id="zero"),
            pytest.param(-3.5, "exclusiveMinimum", id="below zero"),
            pytest.param("150", "type", id="text"),
            pytest.param(None, "type", id="null"),
            pytest.param(True, "type", id="true"),
        ],
    )
    def test_the_length_is_a_positive_number(
        self, harbour: Json, package_errors: PackageErrors, length: object, keyword: str
    ) -> None:
        harbour["brief"]["song"] = {**song(), "length_s": length}

        assert package_errors(harbour) == [f"brief/song/length_s:{keyword}"]

    def test_a_list_of_sections_has_a_section(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["brief"]["song"] = {**song(), "sections": []}

        assert package_errors(harbour) == ["brief/song/sections:minItems"]

    @pytest.mark.parametrize("member", ["name", "start_s"])
    def test_a_section_has_a_name_and_a_start(
        self, harbour: Json, package_errors: PackageErrors, member: str
    ) -> None:
        with_gap = song()
        del with_gap["sections"][1][member]
        harbour["brief"]["song"] = with_gap

        assert package_errors(harbour) == ["brief/song/sections/1:required"]

    @pytest.mark.parametrize(
        ("start", "keyword"),
        [
            pytest.param(-0.5, "minimum", id="below zero"),
            pytest.param("12", "type", id="text"),
            pytest.param(None, "type", id="null"),
        ],
    )
    def test_a_section_starts_at_a_second_of_the_song(
        self, harbour: Json, package_errors: PackageErrors, start: object, keyword: str
    ) -> None:
        with_start = song()
        with_start["sections"][1]["start_s"] = start
        harbour["brief"]["song"] = with_start

        assert package_errors(harbour) == [f"brief/song/sections/1/start_s:{keyword}"]

    def test_the_order_and_the_reach_of_the_sections_are_for_the_checks(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        # JSON Schema cannot compare one member with another, so PKG-012 does it.
        backwards = {
            "file": "song.wav",
            "length_s": 20,
            "sections": [{"name": "a", "start_s": 30}, {"name": "b", "start_s": 5}],
        }
        harbour["brief"]["song"] = backwards

        assert package_errors(harbour) == []

    def test_nothing_else_is_kept_beside_the_members(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["brief"]["song"] = {**song(), "tempo": 120}

        assert package_errors(harbour) == ["brief/song:additionalProperties"]

    @pytest.mark.parametrize("bpm", [60, 87.5, 174], ids=str)
    def test_a_tempo_is_a_positive_number_of_beats_a_minute(
        self, harbour: Json, package_errors: PackageErrors, bpm: float
    ) -> None:
        harbour["brief"]["song"] = {**song(), "bpm": bpm}

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("bpm", "keyword"),
        [
            pytest.param(0, "exclusiveMinimum", id="zero"),
            pytest.param(-90, "exclusiveMinimum", id="below zero"),
            pytest.param("120", "type", id="text"),
            pytest.param(None, "type", id="null"),
            pytest.param(True, "type", id="true"),
        ],
    )
    def test_a_tempo_that_is_no_positive_number_is_refused(
        self, harbour: Json, package_errors: PackageErrors, bpm: object, keyword: str
    ) -> None:
        harbour["brief"]["song"] = {**song(), "bpm": bpm}

        assert package_errors(harbour) == [f"brief/song/bpm:{keyword}"]

    @pytest.mark.parametrize("beats", [1, 3, 4, 7, 4.0], ids=str)
    def test_a_bar_holds_a_whole_number_of_beats(
        self, harbour: Json, package_errors: PackageErrors, beats: float
    ) -> None:
        harbour["brief"]["song"] = {**song(), "bpm": 120, "beats_per_bar": beats}

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("beats", "keyword"),
        [
            pytest.param(0, "minimum", id="zero"),
            pytest.param(3.5, "type", id="a fraction"),
            pytest.param("4", "type", id="text"),
            pytest.param(True, "type", id="true"),
        ],
    )
    def test_a_bar_of_no_beats_or_part_of_one_is_refused(
        self, harbour: Json, package_errors: PackageErrors, beats: object, keyword: str
    ) -> None:
        harbour["brief"]["song"] = {**song(), "bpm": 120, "beats_per_bar": beats}

        assert package_errors(harbour) == [f"brief/song/beats_per_bar:{keyword}"]


class TestBeatFields:
    @pytest.mark.parametrize("act", [1, 2, 12, 3.0], ids=str)
    def test_an_act_is_a_whole_number_from_one(
        self, harbour: Json, package_errors: PackageErrors, act: float
    ) -> None:
        harbour["script"]["beats"][0]["act"] = act

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("act", "keyword"),
        [
            pytest.param(0, "minimum", id="zero"),
            pytest.param(-1, "minimum", id="below zero"),
            pytest.param(1.5, "type", id="a fraction"),
            pytest.param("1", "type", id="text"),
            pytest.param(True, "type", id="true"),
            pytest.param(None, "type", id="null"),
        ],
    )
    def test_anything_else_is_no_act(
        self, harbour: Json, package_errors: PackageErrors, act: object, keyword: str
    ) -> None:
        harbour["script"]["beats"][0]["act"] = act

        assert package_errors(harbour) == [f"script/beats/0/act:{keyword}"]

    @pytest.mark.parametrize("place", ["harbour", "A1", "a.b-c_d", "x" * 128])
    def test_a_beat_names_its_place_by_any_id(
        self, harbour: Json, package_errors: PackageErrors, place: str
    ) -> None:
        harbour["script"]["beats"][0]["location_id"] = place

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("place", "keyword"),
        [
            pytest.param("", "pattern", id="empty"),
            pytest.param("two words", "pattern", id="a space"),
            pytest.param("x" * 129, "maxLength", id="too long"),
            pytest.param(7, "type", id="a number"),
            pytest.param(None, "type", id="null"),
        ],
    )
    def test_anything_that_is_no_id_is_refused_as_a_place(
        self, harbour: Json, package_errors: PackageErrors, place: object, keyword: str
    ) -> None:
        harbour["script"]["beats"][0]["location_id"] = place

        assert package_errors(harbour) == [f"script/beats/0/location_id:{keyword}"]

    @pytest.mark.parametrize(
        "plants",
        [[], ["the last ladder"], ["the last ladder", "a promise to the neighbour"]],
        ids=["none", "one", "two"],
    )
    def test_a_beat_lists_what_it_plants_as_phrases(
        self, harbour: Json, package_errors: PackageErrors, plants: list[str]
    ) -> None:
        harbour["script"]["beats"][0]["plants"] = plants

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("plants", "problem"),
        [
            pytest.param("the last ladder", "script/beats/0/plants:type", id="a text, no list"),
            pytest.param(None, "script/beats/0/plants:type", id="null"),
            pytest.param([""], "script/beats/0/plants/0:minLength", id="an empty phrase"),
            pytest.param([3], "script/beats/0/plants/0:type", id="a number"),
        ],
    )
    def test_anything_else_is_no_list_of_plants(
        self, harbour: Json, package_errors: PackageErrors, plants: object, problem: str
    ) -> None:
        harbour["script"]["beats"][0]["plants"] = plants

        assert package_errors(harbour) == [problem]

    def test_a_payoff_names_the_beats_it_pays_off(
        self, harbour: Json, package_errors: PackageErrors
    ) -> None:
        harbour["script"]["beats"][1]["pays_off"] = ["b1"]

        assert package_errors(harbour) == []

    @pytest.mark.parametrize(
        ("named", "problem"),
        [
            pytest.param("b1", "script/beats/1/pays_off:type", id="an id, no list"),
            pytest.param(None, "script/beats/1/pays_off:type", id="null"),
            pytest.param(["b1", "b1"], "script/beats/1/pays_off:uniqueItems", id="twice"),
            pytest.param(["two words"], "script/beats/1/pays_off/0:pattern", id="no id"),
            pytest.param([4], "script/beats/1/pays_off/0:type", id="a number"),
        ],
    )
    def test_anything_else_is_no_list_of_beats(
        self, harbour: Json, package_errors: PackageErrors, named: object, problem: str
    ) -> None:
        harbour["script"]["beats"][1]["pays_off"] = named

        assert package_errors(harbour) == [problem]
