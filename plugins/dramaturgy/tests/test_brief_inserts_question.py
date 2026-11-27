"""The interview of drama-brief asks the inserts question of every family and writes the answer to
`brief.inserts`, not to `constraints`."""

from __future__ import annotations

from dramakit.package_terms import Inserts
from skill_docs import SKILLS_DIR

REFERENCES = SKILLS_DIR / "drama-brief" / "references"


def read(name: str) -> str:
    return (REFERENCES / name).read_text(encoding="utf-8")


class TestTheInterview:
    def test_the_question_has_a_section_of_its_own_and_a_place_in_the_call(self) -> None:
        text = read("interview.md")

        assert "## The inserts question" in text
        assert "1. Inserts, which sets `inserts`" in text

    def test_every_answer_is_a_value_of_the_field(self) -> None:
        section = read("interview.md").split("## The inserts question")[1].split("\n## ")[0]

        for value in Inserts:
            assert f"`{value.value}`" in section

    def test_the_answer_no_longer_goes_to_constraints(self) -> None:
        text = read("interview.md") + read("brief-fields.md") + read("footage-mode.md")

        assert "Close inserts only on the strongest hits" not in text
        assert "the inserts of a music video" not in text

    def test_the_question_is_not_a_music_video_special(self) -> None:
        music = read("interview.md").split("## The music video")[1].split("\n## ")[0]

        assert "**Inserts.**" not in music
