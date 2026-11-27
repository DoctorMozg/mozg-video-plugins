"""SND-001 to SND-004: segments to a shot, the speaker of a lip-sync line, SSML and tags."""

from __future__ import annotations

import logging
from collections.abc import Callable

import pytest
from catalog_edits import with_voice
from dramakit.band import Band
from dramakit.catalog import Catalog
from dramakit.findings import FixKind, Issue
from dramakit.speech_segments import (
    lipsync_speaker_in_shot,
    no_ssml,
    one_segment_per_shot,
    tag_count,
)
from dramakit.subject import Subject, Unavailable
from issue_docs import paths, skipped
from speech_docs import line, narration

MakeSubject = Callable[..., Subject]

NO_SEGMENT = "the package has no narration line, so no voiced segment of a shot can be judged"
NO_SPEAKER_TO_FIND = "the package has no narration line, so no lip-sync speaker can be judged"
NO_LIP_SYNC = "no lip-sync line sits in a shot of the package, so no speaker can be looked for"
NO_VOICE_TEXT = "the package has no narration line, so no voice text can be judged"
NO_TAGGED_SEGMENT = "the package has no narration line, so no voiced segment can be judged"


class TestOneSegmentPerShot:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_carry_one_segment_where_they_carry_any(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert one_segment_per_shot(make_subject(base=base)) == []

    def test_a_package_without_narration_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration": []})

        assert skipped(lambda: one_segment_per_shot(subject)) == NO_SEGMENT

    def test_lines_on_different_shots_are_fine(self, make_subject: MakeSubject) -> None:
        edits = narration(
            line("One.", ident="a", shot="s01"),
            line("Two.", ident="b", shot="s02"),
            line("Three.", ident="c", shot="s03"),
        )

        assert one_segment_per_shot(make_subject(edits)) == []

    def test_a_second_line_on_a_shot_is_flagged_where_it_stands(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(line("One.", ident="a"), line("Two.", ident="b"))

        (issue,) = one_segment_per_shot(make_subject(edits))

        assert (issue.path, issue.message, issue.quote) == (
            "narration[1].shot_id",
            "Shot s01 carries 2 voiced segments (a, b)",
            "narration[1].shot_id = s01; 2 narration lines name this shot and a shot carries "
            "at most 1 voiced segment",
        )

    def test_the_fix_is_for_a_writer_to_make(self, make_subject: MakeSubject) -> None:
        edits = narration(line("One.", ident="a"), line("Two.", ident="b"))

        (issue,) = one_segment_per_shot(make_subject(edits))

        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Keep one line on shot s01: merge the lines into one, or move the others to shots "
            "of their own."
        )

    def test_three_lines_on_one_shot_are_one_issue_that_names_them_all(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(
            line("One.", ident="a"), line("Two.", ident="b"), line("Three.", ident="c")
        )

        (issue,) = one_segment_per_shot(make_subject(edits))

        assert (issue.path, issue.message) == (
            "narration[1].shot_id",
            "Shot s01 carries 3 voiced segments (a, b, c)",
        )

    def test_each_crowded_shot_is_flagged_once_in_the_order_it_first_appears(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(
            line("One.", ident="a", shot="s02"),
            line("Two.", ident="b", shot="s01"),
            line("Three.", ident="c", shot="s02"),
            line("Four.", ident="d", shot="s01"),
        )

        issues = one_segment_per_shot(make_subject(edits))

        assert paths(issues) == ["narration[2].shot_id", "narration[3].shot_id"]

    def test_a_voice_over_and_a_lip_sync_line_on_one_shot_are_two_segments(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(line("One.", ident="a"), line("Two.", ident="b", mode="lip_sync"))

        assert paths(one_segment_per_shot(make_subject(edits))) == ["narration[1].shot_id"]

    def test_a_line_of_tags_alone_is_still_a_segment(self, make_subject: MakeSubject) -> None:
        edits = narration(line("Words.", ident="a"), line("[sighs]", ident="b"))

        assert paths(one_segment_per_shot(make_subject(edits))) == ["narration[1].shot_id"]

    def test_the_shot_need_not_exist_to_be_crowded(self, make_subject: MakeSubject) -> None:
        edits = narration(line("One.", ident="a", shot="s99"), line("Two.", ident="b", shot="s99"))

        assert paths(one_segment_per_shot(make_subject(edits))) == ["narration[1].shot_id"]

    def test_data_in_a_message_is_folded_to_one_line(self, make_subject: MakeSubject) -> None:
        edits = narration(
            line("One.", ident="a\nb", shot="s9\nx"), line("Two.", ident="c", shot="s9\nx")
        )

        (issue,) = one_segment_per_shot(make_subject(edits))

        assert issue.message == "Shot s9 x carries 2 voiced segments (a b, c)"
        assert issue.quote.startswith("narration[1].shot_id = s9 x; ")

    def test_a_long_id_is_cut_in_the_message(self, make_subject: MakeSubject) -> None:
        edits = narration(line("One.", ident="a" * 100), line("Two.", ident="b"))

        (issue,) = one_segment_per_shot(make_subject(edits))

        assert issue.message == f"Shot s01 carries 2 voiced segments ({'a' * 57}..., b)"


class TestLipsyncSpeakerInShot:
    def test_a_voice_over_is_not_a_lip_sync_line_and_leaves_the_check_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: lipsync_speaker_in_shot(make_subject())) == NO_LIP_SYNC

    def test_a_package_without_narration_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration": []})

        assert skipped(lambda: lipsync_speaker_in_shot(subject)) == NO_SPEAKER_TO_FIND

    def test_a_speaker_who_is_in_the_shot_passes(self, make_subject: MakeSubject) -> None:
        edits = narration(line("Hi.", shot="s02", mode="lip_sync", speaker="fisherman"))

        assert lipsync_speaker_in_shot(make_subject(edits)) == []

    def test_a_speaker_who_is_not_in_the_shot_is_flagged_on_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(line("Hi.", shot="s02", mode="lip_sync", speaker="narrator"))

        (issue,) = lipsync_speaker_in_shot(make_subject(edits))

        assert (issue.path, issue.message, issue.quote) == (
            "narration[0].speaker_ref",
            "The lip-sync line narration_s01 is spoken by narrator, who is not placed in shot s02",
            "narration[0].speaker_ref = narrator; shots[1].characters holds fisherman",
        )

    def test_the_fix_gives_two_ways_out(self, make_subject: MakeSubject) -> None:
        edits = narration(line("Hi.", shot="s02", mode="lip_sync", speaker="narrator"))

        (issue,) = lipsync_speaker_in_shot(make_subject(edits))

        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Place narrator in shot s02, or give the line to a character who is in the shot."
        )

    def test_a_shot_with_nobody_in_it_says_so(self, make_subject: MakeSubject) -> None:
        edits = narration(line("Hi.", shot="s01", mode="lip_sync", speaker="fisherman"))

        (issue,) = lipsync_speaker_in_shot(make_subject(edits))

        assert (
            issue.quote == "narration[0].speaker_ref = fisherman; shots[0].characters holds nobody"
        )

    def test_data_in_the_messages_is_folded_to_one_line(self, make_subject: MakeSubject) -> None:
        edits = {
            **narration(line("Hi.", ident="a\nb", shot="s9\nx", mode="lip_sync", speaker="x\ny")),
            "shots[1].id": "s9\nx",
            "shots[1].characters": ["p\nq", "r"],
        }

        (issue,) = lipsync_speaker_in_shot(make_subject(edits))

        assert issue.message == (
            "The lip-sync line a b is spoken by x y, who is not placed in shot s9 x"
        )
        assert issue.quote == "narration[0].speaker_ref = x y; shots[1].characters holds p q, r"
        assert issue.suggested_fix == (
            "Place x y in shot s9 x, or give the line to a character who is in the shot."
        )

    def test_the_missing_speaker_message_folds_the_ids_too(self, make_subject: MakeSubject) -> None:
        edits = {
            **narration(line("Hi.", ident="a\nb", shot="s9\nx", mode="lip_sync")),
            "shots[1].id": "s9\nx",
        }

        (issue,) = lipsync_speaker_in_shot(make_subject(edits))

        assert issue.message == (
            "The lip-sync line a b names no speaker, "
            "so no character of shot s9 x is known to say it"
        )
        assert issue.suggested_fix == (
            "Name the speaker in speaker_ref and place that character in shot s9 x."
        )

    def test_the_message_lists_everyone_who_is_in_the_shot(self, make_subject: MakeSubject) -> None:
        edits = {
            **narration(line("Hi.", shot="s02", mode="lip_sync", speaker="narrator")),
            "shots[1].characters": ["fisherman", "boy"],
        }

        (issue,) = lipsync_speaker_in_shot(make_subject(edits))

        assert issue.quote == (
            "narration[0].speaker_ref = narrator; shots[1].characters holds fisherman, boy"
        )

    def test_a_lip_sync_line_with_no_speaker_is_flagged_as_such(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(line("Hi.", shot="s02", mode="lip_sync"))

        (issue,) = lipsync_speaker_in_shot(make_subject(edits))

        assert (issue.path, issue.message, issue.quote) == (
            "narration[0].speaker_ref",
            "The lip-sync line narration_s01 names no speaker, so no character of shot s02 "
            "is known to say it",
            "narration[0].speaker_ref is not set; a lip-sync line is spoken by a character "
            "placed in shots[1].characters",
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert (
            issue.suggested_fix
            == "Name the speaker in speaker_ref and place that character in shot s02."
        )

    def test_ids_are_compared_exactly(self, make_subject: MakeSubject) -> None:
        edits = narration(line("Hi.", shot="s02", mode="lip_sync", speaker="Fisherman"))

        assert paths(lipsync_speaker_in_shot(make_subject(edits))) == ["narration[0].speaker_ref"]

    def test_each_wrong_line_is_flagged(self, make_subject: MakeSubject) -> None:
        edits = narration(
            line("One.", ident="a", shot="s02", mode="lip_sync", speaker="narrator"),
            line("Two.", ident="b", shot="s03", mode="lip_sync", speaker="fisherman"),
            line("Three.", ident="c", shot="s04", mode="lip_sync"),
        )

        issues = lipsync_speaker_in_shot(make_subject(edits))

        assert paths(issues) == ["narration[0].speaker_ref", "narration[2].speaker_ref"]

    def test_a_line_on_a_shot_the_package_lacks_is_left_to_the_reference_check(
        self, make_subject: MakeSubject, caplog: pytest.LogCaptureFixture
    ) -> None:
        edits = narration(line("Hi.", shot="s99", mode="lip_sync", speaker="narrator"))

        with caplog.at_level(logging.WARNING, logger="dramakit.speech_lines"):
            reason = skipped(lambda: lipsync_speaker_in_shot(make_subject(edits)))

        assert reason == NO_LIP_SYNC
        assert "s99" in caplog.text

    def test_a_voice_over_with_a_speaker_outside_the_shot_is_not_this_rules_business(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(line("Hi.", shot="s02", speaker="narrator"))

        assert skipped(lambda: lipsync_speaker_in_shot(make_subject(edits))) == NO_LIP_SYNC


class TestNoSsml:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_have_no_break_tags(self, make_subject: MakeSubject, base: str) -> None:
        assert no_ssml(make_subject(base=base)) == []

    def test_a_package_without_narration_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration": []})

        assert skipped(lambda: no_ssml(subject)) == NO_VOICE_TEXT

    def test_a_break_tag_is_flagged_on_the_voice_text(self, make_subject: MakeSubject) -> None:
        edits = narration(line('[calm] Wait <break time="1.5s" /> for it.'))

        (issue,) = no_ssml(make_subject(edits))

        assert (issue.path, issue.message, issue.quote) == (
            "narration[0].tts_text",
            "The voice text of narration_s01 holds 1 SSML break tag, "
            'the first <break time="1.5s" />',
            'narration[0].tts_text holds <break time="1.5s" />; the voice eleven_v3@1 takes no '
            "SSML breaks (ssml_breaks is false)",
        )

    def test_a_machine_can_make_the_fix(self, make_subject: MakeSubject) -> None:
        (issue,) = no_ssml(make_subject(narration(line("Wait <break/> for it."))))

        assert issue.fix_kind is FixKind.MECHANICAL
        assert issue.suggested_fix == (
            "Replace each break tag with an ellipsis (...) or an audio tag such as [pause]."
        )

    @pytest.mark.parametrize(
        "tag",
        [
            "<break>",
            "<break/>",
            "<break />",
            '<break time="1s"/>',
            "<BREAK time='2s'>",
            "< break time=1s >",
            "<Break\ntime='1s'/>",
        ],
    )
    def test_every_spelling_of_the_break_tag_is_found(
        self, make_subject: MakeSubject, tag: str
    ) -> None:
        assert paths(no_ssml(make_subject(narration(line(f"Wait {tag} now."))))) == [
            "narration[0].tts_text"
        ]

    @pytest.mark.parametrize(
        "text",
        [
            "Wait... for it.",
            "[pause] Wait for it.",
            "I <3 you.",
            "<breakfast> is ready.",
            "a < b and b > c",
            "<emphasis>no</emphasis>",
        ],
    )
    def test_pauses_made_the_allowed_way_and_other_angle_brackets_pass(
        self, make_subject: MakeSubject, text: str
    ) -> None:
        assert no_ssml(make_subject(narration(line(text)))) == []

    def test_the_message_shows_the_first_tag_of_the_line(self, make_subject: MakeSubject) -> None:
        edits = narration(line("A <break time='1s'/> B <break time='2s'/> C."))

        (issue,) = no_ssml(make_subject(edits))

        assert issue.message.endswith("the first <break time='1s'/>")

    def test_data_in_the_message_is_folded_to_one_line(self, make_subject: MakeSubject) -> None:
        edits = narration(line("A <Break\ntime='1s'/> B.", ident="a\nb"))

        (issue,) = no_ssml(make_subject(edits))

        assert issue.message == (
            "The voice text of a b holds 1 SSML break tag, the first <Break time='1s'/>"
        )
        assert "holds <Break time='1s'/>;" in issue.quote

    def test_the_count_is_in_the_message(self, make_subject: MakeSubject) -> None:
        edits = narration(line("A <break/> B <break/> C <break/> D."))

        (issue,) = no_ssml(make_subject(edits))

        assert "holds 3 SSML break tags, the first <break/>" in issue.message

    def test_without_made_for_speech_text_the_plain_text_is_what_the_voice_reads(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(line("Wait <break/> for it.", plain=True))

        assert paths(no_ssml(make_subject(edits))) == ["narration[0].text"]

    def test_a_tag_in_the_plain_text_does_not_count_when_the_voice_reads_other_text(
        self, make_subject: MakeSubject
    ) -> None:
        entry = {**line("Wait <break/> for it."), "tts_text": "[calm] Wait for it."}

        assert no_ssml(make_subject(narration(entry))) == []

    def test_every_line_with_a_tag_is_flagged(self, make_subject: MakeSubject) -> None:
        edits = narration(
            line("A <break/> B.", ident="a", shot="s01"),
            line("Fine.", ident="b", shot="s02"),
            line("C <break/> D.", ident="c", shot="s03"),
        )

        assert paths(no_ssml(make_subject(edits))) == [
            "narration[0].tts_text",
            "narration[2].tts_text",
        ]

    def test_a_voice_that_takes_breaks_is_not_held_to_the_rule(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_voice(shipped_catalog, ssml_breaks=True)

        assert no_ssml(make_subject(narration(line("A <break/> B.")), catalog=catalog)) == []

    def test_a_brief_without_a_voice_profile_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no voice profile"):
            no_ssml(make_subject({"brief.voice_profile": None}))


class TestTagCount:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_the_examples_carry_a_tag_each(self, make_subject: MakeSubject, base: str) -> None:
        assert tag_count(make_subject(base=base)) == []

    def test_a_package_without_narration_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({"narration": []})

        assert skipped(lambda: tag_count(subject)) == NO_TAGGED_SEGMENT

    def test_a_line_without_a_tag_is_flagged_with_what_the_voice_asks_for(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = tag_count(make_subject(narration(line("No tags here."))))

        assert (issue.path, issue.message, issue.quote) == (
            "narration[0].tts_text",
            "The voiced segment narration_s01 carries 0 audio tags; eleven_v3 asks for 1 to 3",
            "narration[0].tts_text holds 0 audio tags; tags_per_segment of eleven_v3@1 is 1 to 3",
        )
        assert issue.fix_kind is FixKind.CREATIVE
        assert issue.suggested_fix == (
            "Add a tag before the first word that gives the delivery, up to 3 in all."
        )

    def test_data_in_the_message_is_folded_and_cut(self, make_subject: MakeSubject) -> None:
        edits = narration(line("Go.", ident="a\nb"), line("Go.", ident="c" * 100, shot="s02"))

        folded, cut = tag_count(make_subject(edits))

        assert folded.message.startswith("The voiced segment a b carries 0 audio tags;")
        assert cut.message.startswith(f"The voiced segment {'c' * 57}... carries 0 audio tags;")

    def test_a_single_tag_is_counted_in_the_singular(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_voice(shipped_catalog, tags_per_segment=Band(2, 3))

        (issue,) = tag_count(make_subject(narration(line("[a] Go.")), catalog=catalog))

        assert issue.message.endswith("carries 1 audio tag; eleven_v3 asks for 2 to 3")
        assert issue.quote == (
            "narration[0].tts_text holds 1 audio tag; tags_per_segment of eleven_v3@1 is 2 to 3"
        )

    def test_too_many_tags_are_flagged_with_a_fix_that_cuts(
        self, make_subject: MakeSubject
    ) -> None:
        (issue,) = tag_count(make_subject(narration(line("[a] [b] [c] [d] Go."))))

        assert issue.message.endswith("carries 4 audio tags; eleven_v3 asks for 1 to 3")
        assert (
            issue.suggested_fix
            == "Keep at most 3 tags: those that change how the line is delivered."
        )

    @pytest.mark.parametrize(
        ("text", "flagged"),
        [
            ("Go.", True),
            ("[a] Go.", False),
            ("[a] [b] Go.", False),
            ("[a] [b] [c] Go.", False),
            ("[a] [b] [c] [d] Go.", True),
        ],
    )
    def test_the_band_includes_both_of_its_ends(
        self, make_subject: MakeSubject, text: str, flagged: bool
    ) -> None:
        assert bool(tag_count(make_subject(narration(line(text))))) is flagged

    def test_one_tag_is_counted_as_one_not_as_tags(self, make_subject: MakeSubject) -> None:
        (issue,) = tag_count(make_subject(narration(line("[a] [b] [c] [d] [e] Go."))))

        assert "carries 5 audio tags" in issue.message

    def test_a_line_of_one_tag_and_no_words_passes(self, make_subject: MakeSubject) -> None:
        assert tag_count(make_subject(narration(line("[sighs]")))) == []

    def test_empty_brackets_are_no_tag(self, make_subject: MakeSubject) -> None:
        assert paths(tag_count(make_subject(narration(line("[] Go."))))) == [
            "narration[0].tts_text"
        ]

    def test_a_tag_of_several_words_is_one_tag(self, make_subject: MakeSubject) -> None:
        assert tag_count(make_subject(narration(line("[long pause] Go.")))) == []

    def test_tags_in_another_alphabet_count(self, make_subject: MakeSubject) -> None:
        edits = narration(line("[вздыхает] Привет."))

        assert tag_count(make_subject(edits)) == []

    def test_without_made_for_speech_text_the_plain_text_is_counted(
        self, make_subject: MakeSubject
    ) -> None:
        edits = narration(line("No tags here.", plain=True))

        assert paths(tag_count(make_subject(edits))) == ["narration[0].text"]

    def test_the_tags_of_the_plain_text_do_not_count_when_the_voice_reads_other_text(
        self, make_subject: MakeSubject
    ) -> None:
        entry = {**line("[a] Go."), "tts_text": "Go."}

        assert paths(tag_count(make_subject(narration(entry)))) == ["narration[0].tts_text"]

    def test_the_band_is_the_one_the_voice_profile_documents(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        catalog = with_voice(shipped_catalog, tags_per_segment=Band(0, 1))

        flagged = tag_count(make_subject(narration(line("[a] [b] Go.")), catalog=catalog))
        allowed = tag_count(make_subject(narration(line("Go.")), catalog=catalog))

        assert (len(flagged), allowed) == (1, [])
        assert flagged[0].message.endswith("asks for 0 to 1")

    def test_every_wrong_line_is_flagged(self, make_subject: MakeSubject) -> None:
        edits = narration(
            line("Go.", ident="a", shot="s01"),
            line("[a] Go.", ident="b", shot="s02"),
            line("[a] [b] [c] [d] Go.", ident="c", shot="s03"),
        )

        issues: list[Issue] = tag_count(make_subject(edits))

        assert paths(issues) == ["narration[0].tts_text", "narration[2].tts_text"]

    def test_a_brief_without_a_voice_profile_cannot_be_checked(
        self, make_subject: MakeSubject
    ) -> None:
        with pytest.raises(Unavailable, match="the brief names no voice profile"):
            tag_count(make_subject({"brief.voice_profile": None}))
