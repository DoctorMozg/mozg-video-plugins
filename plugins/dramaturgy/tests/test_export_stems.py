"""The stems of a manifest: the voice of each line, and the music and sounds to place."""

from __future__ import annotations

import pytest
from export_docs import (
    LIP_SYNC,
    NO_WORDS,
    NOT_CARRIED,
    VIDEO_SOUND,
    Json,
    MakeSubject,
    entry,
    manifest_of,
    problem_lines,
    problems_at,
    section,
)

RANGE = "audio_cues[0].range_s"


def second_line(**changes: object) -> Json:
    """Edits that add a second line after the narrator's, in the same shot."""
    return {
        "narration": lambda old: [
            *old,
            {
                **old[0],
                "id": "narration_s02",
                "text": "Gulls answer.",
                "est_duration_s": 1.5,
                **changes,
            },
        ]
    }


def stem(
    make_subject: MakeSubject, stem_id: str, edits: Json | None = None, base: str = "harbour"
) -> Json:
    return entry(manifest_of(make_subject, edits, base=base), "stems", "stem_id", stem_id)


class TestVoiceStems:
    def test_a_line_is_a_voice_stem_of_its_shot_with_the_words_that_are_said(
        self, make_subject: MakeSubject
    ) -> None:
        assert stem(make_subject, "narration_s01") == {
            "stem_id": "narration_s01",
            "kind": "voice",
            "status": "planned",
            "shot_id": "s01",
            "duration_s": 3.2,
            "duck_priority": 2,
            "voice": {
                "speaker_id": "narrator",
                "text": "The harbour wakes before the town does.",
            },
        }

    def test_a_line_without_a_speaker_has_no_speaker_id(self, make_subject: MakeSubject) -> None:
        found = stem(make_subject, "narration_f03", base="kitchen")
        assert found["voice"] == {"text": "Six weeks, one wall, no regrets."}

    def test_a_line_without_an_estimate_has_no_duration(self, make_subject: MakeSubject) -> None:
        found = stem(make_subject, "narration_s01", {"narration[0].est_duration_s": None})
        assert "duration_s" not in found

    def test_a_measured_line_is_as_long_as_its_voiced_file(self, make_subject: MakeSubject) -> None:
        found = stem(make_subject, "narration_s01", {"narration[0].measured_duration_s": 2.6})
        assert found["duration_s"] == 2.6

    def test_the_line_after_a_measured_one_starts_when_the_voiced_file_ends(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**second_line(), "narration[0].measured_duration_s": 2.6}
        second = entry(manifest_of(make_subject, edits), "stems", "stem_id", "narration_s02")
        assert second["offset_s"] == 2.6

    def test_a_lip_sync_line_is_marked_so_the_conform_keeps_the_voice_on_the_picture(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(make_subject, "narration_s01", LIP_SYNC)
        assert found["lip_sync"] is True
        assert found["shot_id"] == "s02"

    def test_a_lip_sync_line_of_an_animated_shot_is_not_marked_so_its_voice_is_mixed(
        self, make_subject: MakeSubject
    ) -> None:
        # animkit takes are silent, so the voice reaches the film only as this stem.
        animated = {"shots[1].engine": "animated", "shots[1].animation": {"technique": "cutout"}}
        export = manifest_of(make_subject, {**LIP_SYNC, **animated})

        found = entry(export, "stems", "stem_id", "narration_s01")

        assert "lip_sync" not in found
        assert entry(export, "shots", "shot_id", "s02")["audio_content"] == "none"

    def test_a_voice_over_line_is_not_marked(self, make_subject: MakeSubject) -> None:
        assert "lip_sync" not in stem(make_subject, "narration_s01")

    def test_the_second_line_of_a_shot_starts_when_the_first_ends(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, second_line())
        first = entry(export, "stems", "stem_id", "narration_s01")
        second = entry(export, "stems", "stem_id", "narration_s02")
        assert "offset_s" not in first
        assert (second["offset_s"], second["duration_s"]) == (3.2, 1.5)

    def test_a_line_after_one_of_unknown_length_has_no_offset(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"narration[0].est_duration_s": None, **second_line()}
        assert "offset_s" not in stem(make_subject, "narration_s02", edits)

    def test_lines_in_different_shots_both_start_with_their_shot(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(make_subject, "narration_s02", second_line(shot_id="s02"))
        assert "offset_s" not in found
        assert found["shot_id"] == "s02"


class TestTheDuckPriorityOfAVoice:
    @pytest.mark.parametrize(
        ("base", "line", "edits", "priority"),
        [
            pytest.param("harbour", "narration_s01", {}, 2, id="one above the bed"),
            pytest.param("kitchen", "narration_f03", {}, 3, id="one above the hit over the bed"),
            pytest.param(
                "kitchen",
                "narration_f03",
                {"audio_cues[0].duck_priority": None},
                2,
                id="a cue without one is passed over",
            ),
            pytest.param(
                "harbour",
                "narration_s01",
                {"audio_cues[0].duck_priority": None},
                1,
                id="no cue gives one",
            ),
            pytest.param("harbour", "narration_s01", {"audio_cues": []}, 1, id="no cue at all"),
            pytest.param(
                "harbour", "narration_s01", {"audio_cues[0].duck_priority": 0}, 1, id="a cue of 0"
            ),
            pytest.param(
                "harbour",
                "narration_s01",
                {"audio_cues[0].kind": "silence", "audio_cues[0].duck_priority": 4},
                5,
                id="a silence cue that makes no stem",
            ),
        ],
    )
    def test_a_voice_stem_sits_one_above_the_highest_priority_of_the_cues(
        self, make_subject: MakeSubject, base: str, line: str, edits: Json, priority: int
    ) -> None:
        assert stem(make_subject, line, edits, base=base)["duck_priority"] == priority

    def test_a_lip_sync_line_carries_it_as_well(self, make_subject: MakeSubject) -> None:
        assert stem(make_subject, "narration_s01", LIP_SYNC)["duck_priority"] == 2

    def test_every_line_takes_the_same_number(self, make_subject: MakeSubject) -> None:
        export = manifest_of(make_subject, second_line(shot_id="s02"))
        first = entry(export, "stems", "stem_id", "narration_s01")
        second = entry(export, "stems", "stem_id", "narration_s02")
        assert (first["duck_priority"], second["duck_priority"]) == (2, 2)

    def test_the_cues_keep_their_own_numbers(self, make_subject: MakeSubject) -> None:
        export = manifest_of(make_subject, base="kitchen")
        crash = entry(export, "stems", "stem_id", "cue_crash")
        bed = entry(export, "stems", "stem_id", "cue_bed")
        assert (crash["duck_priority"], bed["duck_priority"]) == (2, 1)


class TestSoundStems:
    def test_a_bed_under_the_whole_piece_hangs_on_the_timeline(
        self, make_subject: MakeSubject
    ) -> None:
        assert stem(make_subject, "cue_bed") == {
            "stem_id": "cue_bed",
            "kind": "music",
            "status": "planned",
            "duration_s": 16,
            "duck_priority": 1,
            "note": "slow acoustic morning bed under the whole piece",
        }

    def test_a_range_on_the_timeline_is_an_offset_from_the_start(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(make_subject, "cue_bed", {RANGE: {"start_s": 2, "end_s": 14}})
        assert (found["offset_s"], found["duration_s"]) == (2, 12)
        assert "shot_id" not in found

    def test_a_range_inside_a_shot_is_counted_from_the_start_of_that_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {RANGE: {"start_s": 5, "end_s": 7}, "audio_cues[0].shot_id": "s02"}
        found = stem(make_subject, "cue_bed", edits)
        assert (found["shot_id"], found["offset_s"], found["duration_s"]) == ("s02", 1, 2)

    def test_a_range_that_outruns_its_shot_stays_on_the_timeline(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(make_subject, "cue_bed", {"audio_cues[0].shot_id": "s01"})
        assert "shot_id" not in found
        assert found["duration_s"] == 16

    @pytest.mark.parametrize(("kind", "duration"), [("music", 4), ("ambience", 4), ("sfx", None)])
    def test_a_cue_of_a_shot_without_a_range_lasts_the_shot_unless_it_is_a_single_sound(
        self, make_subject: MakeSubject, kind: str, duration: int | None
    ) -> None:
        edits = {RANGE: None, "audio_cues[0].shot_id": "s02", "audio_cues[0].kind": kind}
        found = stem(make_subject, "cue_bed", {**edits, "audio_cues[0].source": "user"})
        assert found["shot_id"] == "s02"
        assert found.get("duration_s") == duration

    def test_a_cue_with_neither_range_nor_shot_has_no_place(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(make_subject, "cue_bed", {RANGE: None})
        assert not {"shot_id", "offset_s", "duration_s"} & set(found)

    def test_the_duck_priority_is_passed_on_only_when_the_package_gives_one(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(make_subject, "cue_bed", {"audio_cues[0].duck_priority": None})
        assert "duck_priority" not in found


class TestNotes:
    @pytest.mark.parametrize(
        ("stem_id", "note"),
        [
            ("cue_crash", "From the library: cabinets hitting the floor, close and dry"),
            ("cue_bed", "From the user: light percussive bed that opens up on the result"),
        ],
    )
    def test_a_sound_from_the_user_or_the_library_says_so_for_the_person_who_places_it(
        self, make_subject: MakeSubject, stem_id: str, note: str
    ) -> None:
        assert stem(make_subject, stem_id, base="kitchen")["note"] == note

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_supplied_sound_with_no_intent_still_says_where_it_comes_from(
        self, make_subject: MakeSubject, nothing: str | None
    ) -> None:
        found = stem(make_subject, "cue_bed", {"audio_cues[1].intent": nothing}, base="kitchen")
        assert found["note"] == "From the user."

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_sound_to_generate_with_no_intent_has_no_note(
        self, make_subject: MakeSubject, nothing: str | None
    ) -> None:
        assert "note" not in stem(make_subject, "cue_bed", {"audio_cues[0].intent": nothing})


class TestCuesWithoutStems:
    def test_a_silence_cue_has_no_sound_to_place(self, make_subject: MakeSubject) -> None:
        export = manifest_of(make_subject, {"audio_cues[0].kind": "silence"})
        assert [(part.path, part.reason) for part in export.left_out] == [
            ("audio_cues[0]", "a silence cue asks the mix for quiet, and has no sound to place")
        ]

    @pytest.mark.parametrize("source", ["generate", None])
    @pytest.mark.parametrize("kind", ["sfx", "ambience"])
    def test_a_sound_of_a_generated_shot_is_carried_by_its_video(
        self, make_subject: MakeSubject, kind: str, source: str | None
    ) -> None:
        edits = {
            "audio_cues[0].kind": kind,
            "audio_cues[0].source": source,
            "audio_cues[0].shot_id": "s02",
            RANGE: None,
        }
        export = manifest_of(make_subject, edits)
        assert [(part.path, part.reason) for part in export.left_out] == [
            ("audio_cues[0]", "the video of shot s02 carries the sound with the picture")
        ]

    @pytest.mark.parametrize(("shot_edits", "reason"), NOT_CARRIED)
    def test_a_sound_of_a_shot_whose_video_cannot_carry_it_says_what_happens_instead(
        self, make_subject: MakeSubject, shot_edits: Json, reason: str
    ) -> None:
        export = manifest_of(make_subject, {**VIDEO_SOUND, **shot_edits})
        assert [(part.path, part.reason) for part in export.left_out] == [("audio_cues[0]", reason)]

    def test_a_sound_of_a_generated_shot_that_the_user_supplies_still_has_a_stem(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            "audio_cues[0].kind": "sfx",
            "audio_cues[0].source": "user",
            RANGE: None,
            "audio_cues[0].shot_id": "s02",
        }
        assert stem(make_subject, "cue_bed", edits)["shot_id"] == "s02"

    def test_a_sound_of_a_footage_shot_with_no_source_has_a_stem(
        self, make_subject: MakeSubject
    ) -> None:
        found = stem(make_subject, "cue_crash", {"audio_cues[0].source": None}, base="kitchen")
        assert found["shot_id"] == "f01"


class TestRefusals:
    def test_a_line_of_a_shot_the_package_lacks_is_a_problem_at_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"narration[0].shot_id": "s99"})
        assert problems_at(export, "narration[0]") == [
            "narration[0].shot_id: names s99, which is no shot"
        ]

    def test_a_cue_of_a_shot_the_package_lacks_is_a_problem_at_the_cue(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"audio_cues[0].shot_id": "s99"})
        assert problems_at(export, "audio_cues[0]") == [
            "audio_cues[0].shot_id: names s99, which is no shot"
        ]

    def test_a_cue_that_shares_its_id_with_a_line_is_a_problem_that_names_both(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, {"audio_cues[0].id": "narration_s01"})
        assert problem_lines(export) == [
            "audio_cues[0]: the id narration_s01 is also the id of narration[0], "
            "and each stem takes its own"
        ]

    def test_voice_stems_come_before_the_stems_of_the_music_and_sounds(
        self, make_subject: MakeSubject
    ) -> None:
        export = manifest_of(make_subject, base="kitchen")
        assert [each["stem_id"] for each in section(export, "stems")] == [
            "narration_f03",
            "cue_crash",
            "cue_bed",
        ]
