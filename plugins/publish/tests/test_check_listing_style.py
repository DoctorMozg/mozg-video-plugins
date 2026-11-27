"""The tone of a listing: requests, machine phrasing, hype, stray Latin and sameness."""

from __future__ import annotations

import pytest
from listing_check_docs import RunCheck, film, make_listing_subject, paths, run_check
from listing_docs import MakeListing, make_listing, make_listing_document
from pubkit.listing_model import Listing

__all__ = ["make_listing", "make_listing_document", "make_listing_subject", "run_check"]

SHORT_TITLE = "targets.youtube_short.title"
SHORT_TEXT = "targets.youtube_short.description"
REEL = "targets.instagram_reel.caption"
TIKTOK = "targets.tiktok.caption"


class TestEngagementBait:
    @pytest.mark.parametrize(
        "ask",
        [
            "Like and subscribe for more",
            "Comment below what you saw",
            "Tag a friend who gets up early",
            "Follow for part two",
            "Подписывайся на канал",
            "Пиши в комментариях, что думаешь",
        ],
    )
    def test_a_request_to_the_viewer_is_found(self, run_check: RunCheck, ask: str) -> None:
        issues = run_check("listing.engagement_bait", {TIKTOK: f"A quiet harbour. {ask}"})

        assert paths(issues) == [TIKTOK]
        assert ask.split()[0].casefold()[:6] in issues[0].message

    def test_a_plain_caption_passes(self, run_check: RunCheck) -> None:
        assert run_check("listing.engagement_bait", whole=True) == []

    def test_a_word_that_only_ends_in_a_request_does_not_count(self, run_check: RunCheck) -> None:
        assert (
            run_check("listing.engagement_bait", {TIKTOK: "He cannot unsubscribe from dawn"}) == []
        )


class TestAiTone:
    @pytest.mark.parametrize("dash", ["\N{EM DASH}", "\N{EN DASH}", " -- "])
    def test_a_dash_used_as_punctuation_is_found(self, run_check: RunCheck, dash: str) -> None:
        issues = run_check("listing.ai_tone", {REEL: f"A boat{dash}leaving the harbour"})

        assert paths(issues) == [REEL]

    @pytest.mark.parametrize(
        "phrase",
        [
            "Dive into a quiet morning",
            "It is not just a boat, but a way out",
            "Это не просто лодка, а побег",  # noqa: RUF001
            "Погрузитесь в утро",
        ],
    )
    def test_a_machine_turn_of_phrase_is_found(self, run_check: RunCheck, phrase: str) -> None:
        assert paths(run_check("listing.ai_tone", {TIKTOK: phrase})) == [TIKTOK]

    def test_a_run_of_three_emoji_is_found_and_two_pass(self, run_check: RunCheck) -> None:
        assert paths(run_check("listing.ai_tone", {TIKTOK: "Morning \U0001f30a⛵\U0001f305"})) == [
            TIKTOK
        ]
        assert run_check("listing.ai_tone", {TIKTOK: "Morning \U0001f30a⛵"}) == []

    def test_three_list_lines_in_a_caption_are_found(self, run_check: RunCheck) -> None:
        caption = "A harbour:\n- rope\n- boat\n- mist"

        assert paths(run_check("listing.ai_tone", {REEL: caption})) == [REEL]

    def test_a_fault_is_told_once_for_a_text(self, run_check: RunCheck) -> None:
        issues = run_check("listing.ai_tone", {REEL: "A \N{EM DASH} B \N{EM DASH} C \N{EM DASH} D"})

        assert len(issues) == 1

    def test_plain_text_passes(self, run_check: RunCheck) -> None:
        assert run_check("listing.ai_tone", whole=True) == []


class TestClickbait:
    def test_a_shouted_word_is_found(self, run_check: RunCheck) -> None:
        issues = run_check("listing.clickbait", {SHORT_TITLE: "WATCH the harbour wake"})

        assert paths(issues) == [SHORT_TITLE]

    def test_a_shouted_word_the_film_itself_holds_passes(self, run_check: RunCheck) -> None:
        corpus = film("The sign said OPEN over the pier")

        assert run_check("listing.clickbait", {SHORT_TITLE: "OPEN at dawn"}, corpus=corpus) == []

    def test_a_short_all_caps_word_is_no_shout(self, run_check: RunCheck) -> None:
        assert run_check("listing.clickbait", {SHORT_TITLE: "An AI harbour at dawn"}) == []

    @pytest.mark.parametrize(
        "title",
        ["You won't believe this harbour", "Невероятное утро в гавани", "The ultimate morning"],
    )
    def test_a_hype_phrase_is_found(self, run_check: RunCheck, title: str) -> None:
        assert paths(run_check("listing.clickbait", {SHORT_TITLE: title})) == [SHORT_TITLE]

    def test_hype_the_film_says_itself_passes(self, run_check: RunCheck) -> None:
        corpus = film("An incredible hush lay on the water")

        assert (
            run_check("listing.clickbait", {SHORT_TITLE: "An incredible hush"}, corpus=corpus) == []
        )

    def test_a_run_of_marks_is_found(self, run_check: RunCheck) -> None:
        assert paths(run_check("listing.clickbait", {SHORT_TITLE: "The harbour wakes?!"})) == [
            SHORT_TITLE
        ]


RUSSIAN = {"language": "ru"}


class TestStrayLatin:
    def test_a_latin_word_in_a_russian_text_is_found(self, run_check: RunCheck) -> None:
        issues = run_check(
            "listing.stray_latin", {**RUSSIAN, TIKTOK: "Тихое утро, mood на рассвете"}
        )

        assert TIKTOK in paths(issues)
        assert "mood" in next(each.message for each in issues if each.path == TIKTOK)

    def test_hashtags_and_names_of_the_film_pass(self, run_check: RunCheck) -> None:
        corpus = film("Series Harbour Morning")
        edits = {**RUSSIAN, TIKTOK: "Harbour Morning, серия 2 #harbour"}

        assert TIKTOK not in paths(run_check("listing.stray_latin", edits, corpus=corpus))

    def test_a_word_the_user_asked_for_passes(self, run_check: RunCheck) -> None:
        edits = {**RUSSIAN, TIKTOK: "Тихая harbour на рассвете"}

        assert TIKTOK not in paths(run_check("listing.stray_latin", edits))

    def test_an_english_listing_has_no_such_rule(self, run_check: RunCheck) -> None:
        assert run_check("listing.stray_latin", {TIKTOK: "Plain English text"}) == []


class TestSeriesSameness:
    LINE = "A fisherman coils his rope on the pier and steps into a small blue boat before dawn"

    def earlier(
        self, make_listing: MakeListing, text: str, title: str = "Another title"
    ) -> Listing:
        return make_listing({"listing_id": "episode-1", SHORT_TEXT: text, SHORT_TITLE: title})

    def test_a_description_that_repeats_an_earlier_one_is_found(
        self, run_check: RunCheck, make_listing: MakeListing
    ) -> None:
        before = self.earlier(make_listing, self.LINE + " and leaves.")

        issues = run_check(
            "listing.series_sameness", {SHORT_TEXT: self.LINE + " and rows out."}, earlier=[before]
        )

        assert SHORT_TEXT in paths(issues)
        assert "episode-1" in next(each.message for each in issues if each.path == SHORT_TEXT)

    def test_a_new_description_passes(self, run_check: RunCheck, make_listing: MakeListing) -> None:
        before = self.earlier(make_listing, self.LINE + " and leaves.")
        edits = {SHORT_TEXT: "Gulls wheel over the empty nets while the tide turns slowly outward"}

        assert SHORT_TEXT not in paths(
            run_check("listing.series_sameness", edits, earlier=[before])
        )

    def test_the_same_title_is_found(self, run_check: RunCheck, make_listing: MakeListing) -> None:
        before = self.earlier(
            make_listing, "Other words, none of them shared at all here", "Same title"
        )

        issues = run_check("listing.series_sameness", {SHORT_TITLE: "same TITLE"}, earlier=[before])

        assert SHORT_TITLE in paths(issues)

    def test_hashtags_do_not_make_two_texts_alike(
        self, run_check: RunCheck, make_listing: MakeListing
    ) -> None:
        tags = "#one #two #three #four #five"
        before = self.earlier(make_listing, f"Rain on the roof tonight\n\n{tags}")
        edits = {SHORT_TEXT: f"Gulls over the quay again\n\n{tags}"}

        assert SHORT_TEXT not in paths(
            run_check("listing.series_sameness", edits, earlier=[before])
        )

    def test_a_first_episode_has_nothing_to_repeat(self, run_check: RunCheck) -> None:
        assert run_check("listing.series_sameness") == []
