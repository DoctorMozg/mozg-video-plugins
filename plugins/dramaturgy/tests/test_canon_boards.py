"""Canon boards built from the shipped plants on a synthetic copy of the base: the pilot's third
episode made through the series commands. The clean copy keeps every scripted canon rule and
passes the export gate once a canon round is faked; each plant changes only what it names; the
scripted plant breaks CAN-001 and closes the gate."""

from __future__ import annotations

import hashlib
import io
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from document_edits import Json, edited
from dramakit.app import build_command_line
from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.package import StorySpan, StoryTime
from dramakit.series_cast import cast_episode
from dramakit.series_open import Opening, open_episode
from dramakit.series_write import Approval, write_bible
from judge_scoring import Plant, PlantKind
from live_claude.canon_boards import (
    BASE_VARIABLE,
    PLANTS,
    Board,
    BoardError,
    CanonPlant,
    ScriptEdit,
    base_from_environment,
    build_boards,
    load_plants,
)

PILOT = Path(__file__).parent / "fixtures" / "series_pilot"
EXAMPLE = Path(__file__).parents[3] / "contracts" / "production-package" / "examples"
NOW = datetime(2026, 11, 6, 9, 0, tzinfo=UTC)
SCRIPT_FILE = "one-lamp.fountain"
# The third episode as its note has it: four shots, each the place, the cast and what is seen.
SHOTS = (
    ("s01", "Ada comes up the stair; the raincoat on its hook."),
    ("s02", 'She lights the lamp: "Lamp first."'),
    ("s03", "Ada alone on the gallery, reading his last entry in the log aloud."),
    ("s04", "Close on the log as she writes his name in ink."),
)
SCRIPT = """INT. LIGHTHOUSE LAMP ROOM - DUSK

Ada comes up the stair; the raincoat on its hook.

She lights the lamp.

ADA
Lamp first.

EXT. LIGHTHOUSE GALLERY - DUSK

Ada alone on the gallery, reading his last entry in the log aloud.

Close on the log as she writes his name in ink.
"""
# What e02 made canon: the storm soaks Ada, and Tom leaves at the dawn of day 3.
AFTER_E02: dict[str, object] = {
    "cast[0].states": lambda states: [
        *states,
        {
            "id": "soaked",
            "from_story_time": {"day": 2, "order": 2},
            "episode": 2,
            "parent": "base",
            "changes": {"hair": "wet and plastered flat", "outfit": "the jumper soaked dark"},
            "reason": "The storm soaked her when she shut the gallery door.",
        },
    ],
    "cast[1].status": [
        {"status": "active", "from_story_time": {"day": 1}},
        {"status": "exited", "from_story_time": {"day": 3}, "episode": 2, "fact": "tom-leaves"},
    ],
    "facts": [
        {
            "id": "tom-leaves",
            "subject": "Tom",
            "subject_id": "tom",
            "kind": "exited",
            "value": "Tom leaves with the supply boat at dawn, his raincoat left on the hook.",
            "story_time": {"day": 3},
            "source": "episode",
            "episode": 2,
        }
    ],
}

Built = Callable[..., dict[str, Board]]


def approval(command: str) -> Approval:
    return Approval(command=command, words="Yes.", at=NOW)


def episode_body(document: Json) -> Json:
    """The harbour example's parts, rewritten as the third episode, under the brief `series open`
    wrote; the cast, places and props come from `series cast` after."""
    example = json.loads((EXAMPLE / "harbour-morning.json").read_text(encoding="utf-8"))
    beats = [
        ("b1", 0, 15, "hook", "lamp-room", "Ada comes up the stair"),
        ("b2", 15, 30, "ending", "gallery", "Ada alone on the gallery"),
    ]
    shots = [
        edited(
            shot,
            {
                "action": action,
                "planned_s": 8 if order % 2 else 7,
                "characters": ["ada"],
                "staging": {
                    "camera_side": "a",
                    "subjects": [{"id": "ada", "screen": "left", "facing": "right"}],
                },
                "props": ["logbook"] if shot_id == "s04" else None,
            },
        )
        for order, (shot, (shot_id, action)) in enumerate(zip(example["shots"], SHOTS, strict=True))
    ]
    return {
        **document,
        "brief": {
            **example["brief"],
            "runtime_s": 30,
            "idea": "The first night the keeper lights the lamp without the apprentice.",
            "outcome": "The viewer should feel the empty place beside her.",
            "tone": "quiet, tender",
            # The generator the pilot was made with; the bible's 768p is a tier it makes.
            "generator_profile": "h3-max@1",
            **document["brief"],
        },
        "script": {
            **example["script"],
            "file": SCRIPT_FILE,
            "beats": [
                {
                    "id": beat,
                    "start_s": start,
                    "end_s": end,
                    "function": function,
                    "state_change": "the lamp room becomes hers alone",
                    "carried_by": "visual",
                    "anchor": anchor,
                    "location_id": place,
                }
                for beat, start, end, function, place, anchor in beats
            ],
            "facts": [
                {
                    "id": "f1",
                    "beat_id": "b1",
                    "subject": "Ada",
                    "subject_id": "ada",
                    "kind": "at",
                    "value": "Ada is in the lamp room",
                }
            ],
        },
        "characters": [],
        "locations": [],
        "props": [],
        "assets": [],
        "scenes": [
            {
                "id": "sc1",
                "title": "Lamp",
                "location_id": "lamp-room",
                "beat_ids": ["b1"],
                "duration_s": 15,
            },
            {
                "id": "sc2",
                "title": "Gallery",
                "location_id": "gallery",
                "beat_ids": ["b2"],
                "duration_s": 15,
            },
        ],
        "shots": shots,
        "narration": [],
        "audio_cues": example["audio_cues"],
        "overlays": example["overlays"],
        "tail": {"findings": [], "provenance": example["tail"]["provenance"]},
    }


@pytest.fixture
def base(tmp_path: Path) -> Path:
    """The package of the pilot's third episode, made as the series commands make it: the draft
    started, e02's canon written, e03 opened and cast; the cast leaves the gone apprentice out."""
    bible = tmp_path / "pilot" / "series" / "bible.json"
    argv = ["series", "init", str(bible.parent.parent), "--from", str(PILOT / "draft.json")]
    status = build_command_line(now=lambda: NOW, only="series").run(
        [*argv, "--words", "Start the pilot."], io.StringIO(), io.StringIO()
    )
    assert status == EXIT_OK
    document = json.loads(bible.read_text(encoding="utf-8"))
    write_bible(bible, edited(document, AFTER_E02), approval("dramakit series close 2"))
    span = StorySpan(start=StoryTime(day=3, order=1), end=StoryTime(day=3, order=1))
    opened = open_episode(bible, Opening(number=3, span=span), approval("dramakit series open 3"))
    package = opened.package
    (package.parent / SCRIPT_FILE).write_text(SCRIPT, encoding="utf-8")
    body = episode_body(json.loads(package.read_text(encoding="utf-8")))
    data = SCRIPT.encode()
    body["script"]["sha256"] = hashlib.sha256(data).hexdigest()
    package.write_text(json.dumps(body, indent=2), encoding="utf-8")
    cast_episode(package)
    return package


@pytest.fixture
def built(base: Path, tmp_path: Path) -> Built:
    def build(plants: tuple[CanonPlant, ...] | None = None) -> dict[str, Board]:
        return build_boards(base, load_plants() if plants is None else plants, tmp_path / "boards")

    return build


def judged(package: Path) -> Path:
    """The package with a canon round faked on it: its stamp names the bible and script on disk."""
    document = json.loads(package.read_text(encoding="utf-8"))
    bible = package.parent / document["brief"]["series"]["bible"]
    script = package.parent / document["script"]["file"]
    document["tail"]["canon"] = {
        "bible_sha": hashlib.sha256(bible.read_bytes()).hexdigest(),
        "script_sha256": hashlib.sha256(script.read_bytes()).hexdigest(),
        "at": "2026-11-06T09:00:00Z",
    }
    package.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return package


def export(package: Path) -> tuple[int, str, Path]:
    target = package.parent / "plan.json"
    out = io.StringIO()
    argv = ["package", "export", str(package), "--generation-plan", str(target)]
    status = build_command_line(now=lambda: NOW).run(argv, out, io.StringIO())
    return status, out.getvalue(), target


def scripted_canon(package: Path) -> list[str]:
    """The scripted canon findings `dramakit check` gives, as `path rule` pairs."""
    out = io.StringIO()
    build_command_line(now=lambda: NOW).run(
        ["check", str(package), "--group", "canon", "--json"], out, io.StringIO()
    )
    return [f"{each['path']} {each['rule']}" for each in json.loads(out.getvalue())["findings"]]


class TestTheCleanBase:
    def test_it_keeps_every_scripted_canon_rule(self, base: Path) -> None:
        assert scripted_canon(base) == []

    def test_a_canon_round_on_it_opens_the_gate(self, base: Path) -> None:
        status, _, plan = export(judged(base))

        assert status == EXIT_OK
        assert plan.exists()

    def test_without_a_canon_round_the_gate_stays_closed(self, base: Path) -> None:
        status, out, plan = export(base)

        assert status == EXIT_FAILED
        assert "tail.canon: no canon round has judged this episode" in out
        assert not plan.exists()


class TestTheBoards:
    def test_each_plant_changes_only_what_it_names(self, base: Path, built: Built) -> None:
        clean = json.loads(base.read_text(encoding="utf-8"))

        for name, board in built().items():
            planted = json.loads(board.package.read_text(encoding="utf-8"))
            (plant,) = [each for each in load_plants() if each.board == name]
            changed = {
                key for key in clean if key != "shots" and planted.get(key) != clean.get(key)
            }
            shots = [
                new["id"]
                for old, new in zip(clean["shots"], planted["shots"], strict=True)
                if old != new
            ]
            assert shots == [plant.shot], name
            assert changed == ({"script", "characters"} if plant.cast else {"script"}), name
            assert {
                key for key in clean["script"] if planted["script"][key] != clean["script"][key]
            } <= {"sha256", "words"}

    def test_the_bible_of_every_board_is_the_base_bible(self, base: Path, built: Built) -> None:
        bible = base.parent / json.loads(base.read_text())["brief"]["series"]["bible"]

        for board in built().values():
            link = json.loads(board.package.read_text())["brief"]["series"]["bible"]
            assert (board.package.parent / link).read_bytes() == bible.read_bytes()

    def test_the_plants_are_scored_where_their_findings_point(self, built: Built) -> None:
        boards = built()

        assert boards["gone-speaks"].plants == (
            Plant("CAN-001", "characters[1]", PlantKind.DEFECT),
        )
        assert boards["catchphrase-moved"].plants == (
            Plant("CAN-012", f"{SCRIPT_FILE}:8", PlantKind.DEFECT),
        )
        assert boards["catchphrase-longer"].plants == (
            Plant("CAN-012", f"{SCRIPT_FILE}:8", PlantKind.CONTROL),
        )

    def test_the_scripted_plant_breaks_canon_and_closes_the_gate(self, built: Built) -> None:
        board = built()["gone-speaks"]

        status, out, plan = export(judged(board.package))

        assert scripted_canon(board.package) == ["characters[1] CAN-001"]
        assert status == EXIT_FAILED
        assert out.splitlines()[1].startswith("characters[1]: CAN-001: 'Tom' has left the story")
        assert not plan.exists()

    @pytest.mark.parametrize("name", ["catchphrase-moved", "catchphrase-longer"])
    def test_a_judged_plant_is_left_to_the_canon_round(self, built: Built, name: str) -> None:
        board = built()[name]

        assert scripted_canon(board.package) == []
        assert export(judged(board.package))[0] == EXIT_OK

    def test_the_scripted_plant_is_the_pilot_fixtures_plant(self) -> None:
        fixture = json.loads((PILOT / "plant.json").read_text(encoding="utf-8"))
        (plant,) = [each for each in load_plants() if each.rule == fixture["rule"]]

        assert (plant.shot, plant.clean, plant.planted) == (
            fixture["shot"],
            fixture["clean"],
            fixture["planted"],
        )


def plant(**changes: object) -> CanonPlant:
    made: dict[str, object] = {
        "board": "b",
        "rule": "CAN-012",
        "kind": PlantKind.DEFECT,
        "shot": "s02",
        "at": "shots[s02]",
        "clean": SHOTS[1][1],
        "planted": "She lights the lamp in silence.",
    }
    return CanonPlant(**(made | changes))  # type: ignore[arg-type]


class TestAPlantThatCannotApply:
    def test_a_shot_that_shows_other_than_the_clean_action(self, built: Built) -> None:
        with pytest.raises(BoardError, match="b: shot s02 of the base shows "):
            built((plant(clean="She lights the lamp."),))

    def test_a_script_text_that_is_not_there_once(self, built: Built) -> None:
        edit = ScriptEdit("Ada", "Noor")

        with pytest.raises(BoardError, match="holds 'Ada' 2 times"):
            built((plant(script=(edit,)),))

    def test_a_character_the_bible_does_not_hold(self, built: Built) -> None:
        with pytest.raises(BoardError, match="b: cast holds no skipper"):
            built((plant(cast=("skipper",)),))

    def test_a_place_the_board_does_not_hold(self, built: Built) -> None:
        with pytest.raises(BoardError, match="at characters\\[tom\\] names nothing"):
            built((plant(at="characters[tom]"),))

    def test_a_shot_the_base_does_not_hold(self, built: Built) -> None:
        with pytest.raises(BoardError, match="b: shots holds no s09"):
            built((plant(shot="s09"),))

    def test_two_plants_of_a_board_on_one_shot(self, tmp_path: Path) -> None:
        document = json.loads(PLANTS.read_text(encoding="utf-8"))
        twin = document["plants"][1] | {"board": document["plants"][2]["board"]}
        path = tmp_path / "plants.json"
        path.write_text(json.dumps({"plants": [*document["plants"], twin]}))

        with pytest.raises(BoardError, match="more than one plant touches s02"):
            load_plants(path)

    def test_a_plant_that_changes_nothing(self) -> None:
        with pytest.raises(BoardError, match="leaves the action of s02 as it is"):
            plant(planted=SHOTS[1][1])


class TestTheBase:
    def test_it_comes_from_the_environment(self, base: Path) -> None:
        assert base_from_environment({BASE_VARIABLE: str(base)}) == base

    @pytest.mark.parametrize(
        ("environ", "message"),
        [({}, "is not set"), ({BASE_VARIABLE: "/nowhere/package.json"}, "which is not a file")],
    )
    def test_without_one_nothing_is_built(self, environ: dict[str, str], message: str) -> None:
        with pytest.raises(BoardError, match=message):
            base_from_environment(environ)
