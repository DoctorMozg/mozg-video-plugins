"""DLG-008, TIM-007 and TIM-008: the lip-sync budget, the window of a shot and the runtime."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TypedDict

import pytest
from catalog_edits import with_tempo, with_voice
from dramakit.catalog import Catalog
from dramakit.findings import FixKind
from dramakit.speech_density import band
from dramakit.speech_timing import lipsync_words, runtime_estimate, slot_ratio
from dramakit.subject import Subject, Unavailable
from dramakit.tolerance import EPSILON
from issue_docs import paths, skipped
from speech_catalogs import with_lipsync_band
from speech_docs import Json, counted, line, narration, screenplay

MakeSubject = Callable[..., Subject]

NO_SPEECH = screenplay()
NO_LIP_SYNC = "no lip-sync line sits in a shot of the package, so no word budget can be judged"
NO_LINE_IN_A_SHOT = (
    "no narration line sits in a shot of the package, so no line can be held to the window "
    "of its shot"
)
NO_VOICED_TEXT = "the package has no voiced text, so there is no speaking time to estimate"
WORDLESS = "the brief orders a wordless piece, so no speech band applies"


@pytest.fixture
def speedy(shipped_catalog: Catalog) -> Catalog:
    """The shipped data with a voice whose endpoint takes a speed, up to the vendor's 1.2."""
    return with_voice(shipped_catalog, takes_speed=True)


def lip_sync(
    text: str, *, ident: str = "narration_s01", shot: str = "s02", plain: bool = False
) -> Json:
    return line(text, ident=ident, shot=shot, mode="lip_sync", speaker="fisherman", plain=plain)


class TestLipsyncWords:
    def test_the_example_has_no_lip_sync_speech_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: lipsync_words(make_subject())) == NO_LIP_SYNC

    def test_a_brief_without_a_generator_cannot_be_checked(self, make_subject: MakeSubject) -> None:
        with pytest.raises(Unavailable, match="the brief names no generator profile"):
            lipsync_words(make_subject(base="kitchen"))

    def test_a_generator_the_plugin_does_not_ship_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="there is no generator profile 'other'"):
            lipsync_words(make_subject({"brief.generator_profile": "other@1"}))

    @pytest.mark.parametrize(
        ("planned", "words", "flagged"),
        [
            (1, 1, False),
            (1, 2, True),
            (3, 4, False),
            (3, 5, True),
            (4, 5, False),
            (4, 6, True),
            (11, 14, False),
            (11, 15, True),
            (15, 20, False),
            (15, 21, True),
            (30, 40, False),
            (30, 41, True),
        ],
    )
    def test_the_budget_grows_with_the_length_of_the_shot(
        self, make_subject: MakeSubject, planned: int, words: int, flagged: bool
    ) -> None:
        edits = {**narration(lip_sync(counted(words))), "shots[1].planned_s": planned}

        assert bool(lipsync_words(make_subject(edits))) is flagged

    def test_the_finding_names_the_words_the_window_and_the_budget(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = lipsync_words(make_subject(narration(lip_sync(counted(6)))))

        assert (issue.path, issue.message, issue.quote) == (
            "narration[0].tts_text",
            "Shot s02 asks the generator to lip-sync 6 words in 4 s, "
            "over the 5 that seedance-2.5 syncs reliably in that time",
            "narration[0].tts_text holds 6 spoken words; shots[1].planned_s = 4 allows 5 "
            "at 20 words per 15 s (lipsync.words_per_15s of seedance-2.5@1)",
        )

    def test_ids_in_the_message_are_folded_to_one_line_and_cut(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **narration(lip_sync(counted(6), shot="s9\nx")),
            "shots[1].id": "s9\nx",
        }

        (issue,) = lipsync_words(make_subject(edits))

        assert issue.message.startswith("Shot s9 x asks the generator")
        assert issue.suggested_fix is not None
        assert issue.suggested_fix.startswith("Cut the lip-sync speech of shot s9 x to ")

    def test_a_budget_that_is_a_whole_number_on_paper_is_not_lost_to_float_noise(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # 10.2 words per 15 s over 25 s is 17 words, but the float product is 16.999999999999996.
        catalog = with_lipsync_band(shipped_catalog, 10.2, 10.2)
        edits = {"shots[1].planned_s": 25}

        fits = lipsync_words(
            make_subject({**narration(lip_sync(counted(17))), **edits}, catalog=catalog)
        )
        over = lipsync_words(
            make_subject({**narration(lip_sync(counted(18))), **edits}, catalog=catalog)
        )

        assert fits == []
        assert "over the 17 that" in over[0].message

    @pytest.mark.parametrize(("short", "flagged"), [(EPSILON / 2, 0), (2 * EPSILON, 1)])
    def test_a_budget_within_the_tolerance_of_a_whole_number_is_that_number(
        self, make_subject: MakeSubject, shipped_catalog: Catalog, short: float, flagged: int
    ) -> None:
        # In a shot of 15 s the budget is the band itself: 17 words less a hair.
        catalog = with_lipsync_band(shipped_catalog, 17 - short, 17 - short)
        edits = {"shots[1].planned_s": 15}

        found = lipsync_words(
            make_subject({**narration(lip_sync(counted(17))), **edits}, catalog=catalog)
        )

        assert len(found) == flagged

    def test_the_seconds_asked_for_are_not_pushed_up_by_float_noise(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # 29 words at 8.7 per 15 s need 50 s, but the float quotient is 50.00000000000001.
        catalog = with_lipsync_band(shipped_catalog, 8.7, 8.7)

        (issue,) = lipsync_words(make_subject(narration(lip_sync(counted(29))), catalog=catalog))

        assert issue.suggested_fix is not None
        assert issue.suggested_fix.endswith("or plan the shot at 50 s or more.")

    def test_the_fix_gives_a_word_count_or_a_longer_shot(self, make_subject: MakeSubject) -> None:
        (issue,) = lipsync_words(make_subject(narration(lip_sync(counted(6)))))

        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Cut the lip-sync speech of shot s02 to 5 words or fewer, or plan the shot at 5 s "
            "or more."
        )

    def test_a_single_word_is_not_pluralised(self, make_subject: MakeSubject) -> None:
        edits = {**narration(lip_sync(counted(2))), "shots[1].planned_s": 1}

        (issue,) = lipsync_words(make_subject(edits))

        assert issue.suggested_fix == (
            "Cut the lip-sync speech of shot s02 to 1 word or fewer, or plan the shot at 2 s "
            "or more."
        )

    def test_the_budget_is_the_upper_end_of_the_band_the_profile_documents(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_lipsync_band(shipped_catalog, 10, 12)

        three = lipsync_words(make_subject(narration(lip_sync(counted(3))), catalog=catalog))
        four = lipsync_words(make_subject(narration(lip_sync(counted(4))), catalog=catalog))

        assert three == []
        assert [issue.message for issue in four] == [
            "Shot s02 asks the generator to lip-sync 4 words in 4 s, "
            "over the 3 that seedance-2.5 syncs reliably in that time"
        ]
        assert "at 12 words per 15 s" in four[0].quote

    def test_only_lip_sync_lines_count_against_the_budget(self, make_subject: MakeSubject) -> None:
        edits = narration(
            line(counted(30), ident="over", shot="s02"),
            lip_sync(counted(5), ident="synced"),
        )

        assert lipsync_words(make_subject(edits)) == []

    def test_lip_sync_lines_of_one_shot_are_added_up_and_named_together(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(lip_sync(counted(3), ident="a"), lip_sync(counted(3, "other"), ident="b"))

        (issue,) = lipsync_words(make_subject(edits))

        assert issue.path == "narration[0].tts_text"
        assert issue.message.startswith("Shot s02 asks the generator to lip-sync 6 words in 4 s")
        assert issue.quote.startswith(
            "narration[0].tts_text, narration[1].tts_text hold 6 spoken words; "
        )

    def test_each_shot_is_held_to_its_own_budget(self, make_subject: MakeSubject) -> None:
        edits = narration(
            lip_sync(counted(3), ident="a", shot="s02"),
            lip_sync(counted(6), ident="b", shot="s03"),
        )

        (issue,) = lipsync_words(make_subject(edits))

        assert issue.path == "narration[1].tts_text"
        assert issue.message.startswith("Shot s03 asks the generator to lip-sync 6 words in 4 s")

    def test_every_shot_over_its_budget_is_flagged_in_package_order(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(
            lip_sync(counted(6), ident="a", shot="s02"),
            lip_sync(counted(6), ident="b", shot="s03"),
        )

        assert paths(lipsync_words(make_subject(edits))) == [
            "narration[0].tts_text",
            "narration[1].tts_text",
        ]

    def test_one_spoken_word_is_not_pluralised(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_lipsync_band(shipped_catalog, 1, 1)

        (issue,) = lipsync_words(make_subject(narration(lip_sync("Hi")), catalog=catalog))

        assert issue.message.startswith("Shot s02 asks the generator to lip-sync 1 word in 4 s")
        assert issue.quote.startswith("narration[0].tts_text holds 1 spoken word;")

    def test_audio_tags_and_bare_punctuation_are_no_words(self, make_subject: MakeSubject) -> None:
        edits = narration(lip_sync(f"[whispers] [sighs] {counted(5)} -- ..."))

        assert lipsync_words(make_subject(edits)) == []

    def test_a_line_of_tags_alone_says_nothing(self, make_subject: MakeSubject) -> None:
        assert lipsync_words(make_subject(narration(lip_sync("[sighs]")))) == []

    def test_words_of_another_alphabet_count(self, make_subject: MakeSubject) -> None:
        edits = narration(lip_sync("Привет всем кто нас слушает сегодня"))

        assert paths(lipsync_words(make_subject(edits))) == ["narration[0].tts_text"]

    def test_the_text_made_for_speech_is_what_is_counted(self, make_subject: MakeSubject) -> None:
        entry = {**lip_sync("short"), "tts_text": counted(6)}

        assert paths(lipsync_words(make_subject(narration(entry)))) == ["narration[0].tts_text"]

    def test_without_it_the_plain_text_is_counted(self, make_subject: MakeSubject) -> None:
        entry = lip_sync(counted(6), plain=True)

        assert paths(lipsync_words(make_subject(narration(entry)))) == ["narration[0].text"]

    def test_a_line_on_a_shot_the_package_lacks_is_left_to_the_reference_check(
        self, make_subject: MakeSubject, caplog: pytest.LogCaptureFixture
    ) -> None:
        edits = narration(lip_sync(counted(30), shot="s99"))

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_lines"):
            reason = skipped(lambda: lipsync_words(make_subject(edits)))

        assert reason == NO_LIP_SYNC
        assert "s99" in caplog.text

    @pytest.mark.parametrize("planned", [0, -3])
    def test_a_shot_with_no_window_is_left_to_the_schema_check(
        self, make_subject: MakeSubject, caplog: pytest.LogCaptureFixture, planned: int
    ) -> None:
        edits = {**narration(lip_sync(counted(30))), "shots[1].planned_s": planned}

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_timing"):
            reason = skipped(lambda: lipsync_words(make_subject(edits)))

        assert reason == NO_LIP_SYNC
        assert f"the shot s02 is planned at {planned} s" in caplog.text


class TestSlotRatio:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_fit_their_shots(self, make_subject: MakeSubject, base: str) -> None:
        assert slot_ratio(make_subject(base=base)) == []

    @pytest.mark.parametrize(
        ("planned", "words", "flagged"),
        [
            (1, 2, False),
            (1, 3, True),
            (4, 10, False),
            (4, 11, True),
            (10, 25, False),
            (10, 26, True),
        ],
    )
    def test_a_line_fits_up_to_the_natural_tempo_where_the_route_takes_no_speed(
        self, make_subject: MakeSubject, planned: int, words: int, flagged: bool
    ) -> None:
        edits = {**narration(line(counted(words))), "shots[0].planned_s": planned}

        assert bool(slot_ratio(make_subject(edits))) is flagged

    def test_a_line_that_fits_only_at_the_documented_speed_overruns_where_none_can_be_set(
        self, make_subject: MakeSubject, speedy: Catalog
    ) -> None:
        edits = narration(line(counted(12)))

        assert slot_ratio(make_subject(edits, catalog=speedy)) == []
        assert paths(slot_ratio(make_subject(edits))) == ["narration[0].tts_text"]

    def test_the_finding_names_the_words_the_tempo_the_window_and_the_limit(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = slot_ratio(make_subject(narration(line(counted(13)))))

        assert (issue.path, issue.message, issue.quote) == (
            "narration[0].tts_text",
            "The line narration_s01 takes 5.03 s to say in a shot planned at 4 s, "
            "a ratio of 1.26 against a limit of 1",
            "narration[0].tts_text holds 13 spoken words; at 2.584 words per second "
            "(eleven_v3@1) that is 5.03 s against shots[0].planned_s = 4; "
            "the limit is the natural tempo, as takes_speed of eleven_v3@1 is false",
        )

    def test_the_fix_gives_the_words_that_fit_or_the_seconds_that_are_needed(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = slot_ratio(make_subject(narration(line(counted(13)))))

        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Cut the line to 10 words or fewer, or plan the shot at 6 s or more."
        )

    def test_the_line_id_is_folded_to_one_line_and_cut(self, make_subject: MakeSubject) -> None:
        edits = narration(line(counted(13), ident="a\nb"), line(counted(13), ident="c" * 100))

        folded, cut = slot_ratio(make_subject({**edits, "shots[1].planned_s": 4}))

        assert folded.message.startswith("The line a b takes ")
        assert cut.message.startswith(f"The line {'c' * 57}... takes ")

    def test_one_word_that_does_not_fit_is_not_pluralised(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 0.5)
        edits = {**narration(line("Hi")), "shots[0].planned_s": 1}

        (issue,) = slot_ratio(make_subject(edits, catalog=catalog))

        assert issue.quote.startswith("narration[0].tts_text holds 1 spoken word;")

    def test_a_ratio_exactly_at_the_natural_tempo_on_paper_fits_despite_float_noise(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # 69 words at 2.3 per second over 30 s is 1 on paper, 1.0000000000000002 as a float.
        catalog = with_tempo(shipped_catalog, 2.3)
        edits = {"shots[0].planned_s": 30}

        assert (
            slot_ratio(make_subject({**narration(line(counted(69))), **edits}, catalog=catalog))
            == []
        )

    def test_a_line_of_tags_alone_needs_no_time(self, make_subject: MakeSubject) -> None:
        assert slot_ratio(make_subject(narration(line("[sighs] [pause]")))) == []

    def test_audio_tags_are_not_counted_as_words(self, make_subject: MakeSubject) -> None:
        assert slot_ratio(make_subject(narration(line(f"[calm] [slowly] {counted(10)}")))) == []

    def test_the_text_made_for_speech_is_what_the_voice_says(
        self, make_subject: MakeSubject
    ) -> None:
        entry = {**line("1993"), "tts_text": f"[dry] {counted(13)}"}

        assert paths(slot_ratio(make_subject(narration(entry)))) == ["narration[0].tts_text"]

    def test_without_it_the_plain_text_is_said(self, make_subject: MakeSubject) -> None:
        entry = line(counted(13), plain=True)

        assert paths(slot_ratio(make_subject(narration(entry)))) == ["narration[0].text"]

    def test_each_line_is_held_to_the_window_of_its_own_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **narration(
                line(counted(13), ident="a", shot="s01"),
                line(counted(13), ident="b", shot="s02"),
            ),
            "shots[1].planned_s": 10,
        }

        assert paths(slot_ratio(make_subject(edits))) == ["narration[0].tts_text"]

    def test_every_line_that_is_over_is_flagged(self, make_subject: MakeSubject) -> None:
        edits = narration(
            line(counted(13), ident="a", shot="s01"),
            line(counted(5), ident="b", shot="s02"),
            line(counted(14), ident="c", shot="s03"),
        )

        assert paths(slot_ratio(make_subject(edits))) == [
            "narration[0].tts_text",
            "narration[2].tts_text",
        ]

    def test_words_of_another_alphabet_are_timed_too(self, make_subject: MakeSubject) -> None:
        edits = narration(line(" ".join(["слово"] * 13)))

        assert paths(slot_ratio(make_subject(edits))) == ["narration[0].tts_text"]

    def test_a_line_on_a_shot_the_package_lacks_is_left_to_the_reference_check(
        self, make_subject: MakeSubject, caplog: pytest.LogCaptureFixture
    ) -> None:
        edits = narration(line(counted(40), shot="s99"))

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_lines"):
            reason = skipped(lambda: slot_ratio(make_subject(edits)))

        assert reason == NO_LINE_IN_A_SHOT
        assert "s99" in caplog.text

    def test_a_shot_with_no_window_is_left_to_the_schema_check(
        self, make_subject: MakeSubject, caplog: pytest.LogCaptureFixture
    ) -> None:
        edits = {**narration(line(counted(40))), "shots[0].planned_s": 0}

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_timing"):
            reason = skipped(lambda: slot_ratio(make_subject(edits)))

        assert reason == NO_LINE_IN_A_SHOT
        assert "the shot s01 is planned at 0 s" in caplog.text

    def test_a_brief_without_a_voice_profile_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no voice profile"):
            slot_ratio(make_subject({"brief.voice_profile": None}))


class TestSlotRatioOnAMeasuredLine:
    def test_the_measured_length_judges_a_line_that_its_words_say_fits(
        self, make_subject: MakeSubject
    ) -> None:
        # 8 words are 3.1 s at the tempo of the voice, inside the 4 s shot; the file runs 5 s.
        entry = {**line(counted(8)), "measured_duration_s": 5.0}

        (issue,) = slot_ratio(make_subject(narration(entry)))

        assert issue.message == (
            "The line narration_s01 takes 5.00 s to say in a shot planned at 4 s, "
            "a ratio of 1.25 against a limit of 1"
        )
        assert "measured_duration_s is 5.00 s, read from the voiced file" in issue.quote

    def test_the_measured_length_clears_a_line_that_its_words_say_overruns(
        self, make_subject: MakeSubject
    ) -> None:
        entry = {**line(counted(13)), "measured_duration_s": 3.8}

        assert slot_ratio(make_subject(narration(entry))) == []

    def test_the_fix_counts_the_words_at_the_pace_of_the_measured_line(
        self, make_subject: MakeSubject
    ) -> None:
        entry = {**line(counted(10)), "measured_duration_s": 8.0}

        (issue,) = slot_ratio(make_subject(narration(entry)))

        assert issue.suggested_fix == (
            "Cut the line to 5 words or fewer, or plan the shot at 8 s or more."
        )


class TestSlotRatioWhereTheRouteTakesASpeed:
    """A voice whose endpoint has a speed input may be played up to the speed it documents."""

    @pytest.mark.parametrize(
        ("planned", "words", "flagged"),
        [
            (1, 3, False),
            (1, 4, True),
            (4, 12, False),
            (4, 13, True),
            (10, 31, False),
            (10, 32, True),
        ],
    )
    def test_a_line_fits_up_to_the_fastest_speed_the_voice_documents(
        self, make_subject: MakeSubject, speedy: Catalog, planned: int, words: int, flagged: bool
    ) -> None:
        edits = {**narration(line(counted(words))), "shots[0].planned_s": planned}

        assert bool(slot_ratio(make_subject(edits, catalog=speedy))) is flagged

    def test_the_finding_names_the_words_the_tempo_the_window_and_the_limit(
        self, make_subject: MakeSubject, speedy: Catalog
    ) -> None:
        (issue,) = slot_ratio(make_subject(narration(line(counted(13))), catalog=speedy))

        assert (issue.path, issue.message, issue.quote) == (
            "narration[0].tts_text",
            "The line narration_s01 takes 5.03 s to say in a shot planned at 4 s, "
            "a ratio of 1.26 against a limit of 1.2",
            "narration[0].tts_text holds 13 spoken words; at 2.584 words per second "
            "(eleven_v3@1) that is 5.03 s against shots[0].planned_s = 4; "
            "the limit is the fastest speed eleven_v3@1 documents",
        )

    def test_the_fix_gives_the_words_that_fit_or_the_seconds_that_are_needed(
        self, make_subject: MakeSubject, speedy: Catalog
    ) -> None:
        (issue,) = slot_ratio(make_subject(narration(line(counted(13))), catalog=speedy))

        assert issue.suggested_fix == (
            "Cut the line to 12 words or fewer, or plan the shot at 5 s or more."
        )

    def test_a_ratio_that_is_exactly_the_limit_on_paper_fits_despite_float_noise(
        self, make_subject: MakeSubject, speedy: Catalog
    ) -> None:
        # 69 words at 2.3 per second over 25 s is 1.2 on paper, 1.2000000000000002 as a float.
        catalog = with_tempo(speedy, 2.3)
        edits = {"shots[0].planned_s": 25}

        assert (
            slot_ratio(make_subject({**narration(line(counted(69))), **edits}, catalog=catalog))
            == []
        )

    @pytest.mark.parametrize(("over", "flagged"), [(EPSILON / 2, 0), (2 * EPSILON, 1)])
    def test_a_ratio_within_the_tolerance_of_the_limit_fits(
        self, make_subject: MakeSubject, speedy: Catalog, over: float, flagged: int
    ) -> None:
        # 20 words in 10 s need a speed of 2 / tempo, so this tempo gives 1.2 plus a hair.
        catalog = with_tempo(speedy, 2 / (1.2 + over))
        edits = {"shots[0].planned_s": 10}

        found = slot_ratio(make_subject({**narration(line(counted(20))), **edits}, catalog=catalog))

        assert len(found) == flagged

    def test_the_fix_is_not_thrown_off_by_float_noise(
        self, make_subject: MakeSubject, speedy: Catalog
    ) -> None:
        # 25 s at 2.3 words per second and 1.2 times the speed hold 69 words, as 68.99999999999999.
        catalog = with_tempo(speedy, 2.3)
        edits = {"shots[0].planned_s": 25}

        (issue,) = slot_ratio(
            make_subject({**narration(line(counted(70))), **edits}, catalog=catalog)
        )

        assert issue.suggested_fix == (
            "Cut the line to 69 words or fewer, or plan the shot at 26 s or more."
        )

    def test_the_seconds_asked_for_are_not_pushed_up_by_float_noise(
        self, make_subject: MakeSubject, speedy: Catalog
    ) -> None:
        # 21 words at 2.5 per second and 1.2 times the speed need 7 s, as 7.000000000000001.
        catalog = with_tempo(speedy, 2.5)

        (issue,) = slot_ratio(make_subject(narration(line(counted(21))), catalog=catalog))

        assert issue.suggested_fix == (
            "Cut the line to 12 words or fewer, or plan the shot at 7 s or more."
        )

    def test_a_ratio_exactly_at_the_wall_of_the_design_fits(
        self, make_subject: MakeSubject, speedy: Catalog
    ) -> None:
        catalog = with_tempo(speedy, 2.0, speed=None)

        assert slot_ratio(make_subject(narration(line(counted(10))), catalog=catalog)) == []

    def test_a_voice_that_documents_no_speed_is_held_to_the_wall_of_the_design(
        self, make_subject: MakeSubject, speedy: Catalog
    ) -> None:
        catalog = with_tempo(speedy, 2.0, speed=None)

        (issue,) = slot_ratio(make_subject(narration(line(counted(11))), catalog=catalog))

        assert issue.message.endswith("a ratio of 1.38 against a limit of 1.25")
        assert issue.quote.endswith("the limit is the wall of the design (speed.design_wall)")
        assert issue.suggested_fix == (
            "Cut the line to 10 words or fewer, or plan the shot at 5 s or more."
        )

    def test_the_same_line_is_over_for_a_voice_that_documents_a_slower_top_speed(
        self, make_subject: MakeSubject, speedy: Catalog
    ) -> None:
        catalog = with_tempo(speedy, 2.0)

        (issue,) = slot_ratio(make_subject(narration(line(counted(10))), catalog=catalog))

        assert issue.message.endswith("a ratio of 1.25 against a limit of 1.2")

    def test_a_speed_the_voice_documents_is_no_use_where_the_route_takes_none(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0, speed=None, takes_speed=False)

        (issue,) = slot_ratio(make_subject(narration(line(counted(9))), catalog=catalog))

        assert issue.message.endswith("a ratio of 1.12 against a limit of 1")


class TestRuntimeEstimate:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_fit_their_runtime(self, make_subject: MakeSubject, base: str) -> None:
        assert runtime_estimate(make_subject(base=base)) == []

    def test_a_package_with_no_voiced_text_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: runtime_estimate(make_subject({"narration": []}))) == NO_VOICED_TEXT

    def test_lines_of_tags_alone_say_nothing_to_time(self, make_subject: MakeSubject) -> None:
        subject = make_subject(narration(line("[sighs]")))

        assert skipped(lambda: runtime_estimate(subject)) == NO_VOICED_TEXT

    def test_no_voiced_text_is_skipped_whatever_the_runtime_says(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration": [], "brief.runtime_s": -1})

        assert skipped(lambda: runtime_estimate(subject)) == NO_VOICED_TEXT

    def test_one_word_that_does_not_fit_is_flagged_and_not_pluralised(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**narration(line("Hi")), "brief.runtime_s": 0.1}

        (issue,) = runtime_estimate(make_subject(edits, script=NO_SPEECH))

        assert issue.quote.startswith("narration holds 1 spoken word;")

    def test_the_words_that_fit_are_cut_to_whole_words(self, make_subject: MakeSubject) -> None:
        (issue,) = runtime_estimate(make_subject(narration(line(counted(50)))))

        assert issue.suggested_fix == (
            "Cut the voiced text to 41 words or fewer, or lengthen the piece to 20 s or more."
        )

    def test_the_seconds_asked_for_are_not_pushed_up_by_float_noise(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # 69 words at 2.3 per second are 30 s on paper and 30.000000000000004 as a float.
        catalog = with_tempo(shipped_catalog, 2.3)
        edits = {**narration(line(counted(69))), "brief.runtime_s": 29}

        (issue,) = runtime_estimate(make_subject(edits, catalog=catalog))

        assert issue.suggested_fix == (
            "Cut the voiced text to 66 words or fewer, or lengthen the piece to 30 s or more."
        )

    @pytest.mark.parametrize(("runtime", "flagged"), [(10 - EPSILON / 2, 0), (10 - 2 * EPSILON, 1)])
    def test_speech_within_the_tolerance_of_the_runtime_fits(
        self, make_subject: MakeSubject, shipped_catalog: Catalog, runtime: float, flagged: int
    ) -> None:
        # 20 words at 2 per second take 10 s.
        catalog = with_tempo(shipped_catalog, 2.0)
        edits = {**narration(line(counted(20))), "brief.runtime_s": runtime}

        assert len(runtime_estimate(make_subject(edits, catalog=catalog))) == flagged

    def test_speech_that_is_exactly_the_runtime_on_paper_fits_despite_float_noise(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # 69 words at 2.3 per second are 30 s on paper and 30.000000000000004 as a float.
        catalog = with_tempo(shipped_catalog, 2.3)
        edits = {**narration(line(counted(69))), "brief.runtime_s": 30}

        assert runtime_estimate(make_subject(edits, catalog=catalog)) == []

    def test_the_words_that_fit_are_not_lost_to_float_noise(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # 50 s at 2.3 words per second hold 115 words, as 114.99999999999999.
        catalog = with_tempo(shipped_catalog, 2.3)
        edits = {**narration(line(counted(116))), "brief.runtime_s": 50}

        (issue,) = runtime_estimate(make_subject(edits, catalog=catalog))

        assert issue.suggested_fix is not None
        assert issue.suggested_fix.startswith("Cut the voiced text to 115 words or fewer")

    def test_speech_that_just_fits_the_runtime_is_fine(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)

        assert runtime_estimate(make_subject(narration(line(counted(32))), catalog=catalog)) == []

    def test_speech_that_needs_more_than_the_runtime_is_flagged_on_the_runtime(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)

        (issue,) = runtime_estimate(make_subject(narration(line(counted(33))), catalog=catalog))

        assert (issue.path, issue.message, issue.quote) == (
            "brief.runtime_s",
            "The voiced text takes 16.50 s to say but the piece runs 16 s",
            "narration holds 33 spoken words; at 2 words per second (eleven_v3@1, "
            "tempo.eleven_v3) that is 16.50 s against brief.runtime_s = 16",
        )

    def test_the_fix_gives_the_words_that_fit_or_the_length_that_is_needed(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)

        (issue,) = runtime_estimate(make_subject(narration(line(counted(33))), catalog=catalog))

        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Cut the voiced text to 32 words or fewer, or lengthen the piece to 17 s or more."
        )

    def test_the_words_of_all_the_lines_are_added_up(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)
        edits = narration(
            line(counted(20), ident="a", shot="s01"),
            line(counted(13, "other"), ident="b", shot="s02", mode="lip_sync"),
        )

        (issue,) = runtime_estimate(make_subject(edits, catalog=catalog))

        assert "narration holds 33 spoken words" in issue.quote

    def test_the_tempo_is_that_of_the_voice_the_brief_names(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)

        named = runtime_estimate(make_subject(narration(line(counted(33))), catalog=catalog))
        edits = {**narration(line(counted(33))), "brief.voice_profile": None}
        unnamed = runtime_estimate(make_subject(edits, catalog=catalog))

        assert len(named) == 1
        assert unnamed == []

    def test_a_brief_without_a_voice_uses_a_human_audiobook_narrator(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**narration(line(counted(42))), "brief.voice_profile": None}

        (issue,) = runtime_estimate(make_subject(edits))

        assert issue.quote == (
            "narration holds 42 spoken words; at 2.583 words per second "
            "(a human audiobook narrator, tempo.human_audiobook) that is 16.26 s "
            "against brief.runtime_s = 16"
        )

    def test_a_voice_the_plugin_does_not_ship_falls_back_to_the_human_narrator(
        self, make_subject: MakeSubject, caplog: pytest.LogCaptureFixture
    ) -> None:
        edits = {**narration(line(counted(42))), "brief.voice_profile": "other@1"}

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_timing"):
            (issue,) = runtime_estimate(make_subject(edits))

        assert "a human audiobook narrator" in issue.quote
        assert "there is no voice profile 'other'" in caplog.text

    @pytest.mark.parametrize("runtime", [0, -5])
    def test_a_runtime_that_is_no_time_at_all_is_flagged_without_failing(
        self, make_subject: MakeSubject, runtime: int
    ) -> None:
        edits = {**narration(line(counted(5))), "brief.runtime_s": runtime}

        (issue,) = runtime_estimate(make_subject(edits))

        assert issue.suggested_fix is not None
        assert issue.suggested_fix.startswith("Cut the voiced text to 0 words or fewer")

    def test_words_of_another_alphabet_are_timed_too(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_tempo(shipped_catalog, 2.0)
        edits = narration(line(" ".join(["слово"] * 33)))

        assert paths(runtime_estimate(make_subject(edits, catalog=catalog))) == ["brief.runtime_s"]


class SubjectArguments(TypedDict):
    edits: Json
    script: str


def said_in_16_s(
    words: int, *, family: str = "social", mode: str = "visual_first"
) -> SubjectArguments:
    """Arguments for `make_subject`: a narrator who says `words` words in a piece of 16 s."""
    edits = {
        **narration(line(counted(words))),
        "brief.runtime_s": 16,
        "brief.family": family,
        "brief.text_mode": mode,
    }
    return {"edits": edits, "script": screenplay(("NARRATOR (V.O.)", counted(words)))}


class TestRuntimeEstimateAndTheSpeechBand:
    @pytest.mark.parametrize(
        ("family", "mode", "words"),
        [
            ("social", "visual_first", 48),
            ("social", "visual_first", 42),
            ("social", "balanced", 100),
            ("social", "speech_first", 42),
            ("narrative", "speech_first", 60),
            ("ad", "visual_first", 100),
        ],
        ids=[
            "far above a slow band",
            "just above the voice",
            "above a middle band",
            "the top of the band is the voice",
            "another family",
            "an ad that speaks little",
        ],
    )
    def test_a_band_that_asks_for_fewer_words_than_the_voice_can_say_speaks_for_the_piece(
        self, make_subject: MakeSubject, family: str, mode: str, words: int
    ) -> None:
        subject = make_subject(**said_in_16_s(words, family=family, mode=mode))

        assert (len(band(subject)), runtime_estimate(subject)) == (1, [])

    def test_the_same_words_are_flagged_by_the_estimate_when_the_band_is_off(
        self, make_subject: MakeSubject
    ) -> None:
        arguments = said_in_16_s(48)
        subject = make_subject(
            {**arguments["edits"], "brief.wordless": True}, script=arguments["script"]
        )

        assert skipped(lambda: band(subject)) == WORDLESS
        assert paths(runtime_estimate(subject)) == ["brief.runtime_s"]

    @pytest.mark.parametrize(
        ("family", "mode", "words"),
        [("ad", "balanced", 43), ("ad", "balanced", 100), ("explainer", "balanced", 48)],
    )
    def test_a_band_looser_than_the_voice_leaves_the_estimate_to_say_what_the_band_does_not(
        self, make_subject: MakeSubject, family: str, mode: str, words: int
    ) -> None:
        subject = make_subject(**said_in_16_s(words, family=family, mode=mode))

        assert (len(band(subject)), len(runtime_estimate(subject))) == (1, 1)

    @pytest.mark.parametrize(
        ("family", "mode", "words"), [("ad", "balanced", 42), ("explainer", "balanced", 45)]
    )
    def test_a_pace_the_band_allows_but_the_voice_cannot_keep_is_the_estimates_alone(
        self, make_subject: MakeSubject, family: str, mode: str, words: int
    ) -> None:
        subject = make_subject(**said_in_16_s(words, family=family, mode=mode))

        assert (band(subject), paths(runtime_estimate(subject))) == ([], ["brief.runtime_s"])

    def test_when_a_text_mode_would_hold_the_pace_cutting_is_not_the_band_s_only_advice(
        self, make_subject: MakeSubject
    ) -> None:
        # An ad of 158 words a minute is above visual_first, but balanced holds it.
        subject = make_subject(**said_in_16_s(42, family="ad", mode="visual_first"))

        (issue,) = band(subject)

        assert "or declare balanced or speech_first as the text mode" in str(issue.suggested_fix)
        assert paths(runtime_estimate(subject)) == ["brief.runtime_s"]

    def test_the_cut_the_band_asks_for_clears_the_estimate_too(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = band(make_subject(**said_in_16_s(48)))
        assert issue.suggested_fix == "Cut the dialogue to 16 words or fewer."

        cut = make_subject(**said_in_16_s(16))

        assert (band(cut), runtime_estimate(cut)) == ([], [])

    def test_a_piece_cut_from_footage_is_not_held_to_the_band_so_the_estimate_speaks(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**narration(line(counted(60), shot="f03")), "brief.runtime_s": 15}
        subject = make_subject(
            edits, base="kitchen", script=screenplay(("NARRATOR (V.O.)", counted(60)))
        )

        assert paths(runtime_estimate(subject)) == ["brief.runtime_s"]

    def test_narration_longer_than_the_script_is_flagged_by_the_estimate_alone(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(**said_in_16_s(60) | {"script": NO_SPEECH})

        assert (band(subject), paths(runtime_estimate(subject))) == ([], ["brief.runtime_s"])


class TestSlotRatioAndTheLipsyncBudget:
    def test_a_lip_sync_line_in_a_shot_over_the_budget_is_left_to_the_budget(
        self, make_subject: MakeSubject
    ) -> None:
        # 14 words in 4 s are a ratio of 1.35 against the voice's 1.2; the budget is 5 words.
        subject = make_subject(narration(lip_sync(counted(14))))

        assert (paths(lipsync_words(subject)), slot_ratio(subject)) == (
            ["narration[0].tts_text"],
            [],
        )

    def test_every_lip_sync_line_of_a_shot_over_the_budget_is_left_to_it(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(
            lip_sync(counted(2), ident="a"), lip_sync(counted(14, "other"), ident="b")
        )
        subject = make_subject(edits)

        assert (len(lipsync_words(subject)), slot_ratio(subject)) == (1, [])

    def test_a_voice_over_in_the_same_shot_is_still_held_to_the_window(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(
            lip_sync(counted(14), ident="a"), line(counted(14, "other"), ident="b", shot="s02")
        )

        assert paths(slot_ratio(make_subject(edits))) == ["narration[1].tts_text"]

    def test_a_lip_sync_line_in_a_shot_that_fits_the_budget_is_held_to_the_window(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        # A budget of 60 words per 15 s lets a 4 s shot carry 16 words, so 13 words are within it.
        catalog = with_lipsync_band(shipped_catalog, 40, 60)
        subject = make_subject(narration(lip_sync(counted(13))), catalog=catalog)

        assert (lipsync_words(subject), paths(slot_ratio(subject))) == (
            [],
            ["narration[0].tts_text"],
        )

    def test_a_lip_sync_line_is_held_to_the_window_when_the_budget_cannot_be_judged(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(
            {**narration(lip_sync(counted(14))), "brief.generator_profile": None}
        )

        assert paths(slot_ratio(subject)) == ["narration[0].tts_text"]

    def test_a_piece_cut_from_footage_has_no_lip_sync_budget_to_leave_lines_to(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **narration(line(counted(20), shot="f01", mode="lip_sync", speaker="narrator")),
            "brief.generator_profile": "seedance-2.5@1",
        }

        assert paths(slot_ratio(make_subject(edits, base="kitchen"))) == ["narration[0].tts_text"]

    @pytest.mark.parametrize(
        "fix",
        [{"words": 5, "planned_s": 4}, {"words": 14, "planned_s": 11}],
        ids=["cut to the budget", "plan the longer shot"],
    )
    def test_the_fix_of_the_budget_brings_the_line_under_the_window_too(
        self, make_subject: MakeSubject, fix: dict[str, int]
    ) -> None:
        edits = {
            **narration(lip_sync(counted(fix["words"]))),
            "shots[1].planned_s": fix["planned_s"],
        }
        subject = make_subject(edits)

        assert (lipsync_words(subject), slot_ratio(subject)) == ([], [])

    def test_the_budget_of_the_shipped_generator_is_slower_than_the_fastest_voice(
        self, make_subject: MakeSubject
    ) -> None:
        # Else the fix of the budget could leave a line that TIM-007 would still flag.
        subject = make_subject()
        syncs_per_second = subject.generator.lipsync_words.band[1] / 15
        fastest = subject.voice.tempo.number * (subject.voice.max_speed or 1)

        assert syncs_per_second < fastest
