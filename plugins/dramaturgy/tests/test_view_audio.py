"""The audio view: the sound plan by shot, the voiced lines, the cues and the overlays."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import fields

import pytest
from dramakit.package import AudioCue, Overlay
from dramakit.view_audio import audio_view
from dramakit.view_part import ViewPart
from fixtures_package import MakeSubject
from view_docs import headings_of, notes_in, rows_of, sections, table_in

Render = Callable[..., str]
Rows = Callable[..., list[dict[str, str]]]

NO_SOUND: Mapping[str, object] = {"narration": [], "audio_cues": [], "overlays": []}
SECOND_CUE: dict[str, object] = {
    "id": "cue_wind",
    "kind": "sfx",
    "shot_id": "s01",
    "intent": "wind in the rigging",
    "source": "library",
}


@pytest.fixture
def render(make_subject: MakeSubject) -> Render:
    """The audio view of the example after edits to the document; `script` replaces its script."""

    def run(
        edits: Mapping[str, object] | None = None,
        *,
        base: str = "harbour",
        script: str | None = None,
    ) -> str:
        return audio_view(make_subject(edits, base=base, script=script))

    return run


def reader(render: Render, name: str) -> Rows:
    """Reads the rows of the table under a heading of the view the edits give."""

    def rows(edits: Mapping[str, object] | None = None, **more: str) -> list[dict[str, str]]:
        return rows_of(sections(render(edits, **more))[name])

    return rows


@pytest.fixture
def plan(render: Render) -> Rows:
    return reader(render, "Sound plan")


@pytest.fixture
def cues(render: Render) -> Rows:
    return reader(render, "Cues")


@pytest.fixture
def overlays(render: Render) -> Rows:
    return reader(render, "Overlays")


@pytest.fixture
def needs(render: Render) -> Rows:
    return reader(render, "Fill needs")


LONG_LINE = {"narration[0].est_duration_s": 6.5}


class TestHead:
    def test_the_view_begins_with_its_mark_and_names_the_package(self, render: Render) -> None:
        assert render().splitlines()[:2] == [ViewPart.AUDIO.mark, "# harbour-morning: audio"]

    def test_the_sections_are_the_plan_the_voice_the_fill_needs_the_cues_and_the_overlays(
        self, render: Render
    ) -> None:
        assert list(sections(render())) == [
            "Sound plan",
            "Voiced lines",
            "Fill needs",
            "Cues",
            "Overlays",
        ]

    def test_the_summary_counts_what_the_package_holds(self, render: Render) -> None:
        assert render().splitlines()[3] == "Wordless: no. 1 voiced line, 1 cue, 1 overlay."

    def test_a_package_with_no_sound_counts_none_of_it(self, render: Render) -> None:
        assert render(NO_SOUND).splitlines()[3] == (
            "Wordless: no. 0 voiced lines, 0 cues, 0 overlays."
        )

    def test_a_wordless_brief_says_so(self, render: Render) -> None:
        assert (
            render({**NO_SOUND, "brief.wordless": True})
            .splitlines()[3]
            .startswith("Wordless: yes.")
        )


class TestSoundPlan:
    def test_each_shot_is_a_row_with_the_second_it_starts_at_and_how_long_it_runs(
        self, plan: Rows
    ) -> None:
        found = [(row["Shot"], row["Starts"], row["Runs"], row["Sound"]) for row in plan()]

        assert found == [
            ("s01", "0 s", "4 s", "ambience"),
            ("s02", "4 s", "4 s", "ambience"),
            ("s03", "8 s", "4 s", "none"),
            ("s04", "12 s", "4 s", "ambience"),
        ]

    def test_the_shots_play_in_their_order_and_not_the_order_of_the_list(self, plan: Rows) -> None:
        found = plan({"shots[0].order": 2, "shots[1].order": 1, "shots[1].planned_s": 6})

        assert [(row["Shot"], row["Starts"]) for row in found[:2]] == [
            ("s02", "0 s"),
            ("s01", "6 s"),
        ]

    def test_the_voiced_line_sits_on_its_shot_with_its_speaker_mode_and_written_seconds(
        self, plan: Rows
    ) -> None:
        found = plan()

        assert found[0]["Voiced line"] == "narration_s01 (narrator, voice_over, 3.2 s)"
        assert [row["Voiced line"] for row in found[1:]] == ["", "", ""]

    def test_a_measured_line_shows_the_seconds_of_its_voiced_file(self, plan: Rows) -> None:
        found = plan({"narration[0].measured_duration_s": 2.9})

        assert found[0]["Voiced line"] == "narration_s01 (narrator, voice_over, 2.9 s)"

    def test_a_line_with_nothing_else_to_say_is_just_its_id_and_mode(self, plan: Rows) -> None:
        edits = {"narration[0].speaker_ref": None, "narration[0].est_duration_s": None}

        assert plan(edits)[0]["Voiced line"] == "narration_s01 (voice_over)"

    def test_a_cue_with_a_range_sits_on_the_shot_that_plays_when_it_starts(
        self, plan: Rows
    ) -> None:
        found = plan(
            {"audio_cues[0].range_s": {"start_s": 8, "end_s": 16}, "audio_cues[0].shot_id": None}
        )

        assert [row["Cues"] for row in found] == [
            "",
            "",
            "cue_bed (music, generate, 8 to 16 s)",
            "",
        ]

    def test_a_cue_that_names_a_shot_sits_on_it_and_the_range_is_shown_too(
        self, plan: Rows
    ) -> None:
        found = plan({"audio_cues[0].shot_id": "s02"})

        assert found[1]["Cues"] == "cue_bed (music, generate, 0 to 16 s)"
        assert found[0]["Cues"] == ""

    def test_two_cues_on_one_shot_are_joined(self, plan: Rows) -> None:
        found = plan({"audio_cues": lambda old: [*old, SECOND_CUE]})

        assert found[0]["Cues"] == "cue_bed (music, generate, 0 to 16 s); cue_wind (sfx, library)"

    def test_an_overlay_sits_on_its_shot(self, plan: Rows) -> None:
        assert plan()[0]["Overlays"] == "line_s01 (caption)"

    def test_an_overlay_with_a_range_sits_where_it_starts(self, plan: Rows) -> None:
        found = plan(base="kitchen")

        assert [row["Overlays"] for row in found] == [
            "label_f01 (on_screen_text)",
            "",
            "",
            "end_card (title, 13 to 15 s)",
        ]

    def test_a_cue_on_a_shot_that_is_not_there_is_left_out_of_the_plan_but_not_of_the_cues(
        self, render: Render
    ) -> None:
        found = sections(render({"audio_cues[0].shot_id": "s99"}))

        assert "Cues" not in headings_of(table_in(found["Sound plan"]))
        assert rows_of(found["Cues"])[0]["shot_id"] == "s99"

    def test_a_column_nobody_fills_is_left_out(self, render: Render) -> None:
        headings = headings_of(table_in(sections(render(NO_SOUND))["Sound plan"]))

        assert headings == ["Shot", "Starts", "Runs", "Sound"]

    def test_a_package_with_no_shot_says_none(self, render: Render) -> None:
        assert sections(render({"shots": []}))["Sound plan"] == ["None."]


class TestCues:
    def test_a_cue_is_a_row_with_the_fields_it_holds(self, cues: Rows) -> None:
        # The example's bed is 1 in both numbers, so one is moved to tell the columns apart.
        assert cues({"audio_cues[0].intensity": 2}) == [
            {
                "id": "cue_bed",
                "kind": "music",
                "range_s": "0 to 16 s",
                "intent": "slow acoustic morning bed under the whole piece",
                "intensity": "2",
                "duck_priority": "1",
                "source": "generate",
            }
        ]

    def test_a_cue_on_a_shot_shows_the_shot(self, cues: Rows) -> None:
        found = cues(base="kitchen")

        assert (found[0]["id"], found[0]["shot_id"], found[0]["range_s"]) == (
            "cue_crash",
            "f01",
            "",
        )

    def test_every_field_of_a_cue_is_a_column_when_it_is_filled(self, render: Render) -> None:
        edits = {
            "audio_cues[0].shot_id": "s01",
            "audio_cues[0].file": "bed.wav",
            "audio_cues[0].bed": "harbour",
            "audio_cues[0].library_id": "harbour-theme",
        }

        headings = headings_of(table_in(sections(render(edits))["Cues"]))

        assert headings == [field.name for field in fields(AudioCue)]

    def test_the_file_of_a_supplied_cue_is_shown_beside_its_source(self, cues: Rows) -> None:
        edits = {"audio_cues[0].source": "user", "audio_cues[0].file": "audio/morning bed.wav"}

        [row] = cues(edits)

        assert (row["source"], row["file"]) == ("user", "audio/morning bed.wav")

    def test_a_cue_with_no_file_has_no_file_column(self, render: Render) -> None:
        headings = headings_of(table_in(sections(render())["Cues"]))

        assert "file" not in headings

    def test_a_package_with_no_cue_says_none(self, render: Render) -> None:
        assert sections(render({"audio_cues": []}))["Cues"] == ["None."]


class TestOverlays:
    def test_a_caption_of_a_line_shows_as_long_as_the_voice_and_its_speed_is_given(
        self, overlays: Rows
    ) -> None:
        assert overlays() == [
            {
                "id": "line_s01",
                "kind": "caption",
                "text": "The harbour wakes before the town does.",
                "shot_id": "s01",
                "rendered_in": "post",
                "Characters": "39",
                "Seconds shown": "3.2",
                "Characters a second": "12.2",
            }
        ]

    def test_a_title_with_a_range_shows_for_the_range(self, overlays: Rows) -> None:
        found = overlays(base="kitchen")

        assert found[0]["id"] == "end_card"
        assert (found[0]["Seconds shown"], found[0]["Characters a second"]) == ("2", "11.0")

    def test_an_overlay_on_a_shot_with_no_range_shows_as_long_as_the_shot(
        self, overlays: Rows
    ) -> None:
        found = overlays(base="kitchen")

        assert (found[1]["id"], found[1]["Seconds shown"]) == ("label_f01", "5")

    def test_the_fastest_caption_is_named_under_the_table(self, render: Render) -> None:
        notes = notes_in(sections(render())["Overlays"])

        assert notes == ["Fastest caption: 12.2 characters a second on line_s01."]

    def test_no_caption_means_no_fastest_caption(self, render: Render) -> None:
        assert notes_in(sections(render(base="kitchen"))["Overlays"]) == []

    def test_an_overlay_that_shows_for_no_time_has_no_speed(self, overlays: Rows) -> None:
        edits = {"overlays[0].kind": "title", "overlays[0].range_s": {"start_s": 5, "end_s": 5}}

        found = overlays(edits)[0]

        assert found["Seconds shown"] == "0"
        assert "Characters a second" not in found

    def test_an_overlay_on_a_shot_that_is_not_there_has_no_time(self, overlays: Rows) -> None:
        found = overlays({"overlays[0].shot_id": "s99"})[0]

        assert "Seconds shown" not in found
        assert "Characters a second" not in found

    def test_every_field_of_an_overlay_is_a_column_when_it_is_filled(self, render: Render) -> None:
        edits = {
            "overlays": [
                {
                    "id": "title",
                    "kind": "title",
                    "text": "Harbour",
                    "shot_id": "s01",
                    "range_s": {"start_s": 0, "end_s": 3},
                    "rendered_in": "post",
                    "template": {"library_id": "harbour-title", "fields": {"place": "Quay"}},
                },
                {
                    "id": "mark",
                    "kind": "logo",
                    "range_s": {"start_s": 0, "end_s": 3},
                    "logo": {
                        "library_id": "harbour-logo",
                        "position": "top_left",
                        "size": 0.2,
                        "fade": {"in_s": 0.5, "out_s": 0.5},
                    },
                },
                {
                    "id": "terms",
                    "kind": "legal",
                    "legal_id": "terms",
                    "shot_id": "s01",
                    "version": "v6",
                },
            ]
        }

        headings = headings_of(table_in(sections(render(edits))["Overlays"]))

        assert set(headings) >= {field.name for field in fields(Overlay)}

    def test_a_package_with_no_overlay_says_none(self, render: Render) -> None:
        assert sections(render({"overlays": []}))["Overlays"] == ["None."]


class TestFillNeeds:
    def test_a_line_that_fits_its_shot_needs_no_fill(self, render: Render) -> None:
        assert sections(render())["Fill needs"] == ["None."]

    def test_a_line_that_outlasts_its_shot_names_the_seconds_missing_and_its_text(
        self, needs: Rows
    ) -> None:
        assert needs(LONG_LINE) == [
            {
                "Line": "narration_s01",
                "Shot": "s01",
                "Picture": "4 s",
                "Voice": "6.5 s",
                "Missing": "2.5 s",
                "Voiced text": "[calm] The harbour wakes before the town does.",
            }
        ]

    def test_a_measured_voice_sets_the_need_over_its_estimate(self, needs: Rows) -> None:
        rows = needs({**LONG_LINE, "narration[0].measured_duration_s": 5})

        assert [(row["Voice"], row["Missing"]) for row in rows] == [("5 s", "1 s")]

    def test_a_measured_voice_that_fits_its_shot_needs_no_fill(self, render: Render) -> None:
        fits = {**LONG_LINE, "narration[0].measured_duration_s": 3.8}

        assert sections(render(fits))["Fill needs"] == ["None."]

    def test_a_fill_shot_after_it_takes_its_seconds_off_the_need(self, needs: Rows) -> None:
        fill = {"shots[1].fills": {"after": "s01", "kind": "continue", "seconds": 1.5}}

        rows = needs({**LONG_LINE, **fill})

        assert [(row["Filled"], row["Missing"]) for row in rows] == [("1.5 s", "1 s")]

    def test_a_need_that_is_covered_is_not_listed(self, render: Render) -> None:
        fill = {"shots[1].fills": {"after": "s01", "kind": "continue", "seconds": 2.5}}

        assert sections(render({**LONG_LINE, **fill}))["Fill needs"] == ["None."]

    def test_the_view_says_that_a_hold_a_slow_down_or_a_push_in_is_no_fill(
        self, render: Render
    ) -> None:
        body = sections(render(LONG_LINE))["Fill needs"]

        assert any("not a fill" in line and "push-in" in line for line in body)

    def test_a_line_with_no_written_duration_is_counted_at_the_pace_of_the_brief(
        self, needs: Rows
    ) -> None:
        long_text = " ".join(["word"] * 30)
        rows = needs(
            {
                "narration[0].est_duration_s": None,
                "narration[0].text": long_text,
                "narration[0].tts_text": None,
            }
        )

        assert [row["Line"] for row in rows] == ["narration_s01"]
        assert float(rows[0]["Voice"].removesuffix(" s")) > 4

    def test_with_no_voice_profile_a_line_with_no_written_duration_is_said_to_be_uncounted(
        self, render: Render
    ) -> None:
        edits = {"brief.voice_profile": None, "narration[0].est_duration_s": None}

        body = sections(render(edits))["Fill needs"]

        assert body[0] == "None."
        assert (
            "- A line with no written duration is not counted: the brief names no voice profile."
            in body
        )
