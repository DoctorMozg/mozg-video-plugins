"""A kept-out thing: how a text names it, and what a text loses and gains when it must not."""

from __future__ import annotations

import pytest
from dramakit.keep_out import KeepOut, named_in, scrub

LAMP = KeepOut(what="lamp", instead="Above the box there is only empty black darkness.")
GLOW = KeepOut(what="neon sign", instead="The wall is bare plaster.")


class TestNamingAThing:
    @pytest.mark.parametrize(
        "text",
        ["a round lamp hangs", "Two LAMPS above", "the lamp's cone", "its lamp, out of frame"],
    )
    def test_the_word_in_any_case_and_plural_is_named(self, text: str) -> None:
        assert named_in(text, [LAMP]) == (LAMP,)

    @pytest.mark.parametrize("text", ["a lampshade", "lamplight on the floor", "clamp", "nothing"])
    def test_a_longer_word_that_holds_it_is_not_named(self, text: str) -> None:
        assert named_in(text, [LAMP]) == ()

    def test_a_phrase_is_named_across_any_spacing(self) -> None:
        assert named_in("a  neon\nsign buzzes", [GLOW]) == (GLOW,)


class TestAnEntryThatIsRefused:
    def test_it_needs_words_for_both_parts(self) -> None:
        with pytest.raises(ValueError, match="what"):
            KeepOut(what=" ", instead="Empty.")
        with pytest.raises(ValueError, match="instead"):
            KeepOut(what="lamp", instead="")

    def test_the_sentence_that_says_what_is_there_does_not_name_the_thing(self) -> None:
        with pytest.raises(ValueError, match="'lamp'"):
            KeepOut(what="lamp", instead="No lamp is there.")


class TestScrubbing:
    def test_the_clause_that_names_the_thing_goes_and_the_rest_stays(self) -> None:
        text = "A red box, one hard light from above, its lamp out of frame, black around."

        assert scrub(text, [LAMP]) == (
            "A red box, one hard light from above, black around. "
            "Above the box there is only empty black darkness."
        )

    def test_a_clause_that_ended_its_sentence_leaves_the_stop_behind(self) -> None:
        assert scrub("A red box, its lamp out of frame.", [LAMP]) == (
            "A red box. Above the box there is only empty black darkness."
        )

    def test_a_sentence_that_is_only_the_thing_is_replaced_by_what_is_there(self) -> None:
        assert scrub("A red box. Its lamp is out of frame. Dawn.", [LAMP]) == (
            "A red box. Above the box there is only empty black darkness. Dawn."
        )

    def test_the_sentence_is_said_once_for_every_sentence_that_named_the_thing(self) -> None:
        assert scrub("Its lamp hums. A lamp glows.", [LAMP]) == (
            "Above the box there is only empty black darkness."
        )

    def test_a_text_that_does_not_name_it_is_left_as_it_was(self) -> None:
        text = "A red box,  on a black floor.\nDawn."

        assert scrub(text, [LAMP]) == text

    def test_scrubbing_twice_changes_nothing_more(self) -> None:
        once = scrub("A red box, its lamp out of frame.", [LAMP])

        assert scrub(once, [LAMP]) == once

    def test_several_entries_each_leave_their_own_sentence(self) -> None:
        text = "A lamp over a neon sign, in a room."

        assert scrub(text, [LAMP, GLOW]) == (
            "In a room. Above the box there is only empty black darkness. The wall is bare plaster."
        )
