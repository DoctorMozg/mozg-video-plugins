"""The cuts a shot names in its words: one list for SHT-018 and for the video prompt."""

from __future__ import annotations

import pytest
from dramakit.shot_cuts import first_cut


class TestFirstCut:
    @pytest.mark.parametrize(
        ("text", "named"),
        [
            pytest.param("Wide on the pier. Cut to a close-up.", "Cut to", id="a cut to"),
            pytest.param(
                "0 to 9 s: hands. Cut at 9 s. 9 to 16 s: wide.", "Cut at 9 s", id="a second"
            ),
            pytest.param("A MATCH CUT on the rope.", "MATCH CUT", id="capitals as written"),
            pytest.param("The mist, then cutting between boats.", "cutting between", id="cutting"),
        ],
    )
    def test_the_cut_is_given_as_the_text_writes_it(self, text: str, named: str) -> None:
        assert first_cut(text) == named

    def test_the_first_cut_of_a_text_is_the_one_given(self) -> None:
        assert first_cut("Intercut with the dial. Cut to the bell.") == "Intercut"

    def test_the_first_text_that_names_a_cut_decides(self) -> None:
        assert first_cut("He coils the rope.", None, "Jump cut to the boat.", "Cut at 2 s") == (
            "Jump cut"
        )

    @pytest.mark.parametrize(
        "text",
        [
            pytest.param("He cuts the rope with a knife.", id="the verb"),
            pytest.param("A cut finger drips on the pier.", id="a wound"),
            pytest.param("The knife cuts at the rope.", id="cuts at a thing"),
            pytest.param("A haircut for the fisherman.", id="a haircut"),
        ],
    )
    def test_the_plain_senses_of_the_verb_are_no_editing_cut(self, text: str) -> None:
        assert first_cut(text) is None

    @pytest.mark.parametrize(
        "texts",
        [
            pytest.param((), id="no text"),
            pytest.param((None,), id="a missing text"),
            pytest.param(("", "  \n"), id="blank texts"),
            pytest.param((None, "He coils the rope.", ""), id="texts with no cut"),
        ],
    )
    def test_nothing_to_read_names_no_cut(self, texts: tuple[str | None, ...]) -> None:
        assert first_cut(*texts) is None
