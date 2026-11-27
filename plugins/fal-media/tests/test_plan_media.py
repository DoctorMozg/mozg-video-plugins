"""The local media of a plan, looked at before anything goes up: files, tails and the notice."""

from __future__ import annotations

import errno
import os
from dataclasses import replace
from pathlib import Path

import pytest
from fal_media_check_docs import (
    A_CLIP,
    A_PICTURE,
    A_SOUND,
    TEXT_AS_PICTURE,
    UNREADABLE,
    ProbeByName,
    faults_of,
    holding,
    plan_in,
)
from fal_model_docs import document, fact_entry, with_facts
from fal_plan_docs import MakeFile, plate, request, shipped_models
from falkit.config import UPLOAD_MAX_BYTES
from falkit.fetch_process import ToolError, ToolMissingError
from falkit.models import Models
from falkit.plan_media import PUBLIC_NOTICE, MediaChecker, public_notes

CLIP = request()
SEEDANCE = "bytedance/seedance-2.5/reference-to-video"


@pytest.fixture
def film(make_file: MakeFile) -> Path:
    """The folder of a plan, with a picture, a clip and a sound in it."""
    make_file("film/plate.png", b"picture")
    make_file("film/clip.mp4", b"video")
    return make_file("film/voice.wav", b"sound").parent


@pytest.fixture
def probe() -> ProbeByName:
    return ProbeByName({"plate.png": A_PICTURE, "clip.mp4": A_CLIP, "voice.wav": A_SOUND})


@pytest.fixture
def checker(probe: ProbeByName) -> MediaChecker:
    return MediaChecker(shipped_models(), probe)


def problem_at(field: str, text: str, reason: str, index: int | None = 0) -> str:
    place = f"input/{field}" if index is None else f"input/{field}[{index}]"
    return f'{place} holds "{text}", but {reason}'


class TestFilesOfTheKindTheFieldTakes:
    @pytest.mark.parametrize(
        "fields",
        [
            {"image_urls": ["@file:plate.png"]},
            {"image_url": "@file:plate.png"},
            {"video_urls": ["@file:clip.mp4"]},
            {"audio_urls": ["@file:voice.wav"]},
            {"file_url": "@file:plate.png"},
            {"file_url": "@file:clip.mp4"},
            {"elements": [{"frontal_image_url": "@file:plate.png"}]},
        ],
        ids=[
            "pictures",
            "one picture",
            "videos",
            "sounds",
            "a field with no kind takes a picture",
            "a field with no kind takes a video",
            "a field inside a list of objects",
        ],
    )
    def test_such_a_file_is_no_problem(
        self, checker: MediaChecker, film: Path, fields: dict[str, object]
    ) -> None:
        assert faults_of(checker, plan_in(film, holding(**fields))) == ()

    def test_a_plan_without_local_media_runs_no_process(
        self, checker: MediaChecker, probe: ProbeByName, film: Path
    ) -> None:
        plain = holding(image_urls=["@ref:plate", "https://v3.fal.media/files/a.png"])

        assert faults_of(checker, plan_in(film, plain)) == ()
        assert probe.asked == []

    def test_a_file_at_the_size_limit_is_still_taken(self, make_file: MakeFile) -> None:
        huge = make_file("film/huge.png", b"x")
        os.truncate(huge, UPLOAD_MAX_BYTES)
        checker = MediaChecker(shipped_models(), ProbeByName({"huge.png": A_PICTURE}))

        found = faults_of(checker, plan_in(huge.parent, holding(image_urls=["@file:huge.png"])))

        assert found == ()


class TestWhereAPathLeads:
    def test_an_absolute_path_is_read_where_it_lies(self, film: Path, make_file: MakeFile) -> None:
        elsewhere = make_file("elsewhere/other.png", b"picture")
        checker = MediaChecker(shipped_models(), ProbeByName({"other.png": A_PICTURE}))
        outside = holding(image_urls=[f"@file:{elsewhere}"])

        assert faults_of(checker, plan_in(film, outside)) == ()

    def test_a_relative_path_counts_from_the_folder_of_the_plan(
        self, checker: MediaChecker, film: Path, tmp_path: Path
    ) -> None:
        moved = tmp_path / "moved"
        moved.mkdir()
        plan = plan_in(film, holding(image_urls=["@file:plate.png"]))

        assert faults_of(checker, plan) == ()
        assert faults_of(checker, replace(plan, folder=moved)) == (
            problem_at("image_urls", "@file:plate.png", f"{moved / 'plate.png'} does not exist"),
        )

    def test_a_plan_that_was_read_from_no_file_has_no_folder_for_a_relative_path(
        self, checker: MediaChecker
    ) -> None:
        found = faults_of(checker, plan_in(None, holding(image_urls=["@file:plate.png"])))

        assert found == (
            problem_at(
                "image_urls",
                "@file:plate.png",
                "its path is relative, and this plan was not read from a file, "
                "so there is no folder to count it from",
            ),
        )

    def test_an_absolute_path_needs_no_folder(self, checker: MediaChecker, film: Path) -> None:
        absolute = holding(image_urls=[f"@file:{film / 'plate.png'}"])

        assert faults_of(checker, plan_in(None, absolute)) == ()

    def test_one_file_under_two_spellings_is_looked_at_once(
        self, checker: MediaChecker, probe: ProbeByName, film: Path
    ) -> None:
        first = holding(image_urls=["@file:plate.png"])
        second = holding("again", image_urls=["@file:../film/./plate.png"])

        plan = plan_in(film, first, second)

        assert (faults_of(checker, plan), faults_of(checker, plan, "again")) == ((), ())
        assert probe.asked == ["plate.png"]


class TestFilesThatCannotGoUp:
    def test_a_file_that_is_not_there(self, checker: MediaChecker, film: Path) -> None:
        found = faults_of(checker, plan_in(film, holding(image_urls=["@file:missing.png"])))

        assert found == (
            problem_at("image_urls", "@file:missing.png", f"{film / 'missing.png'} does not exist"),
        )

    def test_a_path_through_a_file_is_not_there_either(
        self, checker: MediaChecker, film: Path
    ) -> None:
        found = faults_of(checker, plan_in(film, holding(image_urls=["@file:plate.png/inside"])))

        assert [text.endswith("does not exist") for text in found] == [True]

    def test_a_folder_is_no_file_and_is_not_opened(
        self, checker: MediaChecker, probe: ProbeByName, film: Path
    ) -> None:
        (film / "stills.png").mkdir()

        found = faults_of(checker, plan_in(film, holding(image_urls=["@file:stills.png"])))

        assert found == (
            problem_at(
                "image_urls", "@file:stills.png", f"{film / 'stills.png'} is not a regular file"
            ),
        )
        assert probe.asked == []

    def test_a_named_pipe_is_not_opened_either(
        self, checker: MediaChecker, probe: ProbeByName, film: Path
    ) -> None:
        os.mkfifo(film / "pipe.png")

        found = faults_of(checker, plan_in(film, holding(image_urls=["@file:pipe.png"])))

        assert [text.endswith("is not a regular file") for text in found] == [True]
        assert probe.asked == []

    def test_an_empty_file(self, checker: MediaChecker, film: Path, make_file: MakeFile) -> None:
        make_file("film/empty.png", b"")

        found = faults_of(checker, plan_in(film, holding(image_urls=["@file:empty.png"])))

        assert found == (
            problem_at(
                "image_urls",
                "@file:empty.png",
                f"{film / 'empty.png'} is empty, and fal takes a file of 1 byte or more",
            ),
        )

    def test_a_file_over_the_limit_is_refused_before_ffprobe_is_asked(
        self, checker: MediaChecker, probe: ProbeByName, film: Path
    ) -> None:
        os.truncate(film / "clip.mp4", UPLOAD_MAX_BYTES + 1)

        found = faults_of(checker, plan_in(film, holding(video_urls=["@file:clip.mp4"])))

        assert found == (
            problem_at(
                "video_urls",
                "@file:clip.mp4",
                f"{film / 'clip.mp4'} is {UPLOAD_MAX_BYTES + 1} bytes, "
                f"over the limit of {UPLOAD_MAX_BYTES} bytes for a prepared upload",
            ),
        )
        assert probe.asked == []

    def test_a_name_too_long_for_the_file_system_is_a_problem_not_a_crash(
        self, checker: MediaChecker, film: Path
    ) -> None:
        name = "a" * 300 + ".png"

        found = faults_of(checker, plan_in(film, holding(image_urls=[f"@file:{name}"])))

        reason = os.strerror(errno.ENAMETOOLONG)
        assert [text.endswith(f" cannot be read: {reason}") for text in found] == [True]

    def test_every_request_that_names_the_missing_file_says_so(
        self, checker: MediaChecker, film: Path
    ) -> None:
        both = plan_in(
            film,
            holding(image_urls=["@file:gone.png"]),
            holding("again", image_urls=["@file:gone.png"]),
        )

        assert [len(faults_of(checker, both, name)) for name in ("shot", "again")] == [1, 1]


class TestFilesOfTheWrongKind:
    @pytest.mark.parametrize(
        ("field", "name", "is_a"),
        [
            ("image_urls", "clip.mp4", "video"),
            ("image_urls", "voice.wav", "sound"),
            ("video_urls", "plate.png", "picture"),
            ("video_urls", "voice.wav", "sound"),
            ("audio_urls", "clip.mp4", "video"),
            ("audio_urls", "plate.png", "picture"),
        ],
    )
    def test_the_file_is_said_to_be_what_it_is_and_the_field_what_it_takes(
        self, checker: MediaChecker, film: Path, field: str, name: str, is_a: str
    ) -> None:
        taken = {"image_urls": "picture", "video_urls": "video", "audio_urls": "sound"}[field]

        found = faults_of(checker, plan_in(film, holding(**{field: [f"@file:{name}"]})))

        assert found == (
            problem_at(
                field, f"@file:{name}", f"{film / name} is a {is_a}, and {field} takes a {taken}"
            ),
        )

    def test_a_text_file_with_the_name_of_a_picture(self, film: Path, make_file: MakeFile) -> None:
        make_file("film/notes.png", "dear diary")
        checker = MediaChecker(shipped_models(), ProbeByName({"notes.png": TEXT_AS_PICTURE}))

        found = faults_of(checker, plan_in(film, holding(image_urls=["@file:notes.png"])))

        assert found == (
            problem_at(
                "image_urls",
                "@file:notes.png",
                f"{film / 'notes.png'} is no picture, video or sound: "
                "its picture has no size, so nothing can be decoded from it",
            ),
        )

    def test_a_file_that_ffprobe_cannot_read(self, film: Path, make_file: MakeFile) -> None:
        make_file("film/notes.txt", "dear diary")
        checker = MediaChecker(shipped_models(), ProbeByName({"notes.txt": UNREADABLE}))

        found = faults_of(checker, plan_in(film, holding(file_url="@file:notes.txt")))

        assert found == (
            problem_at(
                "file_url",
                "@file:notes.txt",
                "ffprobe cannot read 'notes.txt': Invalid data found when processing input",
                index=None,
            ),
        )


class TestWhenFfprobeIsNotThere:
    def test_a_missing_ffprobe_is_a_problem_of_the_file_it_could_not_look_at(
        self, film: Path
    ) -> None:
        missing = ToolMissingError("ffprobe is not installed or is not on PATH")
        checker = MediaChecker(shipped_models(), ProbeByName({"plate.png": missing}))

        found = faults_of(checker, plan_in(film, holding(image_urls=["@file:plate.png"])))

        assert found == (
            problem_at(
                "image_urls",
                "@file:plate.png",
                f"ffprobe is not installed or is not on PATH, so {film / 'plate.png'} "
                "cannot be checked",
            ),
        )

    def test_a_hung_ffprobe_is_a_problem_of_that_file_only(self, film: Path) -> None:
        hung = ToolError("ffprobe did not finish within 30 s")
        probe = ProbeByName({"plate.png": hung, "clip.mp4": A_CLIP})
        both = holding(image_urls=["@file:plate.png"], video_urls=["@file:clip.mp4"])

        found = faults_of(MediaChecker(shipped_models(), probe), plan_in(film, both))

        assert [text.startswith("input/image_urls[0]") for text in found] == [True]
        assert probe.asked == ["plate.png", "clip.mp4"]


def tail_in(seconds: str, field: str = "video_urls") -> dict[str, list[str]]:
    return {field: [f"@tail:clip:{seconds}"]}


class TestTails:
    @pytest.mark.parametrize("seconds", ["1.8", "2", "3.5", "10", "30", "30.2"])
    def test_the_last_seconds_of_an_earlier_video_inside_the_limits(
        self, checker: MediaChecker, seconds: str
    ) -> None:
        found = faults_of(checker, plan_in(None, CLIP, holding(**tail_in(seconds))))

        assert found == ()

    @pytest.mark.parametrize("seconds", ["0.5", "1", "1.79", "30.21", "31", "120"])
    def test_seconds_outside_what_the_vendor_takes_for_one_video(
        self, checker: MediaChecker, seconds: str
    ) -> None:
        found = faults_of(checker, plan_in(None, CLIP, holding(**tail_in(seconds))))

        assert found == (
            problem_at(
                "video_urls",
                f"@tail:clip:{seconds}",
                f"a video reference of {SEEDANCE} lasts 1.8 to 30.2 s, "
                f"and this tail asks for {float(seconds):g} s",
            ),
        )

    def test_a_request_that_makes_a_picture_has_no_end_to_cut(self, checker: MediaChecker) -> None:
        pictured = holding(video_urls=["@tail:plate:3"])

        found = faults_of(checker, plan_in(None, plate(), pictured))

        assert found == (
            problem_at(
                "video_urls",
                "@tail:plate:3",
                "plate makes image, and only a video has an end to cut",
            ),
        )

    @pytest.mark.parametrize(
        "requests",
        [
            [holding(video_urls=["@tail:clip:3"]), CLIP],
            [holding(video_urls=["@tail:plate:3"]), plate()],
            [holding(video_urls=["@tail:nowhere:3"]), CLIP],
            [holding(video_urls=["@tail:shot:3"])],
        ],
        ids=["a later video", "a later picture", "no such request", "the request itself"],
    )
    def test_a_source_that_is_not_earlier_is_left_to_the_order_check(
        self, checker: MediaChecker, requests: list[dict[str, object]]
    ) -> None:
        assert faults_of(checker, plan_in(None, *requests)) == ()

    @pytest.mark.parametrize(
        ("field", "takes"), [("image_urls", "picture"), ("audio_urls", "sound")]
    )
    def test_a_tail_is_a_video_whatever_the_field_asks(
        self, checker: MediaChecker, field: str, takes: str
    ) -> None:
        found = faults_of(checker, plan_in(None, CLIP, holding(**tail_in("3", field))))

        assert found == (
            problem_at(field, "@tail:clip:3", f"a tail is a video, and {field} takes a {takes}"),
        )

    def test_a_field_with_no_kind_takes_a_tail(self, checker: MediaChecker) -> None:
        found = faults_of(checker, plan_in(None, CLIP, holding(file_url="@tail:clip:3")))

        assert found == ()

    @pytest.mark.parametrize(
        "models",
        [
            Models.parse(document()),
            Models.parse(with_facts({"video_reference_seconds": fact_entry(value=30.2)})),
        ],
        ids=["no such facts", "only the upper one"],
    )
    def test_without_a_known_window_no_seconds_are_refused(self, models: Models) -> None:
        toy = request(id="shot", endpoint="vendor/model", input={"video_urls": ["@tail:clip:900"]})
        checker = MediaChecker(models, ProbeByName({}))

        assert faults_of(checker, plan_in(None, CLIP, toy)) == ()

    def test_an_endpoint_with_no_price_rule_has_no_window(self, checker: MediaChecker) -> None:
        unknown = request(
            id="shot", endpoint="vendor/unknown", input={"video_urls": ["@tail:clip:900"]}
        )

        assert faults_of(checker, plan_in(None, CLIP, unknown)) == ()


class TestFormsThatBreakTheGrammar:
    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            ("@tail:clip", "which has no seconds: write @tail:<request id>:<seconds>"),
            (
                "@tail:clip:abc",
                "whose seconds are no number such as 3 or 2.5 (up to 5 digits and 3 decimals)",
            ),
            ("@tail:clip:0", "which asks for 0 seconds: a tail needs more"),
            ("@file:", "which names no file: write @file:<path>"),
        ],
    )
    def test_a_field_that_takes_a_url_says_what_is_wrong_with_the_form(
        self, checker: MediaChecker, text: str, reason: str
    ) -> None:
        found = faults_of(checker, plan_in(None, CLIP, holding(video_urls=[text])))

        assert found == (f'input/video_urls[0] holds "{text}", {reason}',)

    def test_a_path_of_blanks_names_no_file_and_is_shown_folded(
        self, checker: MediaChecker
    ) -> None:
        found = faults_of(checker, plan_in(None, CLIP, holding(video_urls=["@file:   "])))

        assert found == (
            'input/video_urls[0] holds "@file: ", which names no file: write @file:<path>',
        )

    @pytest.mark.parametrize("text", ["@tail:clip", "@file:", "@tail:clip:3", "@file:plate.png"])
    def test_a_field_that_takes_no_url_is_left_to_the_input_check(
        self, checker: MediaChecker, text: str
    ) -> None:
        found = faults_of(checker, plan_in(None, CLIP, holding(prompt=text)))

        assert found == ()


class TestTheNoticeThatUploadsArePublic:
    @pytest.mark.parametrize(
        "fields",
        [{"image_urls": ["@file:plate.png"]}, {"video_urls": ["@tail:clip:3"]}],
        ids=["a file", "a tail"],
    )
    def test_a_plan_with_either_form_carries_it(self, fields: dict[str, object]) -> None:
        assert public_notes(plan_in(None, CLIP, holding(**fields))) == (PUBLIC_NOTICE,)

    def test_a_plan_with_many_forms_carries_it_once(self) -> None:
        many = holding(image_urls=["@file:a.png", "@file:b.png"], video_urls=["@tail:clip:3"])

        assert public_notes(plan_in(None, CLIP, many, holding("more", file_url="@file:c.png"))) == (
            PUBLIC_NOTICE,
        )

    def test_a_form_deep_inside_the_input_counts(self) -> None:
        deep = holding(elements=[{"images": [{"frontal_image_url": "@file:plate.png"}]}])

        assert public_notes(plan_in(None, deep)) == (PUBLIC_NOTICE,)

    @pytest.mark.parametrize("link", ["@ref:plate", "https://v3.fal.media/files/a.png"])
    def test_a_plan_with_only_links_carries_none(self, link: str) -> None:
        assert public_notes(plan_in(None, plate(), holding(image_urls=[link]))) == ()

    def test_the_notice_says_that_anyone_with_the_address_can_download(self) -> None:
        assert "anyone who has the address of an upload can download it" in PUBLIC_NOTICE


class TestWhatTheCheckerIsGiven:
    def test_a_plan_must_be_a_plan(self, checker: MediaChecker) -> None:
        step = plan_in(None, CLIP).steps[0]

        with pytest.raises(ValueError, match=r"^plan must be a Plan"):
            checker.problems("plan.json", step)  # type: ignore[arg-type]

    def test_a_step_must_be_a_step(self, checker: MediaChecker) -> None:
        with pytest.raises(ValueError, match=r"^step must be a Step"):
            checker.problems(plan_in(None, CLIP), "clip")  # type: ignore[arg-type]

    def test_the_notice_wants_a_plan_too(self) -> None:
        with pytest.raises(ValueError, match=r"^plan must be a Plan"):
            public_notes({"requests": []})  # type: ignore[arg-type]
