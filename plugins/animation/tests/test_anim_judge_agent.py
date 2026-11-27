"""The anim-judge's definition: its frontmatter, its reach, the answer it shows, and the skill that
starts it."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from animkit.judge import QUESTIONS, JudgeRecorder

PLUGIN = Path(__file__).resolve().parents[1]
AGENT = PLUGIN / "agents" / "anim-judge.md"
RENDER = PLUGIN / "skills" / "anim-render" / "SKILL.md"
# Claude Code reads these eight and ignores any other colour without a warning.
COLOURS = {"red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan"}
FIRST_PERSON = re.compile(r"\b(?:I|I'm|I'll|my|me|we|our)\b")


def split_agent() -> tuple[dict[str, str], str]:
    text = AGENT.read_text(encoding="utf-8")
    assert text.startswith("---\n"), "the definition must open with frontmatter"
    head, _, body = text[4:].partition("\n---\n")
    return dict(line.split(": ", 1) for line in head.splitlines()), body


@pytest.fixture(scope="module")
def front() -> dict[str, str]:
    return split_agent()[0]


@pytest.fixture(scope="module")
def body() -> str:
    return split_agent()[1]


class TestFrontmatter:
    def test_the_name_is_the_file_name(self, front: dict[str, str]) -> None:
        assert front["name"] == AGENT.stem == "anim-judge"

    def test_it_reads_and_can_do_nothing_else(self, front: dict[str, str]) -> None:
        # A judge that a picture tells to run a command has nothing to run.
        assert front["tools"] == "Read"
        assert front["omitClaudeMd"] == "true"

    def test_it_runs_on_the_session_model_with_no_turn_cap(
        self, front: dict[str, str], body: str
    ) -> None:
        assert front["model"] == "inherit"
        assert "maxTurns" not in front
        assert "took 5 to 6 turns in a calibration of 9 judges on 2026-11-18" in body

    def test_the_description_is_quoted_and_says_who_dispatches_it(
        self, front: dict[str, str]
    ) -> None:
        value = front["description"]
        assert value[0] == value[-1] == "'"
        assert value[1:].startswith("Pipeline-only judge of one rendered animkit take")
        assert "Dispatched by anim-render." in value
        assert len(value) - 2 <= 400
        assert front["color"] in COLOURS


class TestTheBody:
    def test_it_is_written_without_a_first_person(self, body: str) -> None:
        assert FIRST_PERSON.search(body) is None

    def test_it_has_its_sections_with_red_flags_last(self, body: str) -> None:
        headings = re.findall(r"^## .+$", body, re.MULTILINE)
        assert {"## When to invoke", "## Process", "## Output"} <= set(headings)
        assert headings[-1] == "## Red Flags"

    def test_every_question_of_the_sheet_has_a_place_to_look(self, body: str) -> None:
        looks = body.split("## Where to look", 1)[1].split("## Output", 1)[0]
        for question in QUESTIONS:
            if question["id"] != "Q6":
                assert f"- {question['id']} {question['name']}:" in looks

    def test_the_two_faults_the_judge_missed_are_named(self, body: str) -> None:
        assert "A held thing of the hand's own colour that overlaps it reads as a second" in body
        assert "a flap that sticks out of the torso past the joint is a fault" in body

    def test_the_sheet_rulings_are_written_down(self, body: str) -> None:
        rulings = body.split("## Rulings the sheet carries", 1)[1].split("## Output", 1)[0]
        assert "never a finding under Q5 or Q6" in rulings
        assert "is not a finding. Another fault on the same part still is." in rulings
        assert "fail neither" in rulings
        assert "Look at every checked frame" in rulings
        assert "major when what is left reads as another word" in rulings
        assert "a finding on the side or order of marks in such a line is minor at most" in body
        assert "A bubble or caption over a speaker's eyes or mouth is major" in body

    def test_every_section_the_sheet_prints_is_named_by_the_agent(self, body: str) -> None:
        for heading in ("Added in post", "Design facts and rulings"):
            assert f"`## {heading}`" in body

    def test_the_example_answer_passes_the_record_check(self, body: str, tmp_path: Path) -> None:
        example = body.split("## Output", 1)[1].split("```")[1]
        answer = json.loads(example.replace('"<the sheet code>"', '"AJ-x"'))
        sheet = {"sheet": "AJ-x", "duration_s": 5.0, "questions": [q["id"] for q in QUESTIONS],
                 "frames": [{"frame": "F4", "tiles": [f"t{i}" for i in range(12)]}]}  # fmt: skip
        (tmp_path / "sheet.json").write_text(json.dumps(sheet))
        assert len(JudgeRecorder().record(tmp_path, json.dumps(answer)).blocking()) == 1


class TestTheRenderStartsIt:
    def test_the_skill_dispatches_the_agent_by_name(self) -> None:
        skill = RENDER.read_text(encoding="utf-8")
        assert "`subagent_type` `animation:anim-judge`" in skill
        assert "animkit judge record" in skill

    def test_the_skill_names_the_new_flags_and_the_composited_cut(self) -> None:
        skill = RENDER.read_text(encoding="utf-8")
        assert "--at FILM_S" in skill
        assert "--facts FACTS.txt" in skill
        assert "frames-only sheet" in skill
        assert 100 <= len(skill.splitlines()) <= 150
        assert len(skill) <= 20_000
