"""The shots view: the shot list in play order, as the gate shows it."""

from __future__ import annotations

from collections.abc import Callable, Mapping

import pytest
from dramakit.view_part import ViewPart
from dramakit.view_shots import shots_view
from fixtures_package import MakeSubject
from insert_docs import insert_of, with_inserts
from view_docs import headings_of, rows_of, sections, table_in

Render = Callable[..., str]
Rows = Callable[..., list[dict[str, str]]]

LIP_SYNC = {"shots[1].audio_content": "speech_lipsync"}
BAKER = "BAKER\nDoor's open, Nell.\n"
TOWN_LOOK = {
    "characters[0].looks": [{"id": "fisherman-town", "outfit": "dark wool suit"}],
    "shots[1].looks": ["fisherman-town"],
}


@pytest.fixture
def render(make_subject: MakeSubject) -> Render:
    """The shots view of the example after edits to the document; `script` replaces its script."""

    def run(
        edits: Mapping[str, object] | None = None,
        *,
        base: str = "harbour",
        script: str | None = None,
    ) -> str:
        return shots_view(make_subject(edits, base=base, script=script))

    return run


@pytest.fixture
def shot_rows(render: Render) -> Rows:
    def rows(edits: Mapping[str, object] | None = None, **more: str) -> list[dict[str, str]]:
        return rows_of(sections(render(edits, **more))["Shot list"])

    return rows


class TestHead:
    def test_the_view_begins_with_its_mark_and_names_the_package(self, render: Render) -> None:
        assert render().splitlines()[:2] == [ViewPart.SHOTS.mark, "# harbour-morning: shots"]

    def test_the_sections_are_the_shot_list_and_the_speech_room(self, render: Render) -> None:
        assert list(sections(render())) == ["Shot list", "Speech room"]

    def test_the_summary_sets_the_planned_seconds_against_the_runtime(self, render: Render) -> None:
        assert render().splitlines()[3] == "4 shots, 16 s planned against a runtime of 16 s."

    def test_the_summary_shows_a_plan_that_does_not_add_up(self, render: Render) -> None:
        summary = render({"shots[0].planned_s": 6}).splitlines()[3]

        assert summary == "4 shots, 18 s planned against a runtime of 16 s."

    def test_one_shot_is_counted_in_the_singular(self, render: Render) -> None:
        summary = render({"shots": lambda old: old[:1]}).splitlines()[3]

        assert summary == "1 shot, 4 s planned against a runtime of 16 s."


class TestRows:
    def test_each_shot_is_a_row_in_the_order_they_play(self, shot_rows: Rows) -> None:
        rows = shot_rows({"shots[0].order": 2, "shots[1].order": 1})

        assert [row["Shot"].split(" ")[0] for row in rows] == ["s02", "s01", "s03", "s04"]

    def test_the_columns_are_the_ones_of_the_gate_message(self, render: Render) -> None:
        table = table_in(sections(render())["Shot list"])

        assert headings_of(table) == ["Shot", "Seconds", "Camera", "Action", "Sound", "Must"]

    def test_a_shot_is_named_with_its_scene_and_its_beat(self, shot_rows: Rows) -> None:
        assert shot_rows()[2]["Shot"] == "s03 (sc2, b2)"

    def test_a_shot_with_no_beat_names_only_its_scene(self, shot_rows: Rows) -> None:
        assert shot_rows({"shots[2].beat_id": None})[2]["Shot"] == "s03 (sc2)"

    def test_a_shot_that_continues_the_one_before_says_so_after_its_seconds(
        self, shot_rows: Rows
    ) -> None:
        assert [row["Seconds"] for row in shot_rows()] == ["4", "4", "4 continuous", "4"]

    def test_criticality_and_fallback_are_one_cell(self, shot_rows: Rows) -> None:
        assert [row["Must"] for row in shot_rows()] == [
            "must, black",
            "should, black",
            "should, black",
            "should, hold",
        ]

    def test_the_action_is_never_shortened(self, shot_rows: Rows) -> None:
        action = "The boat drifts out and the mist closes behind it, " * 12

        assert shot_rows({"shots[3].action": action})[3]["Action"] == action.strip()

    def test_a_pipe_or_a_line_break_in_an_action_cannot_break_the_row(self, render: Render) -> None:
        rows = rows_of(sections(render({"shots[0].action": "a | b\nc"}))["Shot list"])

        assert rows[0]["Action"] == "a | b c"
        assert len(rows) == 4

    def test_control_characters_in_an_action_are_made_visible(self, shot_rows: Rows) -> None:
        assert shot_rows({"shots[0].action": "red \x1b[31m text"})[0]["Action"] == "red ?[31m text"

    def test_the_action_column_is_left_out_when_no_shot_has_an_action(self, render: Render) -> None:
        edits = {f"shots[{index}].action": None for index in range(4)}

        table = table_in(sections(render(edits))["Shot list"])

        assert "Action" not in headings_of(table)

    def test_a_package_with_no_shot_says_none(self, render: Render) -> None:
        assert sections(render({"shots": []}))["Shot list"] == ["None."]


class TestInserts:
    OVER = with_inserts(
        insert_of("s01", 1.5, insert_sound="own", action="A gloved hand ties a knot."),
        insert_of("s02", 0, planned_s=3),
    )

    def test_inserts_are_a_table_of_their_own_after_the_shot_list(self, render: Render) -> None:
        assert list(sections(render(self.OVER))) == ["Shot list", "Inserts", "Speech room"]

    def test_the_shot_list_holds_the_main_line_only(self, shot_rows: Rows) -> None:
        rows = shot_rows(self.OVER)

        assert [row["Shot"].split(" ")[0] for row in rows] == ["s01", "s02", "s03", "s04"]

    def test_an_insert_says_what_it_covers_from_when_and_what_happens_to_the_sound(
        self, render: Render
    ) -> None:
        rows = rows_of(sections(render(self.OVER))["Inserts"])

        assert [row["Shot"] for row in rows] == [
            "i1 (sc1, b1) over s01 at 1.5 s, sound own",
            "i2 (sc1, b1) over s02 at 0 s, sound under",
        ]
        assert [row["Seconds"] for row in rows] == ["2", "3"]
        assert rows[0]["Action"] == "A gloved hand ties a knot."

    def test_the_summary_counts_the_main_line_and_names_the_inserts(self, render: Render) -> None:
        summary = render(self.OVER).splitlines()[3]

        assert summary == "4 shots, 2 inserts over them, 16 s planned against a runtime of 16 s."

    def test_a_package_without_inserts_has_no_table_of_them(self, render: Render) -> None:
        assert "Inserts" not in sections(render())


FILLS = {"shots[3].fills": {"after": "s03", "kind": "cutback", "seconds": 1.5}}


class TestFills:
    def test_a_fill_says_the_gap_it_covers_the_shot_it_follows_and_how_it_opens(
        self, shot_rows: Rows
    ) -> None:
        rows = shot_rows(FILLS)

        assert rows[3]["Shot"] == "s04 (sc2, b2) fills 1.5 s of s03, cutback"
        assert "fills" not in rows[2]["Shot"]


class TestLooks:
    def test_a_shot_shows_the_looks_it_names_and_the_others_show_none(
        self, shot_rows: Rows
    ) -> None:
        assert [row["Looks"] for row in shot_rows(TOWN_LOOK)] == ["", "fisherman-town", "", ""]

    def test_the_looks_of_two_characters_stand_in_the_order_of_the_shot(
        self, shot_rows: Rows
    ) -> None:
        edits = TOWN_LOOK | {"shots[1].looks": ["fisherman-town", "narrator-coat"]}

        assert shot_rows(edits)[1]["Looks"] == "fisherman-town, narrator-coat"

    def test_the_looks_column_is_left_out_when_no_shot_names_a_look(self, render: Render) -> None:
        assert "Looks" not in headings_of(table_in(sections(render())["Shot list"]))


class TestCamera:
    def test_size_angle_and_movement_come_first_and_the_note_follows_in_brackets(
        self, shot_rows: Rows
    ) -> None:
        rows = shot_rows()

        assert rows[0]["Camera"] == (
            "wide, eye level, push in (slow, until the nearest boat fills the lower third)"
        )
        assert rows[1]["Camera"] == "medium, eye level, static"

    @pytest.mark.parametrize(
        ("camera", "shown"),
        [
            ({"size": "close-up"}, "close-up"),
            ({"note": "handheld"}, "(handheld)"),
            ({"size": "wide", "movement": "pan", "note": "slow"}, "wide, pan (slow)"),
            ({}, ""),
        ],
    )
    def test_a_camera_that_holds_only_some_of_the_fields_shows_only_those(
        self, shot_rows: Rows, camera: dict[str, str], shown: str
    ) -> None:
        assert shot_rows({"shots[1].camera": camera})[1]["Camera"] == shown

    def test_a_shot_with_no_camera_shows_none(self, shot_rows: Rows) -> None:
        assert shot_rows({"shots[1].camera": None})[1]["Camera"] == ""


class TestFootage:
    def test_a_footage_shot_shows_its_clip_and_the_stretch_it_cuts(self, shot_rows: Rows) -> None:
        rows = shot_rows(base="kitchen")

        assert [row["Camera"] for row in rows[:2]] == ["A001_C003 12 to 17 s", "A001_C007 3 to 8 s"]

    def test_the_points_are_written_as_the_package_has_them(self, shot_rows: Rows) -> None:
        rows = shot_rows({"shots[0].in_s": 12.5, "shots[0].out_s": 17.25}, base="kitchen")

        assert rows[0]["Camera"] == "A001_C003 12.5 to 17.25 s"

    def test_a_clip_with_a_missing_point_shows_only_the_clip(self, shot_rows: Rows) -> None:
        assert shot_rows({"shots[0].out_s": None}, base="kitchen")[0]["Camera"] == "A001_C003"

    def test_the_origin_is_a_column_once_a_shot_is_not_generated(self, render: Render) -> None:
        rows = rows_of(sections(render(base="kitchen"))["Shot list"])

        assert [row["Origin"] for row in rows] == ["footage", "footage", "still", "title"]

    def test_a_generated_shot_beside_footage_leaves_its_origin_blank(self, shot_rows: Rows) -> None:
        rows = shot_rows({"shots[2].origin": "generated"}, base="kitchen")

        assert [row["Origin"] for row in rows] == ["footage", "footage", "", "title"]

    def test_a_package_of_generated_shots_has_no_origin_column(self, render: Render) -> None:
        assert "Origin" not in headings_of(table_in(sections(render())["Shot list"]))


class TestSound:
    def test_the_sound_of_a_shot_is_its_audio_content(self, shot_rows: Rows) -> None:
        assert [row["Sound"] for row in shot_rows()] == ["ambience", "ambience", "none", "ambience"]

    def test_a_lip_sync_shot_shows_the_line_that_the_speech_room_gives_it(
        self, shot_rows: Rows
    ) -> None:
        rows = shot_rows({**LIP_SYNC, "shots[1].speech_ref": "line_baker"}, script=BAKER)

        assert rows[1]["Sound"] == 'speech_lipsync: BAKER "Door\'s open, Nell."'

    def test_a_lip_sync_shot_with_no_speech_ref_says_so(self, shot_rows: Rows) -> None:
        assert shot_rows(LIP_SYNC, script=BAKER)[1]["Sound"] == "speech_lipsync, no speech_ref"

    def test_a_lip_sync_shot_whose_ref_names_no_line_says_which(self, shot_rows: Rows) -> None:
        rows = shot_rows({**LIP_SYNC, "shots[1].speech_ref": "line_zed"}, script=BAKER)

        assert rows[1]["Sound"] == "speech_lipsync, no line for speech_ref line_zed"

    def test_a_second_shot_that_names_a_carried_line_has_no_line_of_its_own(
        self, shot_rows: Rows
    ) -> None:
        edits = {
            "shots[1].audio_content": "speech_lipsync",
            "shots[1].speech_ref": "line_baker",
            "shots[3].audio_content": "speech_lipsync",
            "shots[3].speech_ref": "line_baker",
        }

        rows = shot_rows(edits, script=BAKER)

        assert rows[1]["Sound"].startswith("speech_lipsync: BAKER")
        assert rows[3]["Sound"] == "speech_lipsync, no line for speech_ref line_baker"
