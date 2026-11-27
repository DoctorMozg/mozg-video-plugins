"""The speech room of the shots view: each spoken line, its shot, its seconds and its room."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from dramakit.view_pace import limits_of, pace_of
from dramakit.view_shots import shots_view
from fixtures_package import MakeSubject
from view_docs import headings_of, notes_in, rows_of, sections, table_in

Room = Callable[..., list[str]]
Rows = Callable[..., list[dict[str, str]]]

TWO_LINES = """\
INT. BAKERY - NIGHT

BAKER
Door's open, Nell.

NELL (V.O.)
I know. I'm coming at six, so keep one warm for me until the bell rings.
"""

# The baker's shot is lip-sync and names its line; the narration is gone, so Nell's line is
# carried only where a shot names it.
BAKER_ON_S02: Mapping[str, object] = {
    "narration": [],
    "shots[1].audio_content": "speech_lipsync",
    "shots[1].speech_ref": "line_baker",
}
HEADINGS = [
    "Ref",
    "Line",
    "Words",
    "Seconds, pooled / slow end",
    "Shot, window",
    "Ratio, pooled / slow end",
    "Lip-sync room",
]


@pytest.fixture
def room(make_subject: MakeSubject) -> Room:
    """The lines of the speech-room section after edits to the document and the script."""

    def run(
        edits: Mapping[str, object] | None = None,
        *,
        script: str | None = None,
        base: str = "harbour",
    ) -> list[str]:
        return sections(shots_view(make_subject(edits, base=base, script=script)))["Speech room"]

    return run


@pytest.fixture
def rows(room: Room) -> Rows:
    def read(edits: Mapping[str, object] | None = None, **more: str) -> list[dict[str, str]]:
        return rows_of(room(edits, **more))

    return read


class TestHarbour:
    def test_the_voice_over_of_the_example_has_its_seconds_its_shot_and_its_ratio(
        self, rows: Rows
    ) -> None:
        assert rows() == [
            {
                "Ref": "line_narrator",
                "Line": 'NARRATOR (V.O.) "The harbour wakes before the town does."',
                "Words": "7",
                "Seconds, pooled / slow end": "2.7 / 3.9",
                "Shot, window": "s01, 4 s",
                "Ratio, pooled / slow end": "0.68 / 0.97",
                "Lip-sync room": "voice-over",
            }
        ]

    def test_the_columns_are_the_ones_of_the_speech_room_table(self, room: Room) -> None:
        assert headings_of(table_in(room())) == HEADINGS

    def test_the_notes_give_the_rate_and_how_to_read_the_ratio(self, room: Room) -> None:
        assert notes_in(room()) == [
            "Rate tempo.eleven_v3 of eleven_v3@1: 2.584 words per second, "
            "1.81 at the slow end of its band.",
            "The ratio is the seconds over the window; one or less fits.",
        ]

    def test_the_footage_example_carries_its_line_by_its_narration(self, rows: Rows) -> None:
        row = rows(base="kitchen")[0]

        assert (row["Shot, window"], row["Lip-sync room"]) == ("f03, 3 s", "voice-over")


class TestLines:
    def test_the_lines_come_in_the_order_of_the_script_with_their_refs(self, rows: Rows) -> None:
        found = rows(BAKER_ON_S02, script=TWO_LINES)

        assert [(row["Ref"], row["Words"]) for row in found] == [
            ("line_baker", "3"),
            ("line_nell", "16"),
        ]

    def test_a_long_line_is_quoted_by_its_first_words_and_ends_in_three_dots(
        self, rows: Rows
    ) -> None:
        line = rows(BAKER_ON_S02, script=TWO_LINES)[1]["Line"]

        assert line == 'NELL (V.O.) "I know. I\'m coming at six, so keep on..."'

    def test_the_seconds_and_the_ratio_follow_the_voice_of_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(BAKER_ON_S02, script=TWO_LINES)
        pace = pace_of(subject)

        row = rows_of(sections(shots_view(subject))["Speech room"])[0]

        assert row["Seconds, pooled / slow end"] == (
            f"{pace.seconds(3):.1f} / {pace.slow_seconds(3):.1f}"
        )
        assert row["Ratio, pooled / slow end"] == (
            f"{pace.ratio(3, 4):.2f} / {pace.slow_ratio(3, 4):.2f}"
        )

    def test_a_script_that_speaks_nothing_says_so(self, room: Room) -> None:
        assert room(script="EXT. PIER - DAWN\n\nMist lies on the water.\n") == [
            "No line is spoken in the script."
        ]


class TestCarriage:
    def test_a_line_that_no_shot_carries_is_marked_and_explained(self, room: Room) -> None:
        lines = room(BAKER_ON_S02, script=TWO_LINES)
        nell = rows_of(lines)[1]

        assert nell["Shot, window"] == "none yet"
        assert nell["Ratio, pooled / slow end"] == ""
        assert "No shot carries the lines marked `none yet`" in notes_in(lines)[-1]

    def test_no_note_about_a_line_without_a_shot_when_every_line_has_one(self, room: Room) -> None:
        assert not any("none yet" in note for note in notes_in(room()))

    def test_a_voice_over_cue_is_a_voice_over_where_no_shot_carries_it(self, rows: Rows) -> None:
        assert rows(BAKER_ON_S02, script=TWO_LINES)[1]["Lip-sync room"] == "voice-over"

    def test_a_line_with_any_other_cue_has_no_room_to_state_where_no_shot_carries_it(
        self, rows: Rows
    ) -> None:
        script = "BAKER\nDoor's open, Nell.\n"

        assert rows({"narration": []}, script=script)[0]["Lip-sync room"] == ""

    def test_a_shot_of_ambience_makes_its_line_a_voice_over(self, rows: Rows) -> None:
        edits = {"narration": [], "shots[0].speech_ref": "line_baker"}

        found = rows(edits, script="BAKER\nDoor's open, Nell.\n")

        assert (found[0]["Shot, window"], found[0]["Lip-sync room"]) == ("s01, 4 s", "voice-over")


class TestLipSyncRoom:
    def test_a_lip_sync_line_is_held_to_the_limits_of_the_generator(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(BAKER_ON_S02, script=TWO_LINES)
        wanted = limits_of(subject).room(3, pace_of(subject).seconds(3), 4)

        row = rows_of(sections(shots_view(subject))["Speech room"])[0]

        assert (row["Shot, window"], row["Lip-sync room"]) == ("s02, 4 s", wanted)

    def test_the_example_line_is_too_short_for_the_voice_file_the_endpoint_takes(
        self, rows: Rows
    ) -> None:
        room = rows(BAKER_ON_S02, script=TWO_LINES)[0]["Lip-sync room"]

        assert room == "3 of 5 words, fits; 1.2 s against the 1.8 s minimum, UNDER"

    def test_the_limits_are_given_in_the_notes_once_a_lip_sync_line_is_there(
        self, room: Room
    ) -> None:
        notes = notes_in(room(BAKER_ON_S02, script=TWO_LINES))

        assert any(note.startswith("Lip-sync limits of seedance-2.5@1") for note in notes)

    def test_a_room_with_no_lip_sync_line_gives_no_limits(self, room: Room) -> None:
        assert not any("Lip-sync limits" in note for note in notes_in(room()))

    def test_too_many_words_for_the_clip_are_over(self, rows: Rows) -> None:
        script = (
            "BAKER\nDoor's open, Nell, and the bread is warm, so come in out of the cold now.\n"
        )

        assert "OVER" in rows(BAKER_ON_S02, script=script)[0]["Lip-sync room"]

    def test_a_shot_with_no_seconds_has_no_ratio_and_no_room(self, rows: Rows) -> None:
        found = rows({**BAKER_ON_S02, "shots[1].planned_s": 0}, script=TWO_LINES)[0]

        assert found["Shot, window"] == "s02, 0 s"
        assert (found["Ratio, pooled / slow end"], found["Lip-sync room"]) == ("", "")


class TestMissingData:
    def test_a_brief_with_no_voice_says_why_the_room_is_not_shown(self, room: Room) -> None:
        assert room({"brief.voice_profile": None}) == [
            "The speech room is not shown: the brief names no voice profile."
        ]

    def test_the_shot_list_stays_when_the_room_cannot_be_shown(
        self, make_subject: MakeSubject
    ) -> None:
        view = shots_view(make_subject({"brief.voice_profile": None}))

        assert len(rows_of(sections(view)["Shot list"])) == 4

    def test_a_voice_the_data_does_not_have_says_so(self, room: Room) -> None:
        (sentence,) = room({"brief.voice_profile": "nobody@1"})

        assert sentence.startswith("The speech room is not shown: ")
        assert "nobody" in sentence

    def test_a_brief_with_no_generator_leaves_the_room_of_a_lip_sync_line_unsaid(
        self, room: Room
    ) -> None:
        lines = room({**BAKER_ON_S02, "brief.generator_profile": None}, script=TWO_LINES)

        assert rows_of(lines)[0]["Lip-sync room"] == ""
        assert "The lip-sync room is not shown: the brief names no generator profile." in notes_in(
            lines
        )

    def test_a_brief_with_no_generator_needs_no_word_when_no_line_is_lip_sync(
        self, room: Room
    ) -> None:
        assert not any(
            "lip-sync" in note.casefold()
            for note in notes_in(room({"brief.generator_profile": None}))
        )


class TestRepeatable:
    def test_rendering_the_same_subject_twice_gives_the_same_view(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(BAKER_ON_S02, script=TWO_LINES)

        assert shots_view(subject) == shots_view(subject)
