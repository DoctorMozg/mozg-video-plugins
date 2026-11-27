"""What a request promises about its file is checked against its input and its kind."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fal_plan_docs import Json, ambience, bed, plan_of, plate, problems_in, request, voice
from falkit.plan_expect import expect_problems

AudioMaker = Callable[..., Json]
AUDIO_MAKERS = pytest.mark.parametrize(
    "make", [voice, bed, ambience], ids=["speech", "music", "sound"]
)


def problems_of(body: Json) -> list[str]:
    step = plan_of(body).steps[0]
    return expect_problems(step, step.input)


def clip(expect: Json, **fields: object) -> Json:
    return request(expect=expect, input={"duration": "4"} | fields)


class TestVideoLength:
    @pytest.mark.parametrize(
        ("duration", "promised"),
        [("4", 4), (4, 4), ("4", 4.4), ("4", 3.5), ("4", 4.5), ("15", 15), ("auto", 9), (None, 9)],
        ids=[
            "digits",
            "number",
            "within the tolerance above",
            "exactly the tolerance below",
            "exactly the tolerance above",
            "the longest clip",
            "auto says nothing",
            "null says nothing",
        ],
    )
    def test_a_length_that_agrees_with_the_duration_asked_for_is_fine(
        self, duration: object, promised: float
    ) -> None:
        assert problems_of(clip({"duration_s": promised}, duration=duration)) == []

    @pytest.mark.parametrize(
        ("duration", "promised", "shown"),
        [("4", 5, "5"), ("4", 4.6, "4.6"), ("4", 3.4, "3.4"), (10, 4, "4")],
    )
    def test_a_length_that_the_duration_contradicts_names_both(
        self, duration: object, promised: float, shown: str
    ) -> None:
        found = problems_of(clip({"duration_s": promised}, duration=duration))

        assert found == [f"clip: expect/duration_s is {shown}, but duration asks for {duration} s"]

    def test_a_duration_the_price_rules_refuse_is_left_to_the_price_check(self) -> None:
        assert problems_of(clip({"duration_s": 4}, duration="soon")) == []

    def test_no_promise_no_contradiction(self) -> None:
        assert problems_of(clip({"width": 720}, duration="9")) == []


class TestVideoSound:
    @pytest.mark.parametrize(("heard", "asked"), [(True, True), (False, False)])
    def test_sound_that_agrees_with_generate_audio_is_fine(self, heard: bool, asked: bool) -> None:
        assert problems_of(clip({"has_audio": heard}, generate_audio=asked)) == []

    @pytest.mark.parametrize(
        ("heard", "asked"), [(True, False), (False, True)], ids=["silent clip", "sounding clip"]
    )
    def test_sound_that_generate_audio_contradicts_names_both(
        self, heard: bool, asked: bool
    ) -> None:
        found = problems_of(clip({"has_audio": heard}, generate_audio=asked))

        assert found == [
            f"clip: expect/has_audio is {str(heard).lower()}, "
            f"but generate_audio is {str(asked).lower()}"
        ]

    @pytest.mark.parametrize("asked", [None, "yes", 1, "false"], ids=repr)
    def test_a_generate_audio_that_is_no_flag_says_nothing(self, asked: object) -> None:
        assert problems_of(clip({"has_audio": True}, generate_audio=asked)) == []

    def test_a_clip_that_leaves_generate_audio_out_says_nothing(self) -> None:
        assert problems_of(clip({"has_audio": False})) == []

    @pytest.mark.parametrize("asked", [True, False])
    def test_a_clip_that_promises_no_sound_has_nothing_to_contradict(self, asked: bool) -> None:
        assert problems_of(clip({"duration_s": 4}, generate_audio=asked)) == []


class TestVideoShape:
    @pytest.mark.parametrize(
        ("ratio", "width", "height"),
        [
            ("9:16", 720, 1280),
            ("9:16", 1080, 1920),
            ("16:9", 1280, 720),
            ("16:9", 1920, 1080),
            ("16:9", 1920, 1088),
            ("1:1", 1024, 1024),
            ("21:9", 2520, 1080),
        ],
    )
    def test_a_frame_size_that_has_the_aspect_ratio_is_fine(
        self, ratio: str, width: int, height: int
    ) -> None:
        assert problems_of(clip({"width": width, "height": height}, aspect_ratio=ratio)) == []

    @pytest.mark.parametrize(
        ("ratio", "width", "height"),
        [("9:16", 1280, 720), ("16:9", 720, 1280), ("4:3", 1280, 720), ("1:1", 1920, 1080)],
    )
    def test_a_frame_size_with_another_shape_names_both(
        self, ratio: str, width: int, height: int
    ) -> None:
        found = problems_of(clip({"width": width, "height": height}, aspect_ratio=ratio))

        assert found == [
            f"clip: expect/width and expect/height make {width}x{height}, "
            f"but aspect_ratio is {ratio}"
        ]

    @pytest.mark.parametrize(
        "ratio", ["auto", "wide", "0:5", "9:0", "9:16:1", " 9:16", None, 9], ids=repr
    )
    def test_an_aspect_ratio_that_is_no_ratio_says_nothing(self, ratio: object) -> None:
        assert problems_of(clip({"width": 1280, "height": 720}, aspect_ratio=ratio)) == []

    @pytest.mark.parametrize("expect", [{"width": 1280}, {"height": 720}, {"duration_s": 4}])
    def test_a_frame_size_with_one_side_missing_cannot_contradict_a_ratio(
        self, expect: Json
    ) -> None:
        assert problems_of(clip(expect, aspect_ratio="9:16")) == []

    def test_just_inside_the_tolerance_is_fine_and_just_outside_is_not(self) -> None:
        assert problems_of(clip({"width": 1000, "height": 1000}, aspect_ratio="1:1")) == []
        assert problems_of(clip({"width": 1029, "height": 1000}, aspect_ratio="1:1")) == []
        assert problems_of(clip({"width": 1031, "height": 1000}, aspect_ratio="1:1")) != []


class TestMusicLength:
    @pytest.mark.parametrize(
        ("length_ms", "promised"), [(16000, 16), (16000, 16.4), (16000, 15.5), (30000, 30)]
    )
    def test_a_length_that_agrees_with_music_length_ms_is_fine(
        self, length_ms: int, promised: float
    ) -> None:
        body = bed(expect={"duration_s": promised}, input={"music_length_ms": length_ms})

        assert problems_of(body) == []

    @pytest.mark.parametrize(
        ("length_ms", "promised", "asked"),
        [(16000, 12, "16"), (16000, 16.6, "16"), (16500, 10, "16.5"), (60000, 30, "60")],
    )
    def test_a_length_that_music_length_ms_contradicts_names_both(
        self, length_ms: int, promised: float, asked: str
    ) -> None:
        body = bed(expect={"duration_s": promised}, input={"music_length_ms": length_ms})

        assert problems_of(body) == [
            f"bed: expect/duration_s is {promised:g}, but music_length_ms asks for {asked} s"
        ]

    @pytest.mark.parametrize(
        "given",
        [{}, {"music_length_ms": "long"}, {"composition_plan": {"sections": []}}],
        ids=["no length", "not a number", "a plan instead"],
    )
    def test_a_music_request_without_a_readable_length_says_nothing(self, given: Json) -> None:
        assert problems_of(bed(expect={"duration_s": 12}, input=given)) == []


class TestSoundLength:
    @pytest.mark.parametrize(("seconds", "promised"), [(30, 30), (30, 30.4), (30, 29.5), (1, 1)])
    def test_a_length_that_agrees_with_seconds_total_is_fine(
        self, seconds: int, promised: float
    ) -> None:
        body = ambience(expect={"duration_s": promised}, input={"seconds_total": seconds})

        assert problems_of(body) == []

    @pytest.mark.parametrize(("seconds", "promised"), [(30, 20), (30, 30.6), (190, 30)])
    def test_a_length_that_seconds_total_contradicts_names_both(
        self, seconds: int, promised: float
    ) -> None:
        body = ambience(expect={"duration_s": promised}, input={"seconds_total": seconds})

        assert problems_of(body) == [
            f"ambience: expect/duration_s is {promised:g}, but seconds_total asks for {seconds} s"
        ]

    @pytest.mark.parametrize("given", [{"prompt": "rain"}, {"seconds_total": "long"}])
    def test_a_sound_request_without_a_readable_length_says_nothing(self, given: Json) -> None:
        assert problems_of(ambience(expect={"duration_s": 12}, input=given)) == []

    def test_only_a_sound_request_is_held_to_seconds_total(self) -> None:
        body = bed(expect={"duration_s": 16}, input={"music_length_ms": 16000, "seconds_total": 3})

        assert problems_of(body) == []


class TestKindOfRequest:
    @pytest.mark.parametrize(
        ("field", "value", "shown", "reason"),
        [
            ("duration_s", 4, "4", "an image has no length"),
            ("fps", 24, "24", "an image has no frame rate"),
            ("fps", 23.976, "23.976", "an image has no frame rate"),
        ],
    )
    def test_an_image_cannot_have_a_length_or_a_frame_rate(
        self, field: str, value: float, shown: str, reason: str
    ) -> None:
        found = problems_of(plate(expect={field: value}))

        assert found == [f"plate: expect/{field} is {shown}, but {reason}"]

    def test_an_image_cannot_have_sound_but_may_say_it_has_none(self) -> None:
        assert problems_of(plate(expect={"has_audio": True})) == [
            "plate: expect/has_audio is true, but an image has no sound"
        ]
        assert problems_of(plate(expect={"has_audio": False})) == []

    def test_an_image_may_have_a_size(self) -> None:
        assert problems_of(plate(expect={"width": 1024, "height": 1024})) == []

    @AUDIO_MAKERS
    @pytest.mark.parametrize(
        ("field", "value", "shown"),
        [("width", 1280, "1280"), ("height", 720, "720"), ("fps", 24, "24")],
    )
    def test_audio_cannot_have_a_picture(
        self, make: AudioMaker, field: str, value: float, shown: str
    ) -> None:
        body = make(expect={field: value})
        kind = body["kind"]

        assert problems_of(body) == [
            f"{body['id']}: expect/{field} is {shown}, but a {kind} request makes no picture"
        ]

    @AUDIO_MAKERS
    def test_audio_must_have_sound_and_may_say_so(self, make: AudioMaker) -> None:
        silent = make(expect={"has_audio": False})
        sounding = make(expect={"has_audio": True})

        assert problems_of(silent) == [
            f"{silent['id']}: expect/has_audio is false, but a {silent['kind']} request makes sound"
        ]
        assert problems_of(sounding) == []

    def test_speech_may_promise_a_length(self) -> None:
        assert problems_of(voice(expect={"duration_s": 3})) == []

    def test_only_a_music_request_is_held_to_music_length_ms(self) -> None:
        body = voice(expect={"duration_s": 3}, input={"text": "x", "music_length_ms": 16000})

        assert problems_of(body) == []

    @pytest.mark.parametrize(
        "expect",
        [{"width": 720, "height": 1280, "fps": 24, "duration_s": 4, "has_audio": False}],
    )
    def test_a_video_can_promise_anything(self, expect: Json) -> None:
        assert problems_of(request(expect=expect, input={"generate_audio": False})) == []

    def test_every_contradiction_of_one_request_is_listed_kind_first(self) -> None:
        body = request(
            expect={"duration_s": 9, "has_audio": True, "width": 1280, "height": 720},
            input={"duration": "4", "generate_audio": False, "aspect_ratio": "9:16"},
        )

        assert problems_of(body) == [
            "clip: expect/duration_s is 9, but duration asks for 4 s",
            "clip: expect/has_audio is true, but generate_audio is false",
            "clip: expect/width and expect/height make 1280x720, but aspect_ratio is 9:16",
        ]

    def test_a_request_that_promises_nothing_has_nothing_to_contradict(self) -> None:
        assert problems_of(request()) == []


class TestWindow:
    def test_a_window_inside_the_length_asked_for_is_fine(self) -> None:
        assert problems_of(clip({"window": {"in_s": 1, "out_s": 5}}, duration="6")) == []

    def test_a_window_past_the_length_asked_for_names_both(self) -> None:
        found = problems_of(clip({"window": {"in_s": 1, "out_s": 6}}, duration="4"))

        assert found == ["clip: expect/window ends at 6 s, but duration asks for 4 s"]

    def test_only_a_take_has_a_window(self) -> None:
        found = problems_of(plate(expect={"window": {"in_s": 1, "out_s": 2}}))

        assert found == ["plate: expect/window is 1 to 2 s, but an image has no part to use"]

    @AUDIO_MAKERS
    def test_audio_has_no_window(self, make: AudioMaker) -> None:
        body = make(expect={"window": {"in_s": 0, "out_s": 2}})

        assert problems_of(body) == [
            f"{body['id']}: expect/window is 0 to 2 s, but only a take has a window"
        ]


class TestAModelThatAlwaysSounds:
    @pytest.mark.parametrize(
        "endpoint", ["minimax/h3/text-to-video", "minimax/h3-max/text-to-video"]
    )
    def test_a_silent_take_cannot_be_expected_of_it(self, endpoint: str) -> None:
        shot = request(endpoint=endpoint, input={"prompt": "a pier"}, expect={"has_audio": False})

        assert sound_problems(shot) == [
            f"clip: expect/has_audio is false, but {endpoint} always returns sound, so fetch would "
            "refuse every take; set it to true, or leave it out"
        ]

    @pytest.mark.parametrize(
        ("endpoint", "expect"),
        [
            pytest.param("minimax/h3-max/text-to-video", {"has_audio": True}, id="sound expected"),
            pytest.param("minimax/h3-max/text-to-video", {}, id="nothing said"),
            pytest.param(
                "bytedance/seedance-2.5/text-to-video",
                {"has_audio": False},
                id="a model with a switch",
            ),
        ],
    )
    def test_anything_else_is_left_to_the_other_checks(
        self, endpoint: str, expect: dict[str, object]
    ) -> None:
        shot = request(endpoint=endpoint, input={"prompt": "a pier"}, expect=expect)

        assert sound_problems(shot) == []


def sound_problems(step: Json) -> list[str]:
    return [each for each in problems_in(plan_of(step)) if "always returns sound" in each]
