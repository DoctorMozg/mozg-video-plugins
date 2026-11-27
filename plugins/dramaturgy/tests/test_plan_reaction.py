"""SHT-088: a cut-in of a listener over a speaking master keeps clear of the speaker's first and
last words, so the lips stay seen where the speech starts and ends.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.findings import FixKind
from dramakit.plan_reaction import reaction_window
from dramakit.subject import Subject
from insert_docs import covered, insert_of
from issue_docs import one, skipped
from plan_docs import ShotSpec, plan

MakeSubject = Callable[..., Subject]
Edits = dict[str, object]

# 44 letters over 4.4 s: the first word "Nobody" plays to 0.6 s and the last, "hold", from 4.0 s.
LINE = "Nobody believed that the old boat would hold"
CAST = [
    {"id": "fisherman", "name": "The fisherman", "role": "protagonist"},
    {"id": "clerk", "name": "The clerk", "role": "supporting"},
]


def speaking(mode: str = "lip_sync", speaker: str = "fisherman") -> Edits:
    """One 6 s master whose first shot says LINE over 4.4 s, spoken by `speaker`."""
    edits = plan(ShotSpec(length=6, beat=None))
    return {
        **edits,
        "characters": CAST,
        "narration": [
            {
                "id": "line1",
                "shot_id": "s01",
                "scene_id": "sc1",
                "speaker_ref": speaker,
                "text": LINE,
                "delivery_mode": mode,
                "est_duration_s": 4.4,
            }
        ],
    }


def listener(at_s: float, length: float = 1.5, who: str = "clerk") -> dict[str, object]:
    return insert_of("s01", at_s, planned_s=length, characters=[who])


class TestTheWindow:
    def test_a_listener_inside_the_speech_is_fine(self, make_subject: MakeSubject) -> None:
        edits = covered(speaking(), listener(1.5))

        assert reaction_window(make_subject(edits)) == []

    @pytest.mark.parametrize(
        ("at_s", "length", "word"),
        [
            pytest.param(0, 1.5, "first", id="over the first word"),
            pytest.param(0.5, 1.5, "first", id="starting in the first word"),
            pytest.param(3.4, 1.5, "last", id="running into the last word"),
            pytest.param(2.7, 1.5, "last", id="ending inside the last word"),
            pytest.param(3.0, 3.0, "last", id="running on past the end of the line"),
        ],
    )
    def test_a_listener_over_an_edge_of_the_speech_is_flagged(
        self, make_subject: MakeSubject, at_s: float, length: float, word: str
    ) -> None:
        edits = covered(speaking(), listener(at_s, length))

        issue = one(reaction_window(make_subject(edits)))

        assert issue.path == "shots[1].at_s"
        assert issue.fix_kind is FixKind.CREATIVE
        assert f"{word} word" in issue.message

    def test_a_listener_ending_just_before_the_last_word_is_fine(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(speaking(), listener(2.45))

        assert reaction_window(make_subject(edits)) == []

    def test_a_measured_line_ends_where_its_voiced_file_does(
        self, make_subject: MakeSubject
    ) -> None:
        # Voiced in 2.2 s, "hold" plays from 2.0 s, inside a listener the 4.4 s estimate cleared.
        edits = speaking()
        lines = edits["narration"]
        assert isinstance(lines, list)
        lines[0]["measured_duration_s"] = 2.2

        issue = one(reaction_window(make_subject(covered(edits, listener(1.5)))))

        assert "last word" in issue.message

    def test_a_line_with_no_speaker_has_no_listener(self, make_subject: MakeSubject) -> None:
        edits = speaking()
        lines = edits["narration"]
        assert isinstance(lines, list)
        del lines[0]["speaker_ref"]

        assert "no lip-sync" in skipped(
            lambda: reaction_window(make_subject(covered(edits, listener(0))))
        )

    def test_a_listener_cut_in_before_the_first_word_ends_is_the_edge(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(speaking(), listener(0.6))

        assert reaction_window(make_subject(edits)) == []

    def test_a_listener_after_the_line_ends_covers_no_speech(
        self, make_subject: MakeSubject
    ) -> None:
        edits = covered(speaking(), listener(4.5, 1))

        assert reaction_window(make_subject(edits)) == []

    def test_a_cut_in_of_the_speaker_is_no_reaction(self, make_subject: MakeSubject) -> None:
        edits = covered(speaking(), listener(0, 1.5, who="fisherman"))

        assert reaction_window(make_subject(edits)) == []

    def test_a_voice_over_is_no_speech_on_screen(self, make_subject: MakeSubject) -> None:
        edits = covered(speaking(mode="voice_over"), listener(0))

        assert "no lip-sync" in skipped(lambda: reaction_window(make_subject(edits)))

    def test_a_package_without_a_listener_is_skipped(self, make_subject: MakeSubject) -> None:
        edits = covered(speaking(), insert_of("s01", 0, planned_s=1.5))

        assert "no cut-in" in skipped(lambda: reaction_window(make_subject(edits)))
