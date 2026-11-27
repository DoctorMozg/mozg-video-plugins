"""The `@part:` strings of a plan: which requests have a sound to cut, the field, the least."""

from __future__ import annotations

import pytest
from fal_media_check_docs import (
    H3_TEXT,
    ProbeByName,
    faults_of,
    holding,
    plan_in,
    song_take,
)
from fal_plan_docs import ambience, bed, plate, request, shipped_models, voice
from falkit.plan_media import PUBLIC_NOTICE, VOICE_NOTICE, MediaChecker, public_notes

H3_REFERENCES = "minimax/h3-max/reference-to-video"
H3_IMAGE = "minimax/h3-max/image-to-video"
CLIP = request(id="clip")


@pytest.fixture
def checker() -> MediaChecker:
    # A part is cut from a file that does not exist yet, so nothing may be probed at the check.
    return MediaChecker(shipped_models(), ProbeByName({}))


def refused(text: str, reason: str, field: str = "target_audio_url") -> tuple[str, ...]:
    return (f'input/{field} holds "{text}", but {reason}',)


class TestAPartThatHasASoundToCut:
    @pytest.mark.parametrize(
        "source", [CLIP, voice(), bed(), ambience()], ids=["video", "speech", "music", "sound"]
    )
    def test_a_request_that_makes_video_speech_music_or_sound_has_a_sound(
        self, checker: MediaChecker, source: dict[str, object]
    ) -> None:
        text = f"@part:{source['id']}:0:3"

        assert faults_of(checker, plan_in(None, source, song_take(text)), "take") == ()

    @pytest.mark.parametrize(
        ("endpoint", "field"),
        [
            (H3_TEXT, "target_audio_url"),
            (H3_IMAGE, "target_audio_url"),
            (H3_REFERENCES, "reference_audio_urls"),
        ],
    )
    def test_a_part_goes_where_a_slice_goes(
        self, checker: MediaChecker, endpoint: str, field: str
    ) -> None:
        text = "@part:clip:1:4"
        value: object = [text] if field.endswith("urls") else text

        plan = plan_in(None, CLIP, song_take(value, endpoint, field))

        assert faults_of(checker, plan, "take") == ()

    def test_a_part_in_a_list_of_sounds_is_no_problem(self, checker: MediaChecker) -> None:
        step = holding("shot", audio_urls=["@part:clip:0:3", "@part:clip:3:6"])

        assert faults_of(checker, plan_in(None, CLIP, step)) == ()

    def test_a_field_with_no_kind_takes_a_part(self, checker: MediaChecker) -> None:
        step = holding("shot", file_url="@part:clip:0:3")

        assert faults_of(checker, plan_in(None, CLIP, step)) == ()

    def test_a_video_asked_for_sound_has_one(self, checker: MediaChecker) -> None:
        sounding = request(id="clip", input={"duration": "4", "generate_audio": True})

        found = faults_of(checker, plan_in(None, sounding, song_take("@part:clip:0:3")), "take")

        assert found == ()

    def test_a_request_that_is_missing_or_comes_later_is_left_to_the_order_check(
        self, checker: MediaChecker
    ) -> None:
        text = "@part:clip:0:3"

        assert faults_of(checker, plan_in(None, song_take(text)), "take") == ()
        assert faults_of(checker, plan_in(None, song_take(text), CLIP), "take") == ()

    def test_no_file_is_looked_at(self) -> None:
        probe = ProbeByName({})
        checker = MediaChecker(shipped_models(), probe)

        faults_of(checker, plan_in(None, CLIP, song_take("@part:clip:0:3")), "take")

        assert probe.asked == []


class TestAPartThatHasNone:
    def test_a_request_that_makes_a_picture_has_no_sound(self, checker: MediaChecker) -> None:
        text = "@part:plate:0:3"

        found = faults_of(checker, plan_in(None, plate(), song_take(text)), "take")

        assert found == refused(
            text, "plate makes image, and only a video, speech, music or sound has a sound to cut"
        )

    def test_a_video_asked_for_no_sound_has_none(self, checker: MediaChecker) -> None:
        silent = request(id="clip", input={"duration": "4", "generate_audio": False})
        text = "@part:clip:0:3"

        found = faults_of(checker, plan_in(None, silent, song_take(text)), "take")

        assert found == refused(
            text, "clip sets generate_audio to false, so its video has no sound to cut"
        )

    def test_the_other_forms_of_a_request_that_makes_a_picture_are_told_by_their_own_checks(
        self, checker: MediaChecker
    ) -> None:
        step = holding("shot", video_urls=["@tail:plate:3"], audio_urls=["@part:plate:0:3"])

        found = faults_of(checker, plan_in(None, plate(), step))

        assert [fault.split(" holds ")[0] for fault in found] == [
            "input/video_urls[0]",
            "input/audio_urls[0]",
        ]


class TestAPartInAFieldForAnotherKind:
    @pytest.mark.parametrize(
        ("field", "taken"),
        [("image_urls", "picture"), ("video_urls", "video"), ("image_url", "picture")],
    )
    def test_a_part_is_a_sound_and_a_field_for_another_kind_refuses_it(
        self, checker: MediaChecker, field: str, taken: str
    ) -> None:
        text = "@part:clip:1:5"
        value: object = text if field == "image_url" else [text]
        step = holding("shot", **{field: value})

        found = faults_of(checker, plan_in(None, CLIP, step))

        place = field if field == "image_url" else f"{field}[0]"
        assert found == (
            f'input/{place} holds "{text}", but a part is a sound, and {field} takes a {taken}',
        )

    def test_a_part_in_a_field_that_takes_no_url_is_left_to_the_input_check(
        self, checker: MediaChecker
    ) -> None:
        step = request(id="take", endpoint=H3_TEXT, input={"duration": 5, "prompt": "@part:a:1:2"})

        assert faults_of(checker, plan_in(None, CLIP, step), "take") == ()

    def test_a_part_that_breaks_the_grammar_says_how(self, checker: MediaChecker) -> None:
        found = faults_of(checker, plan_in(None, CLIP, song_take("@part:clip:5:3")), "take")

        assert found == (
            'input/target_audio_url holds "@part:clip:5:3", which ends at or before its '
            "start: <to> must be after <from>",
        )


class TestTheLeastTheSoundtrackMayLast:
    def test_a_part_of_two_seconds_is_enough(self, checker: MediaChecker) -> None:
        assert faults_of(checker, plan_in(None, CLIP, song_take("@part:clip:3:5")), "take") == ()

    @pytest.mark.parametrize(
        ("window", "lasts", "padded", "offset"),
        [
            ("3:4.999", "1.999", "2.999:5", "0.001"),
            ("3:4", "1", "2.5:4.5", "0.5"),
            ("0:0.5", "0.5", "0:2", "0"),
            ("10.25:11", "0.75", "9.625:11.625", "0.625"),
        ],
    )
    def test_a_shorter_part_is_refused_with_the_same_line_padded_to_two_seconds(
        self, checker: MediaChecker, window: str, lasts: str, padded: str, offset: str
    ) -> None:
        text = f"@part:clip:{window}"

        found = faults_of(checker, plan_in(None, CLIP, song_take(text)), "take")

        assert found == refused(
            text,
            f"{H3_TEXT} takes a target_audio_url of at least 2 s, and this part lasts {lasts} s; "
            f"pad it with the sound around the line, as @part:clip:{padded}, and cut the "
            f"take's window from {offset} s in, where the line falls",
        )

    def test_the_least_is_the_same_for_image_to_video(self, checker: MediaChecker) -> None:
        found = faults_of(
            checker, plan_in(None, CLIP, song_take("@part:clip:3:4", H3_IMAGE)), "take"
        )

        assert len(found) == 1
        assert f"{H3_IMAGE} takes a target_audio_url of at least 2 s" in found[0]

    def test_a_short_part_is_fine_where_it_is_no_soundtrack(self, checker: MediaChecker) -> None:
        reference = song_take(["@part:clip:3:4"], H3_REFERENCES, "reference_audio_urls")

        assert faults_of(checker, plan_in(None, CLIP, reference), "take") == ()

    def test_a_short_part_is_fine_for_a_model_that_states_no_least(
        self, checker: MediaChecker
    ) -> None:
        step = holding("shot", audio_urls=["@part:clip:3:4"])

        assert faults_of(checker, plan_in(None, CLIP, step)) == ()

    def test_a_part_of_a_picture_is_told_before_its_length(self, checker: MediaChecker) -> None:
        found = faults_of(checker, plan_in(None, plate(), song_take("@part:plate:0:1")), "take")

        assert len(found) == 1
        assert "plate makes image" in found[0]


class TestTheNoticeThatAPartGoesUp:
    def test_a_plan_with_a_part_carries_both_notices(self) -> None:
        plan = plan_in(None, CLIP, song_take("@part:clip:0:3"))

        assert public_notes(plan) == (PUBLIC_NOTICE, VOICE_NOTICE)

    def test_a_plan_with_a_slice_and_a_part_carries_them_once(self) -> None:
        both = holding("shot", audio_urls=["@part:clip:0:3", "@slice:song.wav:0:3"])

        assert public_notes(plan_in(None, CLIP, both)) == (PUBLIC_NOTICE, VOICE_NOTICE)

    def test_a_part_that_breaks_the_grammar_warns_too_for_it_may_be_mended_and_sent(self) -> None:
        plan = plan_in(None, CLIP, song_take("@part:clip:5:3"))

        assert public_notes(plan) == (PUBLIC_NOTICE, VOICE_NOTICE)

    def test_the_general_notice_names_the_part_beside_the_other_forms(self) -> None:
        assert "(@file:, @tail:, @slice: and @part:)" in PUBLIC_NOTICE

    def test_the_voice_notice_covers_a_generated_voice_that_may_be_a_cloned_one(self) -> None:
        assert "a part of a sound that fal made (@part:)" in VOICE_NOTICE
        assert "carries the voice of whoever made it" in VOICE_NOTICE
        assert "a generated voice may be a cloned one" in VOICE_NOTICE
        assert "consent to upload is given by default" in VOICE_NOTICE
