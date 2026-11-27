"""A lip-sync shot on a generator that makes no speech of its own: the voice line is generated
first and sent as the target audio of the request, from the first second of the take.
"""

from __future__ import annotations

from budget_docs import shots_made
from export_docs import (
    LIP_SYNC,
    Json,
    MakeSubject,
    entry,
    ids,
    manifest_of,
    plan_of,
    problem_lines,
    problem_paths,
    problems_at,
    request,
)
from frame_docs import ON_FRAME
from package_docs import music_video, song_of
from take_docs import windowed

H3: Json = {"brief.generator_profile": "h3-max@1", "brief.resolution": "768p"}
# The voice request is the one the plan makes for the narration line, which carries its id.
VOICE = "narration_s01"
SPEAKS: Json = {**LIP_SYNC, **H3, "assets": []}
TWO_LINES: Json = {"narration": lambda old: [*old, {**old[0], "id": "narration_s02"}]}


class TestTheRequestOfASpeakingShot:
    def test_a_shot_with_no_reference_goes_to_text_to_video_with_the_voice_as_target_audio(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, SPEAKS), "s02")

        assert sent["endpoint"] == "minimax/h3-max/text-to-video"
        assert sent["input"]["target_audio_url"] == f"@ref:{VOICE}"
        assert "reference_audio_urls" not in sent["input"]

    def test_the_request_waits_for_the_voice_and_the_voice_is_made_first(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, SPEAKS)

        assert request(plan, "s02")["depends_on"] == [VOICE]
        assert ids(plan).index(VOICE) < ids(plan).index("s02")

    def test_a_shot_on_a_first_frame_sends_the_frame_and_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {**ON_FRAME, **LIP_SYNC, **H3})

        sent = request(plan, "s02")
        assert (
            sent["endpoint"],
            sent["input"]["image_url"],
            sent["input"]["target_audio_url"],
        ) == (
            "minimax/h3-max/image-to-video",
            "@ref:frame-1",
            f"@ref:{VOICE}",
        )
        assert sent["depends_on"] == ["frame-1", VOICE]

    def test_the_prompt_says_whose_voice_the_audio_is_and_names_no_token(
        self, make_subject: MakeSubject
    ) -> None:
        prompt = request(plan_of(make_subject, SPEAKS), "s02")["input"]["prompt"]

        assert (
            "overall_soundscape: The natural ambience of the setting; the supplied audio carries "
            "the voice of the fisherman; preserve its spoken voice and timing, with precise lip "
            "articulation and continuous natural micro-expressions."
        ) in prompt
        assert "Audio 1" not in prompt

    def test_a_generator_that_speaks_still_takes_the_voice_as_a_reference(
        self, make_subject: MakeSubject
    ) -> None:
        sent = request(plan_of(make_subject, LIP_SYNC), "s02")

        assert sent["endpoint"].endswith("reference-to-video")
        assert sent["input"]["audio_urls"] == [f"@ref:{VOICE}"]
        assert "target_audio_url" not in sent["input"]

    def test_the_manifest_says_the_clip_carries_the_voice_as_it_does_for_a_generator_that_speaks(
        self, make_subject: MakeSubject
    ) -> None:
        manifest = manifest_of(make_subject, SPEAKS)

        stem = entry(manifest, "stems", "stem_id", VOICE)
        assert (stem["lip_sync"], stem["shot_id"]) == (True, "s02")
        assert problem_lines(manifest) == []


class TestWhatCannotBeExported:
    def test_a_shot_with_plates_has_no_endpoint_that_takes_the_voice(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {**LIP_SYNC, **H3})

        assert problem_lines(plan)[0] == (
            "shots[1].audio_content: h3-max takes a voice only as target audio, and its "
            "reference to video request, which is where shot s02 goes, has no target audio field"
        )
        assert "s02" not in ids(plan)

    def test_two_lines_are_two_files_and_a_request_takes_one(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {**SPEAKS, **TWO_LINES})

        assert problems_at(plan, "shots[1]") == [
            "shots[1].audio_content: the shot has 2 lip-sync lines, and a request takes one file "
            "as target audio"
        ]

    def test_a_line_shorter_than_the_least_the_generator_takes_is_a_problem(
        self, make_subject: MakeSubject
    ) -> None:
        plan = plan_of(make_subject, {**SPEAKS, "narration[0].est_duration_s": 1.5})

        assert problems_at(plan, "narration[0]") == [
            "narration[0].est_duration_s: the line runs about 1.5 s, and h3-max takes a target "
            "audio of 2 s at least"
        ]

    def test_a_line_as_long_as_the_least_is_taken(self, make_subject: MakeSubject) -> None:
        plan = plan_of(make_subject, {**SPEAKS, "narration[0].est_duration_s": 2})

        assert problem_lines(plan) == []

    def test_a_measured_voice_below_the_least_is_a_problem_whatever_the_estimate(
        self, make_subject: MakeSubject
    ) -> None:
        short = {"narration[0].est_duration_s": 2.5, "narration[0].measured_duration_s": 1.5}
        plan = plan_of(make_subject, {**SPEAKS, **short})

        assert problems_at(plan, "narration[0]") == [
            "narration[0].measured_duration_s: the line runs about 1.5 s, and h3-max takes a "
            "target audio of 2 s at least"
        ]

    def test_a_measured_voice_as_long_as_the_least_is_taken_over_a_short_estimate(
        self, make_subject: MakeSubject
    ) -> None:
        long = {"narration[0].est_duration_s": 1.5, "narration[0].measured_duration_s": 2.2}

        assert problem_lines(plan_of(make_subject, {**SPEAKS, **long})) == []

    def test_a_take_made_against_the_song_cannot_also_carry_a_voice(
        self, make_subject: MakeSubject
    ) -> None:
        shot = windowed(0, 4, take_s=8, song_sync=True) | {"audio_content": "speech_lipsync"}
        edits = {
            **music_video(song_of(16)),
            **SPEAKS,
            "narration[0].speaker_ref": "fisherman",
            "narration[0].shot_id": "s01",
            "narration[0].delivery_mode": "lip_sync",
            "shots": shots_made(shot),
        }

        plan = plan_of(make_subject, edits)

        assert problem_paths(plan) == ["shots[0].song_sync"]
