"""SND-010 and SND-011: cues the export drops without a word, and the file of a cue from outside."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from cue_docs import Edits, adding, cue_doc, only
from dramakit.findings import FixKind
from dramakit.plan_cues import cue_files_named, cues_carried
from dramakit.subject import Subject
from export_docs import ids, plan_of, request
from issue_docs import one, paths, skipped
from package_docs import dropping
from speech_docs import span

MakeSubject = Callable[..., Subject]

WHOLE_PIECE = span(0, 16)
SONG = {"brief.song": {"file": "song.wav", "length_s": 15}}


def left_to_the_video(kind: str, shot: str | None, *, source: str | None = "generate") -> Edits:
    """Edits that leave one sound of this kind to the video of a shot."""
    return only("audio_cues", cue_doc("sound", kind, shot=shot, source=source))


class TestTheExamplesCarryTheirCues:
    @pytest.mark.parametrize("base", ["harbour", "kitchen"])
    def test_every_cue_of_an_example_reaches_the_export(
        self, make_subject: MakeSubject, base: str
    ) -> None:
        assert cues_carried(make_subject(base=base)) == []


class TestMusic:
    @pytest.mark.parametrize("source", ["generate", "user", "library"])
    def test_a_music_cue_with_a_source_is_carried(
        self, make_subject: MakeSubject, source: str
    ) -> None:
        edits = only("audio_cues", cue_doc("bed", "music", within=WHOLE_PIECE, source=source))

        assert cues_carried(make_subject(edits)) == []

    def test_a_music_cue_with_no_source_is_flagged_at_the_source(
        self, make_subject: MakeSubject
    ) -> None:
        edits = only("audio_cues", cue_doc("bed", "music", within=WHOLE_PIECE, source=None))

        assert paths(cues_carried(make_subject(edits))) == ["audio_cues[0].source"]

    def test_the_finding_says_what_the_export_makes_of_such_a_cue(
        self, make_subject: MakeSubject
    ) -> None:
        edits = only("audio_cues", cue_doc("bed", "music", within=WHOLE_PIECE, source=None))

        issue = one(cues_carried(make_subject(edits)))

        assert (issue.message, issue.quote, issue.fix_kind) == (
            "The music cue bed names no source, so no request composes it and the stem it plans "
            "has no file.",
            "audio_cues[0].source is not set; the export composes a music cue only when its "
            "source is generate",
            FixKind.CREATIVE,
        )

    def test_a_music_cue_is_judged_by_its_source_wherever_it_sits(
        self, make_subject: MakeSubject
    ) -> None:
        edits = only("audio_cues", cue_doc("bed", "music", shot="s03", source=None))

        assert paths(cues_carried(make_subject(edits))) == ["audio_cues[0].source"]


class TestSoundsLeftToTheVideo:
    @pytest.mark.parametrize("kind", ["sfx", "ambience"])
    @pytest.mark.parametrize("source", ["generate", None], ids=["generate", "no source"])
    def test_a_sound_on_a_generated_shot_written_for_ambience_is_carried(
        self, make_subject: MakeSubject, kind: str, source: str | None
    ) -> None:
        edits = left_to_the_video(kind, "s01", source=source)

        assert cues_carried(make_subject(edits)) == []

    @pytest.mark.parametrize("kind", ["sfx", "ambience"])
    def test_a_sound_on_a_generated_shot_written_for_sync_sound_is_carried(
        self, make_subject: MakeSubject, kind: str
    ) -> None:
        edits = {"shots[0].audio_content": "sync_sfx"} | left_to_the_video(kind, "s01")

        assert cues_carried(make_subject(edits)) == []

    @pytest.mark.parametrize("kind", ["sfx", "ambience"])
    @pytest.mark.parametrize("source", ["user", "library"])
    @pytest.mark.parametrize("shot", ["s03", None], ids=["a shot without sound", "no shot"])
    def test_a_sound_from_the_user_or_the_library_needs_no_shot_of_the_video(
        self, make_subject: MakeSubject, kind: str, source: str, shot: str | None
    ) -> None:
        within = None if shot is not None else span(1, 3)
        edits = only("audio_cues", cue_doc("sound", kind, shot=shot, within=within, source=source))

        assert cues_carried(make_subject(edits)) == []

    @pytest.mark.parametrize("shot", ["s03", None], ids=["a shot without sound", "no shot"])
    def test_a_silence_asks_the_mix_for_quiet_and_is_never_lost(
        self, make_subject: MakeSubject, shot: str | None
    ) -> None:
        within = None if shot is not None else span(1, 3)
        edits = only("audio_cues", cue_doc("quiet", "silence", shot=shot, within=within))

        assert cues_carried(make_subject(edits)) == []

    @pytest.mark.parametrize(
        ("edits", "base", "shot", "phrase"),
        [
            pytest.param(
                {},
                "harbour",
                "s03",
                "is written without sound, and its video request asks for none",
                id="a shot written without sound",
            ),
            pytest.param(
                {"shots[0].audio_content": "speech_lipsync"},
                "harbour",
                "s01",
                "is a lip-sync shot, and its Audio sentence holds the voice and no other sound",
                id="a lip-sync shot",
            ),
            pytest.param(
                {},
                "kitchen",
                "f01",
                "is a footage shot and has no video request of its own",
                id="a footage shot",
            ),
            pytest.param(
                {},
                "kitchen",
                "f03",
                "is a still shot and has no video request of its own",
                id="a still shot",
            ),
            pytest.param(
                {},
                "kitchen",
                "f04",
                "is a title shot and has no video request of its own",
                id="a title shot",
            ),
        ],
    )
    @pytest.mark.parametrize("kind", ["sfx", "ambience"])
    def test_a_sound_on_a_shot_whose_video_cannot_make_it_is_flagged_at_the_shot(
        self,
        make_subject: MakeSubject,
        edits: Edits,
        base: str,
        shot: str,
        phrase: str,
        kind: str,
    ) -> None:
        subject = make_subject(edits | left_to_the_video(kind, shot), base=base)

        issue = one(cues_carried(subject))

        assert (issue.path, issue.message, issue.fix_kind) == (
            "audio_cues[0].shot_id",
            f"The {kind} cue sound is left to the video of shot {shot}, but that shot {phrase}; "
            "the sound is never made.",
            FixKind.CREATIVE,
        )

    def test_the_quote_gives_the_shot_the_origin_and_what_the_shot_is_written_for(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(cues_carried(make_subject(left_to_the_video("sfx", "s03"))))

        assert issue.quote == "audio_cues[0].shot_id is s03, a generated shot written none"

    @pytest.mark.parametrize("source", ["generate", None], ids=["generate", "no source"])
    def test_a_generated_bed_needs_no_shot_of_the_video(
        self, make_subject: MakeSubject, source: str | None
    ) -> None:
        bed = cue_doc("bed", "ambience", source=source) | {"bed": "harbour"}

        assert cues_carried(make_subject(only("audio_cues", bed))) == []

    def test_an_ambience_that_is_no_bed_still_needs_a_shot(self, make_subject: MakeSubject) -> None:
        edits = only("audio_cues", cue_doc("bed", "ambience", within=WHOLE_PIECE))

        assert paths(cues_carried(make_subject(edits))) == ["audio_cues[0].shot_id"]

    @pytest.mark.parametrize("kind", ["sfx", "ambience"])
    def test_a_sound_with_only_a_range_has_no_shot_to_make_it(
        self, make_subject: MakeSubject, kind: str
    ) -> None:
        edits = only("audio_cues", cue_doc("sound", kind, within=span(1, 3)))

        issue = one(cues_carried(make_subject(edits)))

        assert (issue.path, issue.message, issue.quote) == (
            "audio_cues[0].shot_id",
            f"The {kind} cue sound is left to the video model but sits on no shot, so no video "
            "request makes it and the plan makes no sound on its own.",
            f"audio_cues[0] has kind {kind}, a range_s and no shot_id",
        )

    def test_a_range_beside_the_shot_does_not_make_the_shot_carry_the_sound(
        self, make_subject: MakeSubject
    ) -> None:
        # A video request hears the cues that name its shot, never those that overlap it.
        edits = only("audio_cues", cue_doc("sound", "sfx", within=span(0, 4)))

        assert paths(cues_carried(make_subject(edits))) == ["audio_cues[0].shot_id"]

    @pytest.mark.parametrize("intent", [None, "   "], ids=["none", "blank"])
    def test_a_sound_that_says_nothing_of_what_is_heard_adds_nothing_to_the_video(
        self, make_subject: MakeSubject, intent: str | None
    ) -> None:
        edits = only("audio_cues", cue_doc("sound", "sfx", shot="s01", intent=intent))

        issue = one(cues_carried(make_subject(edits)))

        assert (issue.path, issue.message) == (
            "audio_cues[0].intent",
            "The sfx cue sound says nothing of what is heard, so the video of shot s01 keeps the "
            "natural ambience of the setting.",
        )

    def test_the_remedy_names_the_four_ways_out(self, make_subject: MakeSubject) -> None:
        issue = one(cues_carried(make_subject(left_to_the_video("sfx", "s03"))))

        assert issue.suggested_fix == (
            "Supply the sound as user or library with a file, move the cue to a generated shot "
            "written ambience or sync_sfx, or delete the cue."
        )

    def test_a_shot_that_does_not_exist_is_left_to_the_reference_check(
        self, make_subject: MakeSubject
    ) -> None:
        assert cues_carried(make_subject(left_to_the_video("sfx", "s99"))) == []


class TestTheCheckAgreesWithTheGenerationPlan:
    """A cue is passed when a request of the plan makes its sound or someone supplies the file."""

    HEARD = "a rope creaks"

    @pytest.mark.parametrize("kind", ["sfx", "ambience"])
    @pytest.mark.parametrize(
        ("edits", "base", "shot"),
        [
            pytest.param({}, "harbour", "s01", id="a shot written for ambience"),
            pytest.param({}, "harbour", "s04", id="the last shot written for ambience"),
            pytest.param({}, "harbour", "s03", id="a shot written without sound"),
            pytest.param(
                {"shots[2].audio_content": "sync_sfx"},
                "harbour",
                "s03",
                id="a shot written for sync sound",
            ),
            pytest.param(
                {"shots[0].audio_content": "speech_lipsync"}, "harbour", "s01", id="a lip-sync shot"
            ),
            pytest.param({}, "kitchen", "f01", id="a footage shot"),
            pytest.param({}, "kitchen", "f03", id="a still shot"),
            pytest.param({}, "kitchen", "f04", id="a title shot"),
        ],
    )
    def test_a_sound_is_passed_exactly_when_the_video_request_of_its_shot_says_it(
        self, make_subject: MakeSubject, edits: Edits, base: str, shot: str, kind: str
    ) -> None:
        cue = cue_doc("sound", kind, shot=shot, intent=self.HEARD)
        merged = edits | only("audio_cues", cue)
        plan = plan_of(make_subject, merged, base=base)

        said = shot in ids(plan) and self.HEARD in request(plan, shot)["input"]["prompt"]

        assert (cues_carried(make_subject(merged, base=base)) == []) is said

    @pytest.mark.parametrize(
        ("source", "composed", "flagged"),
        [
            pytest.param("generate", True, False, id="generated"),
            pytest.param(None, False, True, id="no source"),
            pytest.param("user", False, False, id="from the user"),
            pytest.param("library", False, False, id="from the library"),
        ],
    )
    def test_music_is_passed_when_the_plan_composes_it_or_a_file_is_to_come(
        self, make_subject: MakeSubject, source: str | None, composed: bool, flagged: bool
    ) -> None:
        edits = only("audio_cues", cue_doc("bed", "music", within=WHOLE_PIECE, source=source))

        made = "bed" in ids(plan_of(make_subject, edits))

        assert (made, cues_carried(make_subject(edits)) != []) == (composed, flagged)


class TestSeveralCues:
    def test_each_lost_cue_is_reported_where_it_stands_in_the_list(
        self, make_subject: MakeSubject
    ) -> None:
        edits = adding(
            "audio_cues",
            cue_doc("fine", "sfx", shot="s01"),
            cue_doc("gone", "sfx", shot="s03"),
            cue_doc("unsourced", "music", within=WHOLE_PIECE, source=None),
        )

        assert paths(cues_carried(make_subject(edits))) == [
            "audio_cues[2].shot_id",
            "audio_cues[3].source",
        ]


class TestWhatTheCheckNeeds:
    def test_a_package_without_a_cue_is_skipped_not_passed(self, make_subject: MakeSubject) -> None:
        assert "no audio cue" in skipped(lambda: cues_carried(make_subject({"audio_cues": []})))


class TestCueFilesNamed:
    def test_the_cues_from_outside_in_the_footage_example_have_no_file_and_are_flagged(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(cue_files_named(make_subject(base="kitchen"))) == [
            "audio_cues[0].file",
            "audio_cues[1].file",
        ]

    def test_the_finding_names_the_cue_its_source_and_the_way_to_name_a_file(
        self, make_subject: MakeSubject
    ) -> None:
        first = cue_files_named(make_subject(base="kitchen"))[0]

        assert (first.message, first.quote, first.fix_kind) == (
            "The sfx cue cue_crash comes from the library but names no file, so its stem has no "
            "sound to place.",
            "audio_cues[0].file is not set on a cue whose source is library",
            FixKind.CREATIVE,
        )

    def test_a_cue_that_names_its_file_passes(self, make_subject: MakeSubject) -> None:
        edits = {"audio_cues[0].file": "sfx/crash.wav", "audio_cues[1].file": "music/bed.wav"}

        assert cue_files_named(make_subject(edits, base="kitchen")) == []

    def test_music_from_the_user_plays_the_song_when_the_brief_records_one(
        self, make_subject: MakeSubject
    ) -> None:
        assert paths(cue_files_named(make_subject(SONG, base="kitchen"))) == ["audio_cues[0].file"]

    @pytest.mark.parametrize(
        "edits",
        [
            pytest.param({"audio_cues[1].source": "library"}, id="music from the library"),
            pytest.param(
                {"audio_cues[1].kind": "sfx"},
                id="a sound of the user, which the song does not play",
            ),
        ],
    )
    def test_the_song_excuses_no_other_cue_from_outside(
        self, make_subject: MakeSubject, edits: Edits
    ) -> None:
        subject = make_subject(SONG | edits, base="kitchen")

        assert paths(cue_files_named(subject)) == ["audio_cues[0].file", "audio_cues[1].file"]

    def test_a_cue_the_package_makes_itself_needs_no_file(self, make_subject: MakeSubject) -> None:
        assert "from the user or the library" in skipped(lambda: cue_files_named(make_subject()))

    def test_a_silence_has_no_sound_to_name_a_file_for(self, make_subject: MakeSubject) -> None:
        edits = only("audio_cues", cue_doc("quiet", "silence", within=span(1, 2), source="user"))

        assert "from the user or the library" in skipped(
            lambda: cue_files_named(make_subject(edits))
        )

    def test_a_cue_without_a_source_is_not_asked_for_a_file(
        self, make_subject: MakeSubject
    ) -> None:
        edits = dropping("audio_cues[0]", "source")

        assert "from the user or the library" in skipped(
            lambda: cue_files_named(make_subject(edits))
        )
