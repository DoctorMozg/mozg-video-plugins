"""SHT-084 and SHT-085 on a narrated piece of single shots: the inserts they ask for are tied to
the words of the voice that name a prop, and a start on such a word lands.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from dramakit.plan_inserts import insert_anchors, insert_floor
from dramakit.subject import Subject
from insert_docs import covered, insert_of
from issue_docs import one, paths
from test_plan_inserts import Edits, scenes_of

MakeSubject = Callable[..., Subject]

# The shape of a narrated piece read on 2026-11-07: 11 single shots of 2 to 8 s, a voice-over line
# over each that names a prop or an action, and no insert.
SHOT_SECONDS = (4, 7, 3, 8, 5, 2, 6, 4, 3, 7, 2)
LINES = {
    2: "She picks up the scissors and cuts the cord. Nobody sees it.",
    4: "Then the key turns in the lock.",
    7: "The terminal hums, and the screen wakes.",
    10: "Dust settles on everything else.",
}
PROPS = (
    {"id": "scissors", "name": "Scissors", "independent": False},
    {"id": "key", "name": "The brass key", "independent": False},
    {"id": "terminal", "name": "Old terminal", "independent": False},
)


def narrated(**inserts: object) -> Edits:
    """The eleven shots, one scene each, with a voice line over some of them."""
    edits = scenes_of(*SHOT_SECONDS)
    shots: Any = edits["shots"]
    lines = [
        {
            "id": f"narration_s{place:02d}",
            "shot_id": shots[place - 1]["id"],
            "scene_id": shots[place - 1]["scene_id"],
            "speaker_ref": "narrator",
            "text": text,
            "delivery_mode": "voice_over",
            "est_duration_s": round(len(text) / 10, 1),
        }
        for place, text in LINES.items()
    ]
    return {
        **edits,
        "narration": lines,
        "props": list(PROPS),
        "brief.inserts": "key_moments",
    } | inserts


class TestTheFloorNamesTheWords:
    def test_each_long_scene_is_asked_and_the_prop_its_line_names_is_told(
        self, make_subject: MakeSubject
    ) -> None:
        issues = insert_floor(make_subject(narrated()))

        assert paths(issues) == ["shots[1]", "shots[3]", "shots[6]", "shots[9]"]
        second = issues[0]
        assert second.path == "shots[1]"
        assert "'scissors'" in (second.suggested_fix or "")
        assert "s02" in (second.suggested_fix or "")

    def test_a_scene_whose_line_names_no_prop_keeps_the_plain_fix(
        self, make_subject: MakeSubject
    ) -> None:
        issues = insert_floor(make_subject(narrated()))
        dusty = next(each for each in issues if each.path == "shots[9]")

        assert (dusty.suggested_fix or "").startswith("Add an insert over a shot of 'sc10' at a")
        assert "tied to a word" not in (dusty.suggested_fix or "")

    def test_at_most_three_words_are_told(self, make_subject: MakeSubject) -> None:
        crowded = {
            "narration": lambda old: [
                {
                    **old[0],
                    "text": "The scissors, the brass key, the terminal and the rope sit in a row.",
                    "est_duration_s": 6,
                }
            ]
        }
        first = scenes_of(8) | crowded | {"brief.inserts": "key_moments"}
        first["props"] = [*PROPS, {"id": "rope", "name": "Rope", "independent": False}]

        fix = one(insert_floor(make_subject(first))).suggested_fix or ""

        assert [f"'{word}'" in fix for word in ("scissors", "brass key", "terminal", "rope")] == [
            True,
            True,
            True,
            False,
        ]


class TestAStartOnAWord:
    def test_an_insert_on_the_word_that_names_the_prop_lands(
        self, make_subject: MakeSubject
    ) -> None:
        # 'scissors' starts 17 letters into a line of 60 that plays for 6 s: at 1.7 s.
        edits = covered(narrated(), insert_of("s02", 1.7))

        assert insert_anchors(make_subject(edits)) == []

    def test_an_insert_well_away_from_every_word_and_break_is_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(narrated(), insert_of("s02", 2.6))

        assert paths(insert_anchors(make_subject(edits))) == ["shots[2].at_s"]

    @pytest.mark.parametrize(
        ("name", "at_s", "lands"),
        [
            pytest.param("The brass key", 0.9, True, id="a name without its article"),
            pytest.param("key", 0.9, True, id="a one-word name"),
            pytest.param("Small brass key", 0.9, True, id="the last word of a long name"),
            pytest.param("Tin ear", 0.9, False, id="a name the line does not hold"),
        ],
    )
    def test_a_prop_is_found_in_the_line_by_its_name_or_its_last_word(
        self, make_subject: MakeSubject, name: str, at_s: float, lands: bool
    ) -> None:
        # 'key' starts 9 letters into a line of 31 that plays for 3.1 s: at 0.9 s of s04.
        edits = narrated(props=[{"id": "key", "name": name, "independent": False}])

        issues = insert_anchors(make_subject(covered(edits, insert_of("s04", at_s))))

        assert (issues == []) is lands

    def test_a_prop_inside_a_longer_word_is_no_anchor(self, make_subject: MakeSubject) -> None:
        # 'Term' sits in 'terminal', which starts 4 letters into the line of s07: at 0.4 s.
        edits = narrated(props=[{"id": "ter", "name": "Term", "independent": False}])

        issues = insert_anchors(make_subject(covered(edits, insert_of("s07", 0.4))))

        assert paths(issues) == ["shots[7].at_s"]
