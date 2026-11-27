"""A listing states only what the film holds: its numbers, names and the ids it cites."""

from __future__ import annotations

import pytest
from listing_check_docs import (
    HARBOUR,
    HARBOUR_TEXTS,
    RunCheck,
    film,
    make_listing_subject,
    paths,
    run_check,
)
from listing_docs import make_listing, make_listing_document
from pubkit.errors import Unavailable
from pubkit.listing_subject import Corpus

__all__ = ["make_listing", "make_listing_document", "make_listing_subject", "run_check"]

TIKTOK = "targets.tiktok.caption"
SHORT_TITLE = "targets.youtube_short.title"


class TestGrounding:
    def test_the_example_rests_on_the_film(self, run_check: RunCheck) -> None:
        assert run_check("listing.grounding", whole=True) == []

    def test_a_number_the_film_does_not_hold_is_found(self, run_check: RunCheck) -> None:
        issues = run_check("listing.grounding", {TIKTOK: "A harbour 40 years old"})

        assert paths(issues) == [TIKTOK]
        assert "40" in issues[0].message

    def test_a_number_the_film_holds_passes(self, run_check: RunCheck) -> None:
        corpus = film("Forty boats, 40 of them blue")

        assert (
            run_check("listing.grounding", {TIKTOK: "A harbour of 40 boats"}, corpus=corpus) == []
        )

    def test_a_name_the_film_does_not_hold_is_found(self, run_check: RunCheck) -> None:
        issues = run_check("listing.grounding", {TIKTOK: "A boat leaves Rotterdam at dawn"})

        assert paths(issues) == [TIKTOK]
        assert "Rotterdam" in issues[0].message

    def test_a_name_the_film_holds_passes_in_any_form(self, run_check: RunCheck) -> None:
        corpus = film("Anna rows to Halden")

        edits = {TIKTOK: "A boat leaves for Halden's pier, and Annas oars dip"}

        assert run_check("listing.grounding", edits, corpus=corpus) == []

    def test_a_shouted_word_is_left_to_the_clickbait_check(self, run_check: RunCheck) -> None:
        assert run_check("listing.grounding", {TIKTOK: "A boat leaves ROTTERDAM at dawn"}) == []

    def test_a_capital_that_only_starts_a_sentence_is_no_name(self, run_check: RunCheck) -> None:
        edits = {TIKTOK: "Mist on the water. Quiet boats. Dawn comes slowly"}

        assert run_check("listing.grounding", edits) == []

    def test_a_title_in_title_case_is_not_read_for_names(self, run_check: RunCheck) -> None:
        assert (
            run_check("listing.grounding", {SHORT_TITLE: "A Quiet Morning Leaves The Pier"}) == []
        )

    def test_a_russian_name_is_found_and_its_ending_forgiven(self, run_check: RunCheck) -> None:
        corpus = film("Лодка уходит из Холдена")

        assert run_check("listing.grounding", {TIKTOK: "Лодка в Холдене"}, corpus=corpus) == []
        assert paths(run_check("listing.grounding", {TIKTOK: "Лодка в Риге"}, corpus=corpus)) == [
            TIKTOK
        ]

    def test_hashtags_and_chapter_times_are_not_numbers(self, run_check: RunCheck) -> None:
        assert run_check("listing.grounding", whole=True) == []

    def test_a_source_that_cites_an_id_the_film_lacks_is_found(self, run_check: RunCheck) -> None:
        issues = run_check("listing.grounding", {"sources[0].refs": ["b1", "b99"]})

        assert paths(issues) == ["sources[0].refs[1]"]

    def test_without_the_film_the_check_cannot_run(self, run_check: RunCheck) -> None:
        with pytest.raises(Unavailable, match="package"):
            run_check("listing.grounding", corpus=Corpus())


SERIES = {"title": "Harbour Days", "episode": 7, "episodes": 10}
EPISODE_LINE = "Harbour Days, episode 7 of 10"


class TestDeclaredSeries:
    def test_an_episode_line_is_flagged_without_a_declared_series(
        self, run_check: RunCheck
    ) -> None:
        issues = run_check("listing.grounding", {TIKTOK: EPISODE_LINE})

        assert paths(issues) == [TIKTOK]
        assert "7, 10" in issues[0].message

    def test_a_declared_series_grounds_its_line(self, run_check: RunCheck) -> None:
        assert run_check("listing.grounding", {TIKTOK: EPISODE_LINE, "series": SERIES}) == []

    def test_an_arabic_line_is_grounded_by_the_same_numbers(self, run_check: RunCheck) -> None:
        edits = {TIKTOK: "Harbour Days 7 10", "series": SERIES}

        assert run_check("listing.grounding", edits) == []

    def test_a_number_the_series_does_not_declare_is_still_found(self, run_check: RunCheck) -> None:
        edits = {TIKTOK: "Harbour Days, episode 8 of 10", "series": SERIES}

        issues = run_check("listing.grounding", edits)

        assert paths(issues) == [TIKTOK]
        assert "8" in issues[0].message

    def test_an_episode_that_differs_from_the_package_is_found(self, run_check: RunCheck) -> None:
        corpus = Corpus.of_texts([HARBOUR_TEXTS], HARBOUR.ids, episode=6)

        issues = run_check("listing.grounding", {"series": SERIES}, corpus=corpus)

        assert paths(issues) == ["series.episode"]
        assert "episode 6" in issues[0].message

    def test_an_episode_that_agrees_with_the_package_passes(self, run_check: RunCheck) -> None:
        corpus = Corpus.of_texts([HARBOUR_TEXTS], HARBOUR.ids, episode=7)

        assert run_check("listing.grounding", {"series": SERIES}, corpus=corpus) == []

    def test_a_count_below_the_episode_is_found(self, run_check: RunCheck) -> None:
        edits = {"series": {"title": "Harbour Days", "episode": 7, "episodes": 5}}

        assert paths(run_check("listing.grounding", edits)) == ["series.episodes"]


class TestCallToAction:
    LINK = "shop.example/boat"
    CORPUS = Corpus.of_texts(["A boat"], call_link=LINK)
    DESCRIPTION = "targets.youtube_video.description"

    def test_without_a_package_the_check_is_unavailable(self, run_check: RunCheck) -> None:
        with pytest.raises(Unavailable, match="no package was given"):
            run_check("listing.call_to_action", corpus=Corpus())

    def test_without_a_link_in_the_brief_the_check_is_unavailable(
        self, run_check: RunCheck
    ) -> None:
        with pytest.raises(Unavailable, match="no call to action with a link"):
            run_check("listing.call_to_action", whole=True)

    def test_a_description_and_captions_without_the_link_are_found(
        self, run_check: RunCheck
    ) -> None:
        issues = run_check("listing.call_to_action", whole=True, corpus=self.CORPUS)

        assert self.DESCRIPTION in paths(issues)
        assert TIKTOK in paths(issues)
        assert SHORT_TITLE not in paths(issues)

    def test_the_link_is_matched_without_regard_to_case(self, run_check: RunCheck) -> None:
        edits = {
            self.DESCRIPTION: "A boat. Shop.Example/Boat",
            "targets.youtube_short.description": f"A boat. {self.LINK}",
            "targets.instagram_reel.caption": f"A boat {self.LINK}",
            TIKTOK: f"A boat {self.LINK}",
        }

        assert run_check("listing.call_to_action", edits, whole=True, corpus=self.CORPUS) == []
