"""The script length: the words of the script against the runtime at the screenplay rate."""

from __future__ import annotations

import re

import pytest
from budget_docs import MakeSubject, Run, runner, words_script
from catalog_edits import with_rate, without_rate
from dramakit.catalog import Catalog
from dramakit.findings import FixKind, Issue
from dramakit.subject import Unavailable
from issue_docs import one

PRODUCED = "script.produced_shorts"
FIXTURES = "script.fixtures_300s"
WORDLESS = "script.wordless_feature"
# The harbour brief with the field that orders the piece wordless.
WORDLESS_BRIEF = {"brief.wordless": True}


def para(first: str, words: int) -> str:
    """One action paragraph of exactly `words` words that opens with `first`."""
    return f"{first} {words_script(words - 1)}"


def two_beats(old: list[dict[str, object]]) -> list[dict[str, object]]:
    """An edit that makes two beats of 30 s each, anchored on 'Opening' and 'Closing'."""
    halves = (("b1", 0, 30, "Opening"), ("b2", 30, 60, "Closing"))
    return [
        {**old[0], "id": beat, "start_s": start, "end_s": end, "anchor": anchor}
        for beat, start, end, anchor in halves
    ]


two_paras = para("Opening", 100) + "\n\n" + para("Closing", 200)


@pytest.fixture
def length(make_subject: MakeSubject) -> Run:
    return runner("budget.script_length", make_subject)


def piece(length: Run, runtime: float, words: int, catalog: Catalog | None = None) -> list[Issue]:
    """The check on a piece of this runtime whose script holds this many words."""
    return length({"brief.runtime_s": runtime}, script=words_script(words), catalog=catalog)


def wordless_piece(
    length: Run, runtime: float, words: int, catalog: Catalog | None = None
) -> list[Issue]:
    """The same for a piece that the brief orders wordless."""
    edits = {"brief.runtime_s": runtime, **WORDLESS_BRIEF}
    return length(edits, script=words_script(words), catalog=catalog)


def band_of(catalog: Catalog, low: float, high: float) -> Catalog:
    """The catalog whose two speech rates both give this band."""
    middle = (low + high) / 2
    first = with_rate(catalog, PRODUCED, low=low, high=high, value=middle)
    return with_rate(first, FIXTURES, low=low, high=high, value=middle)


class TestTheExamples:
    def test_the_kitchen_example_runs_inside_the_band(self, length: Run) -> None:
        assert length(base="kitchen") == []

    def test_the_harbour_example_is_denser_than_the_band_and_says_so(self, length: Run) -> None:
        issue = one(length())

        assert issue == Issue(
            "script.words",
            "The script has 81 words in 16 s, 304 a minute; screenplays hold 161 to 262.1 a "
            "minute, which is 43 to 69 words at this runtime",
            "the script body holds 81 words, the file 81 (script.words); brief.runtime_s 16 at "
            "161 to 262.1 words a minute (script.produced_shorts and script.fixtures_300s) "
            "allows 43 to 69",
            FixKind.CREATIVE,
            (
                "Cut 12 words to reach 69 or fewer, all of them from beat b1, which has 49 words "
                "for its 8 s where about 34 fit; or lengthen the piece to 19 s or more."
            ),
        )


class TestTheSpeechBand:
    @pytest.mark.parametrize(
        ("runtime", "words", "found"),
        [
            (60, 160, 1),
            (60, 161, 0),
            (60, 262, 0),
            (60, 263, 1),
            (30, 80, 1),
            (30, 81, 0),
            (30, 131, 0),
            (30, 132, 1),
            (300, 804, 1),
            (300, 805, 0),
            (300, 1310, 0),
            (300, 1311, 1),
        ],
    )
    def test_the_words_may_reach_the_band_scaled_to_the_runtime_and_rounded_inward(
        self, length: Run, runtime: float, words: int, found: int
    ) -> None:
        assert len(piece(length, runtime, words)) == found

    def test_a_script_too_short_for_the_runtime_is_named_with_what_to_add(
        self, length: Run
    ) -> None:
        issue = one(piece(length, 60, 100))

        assert (issue.message, issue.suggested_fix) == (
            "The script has 100 words in 60 s, 100 a minute; screenplays hold 161 to 262.1 a "
            "minute, which is 161 to 262 words at this runtime",
            "Add at least 61 words, or shorten the piece to 37 s or less.",
        )

    def test_the_runtime_that_would_fit_a_short_script_is_rounded_down(self, length: Run) -> None:
        # 80 words at 161 a minute fill 29.8 s; 30 s would leave them under the band.
        issue = one(piece(length, 30, 80))

        assert issue.suggested_fix == "Add at least 1 word, or shorten the piece to 29 s or less."

    @pytest.mark.parametrize(
        ("words", "advice"),
        [
            (0, "Add at least 161 words."),
            (2, "Add at least 159 words."),
            (3, "Add at least 158 words, or shorten the piece to 1 s or less."),
        ],
    )
    def test_a_script_too_short_to_fit_any_runtime_is_not_told_to_shorten_the_piece(
        self, length: Run, words: int, advice: str
    ) -> None:
        assert one(piece(length, 60, words)).suggested_fix == advice

    def test_a_script_too_long_is_told_how_much_longer_the_piece_would_have_to_be(
        self, length: Run
    ) -> None:
        issue = one(piece(length, 60, 300))

        assert issue.suggested_fix == (
            "Cut 38 words to reach 262 or fewer, or lengthen the piece to 69 s or more."
        )

    def test_the_words_to_cut_are_the_overrun_over_the_most_the_runtime_allows(
        self, length: Run
    ) -> None:
        assert str(one(piece(length, 60, 300)).suggested_fix).startswith("Cut 38 words ")

    def test_an_overrun_in_one_beat_names_that_beat_and_its_share(self, length: Run) -> None:
        issue = one(length({"brief.runtime_s": 60, "script.beats": two_beats}, script=two_paras))

        assert issue.suggested_fix == (
            "Cut 38 words to reach 262 or fewer, all of them from beat b2, which has 200 words "
            "for its 30 s where about 131 fit; or lengthen the piece to 69 s or more."
        )

    def test_an_overrun_in_both_beats_names_no_one_beat(self, length: Run) -> None:
        script = para("Opening", 160) + "\n\n" + para("Closing", 160)

        issue = one(length({"brief.runtime_s": 60, "script.beats": two_beats}, script=script))

        assert issue.suggested_fix == (
            "Cut 58 words to reach 262 or fewer, or lengthen the piece to 74 s or more."
        )

    def test_beats_whose_anchors_are_not_in_the_script_leave_the_cut_overall(
        self, length: Run
    ) -> None:
        issue = one(
            length({"brief.runtime_s": 60, "script.beats": two_beats}, script=words_script(300))
        )

        assert "beat" not in str(issue.suggested_fix)

    @pytest.mark.parametrize(
        "preamble",
        [
            pytest.param("", id="no preamble"),
            pytest.param("Title: Dawn\nAuthor: A. Writer\n\n", id="a title page"),
            pytest.param("[[a note of many words]] ", id="a note"),
            pytest.param("/* a boneyard of many words */ ", id="a boneyard"),
        ],
    )
    def test_only_the_body_of_the_script_is_counted(self, length: Run, preamble: str) -> None:
        # 160 words are one short of the band at 60 s, and words before them do not make it up.
        assert len(length({"brief.runtime_s": 60}, script=preamble + words_script(160))) == 1

    def test_the_finding_names_the_words_of_the_body_and_those_of_the_file(
        self, length: Run
    ) -> None:
        script = "Title: Dawn\n\n" + words_script(300)

        issue = one(length({"brief.runtime_s": 60}, script=script))

        assert issue.quote.startswith(
            "the script body holds 300 words, the file 302 (script.words);"
        )

    @pytest.mark.parametrize(
        ("base", "declared", "found"), [("harbour", 5, 1), ("kitchen", 500, 0)]
    )
    def test_the_count_is_the_one_of_the_script_file_not_the_one_the_package_declares(
        self, length: Run, base: str, declared: int, found: int
    ) -> None:
        assert len(length({"script.words": declared}, base=base)) == found

    def test_the_quote_names_the_rates_the_band_comes_from(self, length: Run) -> None:
        assert "(script.produced_shorts and script.fixtures_300s)" in one(length()).quote

    def test_the_band_comes_from_the_rates_not_from_the_code(
        self, length: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = band_of(shipped_catalog, 100, 200)

        found = [len(piece(length, 60, words, catalog)) for words in (99, 100, 200, 201)]

        assert found == [1, 0, 0, 1]

    @pytest.mark.parametrize(("words", "found"), [(99, 1), (100, 0), (400, 0), (401, 1)])
    def test_the_band_takes_in_both_speech_rates_at_either_end(
        self, length: Run, shipped_catalog: Catalog, words: int, found: int
    ) -> None:
        wide = with_rate(shipped_catalog, FIXTURES, low=100, high=400, value=220.6)
        # The produced shorts reach 161 to 262.1, so the fixtures stretch the band both ways.

        assert len(piece(length, 60, words, wide)) == found

    def test_a_rate_the_data_lacks_skips_the_check(
        self, length: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = without_rate(shipped_catalog, FIXTURES)

        with pytest.raises(Unavailable, match=re.escape("the rates carry no script.fixtures_300s")):
            length(catalog=catalog)

    def test_a_speech_rate_without_a_band_skips_the_check(
        self, length: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_rate(shipped_catalog, PRODUCED, low=None, high=None)

        with pytest.raises(
            Unavailable, match=re.escape("script.produced_shorts is the single value")
        ):
            length(catalog=catalog)

    @pytest.mark.parametrize("runtime", [0, -16])
    def test_a_runtime_that_cannot_be_divided_by_skips_the_check(
        self, length: Run, runtime: float
    ) -> None:
        with pytest.raises(Unavailable, match="needs a runtime above 0"):
            length({"brief.runtime_s": runtime})


class TestAWordlessPiece:
    @pytest.mark.parametrize(
        ("words", "found"), [(85, 1), (86, 0), (100, 0), (139, 0), (140, 1), (200, 1)]
    )
    def test_the_words_may_reach_the_wordless_band_scaled_to_the_runtime(
        self, length: Run, words: int, found: int
    ) -> None:
        # 106.5 words a minute, spread as the produced shorts are: 85.56 to 139.29 at 60 s.
        assert len(wordless_piece(length, 60, words)) == found

    def test_the_wordless_band_is_named_with_the_rate_it_is_made_from(self, length: Run) -> None:
        issue = one(wordless_piece(length, 60, 200))

        assert issue == Issue(
            "script.words",
            "The script has 200 words in 60 s, 200 a minute; wordless screenplays hold 85.6 to "
            "139.3 a minute, which is 86 to 139 words at this runtime",
            "the script body holds 200 words, the file 200 (script.words); brief.runtime_s 60 at "
            "85.6 to 139.3 words a minute (script.wordless_feature 106.5, widened as "
            "script.produced_shorts is) allows 86 to 139",
            FixKind.CREATIVE,
            "Cut 61 words to reach 139 or fewer, or lengthen the piece to 87 s or more.",
        )

    def test_a_wordless_piece_with_the_density_of_speech_is_too_dense(self, length: Run) -> None:
        assert len(wordless_piece(length, 60, 161)) == 1

    def test_the_wordless_rate_comes_from_the_data(
        self, length: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_rate(shipped_catalog, WORDLESS, value=50.0)

        found = [len(wordless_piece(length, 60, words, catalog)) for words in (40, 41, 65, 66)]

        assert found == [1, 0, 0, 1]

    @pytest.mark.parametrize("rate", [WORDLESS, PRODUCED])
    def test_a_wordless_piece_needs_both_the_wordless_rate_and_the_spread_to_widen_it_by(
        self, length: Run, shipped_catalog: Catalog, rate: str
    ) -> None:
        catalog = without_rate(shipped_catalog, rate)

        with pytest.raises(Unavailable, match=re.escape(f"the rates carry no {rate}")):
            length(WORDLESS_BRIEF, catalog=catalog)

    def test_a_speech_piece_does_not_need_the_wordless_rate(
        self, length: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = without_rate(shipped_catalog, WORDLESS)

        assert length(base="kitchen", catalog=catalog) == []

    def test_the_wordless_rate_must_be_one_value(
        self, length: Run, shipped_catalog: Catalog
    ) -> None:
        catalog = with_rate(shipped_catalog, WORDLESS, value=None, low=80, high=140)

        with pytest.raises(Unavailable, match=re.escape("script.wordless_feature is a band")):
            length(WORDLESS_BRIEF, catalog=catalog)
