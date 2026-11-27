"""The music of a plan: one request for each music cue to compose, and a reason for each cue not."""

from __future__ import annotations

import pytest
from export_docs import (
    BLANK_TEXTS,
    NO_WORDS,
    NOT_CARRIED,
    VIDEO_SOUND,
    Json,
    MakeSubject,
    ids,
    left_out_paths,
    plan_of,
    problem_lines,
    request,
)

RANGE = "audio_cues[0].range_s"


def left_out(edits: Json, make_subject: MakeSubject, base: str = "harbour") -> dict[str, str]:
    export = plan_of(make_subject, edits, base=base)
    return {part.path: part.reason for part in export.left_out}


class TestMusicRequest:
    def test_a_cue_is_composed_as_instrumental_music_for_its_length(
        self, make_subject: MakeSubject
    ) -> None:
        music = request(plan_of(make_subject), "cue_bed")
        assert music["kind"] == "music"
        assert music["endpoint"] == "elevenlabs/music/v2.5"
        assert music["input"] == {
            "prompt": "Instrumental music: slow acoustic morning bed under the whole piece. "
            "Mood: calm, warm, unhurried. Intensity: 1 on a scale from 0 to 3.",
            "music_length_ms": 16000,
            "force_instrumental": True,
        }
        assert music["expect"] == {"duration_s": 16, "has_audio": True}
        assert music["links"] == {"cue_id": "cue_bed"}

    def test_a_cue_with_no_shot_has_the_default_priority(self, make_subject: MakeSubject) -> None:
        assert request(plan_of(make_subject), "cue_bed")["priority"] == 2

    def test_a_cue_of_a_shot_takes_the_priority_of_that_shot(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(
            make_subject, {"audio_cues[0].shot_id": "s01", "shots[0].criticality": "may"}
        )
        assert request(export, "cue_bed")["priority"] == 3

    def test_a_range_is_the_length_to_the_millisecond(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {RANGE: {"start_s": 1, "end_s": 8.25}})
        music = request(export, "cue_bed")
        assert music["input"]["music_length_ms"] == 7250
        assert music["expect"]["duration_s"] == 7.25

    def test_a_cue_without_a_range_lasts_as_long_as_its_shot(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {RANGE: None, "audio_cues[0].shot_id": "s02"})
        assert request(export, "cue_bed")["input"]["music_length_ms"] == 4000

    @pytest.mark.parametrize(
        ("edits", "part"),
        [
            ({"audio_cues[0].intent": None}, "Mood: calm, warm, unhurried. Intensity: 1"),
            ({"brief.tone": None}, "Instrumental music: slow acoustic morning bed under"),
            ({"audio_cues[0].intensity": None}, "Mood: calm, warm, unhurried."),
        ],
        ids=["no intent", "no tone", "no intensity"],
    )
    def test_the_prompt_is_made_of_what_the_package_says(
        self, make_subject: MakeSubject, edits: Json, part: str
    ) -> None:
        export = plan_of(make_subject, edits)
        assert part in request(export, "cue_bed")["input"]["prompt"]

    @pytest.mark.parametrize("field", ["audio_cues[0].intent", "brief.tone"])
    @pytest.mark.parametrize("blank", BLANK_TEXTS)
    def test_words_with_nothing_in_them_ask_the_model_what_missing_ones_ask(
        self, make_subject: MakeSubject, field: str, blank: str
    ) -> None:
        asked = request(plan_of(make_subject, {field: blank}), "cue_bed")["input"]["prompt"]
        assert asked == request(plan_of(make_subject, {field: None}), "cue_bed")["input"]["prompt"]


class TestCuesLeftOut:
    def test_a_cue_of_the_library_or_the_user_is_no_request_and_says_where_the_sound_comes_from(
        self, make_subject: MakeSubject
    ) -> None:
        found = left_out({}, make_subject, base="kitchen")
        assert found == {
            "audio_cues[0]": "the sound comes from the library, so no request is made",
            "audio_cues[1]": "the sound comes from the user, so no request is made",
        }

    def test_a_silence_cue_asks_the_mix_for_quiet_and_makes_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        found = left_out({"audio_cues[0].kind": "silence"}, make_subject)
        assert found == {
            "audio_cues[0]": "a silence cue asks the mix for quiet, and there is nothing to make"
        }

    def test_a_music_cue_with_no_source_is_left_out_and_says_so(
        self, make_subject: MakeSubject
    ) -> None:
        found = left_out({"audio_cues[0].source": None}, make_subject)
        assert found == {"audio_cues[0]": "the cue names no source, so no request is made"}

    def test_a_sound_cue_in_a_generated_shot_is_made_by_the_video_request(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"audio_cues[0].kind": "sfx", "audio_cues[0].shot_id": "s02", RANGE: None}
        assert left_out(edits, make_subject) == {
            "audio_cues[0]": "the video request of shot s02 makes the sound with the picture"
        }

    @pytest.mark.parametrize(("shot_edits", "reason"), NOT_CARRIED)
    def test_a_sound_cue_in_a_shot_whose_video_cannot_make_it_says_what_happens_instead(
        self, make_subject: MakeSubject, shot_edits: Json, reason: str
    ) -> None:
        found = left_out({**VIDEO_SOUND, **shot_edits}, make_subject)
        assert found == {"audio_cues[0]": reason}

    def test_a_sound_cue_outside_any_generated_shot_is_made_by_nobody(
        self, make_subject: MakeSubject
    ) -> None:
        found = left_out({"audio_cues[0].kind": "ambience"}, make_subject)
        assert found == {
            "audio_cues[0]": "no generated shot carries the sound, and the plan makes none "
            "on its own"
        }

    def test_a_cue_left_out_is_no_request_and_needs_no_music_profile(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(
            make_subject, {"audio_cues[0].source": "user", "brief.music_profile": None}
        )
        assert "cue_bed" not in ids(export)
        assert export.problems == ()
        assert left_out_paths(export) == ["audio_cues[0]"]


class TestRefusals:
    def test_cues_to_compose_need_the_music_profile_the_brief_names(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"brief.music_profile": None})
        assert problem_lines(export) == [
            "brief.music_profile: the brief names no music profile, so the plan cannot "
            "compose 1 music cue"
        ]

    @pytest.mark.parametrize(
        ("end_s", "length"), [(2, "2"), (2.5, "2.5"), (601, "601"), (1200, "1200")]
    )
    def test_a_length_the_music_model_does_not_compose_is_a_problem_at_the_cue(
        self, make_subject: MakeSubject, end_s: float, length: str
    ) -> None:
        export = plan_of(make_subject, {RANGE: {"start_s": 0, "end_s": end_s}})
        assert problem_lines(export) == [
            f"audio_cues[0]: the cue runs {length} s, and eleven_music_v2.5 composes 3 to 600 s"
        ]

    @pytest.mark.parametrize("seconds", [3, 600])
    def test_the_limits_of_the_music_model_are_inside_the_range(
        self, make_subject: MakeSubject, seconds: int
    ) -> None:
        export = plan_of(make_subject, {RANGE: {"start_s": 0, "end_s": seconds}})
        assert request(export, "cue_bed")["input"]["music_length_ms"] == seconds * 1000

    def test_a_cue_with_neither_a_range_nor_a_shot_has_no_length(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {RANGE: None})
        assert problem_lines(export) == [
            "audio_cues[0]: a music cue to compose needs a range_s or a shot_id for its length"
        ]

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_cue_with_nothing_to_ask_the_model_is_a_problem_at_the_cue(
        self, make_subject: MakeSubject, nothing: str | None
    ) -> None:
        edits = {
            "audio_cues[0].intent": nothing,
            "audio_cues[0].intensity": None,
            "brief.tone": nothing,
        }
        assert problem_lines(plan_of(make_subject, edits)) == [
            "audio_cues[0]: a music cue to compose needs an intent, a tone or an intensity"
        ]

    def test_a_cue_that_shares_its_id_with_a_shot_is_a_problem_that_names_both(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"audio_cues[0].id": "s01"})
        assert problem_lines(export) == [
            "shots[0]: the id s01 is also the id of audio_cues[0], and each request takes its own"
        ]
