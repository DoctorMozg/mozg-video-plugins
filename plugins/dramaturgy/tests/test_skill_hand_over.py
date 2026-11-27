"""Each stage skill's hand-over names the stage the order of STAGES puts after it."""

from __future__ import annotations

import re

import pytest
from dramakit.rules import Mode
from dramakit.stages import STAGES, Stage
from skill_docs import SKILLS_DIR

_NEXT = re.compile(r"^Next: (.+)$", re.MULTILINE)
_SKILL_NAME = re.compile(r"drama-[a-z]+")
_PACKAGE = STAGES[-1]
_BY_SKILL = {stage.skill: stage for stage in STAGES}


def _runs_in(stage: Stage, mode: Mode) -> bool:
    # The seal stage writes nothing that a mode needs, and every film still ends there.
    return stage is _PACKAGE or any(part.is_needed_in(mode) for part in stage.parts)


def _next_line(stage: Stage) -> str:
    sections = []
    for path in sorted((SKILLS_DIR / stage.skill / "references").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if "## Hand-over\n" in text:
            sections.append(text.split("## Hand-over\n", 1)[1].split("\n## ", 1)[0])
    assert len(sections) == 1, f"{stage.skill} needs one 'Hand-over' section in its references"
    found = _NEXT.findall(sections[0])
    assert found, f"the Hand-over of {stage.skill} has no 'Next:' line"
    return str(found[0])


CASES = [(stage, mode) for stage in STAGES[:-1] for mode in Mode if _runs_in(stage, mode)]


@pytest.mark.parametrize(
    ("stage", "mode"), CASES, ids=[f"{stage.name}-{mode.value}" for stage, mode in CASES]
)
def test_next_line_names_the_following_stage_of_the_mode(stage: Stage, mode: Mode) -> None:
    later = STAGES[STAGES.index(stage) + 1 :]
    expected = next(each for each in later if _runs_in(each, mode))
    named = [name for name in _SKILL_NAME.findall(_next_line(stage)) if name in _BY_SKILL]
    first_running = next(name for name in named if _runs_in(_BY_SKILL[name], mode))
    assert first_running == expected.skill
