"""When a judged rule is `not_applicable`: every skill that briefs a judge says it alike."""

from __future__ import annotations

from pathlib import Path

import pytest
from skill_docs import SKILLS_DIR

# The judges of two skills once answered the same rules differently, because one skill allowed
# `not_applicable` for a wordless brief only and another whenever the input was missing.
NOT_APPLICABLE = (
    "A rule is `not_applicable` when the artifact holds none of what its statement reads, "
    "whatever the reason: the layer is missing, the brief orders a wordless piece, or the piece "
    "has none, such as a music video with no spoken line."
)
JUDGE_BRIEFS = (
    "drama-review/references/judge-brief.md",
    "drama-script/references/judgement.md",
    "drama-shots/references/judgement.md",
    "drama-bible/references/judgement.md",
    "drama-audio/references/judgement.md",
    "drama-story/references/judged-checklist.md",
)


def text_of(name: str) -> str:
    return (SKILLS_DIR / name).read_text(encoding="utf-8")


class TestNotApplicable:
    @pytest.mark.parametrize("name", JUDGE_BRIEFS)
    def test_every_judge_brief_states_the_one_rule(self, name: str) -> None:
        assert NOT_APPLICABLE in text_of(name)

    def test_the_list_names_every_skill_that_briefs_a_judge(self) -> None:
        briefs = {
            str(path.relative_to(SKILLS_DIR))
            for path in SKILLS_DIR.glob("*/references/*.md")
            if "`not_applicable`" in path.read_text(encoding="utf-8")
            and path.name in {Path(name).name for name in JUDGE_BRIEFS}
        }
        assert briefs == set(JUDGE_BRIEFS)

    @pytest.mark.parametrize("name", JUDGE_BRIEFS)
    def test_no_brief_keeps_an_older_narrower_rule(self, name: str) -> None:
        text = text_of(name)
        assert "needs a reason read from the" not in text
        assert "answered `holds` or `not_applicable`" not in text.replace(
            "'answered `holds` or `not_applicable`'", ""
        )
