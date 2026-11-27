"""The voiced lines of the audio view: each line against its shot, the script and the generator."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from dramakit.audio_timing import Timeline
from dramakit.speech_room import spoken_lines
from dramakit.view_pace import limits_of, pace_of
from dramakit.view_voice import voiced_section
from fixtures_package import MakeDocument, MakeSubject
from view_docs import headings_of, notes_in, rows_of, table_in

Section = Callable[..., list[str]]
Rows = Callable[..., list[dict[str, str]]]

LIP_SYNC: Mapping[str, object] = {
    "narration[0].delivery_mode": "lip_sync",
    "narration[0].text": "Door's open, Nell.",
    "narration[0].tts_text": "[quietly] Door's open, Nell.",
    "shots[0].audio_content": "speech_lipsync",
}
BAKER = "BAKER\nDoor's open, Nell.\n"


@pytest.fixture
def section(make_subject: MakeSubject) -> Section:
    """The lines of the voiced-lines section after edits to the document and the script."""

    def run(
        edits: Mapping[str, object] | None = None,
        *,
        script: str | None = None,
        base: str = "harbour",
    ) -> list[str]:
        subject = make_subject(edits, base=base, script=script)
        return voiced_section(subject, Timeline(subject.package), spoken_lines(subject.script))

    return run


@pytest.fixture
def rows(section: Section) -> Rows:
    def read(edits: Mapping[str, object] | None = None, **more: str) -> list[dict[str, str]]:
        return rows_of(section(edits, **more))

    return read


class TestRow:
    def test_the_voice_over_of_the_example_is_a_row_with_its_timing(self, rows: Rows) -> None:
        assert rows() == [
            {
                "Line": "narration_s01",
                "Shot": "s01",
                "Speaker": "narrator",
                "Mode": "voice_over",
                "Words": "7",
                "Seconds, pooled / slow end": "2.7 / 3.9",
                "Written": "3.2",
                "Window": "4 s",
                "Ratio, pooled / slow end": "0.68 / 0.97",
                "In script": "yes",
                "Voiced text": "[calm] The harbour wakes before the town does.",
            }
        ]

    def test_the_words_are_counted_without_the_audio_tags(self, rows: Rows) -> None:
        assert rows({"narration[0].tts_text": "[calm] [softly] One two."})[0]["Words"] == "2"

    def test_the_voice_reads_the_plain_text_when_there_is_no_tts_text(self, rows: Rows) -> None:
        found = rows({"narration[0].tts_text": None, "narration[0].text": "One two three."})[0]

        assert (found["Words"], found["Voiced text"]) == ("3", "One two three.")

    def test_the_seconds_and_the_ratio_follow_the_voice_of_the_brief(
        self, section: Section, make_subject: MakeSubject
    ) -> None:
        pace = pace_of(make_subject())

        row = rows_of(section())[0]

        assert row["Seconds, pooled / slow end"] == pace.seconds_cell(7)
        assert row["Ratio, pooled / slow end"] == pace.ratio_cell(7, 4)

    def test_a_pipe_or_a_line_break_in_the_text_cannot_break_the_row(self, rows: Rows) -> None:
        found = rows({"narration[0].tts_text": "a | b\nc \x1b[31m d"})

        assert [row["Voiced text"] for row in found] == ["a | b c ?[31m d"]

    def test_a_package_with_no_narration_says_none(self, section: Section) -> None:
        assert section({"narration": []}) == ["None."]


class TestColumns:
    def test_a_column_that_no_line_fills_is_left_out(self, section: Section) -> None:
        edits = {"narration[0].est_duration_s": None, "narration[0].speaker_ref": None}

        headings = headings_of(table_in(section(edits)))

        assert "Written" not in headings
        assert "Speaker" not in headings

    def test_the_room_of_a_lip_sync_clip_is_a_column_only_when_a_line_is_lip_sync(
        self, section: Section
    ) -> None:
        assert "Lip-sync room" not in headings_of(table_in(section()))
        assert "Lip-sync room" in headings_of(table_in(section(LIP_SYNC, script=BAKER)))


class TestInScript:
    def test_a_line_that_the_script_speaks_is_in_it_however_the_words_are_spelled(
        self, rows: Rows
    ) -> None:
        text = "  the HARBOUR wakes   before the town does."

        assert rows({"narration[0].text": text})[0]["In script"] == "yes"

    def test_a_line_the_script_does_not_speak_is_marked(self, rows: Rows) -> None:
        found = rows({"narration[0].text": "The harbour sleeps."})

        assert found[0]["In script"] == "NOT IN SCRIPT"

    def test_a_script_that_speaks_nothing_holds_no_line(self, rows: Rows) -> None:
        found = rows(script="EXT. PIER - DAWN\n\nMist lies on the water.\n")

        assert found[0]["In script"] == "NOT IN SCRIPT"


class TestWindow:
    def test_a_line_on_a_shot_that_is_not_there_has_no_window_and_no_ratio(
        self, section: Section
    ) -> None:
        lines = section({"narration[0].shot_id": "s99"})

        headings = headings_of(table_in(lines))
        assert "Window" not in headings
        assert "Ratio, pooled / slow end" not in headings
        assert notes_in(lines)[0] == "7 spoken words = 2.7 s of voice in 16 s."

    def test_a_shot_with_no_seconds_gives_no_window_and_no_ratio(self, section: Section) -> None:
        lines = section({"shots[0].planned_s": 0, "shots[1].planned_s": 8})

        headings = headings_of(table_in(lines))
        assert "Window" not in headings
        assert "Ratio, pooled / slow end" not in headings


class TestTotals:
    def test_the_note_gives_the_voice_against_the_runtime_and_the_tightest_line(
        self, section: Section
    ) -> None:
        assert notes_in(section()) == [
            "7 spoken words = 2.7 s of voice in 16 s; tightest ratio 0.68 on narration_s01; "
            "0 lines above 1.",
            "Rate tempo.eleven_v3 of eleven_v3@1: 2.584 words per second, "
            "1.81 at the slow end of its band.",
        ]

    def test_a_line_that_overruns_its_shot_is_counted_above_one(self, section: Section) -> None:
        long = " ".join(["word"] * 12)

        notes = notes_in(section({"narration[0].tts_text": long, "narration[0].text": long}))

        assert notes[0].endswith("tightest ratio 1.16 on narration_s01; 1 line above 1.")

    def test_the_tightest_line_is_the_one_that_fills_its_shot_the_most(
        self, section: Section, make_document: MakeDocument
    ) -> None:
        first = make_document()["narration"][0]
        second = {
            **first,
            "id": "narration_s02",
            "shot_id": "s02",
            "tts_text": " ".join(["w"] * 10),
        }

        notes = notes_in(section({"narration": [first, second]}))

        assert notes[0] == (
            "17 spoken words = 6.6 s of voice in 16 s; tightest ratio 0.97 on narration_s02; "
            "0 lines above 1."
        )


class TestLipSync:
    def test_a_lip_sync_line_is_held_to_the_limits_of_the_generator(
        self, rows: Rows, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(LIP_SYNC, script=BAKER)
        wanted = limits_of(subject).room(3, pace_of(subject).seconds(3), 4)

        assert rows(LIP_SYNC, script=BAKER)[0]["Lip-sync room"] == wanted

    def test_the_limits_are_given_in_the_notes_once_a_line_is_lip_sync(
        self, section: Section
    ) -> None:
        notes = notes_in(section(LIP_SYNC, script=BAKER))

        assert notes[-1].startswith("Lip-sync limits of seedance-2.5@1")

    def test_a_voice_over_line_gets_no_limits_in_the_notes(self, section: Section) -> None:
        assert not any("Lip-sync" in note for note in notes_in(section()))

    def test_a_line_with_no_window_has_no_room(self, section: Section) -> None:
        edits = {**LIP_SYNC, "shots[0].planned_s": 0, "shots[1].planned_s": 8}

        assert "Lip-sync room" not in headings_of(table_in(section(edits, script=BAKER)))


class TestMissingData:
    def test_a_brief_with_no_voice_leaves_the_seconds_out_and_says_why(
        self, section: Section
    ) -> None:
        lines = section({"brief.voice_profile": None})

        headings = headings_of(table_in(lines))
        assert "Seconds, pooled / slow end" not in headings
        assert "Ratio, pooled / slow end" not in headings
        assert notes_in(lines) == [
            "The seconds and ratios are not shown: the brief names no voice profile."
        ]

    def test_the_words_and_the_script_check_stay_when_the_voice_is_unknown(
        self, rows: Rows
    ) -> None:
        found = rows({"brief.voice_profile": None})[0]

        assert (found["Words"], found["Window"], found["In script"]) == ("7", "4 s", "yes")

    def test_a_brief_with_no_generator_leaves_the_room_of_a_lip_sync_line_out_and_says_why(
        self, section: Section
    ) -> None:
        lines = section({**LIP_SYNC, "brief.generator_profile": None}, script=BAKER)

        assert "Lip-sync room" not in headings_of(table_in(lines))
        assert "The lip-sync room is not shown: the brief names no generator profile." in notes_in(
            lines
        )

    def test_a_brief_with_no_generator_needs_no_word_when_no_line_is_lip_sync(
        self, section: Section
    ) -> None:
        notes = notes_in(section({"brief.generator_profile": None}))

        assert not any("lip-sync" in note.casefold() for note in notes)
