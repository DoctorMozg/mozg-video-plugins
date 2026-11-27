"""SND-020: a vertical piece with speech plans captions, so the manifest carries caption cues."""

from __future__ import annotations

from collections.abc import Callable

from dramakit.findings import FixKind
from dramakit.speech_captions_planned import captions_planned
from dramakit.subject import Subject
from export_docs import manifest_of
from issue_docs import skipped
from speech_docs import Json, caption, line, narration, overlays

MakeSubject = Callable[..., Subject]

SPEECH: Json = narration(line("The harbour wakes before the town does."))
VERTICAL: Json = {"brief.aspect_ratio": "9:16"}
LANDSCAPE: Json = {"brief.aspect_ratio": "16:9"}


class TestCaptionsPlanned:
    def test_a_vertical_piece_with_speech_and_no_caption_is_named(
        self, make_subject: MakeSubject
    ) -> None:
        subject = make_subject({**VERTICAL, **SPEECH, **overlays()})

        [issue] = captions_planned(subject)

        assert issue.path == "overlays"
        assert issue.fix_kind is FixKind.CREATIVE
        assert "1 spoken line" in issue.quote

    def test_the_gap_shows_in_the_manifest_as_no_caption_cue(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**VERTICAL, **SPEECH, **overlays()}

        cues = manifest_of(make_subject, edits).document.get("cues", [])
        assert isinstance(cues, list)

        assert [cue for cue in cues if cue["kind"] == "caption"] == []

    def test_one_caption_overlay_settles_it(self, make_subject: MakeSubject) -> None:
        edits = {**VERTICAL, **SPEECH, **overlays(caption("Dawn."))}

        assert captions_planned(make_subject(edits)) == []

    def test_a_caption_planned_gives_a_timed_cue_from_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        text = "The harbour wakes before the town does."
        voice = narration({**line(text), "est_duration_s": 3.0})
        edits = {**VERTICAL, **voice, **overlays(caption(text))}

        cues = manifest_of(make_subject, edits).document["cues"]
        assert isinstance(cues, list)

        [cue] = [cue for cue in cues if cue["kind"] == "caption"]
        assert cue["timing_source"] == "estimate"
        assert cue["end_s"] > cue["start_s"]

    def test_a_title_is_no_caption(self, make_subject: MakeSubject) -> None:
        edits = {**VERTICAL, **SPEECH, **overlays(caption("Harbour", kind="title"))}

        assert len(captions_planned(make_subject(edits))) == 1

    def test_a_landscape_piece_may_go_without(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**LANDSCAPE, **SPEECH, **overlays()})

        assert skipped(lambda: captions_planned(subject)) == (
            "the piece is 16:9, not vertical, so no caption is asked for"
        )

    def test_a_wordless_piece_has_nothing_to_caption(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**VERTICAL, "brief.wordless": True, **narration(), **overlays()})

        assert skipped(lambda: captions_planned(subject)) == (
            "the package has no spoken line, so no caption is asked for"
        )

    def test_a_line_of_no_words_is_not_speech(self, make_subject: MakeSubject) -> None:
        subject = make_subject({**VERTICAL, **narration(line("...")), **overlays()})

        assert skipped(lambda: captions_planned(subject)) == (
            "the package has no spoken line, so no caption is asked for"
        )
