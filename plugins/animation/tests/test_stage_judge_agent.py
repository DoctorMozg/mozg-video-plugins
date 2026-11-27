"""The stage-judge's definition: its frontmatter, its reach, its places to look and the answer it
shows, which the recorder must accept."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from animkit.stage_judge import QUESTIONS, StageJudgeRecorder

AGENT = Path(__file__).resolve().parents[1] / "agents" / "stage-judge.md"
# Claude Code reads these eight and ignores any other colour without a warning.
COLOURS = {"red", "blue", "green", "yellow", "purple", "orange", "pink", "cyan"}
FIRST_PERSON = re.compile(r"\b(?:I|I'm|I'll|my|me|we|our)\b")


@pytest.fixture(scope="module")
def parts() -> tuple[dict[str, str], str]:
    text = AGENT.read_text(encoding="utf-8")
    assert text.startswith("---\n"), "the definition must open with frontmatter"
    head, _, body = text[4:].partition("\n---\n")
    return dict(line.split(": ", 1) for line in head.splitlines()), body


class TestFrontmatter:
    def test_it_is_a_read_only_judge_on_the_session_model(
        self, parts: tuple[dict[str, str], str]
    ) -> None:
        front = parts[0]
        # A judge that a picture tells to run a command has nothing to run.
        assert (front["name"], front["tools"], front["omitClaudeMd"]) == (
            "stage-judge",
            "Read",
            "true",
        )
        assert front["model"] == "inherit"
        assert "maxTurns" not in front
        assert front["color"] in COLOURS

    def test_the_description_says_who_dispatches_it_and_names_its_sibling(
        self, parts: tuple[dict[str, str], str]
    ) -> None:
        value = parts[0]["description"]
        assert value[0] == value[-1] == "'"
        assert value[1:].startswith("Pipeline-only judge of two 3D stage frames")
        assert "Dispatched by anim-stage." in value
        assert "anim-judge" in value
        assert len(value) - 2 <= 400


class TestBody:
    def test_it_is_impersonal_with_red_flags_last(self, parts: tuple[dict[str, str], str]) -> None:
        body = parts[1]
        headings = re.findall(r"^## .+$", body, re.MULTILINE)
        assert FIRST_PERSON.search(body) is None
        assert {"## When to invoke", "## Process", "## Where to look", "## Output"} <= set(headings)
        assert headings[-1] == "## Red Flags"

    def test_every_question_has_a_place_to_look(self, parts: tuple[dict[str, str], str]) -> None:
        looks = parts[1].split("## Where to look", 1)[1].split("## Output", 1)[0]
        for question in QUESTIONS:
            assert f"- {question['id']} {question['name']}:" in looks

    def test_the_side_swap_is_explained_to_the_judge(
        self, parts: tuple[dict[str, str], str]
    ) -> None:
        assert "the record counts it as a tie" in parts[1]

    def test_the_example_answer_passes_the_record_check(
        self, parts: tuple[dict[str, str], str], tmp_path: Path
    ) -> None:
        example = parts[1].split("## Output", 1)[1].split("```")[1]
        found = json.loads(example.replace('"<the sheet code>"', '"SJ-x"'))
        sheet = {"sheet": "SJ-x", "questions": [q["id"] for q in QUESTIONS]}
        (tmp_path / "sheet.json").write_text(json.dumps(sheet))

        verdict = StageJudgeRecorder().record(tmp_path, json.dumps(found))

        assert verdict.winner == "a"
        assert verdict.flipped == ()
