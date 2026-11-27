"""What the drama section of the review page shows of a package: the film, its shots, sound,
assets, sketches and the findings that stand."""

from __future__ import annotations

from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from page_docs import FILM, ReadSection, RunPage, WriteFilm, shot_of
from page_docs import film as film  # the fixture
from page_docs import page_validator as page_validator  # the fixture
from page_docs import read_section as read_section  # the fixture
from page_docs import run_page as run_page  # the fixture
from page_docs import write_film as write_film  # the fixture
from review_cli_docs import PutJson
from review_cli_docs import put_json as put_json  # the fixture
from review_cli_docs import run_review as run_review  # the fixture
from review_cli_docs import shipped_review as shipped_review  # the fixture
from review_docs import review_registry as review_registry  # the fixture


class TestTheFilm:
    def test_the_section_keeps_its_contract(
        self, run_page: RunPage, read_section: ReadSection, page_validator: Draft202012Validator
    ) -> None:
        status, _, err = run_page()

        assert (status, err) == (0, "")
        assert list(page_validator.iter_errors(read_section())) == []

    def test_the_film_is_named_for_people_and_stamped_with_the_clock(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()

        section = read_section()
        del section["film"]["brief"]
        assert section["film"] == {
            "title": "Harbour Morning",
            "package_id": "harbour-morning",
            "mode": "generated",
            "runtime_s": 16,
            "aspect_ratio": "9:16",
            "resolution": "720p",
        }
        assert section["written_at"] == "2026-10-18T16:20:00Z"
        assert section["writer"].startswith("dramakit ")

    def test_beats_keep_their_place_and_what_changes_in_them(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(
            edits={"script.beats[0].act": 1, "script.beats[0].state_change": "The\n harbour wakes."}
        )

        assert read_section()["beats"][0] == {
            "id": "b1",
            "start_s": 0,
            "end_s": 8,
            "act": 1,
            "function": "hook",
            "text": "The harbour wakes.",
        }

    def test_the_brief_is_summed_up_without_its_blank_fields(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits={"brief.tone": "  ", "brief.idea": "A harbour\nwakes at dawn."})

        brief = read_section()["film"]["brief"]
        assert brief["idea"] == "A harbour wakes at dawn."
        assert "tone" not in brief
        assert set(brief) <= {"idea", "outcome", "audience", "platform", "language", "style_line"}


class TestShots:
    def test_shots_play_in_order_one_after_another(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()

        placed = [(shot["id"], shot["start_s"], shot["end_s"]) for shot in read_section()["shots"]]
        assert placed == [("s01", 0, 4), ("s02", 4, 8), ("s03", 8, 12), ("s04", 12, 16)]

    def test_a_card_says_what_the_shot_shows_and_is_made_from(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()

        card = shot_of(read_section(), "s02")
        assert card["track"] == "V1"
        assert card["camera"] == {"size": "medium", "angle": "eye level", "movement": "static"}
        assert card["characters"] == ["fisherman"]
        assert card["location"] == "harbour"
        assert card["refs"] == ["harbour-plate", "fisherman-ref"]
        assert "line" not in card
        assert "window" not in card

    def test_the_spoken_line_goes_on_its_shot_with_the_speaker(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()

        line = {"text": "The harbour wakes before the town does.", "speaker": "narrator"}
        assert shot_of(read_section(), "s01")["line"] == line

    def test_an_insert_rides_over_its_anchor_on_the_second_track(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits={"shots[3].insert_over": "s02", "shots[3].at_s": 1, "shots[3].planned_s": 2})

        card = shot_of(read_section(), "s04")
        assert (card["track"], card["insert_over"]) == ("V2", "s02")
        assert (card["start_s"], card["end_s"]) == (5, 7)

    def test_an_insert_with_no_anchor_is_left_off_and_said(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        status, _, _ = run_page(edits={"shots[3].insert_over": "s99"})

        section = read_section()
        assert status == 0
        assert [shot["id"] for shot in section["shots"]] == ["s01", "s02", "s03"]
        assert section["needs"][-1]["text"] == (
            "Shot s04 is left off the page: it is anchored to s99, which is no shot of the package."
        )

    def test_a_shot_that_shows_another_take_names_it_with_the_stretch(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits={"shots[3].take_from": "s03", "shots[3].in_s": 1, "shots[3].out_s": 3})

        assert shot_of(read_section(), "s04")["window"] == {"from": "s03", "in_s": 1, "out_s": 3}

    def test_text_keeps_its_own_characters(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits={"shots[0].action": "Туман над  водой\nи лодки."})

        assert shot_of(read_section(), "s01")["text"] == "Туман над водой и лодки."

    def test_a_shot_with_no_action_says_so(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits={"shots[0].action": None})

        assert shot_of(read_section(), "s01")["text"] == "No action is written for this shot."


class TestSketches:
    @pytest.fixture
    def sketches(self, film: Path) -> Path:
        folder = film / "review" / "sketches"
        folder.mkdir(parents=True)
        return folder

    def test_the_newest_attempt_of_a_shot_is_shown(
        self, run_page: RunPage, read_section: ReadSection, sketches: Path
    ) -> None:
        for name in ("s01-t1.png", "s01-t10.jpg", "s01-t2.png", "s02-t1.webp"):
            (sketches / name).write_bytes(b"picture")

        run_page()

        section = read_section()
        assert shot_of(section, "s01")["sketch"] == "sketches/s01-t10.jpg"
        assert shot_of(section, "s02")["sketch"] == "sketches/s02-t1.webp"
        assert "sketch" not in shot_of(section, "s03")

    @pytest.mark.parametrize("name", ["s03.png", "s03-t0.png", "s03-t1.gif", "notes-s03-t1"])
    def test_a_file_not_named_as_an_attempt_is_no_sketch(
        self, run_page: RunPage, read_section: ReadSection, sketches: Path, name: str
    ) -> None:
        (sketches / name).write_bytes(b"picture")

        run_page()

        assert "sketch" not in shot_of(read_section(), "s03")


class TestSound:
    def test_a_line_starts_with_its_shot_and_lasts_its_length(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()

        [speech] = [cue for cue in read_section()["audio"] if cue["kind"] == "speech"]
        assert speech == {
            "id": "narration_s01",
            "kind": "speech",
            "label": "narrator: The harbour wakes before the town does.",
            "start_s": 0,
            "end_s": 3.2,
        }

    def test_a_measured_line_lasts_as_long_as_its_voiced_file(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits={"narration[0].measured_duration_s": 2.6})

        [speech] = [cue for cue in read_section()["audio"] if cue["kind"] == "speech"]
        assert (speech["start_s"], speech["end_s"]) == (0, 2.6)

    def test_lines_of_one_shot_follow_one_another_and_end_with_it(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        second = {
            "id": "narration_s01b",
            "shot_id": "s01",
            "text": "Nobody is up yet.",
            "delivery_mode": "voice_over",
        }
        run_page(edits={"narration": lambda lines: [*lines, second]})

        spoken = [
            (cue["id"], cue["start_s"], cue["end_s"])
            for cue in read_section()["audio"]
            if cue["kind"] == "speech"
        ]
        assert spoken == [("narration_s01", 0, 3.2), ("narration_s01b", 3.2, 4)]

    def test_the_music_bed_spans_its_range(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()

        [music] = [cue for cue in read_section()["audio"] if cue["kind"] == "music"]
        assert (music["label"], music["start_s"], music["end_s"]) == (
            "slow acoustic morning bed under the whole piece",
            0,
            16,
        )

    def test_a_cue_without_a_range_sounds_under_its_shot(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits={"audio_cues[0].range_s": None, "audio_cues[0].shot_id": "s03"})

        [music] = [cue for cue in read_section()["audio"] if cue["kind"] == "music"]
        assert (music["start_s"], music["end_s"]) == (8, 12)

    def test_a_song_section_ends_where_the_next_begins(
        self, run_page: RunPage, read_section: ReadSection, film: Path
    ) -> None:
        song = {
            "file": "song.wav",
            "length_s": 20,
            "bpm": 120,
            "sections": [
                {"name": "intro", "start_s": 0, "silent": True},
                {"name": "verse", "start_s": 2},
            ],
        }

        run_page(edits={"brief.song": song})

        assert read_section()["song"] == {
            "length_s": 20,
            "sections": [
                {"name": "intro", "start_s": 0, "end_s": 2, "silent": True},
                {"name": "verse", "start_s": 2, "end_s": 20, "silent": False},
            ],
            "bpm": 120,
            "beats_per_bar": 4,
        }


class TestAssets:
    def test_an_asset_lists_the_shots_that_show_its_subject(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page()

        used = {asset["id"]: asset["used_by"] for asset in read_section()["assets"]}
        assert used["harbour-plate"] == ["s01", "s02", "s03", "s04"]
        assert used["fisherman-ref"] == ["s02", "s03"]

    def test_a_file_is_linked_only_once_it_is_on_disk(
        self, run_page: RunPage, read_section: ReadSection, write_film: WriteFilm, film: Path
    ) -> None:
        package = write_film({"assets[0].file": f"{FILM}/media/plates/harbour-plate-t1.png"})
        run_page(package=package)
        assert "file" not in read_section()["assets"][0]

        plate = film / "media" / "plates" / "harbour-plate-t1.png"
        plate.parent.mkdir(parents=True)
        plate.write_bytes(b"picture")
        run_page(package=package)

        assert read_section()["assets"][0]["file"] == "../media/plates/harbour-plate-t1.png"


class TestFindings:
    def test_a_check_finding_is_a_need_and_a_badge_on_its_shot(
        self, run_page: RunPage, read_section: ReadSection, put_json: PutJson
    ) -> None:
        found = {
            "rule": "SHT-012",
            "severity": "warning",
            "message": "Keep one coat.",
            "path": "shots[1].action",
        }
        check = put_json("check.json", {"findings": [found]})

        run_page("--check", check)

        section = read_section()
        assert section["needs"] == [
            {
                "level": "warning",
                "text": "Keep one coat.",
                "rule": "SHT-012",
                "shot": "s02",
                "where": "shots[1].action",
            }
        ]
        assert shot_of(section, "s02")["findings"] == [
            {"rule": "SHT-012", "level": "warning", "text": "Keep one coat."}
        ]

    def test_a_finding_on_a_line_lands_on_the_shot_of_the_line(
        self, run_page: RunPage, read_section: ReadSection, put_json: PutJson
    ) -> None:
        found = {
            "rule": "AUD-001",
            "severity": "info",
            "message": "Short.",
            "path": "narration[0].text",
        }
        check = put_json("check.json", {"findings": [found]})

        run_page("--check", check)

        assert shot_of(read_section(), "s01")["findings"] == [
            {"rule": "AUD-001", "level": "note", "text": "Short."}
        ]

    def test_needs_come_most_serious_first(
        self, run_page: RunPage, read_section: ReadSection, put_json: PutJson
    ) -> None:
        levels = ["info", "error", "warning", "error"]
        findings = [
            {"rule": f"R-{n}", "severity": level, "message": f"m{n}"}
            for n, level in enumerate(levels)
        ]
        check = put_json("check.json", {"findings": findings})

        run_page("--check", check)

        shown = [(need["rule"], need["level"]) for need in read_section()["needs"]]
        assert shown == [("R-1", "error"), ("R-3", "error"), ("R-2", "warning"), ("R-0", "note")]

    def test_a_waived_or_contradicted_finding_is_settled(
        self, run_page: RunPage, read_section: ReadSection, put_json: PutJson
    ) -> None:
        settled = [
            {"rule": "R-1", "severity": "error", "message": "m", "status": "contradicted"},
            {
                "rule": "R-2",
                "severity": "error",
                "message": "m",
                "waiver": {"reason": "r", "on": "2026-10-18"},
            },
        ]
        check = put_json("check.json", {"findings": settled})

        # The harbour tail holds one waived finding of its own.
        run_page("--check", check)

        assert read_section()["needs"] == []

    def test_a_finding_recorded_and_checked_again_is_shown_once(
        self, run_page: RunPage, read_section: ReadSection, put_json: PutJson
    ) -> None:
        found = {
            "rule": "SHT-011",
            "severity": "warning",
            "message": "Same length.",
            "path": "shots",
        }
        check = put_json("check.json", {"findings": [found]})

        run_page("--check", check, edits={"tail.findings": [found]})

        assert [need["rule"] for need in read_section()["needs"]] == ["SHT-011"]

    def test_a_path_past_the_end_of_its_list_points_to_no_shot(
        self, run_page: RunPage, read_section: ReadSection, put_json: PutJson
    ) -> None:
        found = {"rule": "R-1", "severity": "warning", "message": "m", "path": "shots[9].action"}
        check = put_json("check.json", {"findings": [found]})

        run_page("--check", check)

        assert "shot" not in read_section()["needs"][0]


EPISODE = {
    "brief.series": {
        "series_id": "last-ferry",
        "episode": 3,
        "bible": "../series/bible.json",
        "story_time": {"start": {"day": 3}, "end": {"day": 3, "order": 2}},
        "bible_sha": "a" * 64,
    }
}
GONE = {
    "rule": "CAN-001",
    "severity": "error",
    "message": "Bo has left the series and is cast.",
    "path": "characters[1]",
    "status": "verified",
    "suggested_fix": "Take Bo out.",
}
VOICE = {
    "rule": "CAN-012",
    "severity": "warning",
    "message": "Vera says Noor's catchphrase.",
    "path": "harbour-morning.fountain:7",
    "status": "unverified",
}


class TestCanon:
    def test_an_episode_lists_its_canon_findings_by_kind_and_as_needs(
        self,
        run_page: RunPage,
        read_section: ReadSection,
        put_json: PutJson,
        page_validator: Draft202012Validator,
    ) -> None:
        other = {"rule": "SHT-012", "severity": "warning", "message": "Keep one coat."}
        check = put_json("check.json", {"findings": [VOICE, GONE, other]})

        status, _, err = run_page("--check", check, edits=EPISODE)

        section = read_section()
        assert (status, err) == (0, "")
        assert section["canon"] == [
            {
                "rule": "CAN-001",
                "kind": "scripted",
                "level": "error",
                "text": "Bo has left the series and is cast.",
                "path": "characters[1]",
                "fix": "Take Bo out.",
            },
            {
                "rule": "CAN-012",
                "kind": "judged",
                "level": "warning",
                "text": "Vera says Noor's catchphrase.",
                "path": "harbour-morning.fountain:7",
            },
        ]
        assert [need["rule"] for need in section["needs"]] == ["CAN-001", "CAN-012", "SHT-012"]
        assert list(page_validator.iter_errors(section)) == []

    def test_an_episode_that_breaks_no_canon_has_an_empty_list(
        self, run_page: RunPage, read_section: ReadSection
    ) -> None:
        run_page(edits=EPISODE)

        assert read_section()["canon"] == []

    def test_a_piece_that_is_no_episode_has_none(
        self, run_page: RunPage, read_section: ReadSection, put_json: PutJson
    ) -> None:
        run_page("--check", put_json("check.json", {"findings": [GONE]}))

        assert "canon" not in read_section()
