"""The pilot fixture: a three-episode micro-drama whose draft starts a series and whose e03 plant
changes one shot against one rule."""

from __future__ import annotations

import io
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dramakit.app import build_command_line
from dramakit.cli import EXIT_OK
from dramakit.series_loader import load_bible

PILOT = Path(__file__).parent / "fixtures" / "series_pilot"
PROFILES = Path(__file__).parents[1] / "data" / "profiles"
NOW = datetime(2026, 11, 6, 9, 0, tzinfo=UTC)
# A row of a shot table; the formatter pads the cells to the widest of each column.
SHOT_ROW = re.compile(r"^\| (s\d{2}) +\|[^|]+\|[^|]+\| (.+?) +\|$", re.MULTILINE)


def draft() -> dict[str, Any]:
    found: dict[str, Any] = json.loads((PILOT / "draft.json").read_text(encoding="utf-8"))
    return found


def shots_of(note: str) -> dict[str, str]:
    """The shots of an episode note's table, by id, with what each shows."""
    return dict(SHOT_ROW.findall((PILOT / note).read_text(encoding="utf-8")))


class TestPilot:
    def test_the_draft_starts_a_series_of_three_planned_episodes(self, tmp_path: Path) -> None:
        out, err = io.StringIO(), io.StringIO()
        argv = ["series", "init", str(tmp_path), "--from", str(PILOT / "draft.json")]
        argv += ["--words", "Start the pilot."]

        status = build_command_line(now=lambda: NOW, only="series").run(argv, out, err)

        assert (status, err.getvalue()) == (EXIT_OK, "")
        bible = load_bible(tmp_path / "series" / "bible.json")
        assert [(each.number, each.status.value) for each in bible.episodes] == [
            (1, "planned"),
            (2, "planned"),
            (3, "planned"),
        ]

    def test_each_note_plans_thirty_to_forty_five_seconds(self) -> None:
        for note in ("e01.md", "e02.md", "e03.md"):
            length = re.search(r"Length: (\d+) s", (PILOT / note).read_text(encoding="utf-8"))
            assert length is not None
            assert 30 <= int(length.group(1)) <= 45

    def test_each_cast_member_has_a_voice_the_voice_profile_can_speak(self) -> None:
        for member in draft()["cast"]:
            assert member["voice"]["profile"].startswith("eleven_v3@")
            assert member["voice"]["voice_id"], member["id"]

    def test_a_character_whose_back_is_to_the_camera_has_a_silhouette_hook(self) -> None:
        hooked = {member["id"] for member in draft()["cast"] if member.get("silhouette_hook")}
        assert {"ada", "tom"} <= hooked

    def test_the_resolution_is_one_the_video_model_makes(self) -> None:
        profile = json.loads((PROFILES / "h3-max.json").read_text(encoding="utf-8"))
        assert draft()["format"]["resolution"] in profile["facts"]["resolutions"]["value"]

    def test_the_log_is_seen_in_the_shot_that_puts_the_name_in_it(self) -> None:
        assert "log" in shots_of("e01.md")["s03"]

    def test_the_places_of_e03_are_those_its_table_gives_and_its_note_lists(self) -> None:
        note = (PILOT / "e03.md").read_text(encoding="utf-8")
        table = dict(re.findall(r"^\| (s\d{2}) +\| ([a-z-]+) +\|", note, re.MULTILINE))
        listed = re.search(r"Places: (.+)\.", note)
        assert listed is not None
        assert dict(each.split(" ") for each in listed.group(1).split(", ")) == table

    def test_the_plant_names_one_shot_of_e03_and_one_rule(self) -> None:
        plant = json.loads((PILOT / "plant.json").read_text(encoding="utf-8"))
        shots = shots_of(f"e{plant['episode']:02d}.md")

        assert re.fullmatch(r"CAN-\d{3}", plant["rule"])
        assert plant["shot"] in shots
        assert shots[plant["shot"]] == plant["clean"]
