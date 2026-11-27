"""The speech of a plan: one request for each narration line, in the voice of its speaker."""

from __future__ import annotations

import pytest
from dramakit.catalog import Catalog
from export_docs import (
    BLANK_TEXTS,
    NO_WORDS,
    Json,
    MakeSubject,
    ids,
    plan_of,
    problem_lines,
    request,
)

SECOND_LINE: Json = {
    "narration": lambda old: [*old, {**old[0], "id": "narration_s02", "shot_id": "s02"}],
}


class TestSpeechRequest:
    def test_a_line_is_spoken_by_the_voice_model_of_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        speech = request(plan_of(make_subject), "narration_s01")
        assert speech["kind"] == "speech"
        assert speech["endpoint"] == "fal-ai/elevenlabs/tts/eleven-v3"
        assert speech["input"] == {
            "text": "[calm] The harbour wakes before the town does.",
            "voice": "Rachel",
            "language_code": "en",
        }
        assert speech["expect"] == {"has_audio": True}
        assert speech["links"] == {"narration_id": "narration_s01"}

    @pytest.mark.parametrize("nothing", NO_WORDS)
    def test_a_line_with_no_words_for_the_voice_model_is_spoken_as_written(
        self, make_subject: MakeSubject, nothing: str | None
    ) -> None:
        export = plan_of(make_subject, {"narration[0].tts_text": nothing})
        assert request(export, "narration_s01")["input"]["text"] == (
            "The harbour wakes before the town does."
        )

    def test_a_line_takes_the_priority_of_its_shot(self, make_subject: MakeSubject) -> None:
        export = plan_of(make_subject, {"shots[0].criticality": "may"})
        assert request(export, "narration_s01")["priority"] == 3

    def test_every_line_has_its_own_request_in_the_order_of_the_package(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, SECOND_LINE)
        assert [each for each in ids(export) if each.startswith("narration")] == [
            "narration_s01",
            "narration_s02",
        ]
        assert request(export, "narration_s02")["links"] == {"narration_id": "narration_s02"}

    def test_a_line_without_a_speaker_is_read_in_the_default_voice_of_the_profile(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, base="kitchen")
        assert request(export, "narration_f03")["input"]["voice"] == "Rachel"

    def test_the_voice_id_of_the_speaker_is_passed_as_it_stands(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"characters[1].voice.voice_id": "21m00Tcm4TlvDq8ikWAM"})
        assert request(export, "narration_s01")["input"]["voice"] == "21m00Tcm4TlvDq8ikWAM"

    def test_a_package_without_narration_has_no_speech_and_needs_no_voice_profile(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"narration": [], "brief.voice_profile": None})
        assert not any(each.startswith("narration") for each in ids(export))
        assert export.problems == ()


class TestLanguage:
    @pytest.mark.parametrize(
        ("language", "code"), [("en", "en"), ("en-GB", "en"), ("EN", "en"), ("ru-RU", "ru")]
    )
    def test_the_voice_model_is_told_the_two_letters_the_brief_starts_with(
        self, make_subject: MakeSubject, language: str, code: str
    ) -> None:
        export = plan_of(make_subject, {"brief.language": language})
        assert request(export, "narration_s01")["input"]["language_code"] == code

    @pytest.mark.parametrize("language", ["english", "e", "e1", "-en", ""])
    def test_a_language_with_no_two_letter_start_is_a_problem_at_the_brief(
        self, make_subject: MakeSubject, language: str
    ) -> None:
        export = plan_of(make_subject, {"brief.language": language})
        assert problem_lines(export) == [
            f"brief.language: {language!r} does not start with a two-letter language code"
        ]


class TestRefusals:
    def test_lines_to_voice_need_the_voice_profile_the_brief_names(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"brief.voice_profile": None})
        assert problem_lines(export) == [
            "brief.voice_profile: the brief names no voice profile, so the plan cannot voice "
            "1 narration line"
        ]

    def test_a_speaker_that_is_no_character_is_a_problem_at_the_line(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"narration[0].speaker_ref": "ghost"})
        assert problem_lines(export) == [
            "narration[0].speaker_ref: names ghost, which is no character"
        ]

    @pytest.mark.parametrize(
        "edits",
        [{"characters[1].voice.voice_id": None}, {"characters[1].voice": None}],
        ids=["no voice_id", "no voice"],
    )
    def test_a_speaker_without_a_voice_id_is_a_problem_at_the_character(
        self, make_subject: MakeSubject, edits: Json
    ) -> None:
        export = plan_of(make_subject, edits)
        assert problem_lines(export)[0] == (
            "characters[1].voice.voice_id: The narrator speaks a narration line and has no voice_id"
        )

    @pytest.mark.parametrize("blank", BLANK_TEXTS)
    def test_a_voice_id_with_no_words_is_no_voice_id(
        self, make_subject: MakeSubject, blank: str
    ) -> None:
        export = plan_of(make_subject, {"characters[1].voice.voice_id": blank})
        assert problem_lines(export) == [
            "characters[1].voice.voice_id: The narrator speaks a narration line and has no voice_id"
        ]

    def test_the_same_fault_of_a_speaker_is_told_once_however_many_lines_he_speaks(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**SECOND_LINE, "characters[1].voice.voice_id": None})
        assert len(problem_lines(export)) == 1

    def test_a_voice_of_another_voice_model_than_the_brief_names_is_a_problem(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"characters[1].voice.profile": "other_voice@1"})
        assert problem_lines(export) == [
            "characters[1].voice.profile: Rachel is a voice of other_voice@1, and the brief names "
            "eleven_v3@1"
        ]

    def test_a_line_that_shares_its_id_with_a_shot_is_a_problem_that_names_both(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {"narration[0].id": "s01"})
        assert problem_lines(export) == [
            "shots[0]: the id s01 is also the id of narration[0], and each request takes its own"
        ]


QWEN: Json = {
    "brief.voice_profile": "qwen3_tts@1",
    "characters[1].voice": {
        "profile": "qwen3_tts@1",
        "voice_id": "narrator-voice",
        "embedding": {"file": "voices/narrator.safetensors", "sha256": "a" * 64},
    },
}


class TestAVoiceKeptAsAnEmbeddingFile:
    def test_the_request_sends_the_file_and_names_the_language_in_words(
        self, make_subject: MakeSubject
    ) -> None:
        speech = request(plan_of(make_subject, QWEN), "narration_s01")

        assert speech["endpoint"] == "fal-ai/qwen-3-tts/text-to-speech/1.7b"
        assert speech["input"] == {
            "text": "[calm] The harbour wakes before the town does.",
            "speaker_voice_embedding_file_url": "@file:voices/narrator.safetensors",
            "language": "English",
            "max_new_tokens": 200,
        }

    @pytest.mark.parametrize(
        ("seconds", "tokens"), [(3.2, 200), (16, 300), (30, 563), (600, 8192)], ids=str
    )
    def test_the_token_limit_follows_the_estimated_sound_of_the_line(
        self, make_subject: MakeSubject, seconds: float, tokens: int
    ) -> None:
        edits = {**QWEN, "narration[0].est_duration_s": seconds}

        speech = request(plan_of(make_subject, edits), "narration_s01")

        assert speech["input"]["max_new_tokens"] == tokens

    def test_a_line_with_no_estimate_is_sized_by_its_words(
        self, make_subject: MakeSubject, shipped_catalog: Catalog
    ) -> None:
        text = " ".join(["word"] * 100)
        edits = {**QWEN, "narration[0].est_duration_s": None, "narration[0].tts_text": text}
        profile = shipped_catalog.profiles.voice("qwen3_tts", 1)
        assert profile.speech_request.tokens is not None
        wanted = profile.speech_request.tokens.needed(100 / profile.tempo.number)

        speech = request(plan_of(make_subject, edits), "narration_s01")

        assert speech["input"]["max_new_tokens"] == wanted

    def test_a_voice_named_without_a_file_is_a_preset_of_the_endpoint(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {
            **QWEN,
            "characters[1].voice.embedding": None,
            "characters[1].voice.voice_id": "Dylan",
        }

        speech = request(plan_of(make_subject, edits), "narration_s01")

        assert speech["input"]["voice"] == "Dylan"
        assert "speaker_voice_embedding_file_url" not in speech["input"]

    def test_a_line_without_a_speaker_is_read_in_the_default_preset(
        self, make_subject: MakeSubject
    ) -> None:
        speech = request(
            plan_of(make_subject, {**QWEN, "narration[0].speaker_ref": None}), "narration_s01"
        )

        assert speech["input"]["voice"] == "Vivian"

    def test_a_language_the_endpoint_has_no_name_for_is_a_problem_at_the_brief(
        self, make_subject: MakeSubject
    ) -> None:
        export = plan_of(make_subject, {**QWEN, "brief.language": "sv"})

        assert problem_lines(export) == [
            "brief.language: qwen3_tts has no name for the language code 'sv'"
        ]

    def test_a_voice_of_a_model_that_takes_no_file_cannot_carry_one(
        self, make_subject: MakeSubject
    ) -> None:
        embedding = {"file": "voices/narrator.safetensors", "sha256": "a" * 64}

        export = plan_of(make_subject, {"characters[1].voice.embedding": embedding})

        assert problem_lines(export) == [
            "characters[1].voice.embedding: eleven_v3 takes a voice by name and no embedding file"
        ]

    def test_the_voice_model_that_takes_names_only_sends_no_token_limit(
        self, make_subject: MakeSubject
    ) -> None:
        speech = request(plan_of(make_subject), "narration_s01")

        assert "max_new_tokens" not in speech["input"]
