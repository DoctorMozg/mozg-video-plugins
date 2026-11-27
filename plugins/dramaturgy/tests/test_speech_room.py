"""The lines a script speaks, and which shot carries each of them."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from dramakit.fountain import Script
from dramakit.fountain_parser import parse
from dramakit.package import Package
from dramakit.speech_room import SpokenLine, carriage, spoken_lines
from fixtures_package import MakeDocument, MakePackage
from stage_docs import cut, read_at

Lines = Callable[[str], tuple[SpokenLine, ...]]
Edits = Mapping[str, object]

TWO_SPEAKERS = """\
INT. BAKERY - NIGHT

BAKER
Door's open, Nell.

NELL
I know. I'm coming at six.

BAKER (O.S.)
Then keep one warm.

NELL
Always.
"""

TWICE = "BAKER\nNo.\n\nBAKER\nNo.\n"


def script_of(text: str) -> Script:
    return parse(text, "script.fountain")


@pytest.fixture
def lines_of() -> Lines:
    def read(text: str) -> tuple[SpokenLine, ...]:
        return spoken_lines(script_of(text))

    return read


@pytest.fixture
def narrator(examples_dir: Path) -> tuple[SpokenLine, ...]:
    """The one voice-over line of the harbour example."""
    return spoken_lines(
        script_of((examples_dir / "harbour-morning.fountain").read_text(encoding="utf-8"))
    )


@pytest.fixture
def twice_in_the_package(make_document: MakeDocument, make_package: MakePackage) -> Package:
    """The harbour package with a narration record of the words `No.` on s01 and on s02."""
    record = make_document()["narration"][0]
    first = {**record, "id": "narration_a", "shot_id": "s01", "text": "No.", "tts_text": "No."}
    second = {**first, "id": "narration_b", "shot_id": "s02"}
    return make_package({"narration": [first, second]})


class TestSpokenLines:
    def test_the_voice_over_of_the_example_is_one_line_with_its_cue_and_words(
        self, narrator: tuple[SpokenLine, ...]
    ) -> None:
        assert narrator == (
            SpokenLine(
                "NARRATOR", "(V.O.)", "The harbour wakes before the town does.", 7, "line_narrator"
            ),
        )

    def test_a_speaker_with_one_line_names_it_after_the_speaker(self, lines_of: Lines) -> None:
        lines = lines_of("BAKER\nDoor's open, Nell.\n")

        assert [line.ref for line in lines] == ["line_baker"]

    def test_a_speaker_with_several_lines_numbers_them_from_one_in_script_order(
        self, lines_of: Lines
    ) -> None:
        refs = [line.ref for line in lines_of(TWO_SPEAKERS)]

        assert refs == ["line_baker_1", "line_nell_1", "line_baker_2", "line_nell_2"]

    def test_the_cue_keeps_its_extension_and_the_name_is_the_same_speaker(
        self, lines_of: Lines
    ) -> None:
        cues = [line.cue for line in lines_of(TWO_SPEAKERS)]

        assert cues == ["BAKER", "NELL", "BAKER (O.S.)", "NELL"]

    def test_a_block_over_several_rows_is_one_line_of_text(self, lines_of: Lines) -> None:
        lines = lines_of("BAKER\nDoor's open,\n  Nell.\nCome in.\n")

        assert [(line.text, line.words) for line in lines] == [("Door's open, Nell. Come in.", 5)]

    def test_a_parenthetical_and_an_action_line_are_not_speech(self, lines_of: Lines) -> None:
        lines = lines_of("BAKER\n(quietly)\nCome in.\n\nHe waves her in.\n")

        assert [line.text for line in lines] == ["Come in."]

    def test_the_words_are_counted_as_the_checks_count_them(self, lines_of: Lines) -> None:
        lines = lines_of("BAKER\n[softly] Door's open, Nell -\n")

        assert lines[0].words == 3

    def test_a_block_that_says_no_word_is_left_out(self, lines_of: Lines) -> None:
        lines = lines_of("BAKER\n[sighs]\n\nNELL\nYes.\n")

        assert [line.ref for line in lines] == ["line_nell"]

    def test_a_name_of_several_words_or_with_a_point_is_made_into_one_word(
        self, lines_of: Lines
    ) -> None:
        refs = [line.ref for line in lines_of("OLD MAN\nHm.\n\nDR. SMITH\nYes.\n")]

        assert refs == ["line_old_man", "line_dr_smith"]

    def test_a_script_that_speaks_nothing_has_no_line(self, lines_of: Lines) -> None:
        assert lines_of("INT. BAKERY - NIGHT\n\nHe waits.\n") == ()


class TestVoiceOver:
    @pytest.mark.parametrize("extension", ["(V.O.)", "(v.o.)", "(VO)", "(V.O)"])
    def test_a_voice_over_extension_is_known_however_it_is_spelled(self, extension: str) -> None:
        assert SpokenLine("NARRATOR", extension, "Hello.", 1, "line_narrator").is_voice_over

    @pytest.mark.parametrize("extension", [None, "(O.S.)", "(CONT'D)", "(V.O.) (O.S.)"])
    def test_any_other_cue_is_not_a_voice_over(self, extension: str | None) -> None:
        assert not SpokenLine("BAKER", extension, "Hello.", 1, "line_baker").is_voice_over


class TestSays:
    LINE = SpokenLine("BAKER", None, "Door's open, Nell.", 3, "line_baker")

    @pytest.mark.parametrize(
        "text",
        ["Door's open, Nell.", "  DOOR'S   open,\nNell. ", "Door\u2019s open, Nell."],
    )
    def test_the_same_words_are_the_line_however_they_are_spelled(self, text: str) -> None:
        assert self.LINE.says(text)

    @pytest.mark.parametrize("text", ["", "Door's open.", "Door's open, Nell. Come in."])
    def test_other_words_are_not_the_line(self, text: str) -> None:
        assert not self.LINE.says(text)


class TestCarriage:
    def test_a_shot_that_names_a_line_carries_it(
        self, lines_of: Lines, make_package: MakePackage
    ) -> None:
        lines = lines_of("BAKER\nDoor's open, Nell.\n")
        package = make_package({"narration": [], "shots[2].speech_ref": "line_baker"})

        carried = carriage(lines, package)

        assert carried.shot_of["line_baker"] is package.shots[2]
        assert carried.line_of[package.shots[2].id] == lines[0]

    def test_a_shot_that_names_no_line_of_the_script_carries_nothing(
        self, lines_of: Lines, make_package: MakePackage
    ) -> None:
        package = make_package({"narration": [], "shots[1].speech_ref": "line_zed"})

        carried = carriage(lines_of("BAKER\nHi.\n"), package)

        assert (dict(carried.shot_of), dict(carried.line_of)) == ({}, {})

    def test_the_first_shot_in_play_order_that_names_a_line_carries_it(
        self, lines_of: Lines, make_package: MakePackage
    ) -> None:
        package = make_package(
            {
                "narration": [],
                "shots[0].speech_ref": "line_baker",
                "shots[3].speech_ref": "line_baker",
            }
        )

        carried = carriage(lines_of("BAKER\nHi.\n"), package)

        assert carried.shot_of["line_baker"] is package.shots[0]
        assert set(carried.line_of) == {package.shots[0].id}

    def test_a_line_with_no_shot_that_names_it_is_carried_by_the_shot_of_its_narration(
        self, narrator: tuple[SpokenLine, ...], make_package: MakePackage
    ) -> None:
        package = make_package()

        carried = carriage(narrator, package)

        assert carried.shot_of["line_narrator"].id == package.narration[0].shot_id == "s01"
        assert carried.line_of["s01"] == narrator[0]

    def test_a_shot_that_names_a_line_wins_over_the_narration_that_holds_it(
        self, narrator: tuple[SpokenLine, ...], make_package: MakePackage
    ) -> None:
        package = make_package({"shots[2].speech_ref": "line_narrator"})

        carried = carriage(narrator, package)

        assert carried.shot_of["line_narrator"].id == "s03"

    @pytest.mark.parametrize(
        "written",
        ["  the HARBOUR wakes   before the town does. ", "The harbour wakes before the town does."],
    )
    def test_the_words_of_the_narration_are_compared_as_the_checks_compare_text(
        self, narrator: tuple[SpokenLine, ...], make_package: MakePackage, written: str
    ) -> None:
        package = make_package({"narration[0].text": written})

        assert "line_narrator" in carriage(narrator, package).shot_of

    def test_other_words_in_the_narration_do_not_carry_the_line(
        self, narrator: tuple[SpokenLine, ...], make_package: MakePackage
    ) -> None:
        package = make_package({"narration[0].text": "The harbour sleeps."})

        assert carriage(narrator, package).shot_of == {}

    def test_a_line_that_is_said_twice_is_carried_by_a_narration_record_each_time(
        self, lines_of: Lines, twice_in_the_package: Package
    ) -> None:
        carried = carriage(lines_of(TWICE), twice_in_the_package)

        assert {ref: shot.id for ref, shot in carried.shot_of.items()} == {
            "line_baker_1": "s01",
            "line_baker_2": "s02",
        }

    def test_a_package_with_no_narration_and_no_name_carries_no_line(
        self, narrator: tuple[SpokenLine, ...], make_package: MakePackage
    ) -> None:
        carried = carriage(narrator, make_package({"narration": []}))

        assert (dict(carried.shot_of), dict(carried.line_of)) == ({}, {})

    def test_a_package_read_before_its_narration_is_written_is_carried_by_the_names_alone(
        self, lines_of: Lines, make_document: MakeDocument
    ) -> None:
        document = cut(make_document({"shots[2].speech_ref": "line_baker"}), "shots")
        package = read_at(document, "shots")

        carried = carriage(lines_of("BAKER\nHi.\n\nNELL\nHello.\n"), package)

        assert {ref: shot.id for ref, shot in carried.shot_of.items()} == {"line_baker": "s03"}

    def test_two_lines_on_one_shot_are_both_carried_and_the_first_is_its_line(
        self, lines_of: Lines, make_document: MakeDocument, make_package: MakePackage
    ) -> None:
        record = make_document()["narration"][0]
        records = [
            {**record, "id": f"narration_{name}", "shot_id": "s01", "text": name, "tts_text": name}
            for name in ("One.", "Two.")
        ]
        lines = lines_of("BAKER\nOne.\n\nBAKER\nTwo.\n")

        carried = carriage(lines, make_package({"narration": records}))

        assert {ref: shot.id for ref, shot in carried.shot_of.items()} == {
            "line_baker_1": "s01",
            "line_baker_2": "s01",
        }
        assert carried.line_of["s01"] == lines[0]
