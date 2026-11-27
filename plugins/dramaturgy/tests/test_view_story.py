"""The story view: the beats of the package as one table."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import fields

import pytest
from dramakit.package import Beat
from dramakit.view_part import ViewPart
from dramakit.view_story import story_view
from fixtures_package import MakePackage

Render = Callable[..., str]

SIX = ("id", "start_s", "end_s", "function", "state_change", "carried_by")
NO_ANCHORS: dict[str, object] = {"script.beats[0].anchor": None, "script.beats[1].anchor": None}
NO_PLACES: dict[str, object] = {
    "script.beats[0].location_id": None,
    "script.beats[1].location_id": None,
}
SIX_COLUMNS = {**NO_ANCHORS, **NO_PLACES}


def heading(*more: str) -> str:
    return "| " + " | ".join((*SIX, *more)) + " |"


@pytest.fixture
def render(make_package: MakePackage) -> Render:
    """The story view of the example after edits to the document, harbour or kitchen."""

    def run(edits: Mapping[str, object] | None = None, *, base: str = "harbour") -> str:
        return story_view(make_package(edits, base=base))

    return run


def table_of(view: str) -> list[str]:
    return [line for line in view.splitlines() if line.startswith("|")]


class TestBeatTable:
    def test_the_view_begins_with_its_mark_and_names_the_package(self, render: Render) -> None:
        assert render().splitlines()[:2] == [ViewPart.STORY.mark, "# harbour-morning: story"]

    def test_the_beats_are_a_row_each_in_the_order_of_the_package(self, render: Render) -> None:
        assert table_of(render(SIX_COLUMNS)) == [
            heading(),
            "| -- | -- | -- | -- | -- | -- |",
            "| b1 | 0 | 8 | hook | an empty misty harbour becomes a working morning | visual |",
            "| b2 | 8 | 16 | ending | the fisherman leaves the harbour for open water | visual |",
        ]

    def test_the_table_sits_under_the_heading_beats(self, render: Render) -> None:
        lines = render().splitlines()

        assert lines[lines.index("## Beats") + 1] == ""
        assert lines[lines.index("## Beats") + 2].startswith("| id |")

    def test_a_beat_that_names_an_anchor_and_a_place_shows_them(self, render: Render) -> None:
        lines = table_of(render())

        assert lines[0] == heading("anchor", "location_id")
        assert lines[2].endswith("| visual | Mist lies on flat water | harbour |")

    def test_a_table_where_only_some_beats_have_an_anchor_keeps_the_column_and_blanks_the_rest(
        self, render: Render
    ) -> None:
        lines = table_of(render({**NO_PLACES, "script.beats[1].anchor": None}))

        assert lines[0] == heading("anchor")
        assert lines[2].endswith("| visual | Mist lies on flat water |")
        assert lines[3].endswith("| visual |  |")

    def test_setups_and_acts_show_once_a_beat_holds_them(self, render: Render) -> None:
        lines = table_of(
            render(
                {
                    **SIX_COLUMNS,
                    "script.beats[0].act": 1,
                    "script.beats[0].plants": ["a locket", "a promise"],
                    "script.beats[1].pays_off": ["b1"],
                }
            )
        )

        assert lines[0] == heading("act", "plants", "pays_off")
        assert lines[2].endswith("| visual | 1 | a locket, a promise |  |")
        assert lines[3].endswith("| visual |  |  | b1 |")

    def test_a_column_nobody_fills_is_not_in_the_table(self, render: Render) -> None:
        assert table_of(render(SIX_COLUMNS))[0] == heading()

    def test_every_field_of_a_beat_has_a_column_when_all_are_filled(self, render: Render) -> None:
        edits: dict[str, object] = {
            "script.beats[0].act": 1,
            "script.beats[0].plants": ["a locket"],
            "script.beats[0].pays_off": ["b2"],
        }

        headings = [cell.strip() for cell in table_of(render(edits))[0].strip("|").split("|")]

        assert headings == [field.name for field in fields(Beat)]

    def test_seconds_are_written_as_the_package_has_them(self, render: Render) -> None:
        lines = table_of(
            render({"script.beats[0].end_s": 7.5, "script.beats[1].start_s": 7.5, **SIX_COLUMNS})
        )

        assert lines[2].startswith("| b1 | 0 | 7.5 |")
        assert lines[3].startswith("| b2 | 7.5 | 16 |")

    def test_a_pipe_or_a_line_break_in_a_beat_cannot_break_the_row(self, render: Render) -> None:
        lines = table_of(render({"script.beats[0].function": "hook | and\nsetup", **SIX_COLUMNS}))

        assert len(lines) == 4
        assert "| hook \\| and setup |" in lines[2]

    def test_a_footage_package_has_its_beats_too(self, render: Render) -> None:
        assert [line.split("|")[1].strip() for line in table_of(render(base="kitchen"))[2:]] == [
            "b1",
            "b2",
        ]

    def test_a_package_with_no_beats_says_none(self, render: Render) -> None:
        view = render({"script.beats": []})

        assert table_of(view) == []
        assert view.splitlines()[-1] == "None."
