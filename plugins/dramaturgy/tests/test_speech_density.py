"""DLG-001 and DLG-002: words a minute against the speech band, and speakers against the runtime."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.package_terms import TextMode
from dramakit.speech_density import band, band_cut, speakers_per_minute
from dramakit.subject import Subject, Unavailable
from dramakit.tolerance import EPSILON
from issue_docs import skipped
from speech_catalogs import with_speaker_limits, with_speech_band
from speech_docs import counted, screenplay

MakeSubject = Callable[..., Subject]

WORDLESS = "the brief orders a wordless piece, so no speech band applies"
NO_SPEAKER = "no character of the script says a word, so no speakers can be counted"

# A script that has a single speaker saying `words` words, as a voice-over.
Pace = Callable[[int], str]


def narrated(words: int) -> str:
    return screenplay(("NARRATOR (V.O.)", counted(words)))


def timed(runtime_s: float, mode: str, **more: object) -> dict[str, object]:
    return {"brief.runtime_s": runtime_s, "brief.text_mode": mode, **more}


class TestBandCut:
    @pytest.mark.parametrize(
        ("mode", "words", "cut"),
        [
            ("speech_first", 156, 155),
            ("speech_first", 200, 155),
            ("balanced", 200, 75),
            ("visual_first", 200, 60),
        ],
    )
    def test_a_script_above_every_band_is_asked_to_be_cut_to_the_top_of_its_own(
        self, make_subject: MakeSubject, mode: str, words: int, cut: int
    ) -> None:
        subject = make_subject(timed(60, mode), script=narrated(words))

        assert band_cut(subject) == cut

    def test_the_cut_is_the_number_of_words_the_finding_asks_for(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(timed(16, "speech_first"), script=narrated(48))

        (issue,) = band(subject)

        assert issue.suggested_fix == f"Cut the dialogue to {band_cut(subject)} words or fewer."

    def test_the_cut_is_rounded_down_to_whole_words(self, make_subject: MakeSubject) -> None:
        # 155 words a minute over 16 s is 41.33 words.
        assert band_cut(make_subject(timed(16, "speech_first"), script=narrated(48))) == 41

    @pytest.mark.parametrize(
        ("mode", "words"),
        [("balanced", 70), ("balanced", 30), ("visual_first", 0), ("speech_first", 155)],
        ids=["inside", "below", "no words", "at the top"],
    )
    def test_a_script_that_is_not_above_its_band_has_no_cut(
        self, make_subject: MakeSubject, mode: str, words: int
    ) -> None:
        assert band_cut(make_subject(timed(60, mode), script=narrated(words))) is None

    def test_when_another_text_mode_holds_the_pace_cutting_is_not_the_only_way_out(
        self, make_subject: MakeSubject
    ) -> None:
        edits = timed(60, "visual_first", **{"brief.family": "ad"})

        assert band_cut(make_subject(edits, script=narrated(130))) is None

    def test_a_piece_ordered_wordless_has_no_cut(self, make_subject: MakeSubject) -> None:
        edits = timed(60, "balanced", **{"brief.wordless": True})

        assert band_cut(make_subject(edits, script=narrated(300))) is None

    def test_the_band_does_not_hold_for_a_piece_cut_from_footage(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(timed(15, "balanced"), base="kitchen", script=narrated(60))

        assert band_cut(subject) is None

    def test_a_runtime_with_no_pace_cannot_be_judged(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match="the runtime of the brief is 0 s"):
            band_cut(make_subject(timed(0, "balanced"), script=narrated(60)))


class TestBand:
    def test_the_example_stays_in_its_band(self, make_subject: MakeSubject) -> None:
        assert band(make_subject()) == []

    @pytest.mark.parametrize(
        ("mode", "words", "flagged"),
        [
            ("balanced", 59, True),
            ("balanced", 60, False),
            ("balanced", 75, False),
            ("balanced", 76, True),
            ("visual_first", 0, False),
            ("visual_first", 60, False),
            ("visual_first", 61, True),
            ("speech_first", 74, True),
            ("speech_first", 75, False),
            ("speech_first", 155, False),
            ("speech_first", 156, True),
        ],
    )
    def test_the_band_includes_both_of_its_ends(
        self, make_subject: MakeSubject, mode: str, words: int, flagged: bool
    ) -> None:
        subject = make_subject(timed(60, mode), script=narrated(words))

        assert bool(band(subject)) is flagged

    @pytest.mark.parametrize("mode", ["visual_first", "balanced"])
    def test_a_script_of_the_avalon_kind_is_too_dense_for_the_lower_bands(
        self, make_subject: MakeSubject, mode: str
    ) -> None:
        # 434 words in 300 s, the dialogue of a produced 300 s screenplay, is 86.8 words a minute.
        subject = make_subject(timed(300, mode), script=narrated(434))

        (issue,) = band(subject)

        assert issue.message.startswith("The script speaks 86.8 words per minute, above the ")

    def test_the_same_script_is_fine_for_a_piece_ordered_speech_first(
        self, make_subject: MakeSubject
    ) -> None:
        assert band(make_subject(timed(300, "speech_first"), script=narrated(434))) == []

    def test_the_finding_names_the_words_the_runtime_the_mode_and_the_band(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = band(make_subject(timed(300, "balanced"), script=narrated(434)))

        assert (issue.path, issue.message, issue.quote) == (
            "harbour-morning.fountain",
            "The script speaks 86.8 words per minute, above the 75 that the balanced band "
            "of the social family allows",
            "harbour-morning.fountain holds 434 spoken words; brief.runtime_s = 300 gives "
            "86.8 words per minute; brief.text_mode = balanced allows 60 to 75 "
            "in the social family",
        )

    def test_the_fix_gives_the_words_that_fit_and_the_mode_that_holds_the_pace(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = band(make_subject(timed(300, "balanced"), script=narrated(434)))

        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Cut the dialogue to 375 words or fewer, or declare speech_first as the text mode."
        )

    def test_a_script_below_the_band_is_told_how_many_words_to_add(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = band(make_subject(timed(60, "balanced"), script=narrated(30)))

        assert issue.message.startswith("The script speaks 30.0 words per minute, below the 60 ")
        assert issue.suggested_fix == (
            "Add dialogue to reach 60 words or more, or declare visual_first as the text mode."
        )

    def test_no_text_mode_is_offered_when_none_holds_the_pace(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = band(make_subject(timed(60, "speech_first"), script=narrated(200)))

        assert issue.suggested_fix == "Cut the dialogue to 155 words or fewer."

    def test_every_mode_that_holds_the_pace_is_offered(self, make_subject: MakeSubject) -> None:
        edits = timed(60, "visual_first", **{"brief.family": "ad"})

        (issue,) = band(make_subject(edits, script=narrated(130)))

        assert issue.suggested_fix == (
            "Cut the dialogue to 120 words or fewer, "
            "or declare balanced or speech_first as the text mode."
        )

    def test_a_piece_ordered_wordless_is_exempt_and_the_check_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        edits = timed(300, "balanced", **{"brief.wordless": True})

        assert skipped(lambda: band(make_subject(edits, script=narrated(434)))) == WORDLESS

    def test_a_script_without_dialogue_is_below_every_band_that_starts_above_zero(
        self, make_subject: MakeSubject
    ) -> None:
        script = "INT. PIER - DAWN\n\nThe boats rock.\n"

        assert len(band(make_subject(timed(60, "balanced"), script=script))) == 1
        assert band(make_subject(timed(60, "visual_first"), script=script)) == []

    def test_voice_over_and_spoken_dialogue_add_up_but_other_text_does_not(
        self, make_subject: MakeSubject
    ) -> None:
        script = (
            "INT. PIER - DAWN\n\n"
            "The boats rock and nobody says a word about it for a long time.\n\n"
            "ANNA\n(whispering softly)\n" + counted(30) + "\n\n"
            "NARRATOR (V.O.)\n" + counted(30, "other") + "\n\n"
            "~Lyrics sung by a crowd that are not speech at all\n"
        )

        assert band(make_subject(timed(60, "balanced"), script=script)) == []

    def test_words_of_another_alphabet_are_counted(self, make_subject: MakeSubject) -> None:
        script = screenplay(("ДЕД", " ".join(["слово"] * 76)))

        assert len(band(make_subject(timed(60, "balanced"), script=script))) == 1

    def test_the_pace_is_not_pushed_over_an_edge_by_float_noise(
        self, make_subject: MakeSubject
    ) -> None:
        # 69 words in 55.2 s is 75 words a minute on paper; the float product is 75.00000000000001.
        subject = make_subject(timed(55.2, "balanced"), script=narrated(69))

        assert band(subject) == []

    def test_one_word_is_not_pluralised(self, make_subject: MakeSubject) -> None:
        (issue,) = band(make_subject(timed(60, "balanced"), script=narrated(1)))

        assert issue.quote.startswith("harbour-morning.fountain holds 1 spoken word;")

    @pytest.mark.parametrize(
        ("words", "runtime", "edges", "fix"),
        [
            (2, 60, (0, 1), "Cut the dialogue to 1 word or fewer"),
            (0, 60, (1, 2), "Add dialogue to reach 1 word or more"),
            (20, 20, (0, 50), "Cut the dialogue to 16 words or fewer"),
            (10, 20, (50, 100), "Add dialogue to reach 17 words or more"),
            # 50 words a minute over 20.4 s is 17 words on paper and 16.999999999999996 in floats.
            (20, 20.4, (0, 50), "Cut the dialogue to 17 words or fewer"),
            # 100 words a minute over 18.6 s is 31 words on paper and 31.000000000000004 in floats.
            (10, 18.6, (100, 200), "Add dialogue to reach 31 words or more"),
        ],
    )
    def test_the_fix_counts_whole_words_and_is_not_thrown_off_by_float_noise(
        self,
        make_subject: MakeSubject,
        shipped_catalog: Catalog,
        words: int,
        runtime: float,
        edges: tuple[float, float],
        fix: str,
    ) -> None:
        catalog = with_speech_band(shipped_catalog, "social", TextMode.BALANCED, *edges)
        subject = make_subject(timed(runtime, "balanced"), script=narrated(words), catalog=catalog)

        (issue,) = band(subject)

        assert (issue.suggested_fix or "").startswith(fix)

    @pytest.mark.parametrize(
        ("edges", "words", "runtime"),
        [((0, 125), 67, 32.16), ((100, 200), 109, 65.4)],
    )
    def test_a_pace_on_an_edge_on_paper_is_not_pushed_out_by_float_noise(
        self,
        make_subject: MakeSubject,
        shipped_catalog: Catalog,
        edges: tuple[float, float],
        words: int,
        runtime: float,
    ) -> None:
        # 67 words in 32.16 s is 125.00000000000001 a minute, 109 words in 65.4 s 99.99999999999999.
        catalog = with_speech_band(shipped_catalog, "social", TextMode.BALANCED, *edges)
        subject = make_subject(timed(runtime, "balanced"), script=narrated(words), catalog=catalog)

        assert band(subject) == []

    @pytest.mark.parametrize(
        ("edges", "flagged"),
        [
            ((0, 60 - EPSILON / 2), 0),
            ((0, 60 - 2 * EPSILON), 1),
            ((60 + EPSILON / 2, 200), 0),
            ((60 + 2 * EPSILON, 200), 1),
        ],
    )
    def test_a_pace_within_the_tolerance_of_an_edge_is_inside_the_band(
        self,
        make_subject: MakeSubject,
        shipped_catalog: Catalog,
        edges: tuple[float, float],
        flagged: int,
    ) -> None:
        # 60 words in 60 s is a pace of 60 a minute.
        catalog = with_speech_band(shipped_catalog, "social", TextMode.BALANCED, *edges)
        subject = make_subject(timed(60, "balanced"), script=narrated(60), catalog=catalog)

        assert len(band(subject)) == flagged

    def test_a_family_the_plugin_does_not_ship_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        edits = timed(60, "balanced", **{"brief.family": "documentary"})

        with pytest.raises(Unavailable, match="there is no family 'documentary'"):
            band(make_subject(edits, script=narrated(60)))

    @pytest.mark.parametrize("runtime", [0, -10])
    def test_a_runtime_that_is_no_time_cannot_be_checked(
        self, make_subject: MakeSubject, runtime: int
    ) -> None:
        message = f"the runtime of the brief is {runtime} s, so no pace can be worked out"

        with pytest.raises(Unavailable, match=message):
            band(make_subject(timed(runtime, "balanced"), script=narrated(60)))

    def test_a_piece_of_one_second_is_checked(self, make_subject: MakeSubject) -> None:
        assert band(make_subject(timed(1, "balanced"), script=narrated(1))) == []
        assert len(band(make_subject(timed(1, "balanced"), script=narrated(2)))) == 1


class TestSpeakersPerMinute:
    CAST = (("ANNA", "Hello."), ("BORIS", "Hi."), ("CARL", "Hey."), ("DORA", "Yes."))

    def speakers(self, count: int) -> str:
        return screenplay(*self.CAST[:count])

    def test_the_example_has_a_single_voice(self, make_subject: MakeSubject) -> None:
        assert speakers_per_minute(make_subject()) == []

    def test_a_script_nobody_speaks_in_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        script = "INT. PIER - DAWN\n\nThe boats rock.\n"

        assert skipped(lambda: speakers_per_minute(make_subject(script=script))) == NO_SPEAKER

    def test_a_cue_without_a_word_under_it_is_no_speaker(self, make_subject: MakeSubject) -> None:
        script = screenplay(("ANNA", "..."))

        assert skipped(lambda: speakers_per_minute(make_subject(script=script))) == NO_SPEAKER

    @pytest.mark.parametrize(
        ("runtime", "speakers", "flagged"),
        [
            (16, 2, False),
            (16, 3, True),
            (120, 2, False),
            (120, 3, True),
            (121, 3, False),
            (121, 4, True),
            (300, 3, False),
            (300, 4, True),
            (301, 3, False),
            (301, 4, True),
        ],
    )
    def test_the_limit_follows_the_runtime(
        self, make_subject: MakeSubject, runtime: float, speakers: int, flagged: bool
    ) -> None:
        subject = make_subject({"brief.runtime_s": runtime}, script=self.speakers(speakers))

        assert bool(speakers_per_minute(subject)) is flagged

    def test_the_finding_names_who_speaks_and_the_limit(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"brief.runtime_s": 120}, script=self.speakers(3))

        (issue,) = speakers_per_minute(subject)

        assert (issue.path, issue.message, issue.quote) == (
            "harbour-morning.fountain",
            "3 characters speak in a piece of 120 s, above the 2 that the social family "
            "allows at that length",
            "harbour-morning.fountain gives lines to ANNA, BORIS, CARL; brief.runtime_s = 120; "
            "the speaker limits of the social family allow 2",
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Keep 2 speaking characters at most: let the others answer without words, "
            "through the environment or a sound."
        )

    def test_a_limit_of_one_speaker_reads_in_the_singular(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_speaker_limits(shipped_catalog, "social", (120, 1), (300, 2))
        subject = make_subject({"brief.runtime_s": 60}, script=self.speakers(2), catalog=catalog)

        (issue,) = speakers_per_minute(subject)

        assert issue.suggested_fix is not None
        assert issue.suggested_fix.startswith("Keep 1 speaking character at most:")

    def test_a_character_who_speaks_twice_counts_once(self, make_subject: MakeSubject) -> None:
        script = screenplay(("ANNA", "One."), ("BORIS", "Two."), ("ANNA", "Three."))

        assert speakers_per_minute(make_subject({"brief.runtime_s": 60}, script=script)) == []

    def test_a_voice_over_is_the_same_character_as_the_one_on_screen(
        self, make_subject: MakeSubject
    ) -> None:
        script = screenplay(("ANNA", "One."), ("ANNA (V.O.)", "Two."), ("BORIS (O.S.)", "Three."))

        assert speakers_per_minute(make_subject({"brief.runtime_s": 60}, script=script)) == []

    def test_a_narrator_counts_as_a_voice(self, make_subject: MakeSubject) -> None:
        script = screenplay(("ANNA", "One."), ("BORIS", "Two."), ("NARRATOR (V.O.)", "Three."))

        assert len(speakers_per_minute(make_subject({"brief.runtime_s": 60}, script=script))) == 1

    def test_names_are_compared_without_regard_to_case(self, make_subject: MakeSubject) -> None:
        script = screenplay(
            ("@Anna", "One."), ("ANNA", "Two."), ("BORIS", "Three."), ("CARL", "Four.")
        )

        (issue,) = speakers_per_minute(make_subject({"brief.runtime_s": 60}, script=script))

        assert "gives lines to Anna, BORIS, CARL;" in issue.quote

    def test_names_in_another_alphabet_are_told_apart(self, make_subject: MakeSubject) -> None:
        script = screenplay(("ZOË", "One."), ("JOSÉ (O.S.)", "Two."), ("ЛЮДИ", "Three."))

        (issue,) = speakers_per_minute(make_subject({"brief.runtime_s": 60}, script=script))

        assert "gives lines to ZOË, JOSÉ, ЛЮДИ;" in issue.quote

    def test_a_character_who_says_no_word_does_not_speak(self, make_subject: MakeSubject) -> None:
        script = screenplay(("ANNA", "One."), ("BORIS", "Two."), ("CARL", "..."))

        assert speakers_per_minute(make_subject({"brief.runtime_s": 60}, script=script)) == []

    def test_dialogue_without_a_name_is_nobodys_speech(self, make_subject: MakeSubject) -> None:
        script = "INT. PIER - DAWN\n\nANNA\nOne.\n\nBORIS\nTwo.\n\n> CARL\n"

        assert speakers_per_minute(make_subject({"brief.runtime_s": 60}, script=script)) == []

    def test_a_long_list_of_names_is_cut_in_the_quote(self, make_subject: MakeSubject) -> None:
        names = [
            f"{'ABCDEFGHIJ'[number % 10] * 20}{'KLMNOPQRST'[number // 10]}" for number in range(8)
        ]
        script = screenplay(*[(name, "Hi.") for name in names])

        (issue,) = speakers_per_minute(make_subject({"brief.runtime_s": 60}, script=script))

        assert f"gives lines to {', '.join(names)[:117]}...;" in issue.quote
        assert issue.message.startswith("8 characters speak in a piece of 60 s")

    def test_a_family_the_plugin_does_not_ship_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="there is no family 'documentary'"):
            speakers_per_minute(make_subject({"brief.family": "documentary"}))

    @pytest.mark.parametrize("runtime", [0, -10])
    def test_a_runtime_that_is_no_time_cannot_be_checked(
        self, make_subject: MakeSubject, runtime: int
    ) -> None:
        message = f"the runtime of the brief is {runtime} s, so no pace can be worked out"

        with pytest.raises(Unavailable, match=message):
            speakers_per_minute(make_subject({"brief.runtime_s": runtime}))

    def test_a_piece_of_one_second_is_checked(self, make_subject: MakeSubject) -> None:
        script = self.speakers(3)

        assert len(speakers_per_minute(make_subject({"brief.runtime_s": 1}, script=script))) == 1
