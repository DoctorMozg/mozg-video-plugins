"""The corpus of a package: the words, numbers and ids a listing may rest on."""

from __future__ import annotations

import pytest
from fixtures_package import MakeDocument
from pubkit.listing_corpus import corpus_of, film_lines


class TestCorpusOfAPackage:
    def test_it_holds_the_ids_a_source_may_cite(self, make_document: MakeDocument) -> None:
        corpus = corpus_of(make_document())

        assert {"b1", "s01", "sc1"} <= corpus.ids

    def test_it_holds_the_narration_and_the_brief_words(self, make_document: MakeDocument) -> None:
        package = make_document({"brief.keywords": ["lighthouse"]})
        corpus = corpus_of(package)

        assert corpus.has_word("lighthouse")
        assert corpus.has_word(package["narration"][0]["text"].split()[0])

    def test_it_holds_the_length_of_the_film_as_a_number(self, make_document: MakeDocument) -> None:
        corpus = corpus_of(make_document())

        assert corpus.has_number("16")
        assert not corpus.has_number("17")

    def test_the_text_of_the_script_is_added_when_given(self, make_document: MakeDocument) -> None:
        corpus = corpus_of(make_document(), "A heron stands on the quay.")

        assert corpus.has_word("heron")
        assert not corpus_of(make_document()).has_word("heron")

    def test_it_is_built_from_a_package_only(self) -> None:
        with pytest.raises(ValueError, match="package must be a mapping"):
            corpus_of("harbour-morning")  # type: ignore[arg-type]


SERIES = {
    "brief.series": {
        "series_id": "harbour-days",
        "episode": 7,
        "bible": "bible.md",
        "story_time": "morning",
        "bible_sha": "a" * 64,
    }
}


class TestFilmLinesOfASeries:
    def test_the_series_and_episode_are_a_line(self, make_document: MakeDocument) -> None:
        assert "brief.series: harbour-days, episode 7" in film_lines(make_document(SERIES))

    def test_a_film_outside_a_series_has_none(self, make_document: MakeDocument) -> None:
        assert not [each for each in film_lines(make_document()) if "brief.series" in each]


AN_AD = {
    "brief.call_to_action": {"text": "Book a table tonight", "link": "harbourcafe.example/7"},
    "brief.brand": {"name": "Harbour Cafe", "colours": []},
    "brief.legal": [{"id": "terms", "text": "Tables subject to availability."}],
}


class TestCorpusOfAnAd:
    def test_it_holds_the_action_the_brand_and_the_legal_lines(
        self, make_document: MakeDocument
    ) -> None:
        corpus = corpus_of(make_document(AN_AD))

        assert all(corpus.has_word(each) for each in ("Book", "Harbour", "Cafe", "availability"))

    def test_the_film_lines_name_the_action_and_each_legal_line(
        self, make_document: MakeDocument
    ) -> None:
        lines = film_lines(make_document(AN_AD))

        assert "brief.call_to_action: Book a table tonight - harbourcafe.example/7" in lines
        assert "terms (legal): Tables subject to availability." in lines

    def test_the_link_of_the_action_is_kept_for_the_call_to_action_check(
        self, make_document: MakeDocument
    ) -> None:
        assert corpus_of(make_document(AN_AD)).call_link == "harbourcafe.example/7"
        assert corpus_of(make_document()).call_link == ""
