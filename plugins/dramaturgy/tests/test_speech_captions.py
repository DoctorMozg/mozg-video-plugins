"""SND-006: captions inside the subtitle limits of the language pack."""

from __future__ import annotations

import logging
from collections.abc import Callable

import pytest
from dramakit.catalog import Catalog
from dramakit.export_model import Entry
from dramakit.findings import FixKind
from dramakit.speech_captions import subtitle_limits
from dramakit.subject import Subject
from export_docs import manifest_of
from issue_docs import skipped
from speech_catalogs import with_rate
from speech_docs import Json, caption, line, narration, overlays, paths, span

MakeSubject = Callable[..., Subject]

NO_CAPTION = "the package has no caption overlay, so no subtitle limit applies"
ADULTS: Json = {"brief.youngest_viewer_age": 25}
CHILDREN: Json = {"brief.youngest_viewer_age": 8}


def timed(text: str, start_s: float, end_s: float) -> Json:
    """A caption on the first shot that is shown from `start_s` to `end_s`."""
    return {**caption(text), "range_s": span(start_s, end_s)}


def voiced(text: str, seconds: float | None, *, ident: str = "narration_s01") -> Json:
    """A line of the first shot, which takes `seconds` to say, or an unknown time for None."""
    return {**line(text, ident=ident), "est_duration_s": seconds}


# The harbour caption writes down the harbour line (39 characters) on a shot of 4 s.
HARBOUR_LINE = "The harbour wakes before the town does."
TWO_ROWS = "a" * 40 + "\n" + "b" * 41


class TestSubtitleLimits:
    def test_the_harbour_example_stays_inside_the_limits(self, make_subject: MakeSubject) -> None:
        assert subtitle_limits(make_subject()) == []

    def test_the_kitchen_example_has_no_caption_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject(overlays(), base="kitchen")

        assert skipped(lambda: subtitle_limits(subject)) == NO_CAPTION

    def test_only_captions_are_held_to_the_limits(self, make_subject: MakeSubject) -> None:
        long_text = "word " * 60 + "\nsecond\nthird\nfourth"
        edits = overlays(
            caption(long_text, ident="a", kind="title"),
            caption(long_text, ident="b", kind="on_screen_text"),
        )

        assert skipped(lambda: subtitle_limits(make_subject(edits))) == NO_CAPTION

    def test_a_caption_beside_other_overlays_is_the_only_one_held_to_the_limits(
        self, make_subject: MakeSubject
    ) -> None:
        long_text = "word " * 60 + "\nsecond\nthird\nfourth"
        edits = overlays(
            caption(HARBOUR_LINE, ident="a"),
            caption(long_text, ident="b", kind="title"),
            caption(long_text, ident="c", kind="on_screen_text"),
        )

        assert subtitle_limits(make_subject(edits)) == []

    def test_a_package_without_overlays_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"overlays": []})

        assert skipped(lambda: subtitle_limits(subject)) == NO_CAPTION

    @pytest.mark.parametrize(("length", "flagged"), [(41, False), (42, False), (43, True)])
    def test_a_line_may_hold_forty_two_characters(
        self, make_subject: MakeSubject, length: int, flagged: bool
    ) -> None:
        edits = {**overlays(caption("x" * length)), "shots[0].planned_s": 30}

        assert bool(subtitle_limits(make_subject(edits))) is flagged

    def test_a_line_that_is_too_long_is_told_to_break(self, make_subject: MakeSubject) -> None:
        edits = {**overlays(caption("x" * 50)), "shots[0].planned_s": 30}

        (issue,) = subtitle_limits(make_subject(edits))

        assert (issue.path, issue.message, issue.quote) == (
            "overlays[0].text",
            "The caption line_s01 has 1 line over 42 characters, the longest 50",
            "overlays[0].text holds a line of 50 characters; subtitles.characters_per_line = 42",
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == "Break the text into 2 lines of 42 characters or fewer."

    def test_a_caption_that_cannot_fit_its_lines_is_told_to_split(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**overlays(caption("x" * 100)), "shots[0].planned_s": 30}

        (issue,) = subtitle_limits(make_subject(edits))

        assert (
            issue.suggested_fix
            == "Split the caption: its 100 characters do not fit in 2 lines of 42."
        )

    def test_a_caption_that_just_fits_its_lines_is_told_to_break(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**overlays(caption("x" * 84)), "shots[0].planned_s": 30}

        (issue,) = subtitle_limits(make_subject(edits))

        assert issue.suggested_fix == "Break the text into 2 lines of 42 characters or fewer."

    def test_every_long_line_is_counted(self, make_subject: MakeSubject) -> None:
        edits = {**overlays(caption("a" * 43 + "\n" + "b" * 50)), "shots[0].planned_s": 30}

        (issue,) = subtitle_limits(make_subject(edits))

        assert (
            issue.message == "The caption line_s01 has 2 lines over 42 characters, the longest 50"
        )

    @pytest.mark.parametrize(("rows", "flagged"), [(1, False), (2, False), (3, True), (4, True)])
    def test_a_subtitle_takes_two_lines(
        self, make_subject: MakeSubject, rows: int, flagged: bool
    ) -> None:
        text = "\n".join(["ab"] * rows)
        edits = {**overlays(caption(text)), "shots[0].planned_s": 30}

        assert bool(subtitle_limits(make_subject(edits))) is flagged

    def test_too_many_lines_are_told_to_be_cut_or_split(self, make_subject: MakeSubject) -> None:
        edits = {**overlays(caption("ab\ncd\nef")), "shots[0].planned_s": 30}

        (issue,) = subtitle_limits(make_subject(edits))

        assert (issue.path, issue.message, issue.quote) == (
            "overlays[0].text",
            "The caption line_s01 has 3 lines, above the 2 a subtitle takes",
            "overlays[0].text holds 3 lines; subtitles.lines = 2",
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Cut the caption to 2 lines or fewer, or split it into captions of their own."
        )

    def test_blank_lines_and_padding_are_not_counted(self, make_subject: MakeSubject) -> None:
        text = "ab\n\n   \n  " + "x" * 42 + "  \n"
        edits = {**overlays(caption(text)), "shots[0].planned_s": 30}

        assert subtitle_limits(make_subject(edits)) == []

    def test_windows_line_endings_break_lines_too(self, make_subject: MakeSubject) -> None:
        edits = {**overlays(caption("ab\r\ncd\r\nef")), "shots[0].planned_s": 30}

        assert len(subtitle_limits(make_subject(edits))) == 1

    def test_other_line_separators_break_lines_too(self, make_subject: MakeSubject) -> None:
        text = "ab\N{LINE SEPARATOR}cd\N{LINE SEPARATOR}ef"
        edits = {**overlays(caption(text)), "shots[0].planned_s": 30}

        assert len(subtitle_limits(make_subject(edits))) == 1

    def test_a_line_of_exactly_the_limit_is_not_counted_among_the_long_ones(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**overlays(caption("a" * 43 + "\n" + "b" * 42)), "shots[0].planned_s": 30}

        (issue,) = subtitle_limits(make_subject(edits))

        assert issue.message == "The caption line_s01 has 1 line over 42 characters, the longest 43"
        assert issue.quote.startswith("overlays[0].text holds a line of 43 characters;")

    def test_a_caption_of_blanks_has_nothing_to_flag(self, make_subject: MakeSubject) -> None:
        edits = {**overlays(caption("   \n  ")), "shots[0].planned_s": 30}

        assert subtitle_limits(make_subject(edits)) == []

    def test_a_shot_of_one_second_still_times_its_caption(self, make_subject: MakeSubject) -> None:
        edits = {**overlays(caption("x" * 21)), "shots[0].planned_s": 1, **ADULTS}

        (issue,) = subtitle_limits(make_subject(edits))

        assert "holds 21 characters over 1 s (shots[0].planned_s)" in issue.quote

    def test_letters_of_another_alphabet_count_one_each(self, make_subject: MakeSubject) -> None:
        fits = overlays(caption("ж" * 42))
        over = overlays(caption("ж" * 43))

        assert subtitle_limits(make_subject({**fits, "shots[0].planned_s": 30})) == []
        assert len(subtitle_limits(make_subject({**over, "shots[0].planned_s": 30}))) == 1

    @pytest.mark.parametrize(("length", "flagged"), [(40, False), (41, True)])
    def test_an_adult_audience_reads_twenty_characters_a_second(
        self, make_subject: MakeSubject, length: int, flagged: bool
    ) -> None:
        edits = {**overlays(timed("x" * length, 0, 2)), **ADULTS}

        assert bool(subtitle_limits(make_subject(edits))) is flagged

    @pytest.mark.parametrize(("length", "flagged"), [(34, False), (35, True)])
    def test_a_childrens_audience_reads_seventeen_characters_a_second(
        self, make_subject: MakeSubject, length: int, flagged: bool
    ) -> None:
        edits = {**overlays(timed("x" * length, 0, 2)), **CHILDREN}

        assert bool(subtitle_limits(make_subject(edits))) is flagged

    @pytest.mark.parametrize(
        ("age", "flagged"),
        [(0, True), (6, True), (12, True), (13, False), (17, False), (40, False)],
    )
    def test_the_childrens_speed_holds_for_a_youngest_viewer_of_twelve_or_under(
        self, make_subject: MakeSubject, age: int, flagged: bool
    ) -> None:
        edits = {**overlays(timed("x" * 35, 0, 2)), "brief.youngest_viewer_age": age}

        assert bool(subtitle_limits(make_subject(edits))) is flagged

    @pytest.mark.parametrize(
        "audience",
        ["kids aged 6-10", "children", "parents of toddlers", "ages 3 and 4", "schoolchildren"],
    )
    def test_the_words_of_the_audience_do_not_set_the_speed(
        self, make_subject: MakeSubject, audience: str
    ) -> None:
        edits = {**overlays(timed("x" * 35, 0, 2)), "brief.audience": audience}

        assert subtitle_limits(make_subject(edits)) == []

    def test_the_finding_for_adults_names_the_speed_the_window_and_how_the_limit_was_chosen(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**overlays(timed("x" * 41, 0, 2)), **ADULTS}

        (issue,) = subtitle_limits(make_subject(edits))

        assert (issue.path, issue.message, issue.quote) == (
            "overlays[0].text",
            "The caption line_s01 needs 20.5 characters per second, above the 20 "
            "that an adult audience takes",
            "overlays[0].text holds 41 characters over 2 s (overlays[0].range_s); "
            "subtitles.cps_adult = 20; brief.youngest_viewer_age = 25 is over 12, "
            "so the adult limit applies",
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Cut the caption to 40 characters or fewer, or show it for 3 s or more."
        )

    def test_the_finding_for_children_says_the_youngest_viewer_is_within_the_childrens_age(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**overlays(timed("x" * 35, 0, 2)), **CHILDREN}

        (issue,) = subtitle_limits(make_subject(edits))

        assert issue.message == (
            "The caption line_s01 needs 17.5 characters per second, above the 17 "
            "that a children's audience takes"
        )
        assert issue.quote == (
            "overlays[0].text holds 35 characters over 2 s (overlays[0].range_s); "
            "subtitles.cps_children = 17; brief.youngest_viewer_age = 8 is at most 12, "
            "so the children's limit applies"
        )
        assert issue.suggested_fix == (
            "Cut the caption to 34 characters or fewer, or show it for 3 s or more."
        )

    def test_a_brief_without_a_youngest_viewer_is_held_to_the_adult_limit_and_says_so(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**overlays(timed("x" * 41, 0, 2)), "brief.youngest_viewer_age": None}

        (issue,) = subtitle_limits(make_subject(edits))

        assert issue.quote.endswith(
            "subtitles.cps_adult = 20; brief.youngest_viewer_age is not set, "
            "so the brief names no youngest viewer and the adult limit applies"
        )

    def test_without_a_range_the_caption_is_timed_by_the_window_of_its_shot(
        self, make_subject: MakeSubject
    ) -> None:
        fits = overlays(caption("a" * 39 + "\n" + "b" * 40))
        over = overlays(caption("a" * 39 + "\n" + "b" * 41))

        assert subtitle_limits(make_subject({**fits, **ADULTS})) == []
        (issue,) = subtitle_limits(make_subject({**over, **ADULTS}))
        assert "holds 81 characters over 4 s (shots[0].planned_s)" in issue.quote

    def test_the_range_of_the_caption_is_preferred_to_the_window_of_its_shot(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = subtitle_limits(make_subject({**overlays(timed("x" * 25, 0, 1)), **ADULTS}))

        assert "holds 25 characters over 1 s (overlays[0].range_s)" in issue.quote

    def test_the_range_counts_from_its_start(self, make_subject: MakeSubject) -> None:
        fits = {**overlays(timed("x" * 40, 5, 7)), **ADULTS}
        over = {**overlays(timed("x" * 41, 5, 7)), **ADULTS}

        assert subtitle_limits(make_subject(fits)) == []
        (issue,) = subtitle_limits(make_subject(over))
        assert "holds 41 characters over 2 s (overlays[0].range_s)" in issue.quote

    def test_the_characters_that_fit_are_cut_to_whole_characters(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**overlays(timed("a" * 21 + "\n" + "b" * 21, 0, 2.5)), **CHILDREN}

        (issue,) = subtitle_limits(make_subject(edits))

        assert issue.suggested_fix == (
            "Cut the caption to 42 characters or fewer, or show it for 3 s or more."
        )

    def test_a_single_character_is_not_pluralised(self, make_subject: MakeSubject) -> None:
        edits = {**overlays(timed("x" * 5, 0, 0.06)), **CHILDREN}

        (issue,) = subtitle_limits(make_subject(edits))

        assert issue.suggested_fix is not None
        assert issue.suggested_fix.startswith("Cut the caption to 1 character or fewer")

    @pytest.mark.parametrize("end_s", [3, 2])
    def test_a_range_that_lasts_no_time_falls_back_on_the_window_of_the_shot(
        self, make_subject: MakeSubject, end_s: int
    ) -> None:
        edits = {**overlays(timed("a" * 40 + "\n" + "b" * 40, 3, end_s)), **ADULTS}

        (issue,) = subtitle_limits(make_subject(edits))

        assert "holds 81 characters over 4 s (shots[0].planned_s)" in issue.quote

    def test_a_caption_with_no_range_and_no_shot_has_no_reading_speed_to_check(
        self, make_subject: MakeSubject
    ) -> None:
        edits = overlays(caption("x" * 41, shot=None))

        assert subtitle_limits(make_subject({**edits, **ADULTS})) == []

    def test_a_caption_on_a_shot_the_package_lacks_is_not_timed_and_the_log_says_so(
        self, make_subject: MakeSubject, caplog: pytest.LogCaptureFixture
    ) -> None:
        edits = overlays(caption("x" * 41, shot="s99"))

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_captions"):
            issues = subtitle_limits(make_subject({**edits, **ADULTS}))

        assert issues == []
        assert "the caption line_s01 names the shot s99" in caplog.text

    def test_a_shot_with_no_window_does_not_time_its_caption(
        self, make_subject: MakeSubject, caplog: pytest.LogCaptureFixture
    ) -> None:
        edits = {**overlays(caption("x" * 41)), "shots[0].planned_s": 0}

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_captions"):
            issues = subtitle_limits(make_subject({**edits, **ADULTS}))

        assert issues == []
        assert "the shot s01 is planned at 0 s" in caplog.text

    def test_one_caption_can_go_over_every_limit_at_once(self, make_subject: MakeSubject) -> None:
        edits = {**overlays(timed("a" * 50 + "\nb\nc", 0, 1)), **ADULTS}

        issues = subtitle_limits(make_subject(edits))

        assert [issue.message for issue in issues] == [
            "The caption line_s01 has 3 lines, above the 2 a subtitle takes",
            "The caption line_s01 has 1 line over 42 characters, the longest 50",
            "The caption line_s01 needs 54.0 characters per second, above the 20 "
            "that an adult audience takes",
        ]
        assert set(paths(issues)) == {"overlays[0].text"}

    def test_each_caption_is_held_to_the_limits_on_its_own_and_named_by_its_place(
        self, make_subject: MakeSubject
    ) -> None:
        edits = overlays(
            caption("fine", ident="title_card", kind="title"),
            caption("fine", ident="first", shot="s01"),
            caption("x" * 50, ident="second", shot="s02"),
        )

        (issue,) = subtitle_limits(make_subject({**edits, "shots[1].planned_s": 30}))

        assert issue.path == "overlays[2].text"
        assert issue.message.startswith("The caption second ")

    def test_the_caption_id_is_folded_to_one_line_and_cut(self, make_subject: MakeSubject) -> None:
        edits = {**overlays(caption("x" * 50, ident="a\nb")), "shots[0].planned_s": 30}
        long = {**overlays(caption("x" * 50, ident="c" * 100)), "shots[0].planned_s": 30}

        (folded,) = subtitle_limits(make_subject(edits))
        (cut,) = subtitle_limits(make_subject(long))

        assert folded.message.startswith("The caption a b has ")
        assert cut.message.startswith(f"The caption {'c' * 57}... has ")

    def test_the_limits_are_those_of_the_rate_pack(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        narrow = with_rate(shipped_catalog, "subtitles.characters_per_line", value=10)
        single = with_rate(shipped_catalog, "subtitles.lines", value=1)
        slow = with_rate(shipped_catalog, "subtitles.cps_adult", value=5)
        edits = {**overlays(caption("x" * 11)), "shots[0].planned_s": 30}
        rows = {**overlays(caption("ab\ncd")), "shots[0].planned_s": 30}
        fast = {**overlays(caption("x" * 21)), **ADULTS}

        assert len(subtitle_limits(make_subject(edits, catalog=narrow))) == 1
        assert len(subtitle_limits(make_subject(rows, catalog=single))) == 1
        assert len(subtitle_limits(make_subject(fast, catalog=slow))) == 1


class TestCaptionsTimedByTheirVoice:
    """The export shows a caption that equals a line of its shot for as long as the voice lasts."""

    def test_a_caption_is_read_over_the_voice_and_not_over_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ADULTS, "narration[0].est_duration_s": 1.2}

        (issue,) = subtitle_limits(make_subject(edits))

        assert issue.message == (
            "The caption line_s01 needs 32.5 characters per second, above the 20 "
            "that an adult audience takes"
        )
        assert issue.quote == (
            "overlays[0].text holds 39 characters over 1.2 s (narration[0].est_duration_s, "
            "the voice the caption writes down); subtitles.cps_adult = 20; "
            "brief.youngest_viewer_age = 25 is over 12, so the adult limit applies"
        )

    def test_a_measured_voice_sets_the_span_and_is_named_in_the_finding(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **ADULTS,
            "narration[0].est_duration_s": 2,
            "narration[0].measured_duration_s": 1.2,
        }

        (issue,) = subtitle_limits(make_subject(edits))

        assert "39 characters over 1.2 s (narration[0].measured_duration_s, " in issue.quote

    def test_the_same_caption_passes_when_the_voice_is_as_long_as_the_text_needs(
        self, make_subject: MakeSubject
    ) -> None:
        assert subtitle_limits(make_subject({**ADULTS, "narration[0].est_duration_s": 2})) == []

    def test_the_fix_gives_a_range_of_its_own_since_the_voice_sets_the_span(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = subtitle_limits(make_subject({**ADULTS, "narration[0].est_duration_s": 1.2}))

        assert issue.suggested_fix == (
            "Cut the caption to 24 characters or fewer, or give it a range_s of 2 s or more."
        )

    def test_a_voice_that_runs_past_its_shot_is_cut_at_the_end_of_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **narration(voiced(TWO_ROWS.replace("\n", " "), 6)),
            **overlays(caption(TWO_ROWS)),
            **ADULTS,
        }

        (issue,) = subtitle_limits(make_subject(edits))

        assert issue.message.startswith("The caption line_s01 needs 20.5 characters per second")
        assert "over 4 s (narration[0].est_duration_s, the voice the caption writes down, " in (
            issue.quote
        )
        assert "cut at the end of its shot)" in issue.quote

    def test_a_later_line_of_the_shot_is_read_over_its_own_part_of_it(
        self, make_subject: MakeSubject
    ) -> None:
        second = "x" * 21
        edits = {
            **narration(voiced("Six weeks.", 3, ident="first"), voiced(second, 2, ident="second")),
            **overlays(caption(second)),
            **ADULTS,
        }

        (issue,) = subtitle_limits(make_subject(edits))

        assert "holds 21 characters over 1 s (narration[1].est_duration_s," in issue.quote

    def test_a_voice_of_unknown_length_leaves_the_caption_the_window_of_its_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**overlays(caption(TWO_ROWS)), **narration(voiced(TWO_ROWS, None)), **ADULTS}

        (issue,) = subtitle_limits(make_subject(edits))

        assert "holds 82 characters over 4 s (shots[0].planned_s)" in issue.quote

    def test_a_caption_with_other_words_than_the_line_is_read_over_the_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **narration(voiced(HARBOUR_LINE, 1.2)),
            **overlays(caption(TWO_ROWS)),
            **ADULTS,
        }

        (issue,) = subtitle_limits(make_subject(edits))

        assert "holds 82 characters over 4 s (shots[0].planned_s)" in issue.quote

    def test_line_breaks_do_not_keep_a_caption_from_matching_its_line(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **narration(voiced("Six weeks, one wall,\nno regrets.", 0.5)),
            **overlays(caption("Six weeks,\none wall, no regrets.")),
            **ADULTS,
        }

        (issue,) = subtitle_limits(make_subject(edits))

        assert "over 0.5 s (narration[0].est_duration_s" in issue.quote

    def test_a_range_inside_the_shot_times_the_caption_by_hand_and_not_by_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **overlays(timed(HARBOUR_LINE, 0, 3)),
            "narration[0].est_duration_s": 1.2,
            **ADULTS,
        }

        assert subtitle_limits(make_subject(edits)) == []

    def test_a_range_that_is_the_whole_shot_leaves_the_caption_to_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **overlays(timed(HARBOUR_LINE, 0, 4)),
            "narration[0].est_duration_s": 1.2,
            **ADULTS,
        }

        (issue,) = subtitle_limits(make_subject(edits))

        assert "over 1.2 s (narration[0].est_duration_s" in issue.quote

    def test_only_a_caption_follows_a_voice(self, make_subject: MakeSubject) -> None:
        edits = {
            **overlays(caption(HARBOUR_LINE, ident="card", kind="title")),
            "narration[0].est_duration_s": 0.5,
            **ADULTS,
        }

        assert skipped(lambda: subtitle_limits(make_subject(edits))) == NO_CAPTION

    @pytest.mark.parametrize(
        ("cue", "error", "fragment"),
        [
            pytest.param(
                {"start_s": "soon", "end_s": 3, "stem_id": "narration_s01"},
                TypeError,
                "'soon' as start_s, not seconds",
                id="times that are no numbers",
            ),
            pytest.param(
                {"start_s": 0, "end_s": 3, "stem_id": "ghost"},
                LookupError,
                "follows 'ghost', no narration line",
                id="a voice that is no line",
            ),
        ],
    )
    def test_a_cue_the_export_did_not_shape_as_expected_fails_instead_of_passing_quietly(
        self,
        make_subject: MakeSubject,
        monkeypatch: pytest.MonkeyPatch,
        cue: Json,
        error: type[Exception],
        fragment: str,
    ) -> None:
        made = Entry("overlays[0]", {"cue_id": "line_s01", "timing_source": "estimate", **cue})
        monkeypatch.setattr("dramakit.speech_voice_span.build_cues", lambda *_: (made,))

        with pytest.raises(error, match=fragment):
            subtitle_limits(make_subject(ADULTS))

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({"narration[0].est_duration_s": 1.2}, id="a short voice"),
            pytest.param(
                {
                    **narration(voiced(TWO_ROWS.replace("\n", " "), 6)),
                    **overlays(caption(TWO_ROWS)),
                },
                id="a voice cut by its shot",
            ),
            pytest.param(
                {
                    **narration(
                        voiced("Six weeks.", 3, ident="first"), voiced("x" * 21, 2, ident="second")
                    ),
                    **overlays(caption("x" * 21)),
                },
                id="the second line of a shot",
            ),
        ],
    )
    def test_the_span_is_the_one_the_export_gives_the_cue(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        both = {**edits, **ADULTS}
        (issue,) = subtitle_limits(make_subject(both))
        cues = manifest_of(make_subject, both).document["cues"]
        assert isinstance(cues, list)
        (cue,) = (each for each in cues if each["cue_id"] == "line_s01")

        assert cue["timing_source"] == "estimate"
        assert f" over {cue['end_s'] - cue['start_s']:g} s (" in issue.quote
