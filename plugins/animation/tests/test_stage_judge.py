"""The stage judge sheet and recorder offline, and one paid calibration of the agent on planted
pairs (`live_claude`, out of `make check`)."""

from __future__ import annotations

import io
import json
import os
import pwd
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from anim_rig import requires_tools
from animkit.app import main
from animkit.stage_compare import StageComparer
from animkit.stage_judge import (
    QUESTION_IDS,
    StageJudgeError,
    StageJudgeRecorder,
    StageSheetMaker,
)
from PIL import Image, ImageDraw
from stage_builders import save_stage, stage_folder

PLUGIN = Path(__file__).resolve().parents[1]


def picture(path: Path, colour: tuple[int, int, int], block: tuple[int, int, int]) -> Path:
    image = Image.new("RGB", (180, 320), colour)
    ImageDraw.Draw(image).rectangle((40, 140, 140, 280), fill=block)
    image.save(path)
    return path


@pytest.fixture
def sheet(tmp_path: Path) -> Path:
    ref = picture(tmp_path / "ref.png", (200, 210, 220), (160, 90, 60))
    a = picture(tmp_path / "a.png", (200, 210, 220), (150, 95, 65))
    b = picture(tmp_path / "b.png", (90, 120, 200), (40, 40, 40))
    StageSheetMaker().make(ref, a, b, 0.0, tmp_path / "round")
    return tmp_path / "round"


def answer(code: str, p1: dict[str, str], p2: dict[str, str]) -> dict[str, Any]:
    def plate(picks: dict[str, str]) -> dict[str, Any]:
        return {
            q: {"pick": picks.get(q, "same"), "why": "seen in the panels"} for q in QUESTION_IDS
        }

    return {"sheet": code, "plates": {"P1": plate(p1), "P2": plate(p2)}, "summary": "a is closer"}


def code_of(folder: Path) -> str:
    return str(json.loads((folder / "sheet.json").read_text())["sheet"])


class TestSheet:
    def test_the_plates_show_the_pair_twice_with_the_sides_swapped(self, sheet: Path) -> None:
        with (
            Image.open(sheet / "plate-1.png") as first,
            Image.open(sheet / "plate-2.png") as second,
        ):
            third = first.width // 3
            left_1 = first.crop((third, 20, 2 * third, 60)).convert("RGB").getpixel((60, 10))
            right_2 = second.crop((2 * third, 20, 3 * third, 60)).convert("RGB").getpixel((60, 10))
        assert left_1 == right_2

    def test_the_sheet_names_its_plates_and_questions_but_not_the_candidates(
        self, sheet: Path
    ) -> None:
        text = (sheet / "sheet.md").read_text()
        data = json.loads((sheet / "sheet.json").read_text())
        assert data["sheet"].startswith("SJ-")
        assert data["sheet"] in text
        assert (data["a"], data["b"], data["questions"]) == ("a.png", "b.png", list(QUESTION_IDS))
        assert str(sheet / "plate-1.png") in text
        assert "S6 faults:" in text
        assert "a.png" not in text
        assert "b.png" not in text

    def test_a_folder_that_exists_is_refused(self, tmp_path: Path, sheet: Path) -> None:
        with pytest.raises(StageJudgeError, match="new folder"):
            StageSheetMaker().make(
                tmp_path / "ref.png", tmp_path / "a.png", tmp_path / "b.png", 0, sheet
            )


class TestRecord:
    def test_picks_map_back_to_the_candidates_and_side_bias_is_a_tie(self, sheet: Path) -> None:
        found = answer(
            code_of(sheet),
            {"S1": "left", "S2": "left", "S3": "left", "S4": "right"},
            {"S1": "right", "S2": "left", "S3": "same", "S4": "left"},
        )

        verdict = StageJudgeRecorder().record(sheet, json.dumps(found))

        assert verdict.results == {
            "S1": "a",
            "S2": "tie",
            "S3": "tie",
            "S4": "b",
            "S5": "tie",
            "S6": "tie",
        }
        assert verdict.flipped == ("S2",)
        assert verdict.winner == "tie"
        assert json.loads((sheet / "verdict.json").read_text())["results"]["S1"] == "a"

    @pytest.mark.parametrize(
        ("change", "message"),
        [
            (lambda a: a.update(sheet="SJ-other"), "sheet is 'SJ-other'"),
            (lambda a: a["plates"].pop("P2"), "plates.P2 is missing"),
            (lambda a: a["plates"]["P1"].pop("S3"), "plates.P1.S3 is missing"),
            (lambda a: a["plates"]["P1"]["S1"].update(pick="a"), "plates.P1.S1.pick is 'a'"),
            (lambda a: a["plates"]["P2"]["S6"].update(why=" "), "plates.P2.S6.why is missing"),
            (
                lambda a: a["plates"]["P1"].update(S9={"pick": "left", "why": "x"}),
                "S9 names no question",
            ),
            (lambda a: a.pop("summary"), "summary is missing"),
        ],
    )
    def test_a_bad_answer_is_refused_with_its_fault(
        self, sheet: Path, change: Callable[[dict[str, Any]], object], message: str
    ) -> None:
        found = answer(code_of(sheet), {}, {})
        change(found)
        with pytest.raises(StageJudgeError, match="refused") as caught:
            StageJudgeRecorder().record(sheet, json.dumps(found))
        assert message in str(caught.value)
        assert not (sheet / "verdict.json").exists()

    def test_the_commands_write_a_sheet_and_record_an_answer(self, tmp_path: Path) -> None:
        ref = picture(tmp_path / "ref.png", (200, 210, 220), (160, 90, 60))
        b = picture(tmp_path / "b.png", (90, 120, 200), (40, 40, 40))
        folder = tmp_path / "round"
        out = io.StringIO()
        sheet_args = ["stage", "judge", "sheet", str(ref), "--a", str(ref), "--b", str(b)]
        assert main([*sheet_args, "--out", str(folder)], out, io.StringIO()) == 0
        (tmp_path / "answer.json").write_text(
            json.dumps(answer(code_of(folder), {"S1": "left"}, {"S1": "right"}))
        )

        code = main(
            ["stage", "judge", "record", str(folder), "--answer", str(tmp_path / "answer.json")],
            out,
            io.StringIO(),
        )

        assert code == 0
        assert "winner a" in out.getvalue()


# Planted pairs: the reference is a render of the clean stage; the good candidate is the same
# stage with the sun 8 degrees round, the bad one carries one planted fault.
PLANTS: dict[str, Callable[[dict[str, Any]], object]] = {
    "S1": lambda s: s.update(objects=[o for o in s["objects"] if o["id"] != "puppet"]),
    "S2": lambda s: s["camera"].update(position=[0, 6.5, 6]),
    "S3": lambda s: s["lights"][0].update(azimuth=-60, elevation=15),
    "S4": lambda s: s["objects"][0].update(colour="#3050c8"),
}
# Written before the first run: recall on the planted question at least 3 of 4, and at least
# 0.9 of all non-tie questions going to the good candidate.
MIN_RECALL, MIN_PRECISION = 0.75, 0.9
# Run of 2026-11-22 (n = 4 judges, session model, $0.24): recall 4 of 4, 5 of 5 non-tie
# answers to the good candidate, no side flips. Coarse plants; subtle pairs are UNTESTED.
RUN_CAP_USD = 1.5
# The user's instructions, memory and connectors stay out of the judge's context.
SESSION = {
    "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
}
ISOLATION = ("--restricted", "--strict-mcp-config", "--tools", "Read", "--disable-slash-commands",
             "--no-chrome", "--permission-prompts", "none", "--no-session-persistence",
             "--settings", '{"disableClaudeAiConnectors": true}')  # fmt: skip


def clean_stage(folder: Path) -> dict[str, Any]:
    stage = stage_folder(folder)
    stage["size"] = [320, 568]
    stage["camera"] = {
        "intent": "wide",
        "fov_y": 38,
        "position": [0, 2.2, 11],
        "target": [0, 0.9, 0],
    }
    stage["objects"][0] = {
        "id": "house",
        "kind": "box",
        "size": [2.4, 2.4, 2.4],
        "colour": "#a89a86",
        "position": [0, 0, 0],
    }
    stage["objects"][3]["position"] = [1.2, 0, 1.6]
    return stage


def run_judge(sheet_md: Path) -> tuple[str, float]:
    claude = shutil.which("claude")
    assert claude is not None, "claude is not on the PATH"
    prompt = f"Judge the stage judge sheet at {sheet_md}."
    argv = [claude, "-p", prompt, "--plugin-dir", str(PLUGIN), "--agent", "animation:stage-judge",
            "--output-format", "json", "--max-budget-usd", f"{RUN_CAP_USD:g}", *ISOLATION,
            "--add-dir", str(sheet_md.parent)]  # fmt: skip
    kept = {k: os.environ[k] for k in ("PATH", "LANG", "TERM", "USER", "TMPDIR") if k in os.environ}
    env = {**kept, "HOME": pwd.getpwuid(os.getuid()).pw_dir, **SESSION}
    done = subprocess.run(
        argv,
        capture_output=True,
        text=True,
        timeout=1200,
        env=env,
        cwd=sheet_md.parent,
        check=False,
    )
    result = json.loads(done.stdout)
    return str(result["result"]), float(result["total_cost_usd"])


@pytest.mark.live_claude
@requires_tools
def test_the_judge_finds_each_planted_difference(tmp_path: Path) -> None:
    hits, good, bad, spent = 0, 0, 0, 0.0
    rows: list[dict[str, Any]] = []
    for question, plant in PLANTS.items():
        folder = tmp_path / question
        folder.mkdir()
        reference = clean_stage(folder)
        candidate = json.loads(json.dumps(reference))
        candidate["lights"][0]["azimuth"] += 8
        planted = json.loads(json.dumps(reference))
        plant(planted)
        paths = {}
        for name, data in (("reference", reference), ("good", candidate), ("bad", planted)):
            paths[name] = save_stage(folder, data).rename(folder / f"{name}.json")
        ref_png = folder / "reference.png"
        StageComparer().scene_frame(paths["reference"], 0.0).save(ref_png)
        # Alternate which candidate is a, so a judge leaning to a cannot score.
        a, b = (
            (paths["good"], paths["bad"]) if len(rows) % 2 == 0 else (paths["bad"], paths["good"])
        )
        sheet_md = StageSheetMaker().make(ref_png, a, b, 0.0, folder / "round")
        reply, cost = run_judge(sheet_md)
        spent += cost
        verdict = StageJudgeRecorder().record(sheet_md.parent, reply)
        good_side = "a" if a == paths["good"] else "b"
        hits += verdict.results[question] == good_side
        good += sum(1 for r in verdict.results.values() if r == good_side)
        bad += sum(1 for r in verdict.results.values() if r not in (good_side, "tie"))
        rows.append(
            {"plant": question, "results": verdict.results, "good": good_side, "cost": cost}
        )
    print(
        json.dumps({"rows": rows, "spent_usd": spent}, indent=1)
    )  # the run's record, read with -s
    assert hits / len(PLANTS) >= MIN_RECALL
    assert good / max(1, good + bad) >= MIN_PRECISION
