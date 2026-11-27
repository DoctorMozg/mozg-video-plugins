"""The `@frame:` strings of a plan: which requests have a video to cut a frame from, the field."""

from __future__ import annotations

import pytest
from fal_media_check_docs import ProbeByName, faults_of, holding, plan_in
from fal_plan_docs import plate, request, shipped_models, voice
from falkit.plan_media import PUBLIC_NOTICE, MediaChecker, public_notes

CLIP = request(id="clip")
FRAME = "@frame:clip:3"


@pytest.fixture
def checker() -> MediaChecker:
    # A frame is cut from a file that does not exist yet, so nothing may be probed at the check.
    return MediaChecker(shipped_models(), ProbeByName({}))


def refused(text: str, reason: str, field: str = "image_url") -> tuple[str, ...]:
    return (f'input/{field} holds "{text}", but {reason}',)


class TestAFrameOfAVideo:
    @pytest.mark.parametrize(
        "fields",
        [
            {"image_url": "@frame:clip:3"},
            {"image_urls": ["@frame:clip:0", "@frame:clip:3.5"]},
            {"start_image_url": "@frame:clip:2"},
            {"file_url": "@frame:clip:2"},
        ],
        ids=["a picture field", "a list of pictures", "a start picture", "a field of no kind"],
    )
    def test_a_frame_of_a_video_goes_where_a_picture_goes(
        self, checker: MediaChecker, fields: dict[str, object]
    ) -> None:
        assert faults_of(checker, plan_in(None, CLIP, holding("shot", **fields))) == ()

    def test_a_request_that_is_missing_or_comes_later_is_left_to_the_order_check(
        self, checker: MediaChecker
    ) -> None:
        step = holding("shot", image_url="@frame:clip:3")

        assert faults_of(checker, plan_in(None, step)) == ()
        assert faults_of(checker, plan_in(None, step, CLIP)) == ()

    def test_no_file_is_looked_at(self) -> None:
        probe = ProbeByName({})
        checker = MediaChecker(shipped_models(), probe)

        faults_of(checker, plan_in(None, CLIP, holding("shot", image_url="@frame:clip:3")))

        assert probe.asked == []

    def test_a_plan_with_a_frame_is_told_that_uploads_are_public_and_no_more(self) -> None:
        plan = plan_in(None, CLIP, holding("shot", image_url="@frame:clip:3"))

        assert public_notes(plan) == (PUBLIC_NOTICE,)


class TestAFrameThatCannotBeCut:
    @pytest.mark.parametrize(
        ("source", "kind"), [(plate(), "image"), (voice(), "speech")], ids=["a still", "a voice"]
    )
    def test_a_request_that_makes_no_video_has_no_frame(
        self, checker: MediaChecker, source: dict[str, object], kind: str
    ) -> None:
        text = f"@frame:{source['id']}:1"

        found = faults_of(checker, plan_in(None, source, holding("shot", image_url=text)))

        assert found == refused(
            text, f"{source['id']} makes {kind}, and only a video has a frame to cut"
        )

    @pytest.mark.parametrize(
        ("field", "value", "place", "taken"),
        [
            ("video_urls", [FRAME], "video_urls[0]", "video"),
            ("audio_url", FRAME, "audio_url", "sound"),
            ("reference_video_urls", [FRAME], "reference_video_urls[0]", "video"),
        ],
    )
    def test_a_frame_in_a_field_for_another_kind_is_refused(
        self, checker: MediaChecker, field: str, value: object, place: str, taken: str
    ) -> None:
        found = faults_of(checker, plan_in(None, CLIP, holding("shot", **{field: value})))

        assert found == refused(FRAME, f"a frame is a picture, and {field} takes a {taken}", place)

    def test_a_frame_that_breaks_the_grammar_is_told_in_its_own_words(
        self, checker: MediaChecker
    ) -> None:
        found = faults_of(checker, plan_in(None, CLIP, holding("shot", image_url="@frame:clip")))

        assert found == (
            'input/image_url holds "@frame:clip", which has no seconds: '
            "write @frame:<request id>:<seconds>",
        )
