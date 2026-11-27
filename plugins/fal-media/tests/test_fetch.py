"""Fetching a call's files: what is downloaded, what is checked, and what is kept or set aside."""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

import pytest
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_PROBE,
    CLIP_URL,
    GOOD_PROBE,
    NEXT_URL,
    SECRET,
    SIGNED_URL,
    SOUND_ONLY,
    STILL_PICTURE,
    TOOL_VERSION,
    FakeDisk,
    FakeReply,
    FakeRunner,
    TakingTheName,
    a_job,
    clip_bytes,
    fetch_rig,
    fill_rejected_copies,
    log_messages,
    media_reply,
    names,
    ok_reply,
    only,
    rig,
)
from falkit.config import PROBE_TIMEOUT_SECONDS
from falkit.expect import Expect
from falkit.fetch import Failed, Fetched, Job, Rejected, Target
from falkit.fetch_http import TransportError
from falkit.fetch_process import ProcessResult, ToolError, ToolMissingError

CLIP_SHA256 = hashlib.sha256(CLIP_BODY).hexdigest()
# A link with no suffix, as a sound of unstated format may come.
BARE_URL = "https://v3.fal.media/files/a/out"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


class TestAGoodFile:
    def test_it_is_downloaded_checked_and_named(self, folder: Path) -> None:
        fetching = rig(clip_bytes(), GOOD_PROBE)

        outcome = only(fetching, a_job(folder, kind="video"))

        assert outcome == Fetched(
            url=CLIP_URL,
            path=folder / "call.mp4",
            size=len(CLIP_BODY),
            sha256=CLIP_SHA256,
            content_type="video/mp4",
            probe=CLIP_PROBE,
        )
        assert (folder / "call.mp4").read_bytes() == CLIP_BODY
        assert names(folder) == ["call.mp4"]

    def test_ffprobe_is_checked_first_and_reads_the_part_before_the_name_is_given(
        self, folder: Path
    ) -> None:
        fetching = rig(clip_bytes(), GOOD_PROBE)

        only(fetching, a_job(folder))

        calls = [args for args, _ in fetching.runner.calls]
        assert calls[0] == ("ffprobe", "-version")
        assert calls[1][-1] == str(folder / "call.mp4.part")
        assert len(calls) == 2

    def test_the_folder_is_made_when_it_is_missing(self, tmp_path: Path) -> None:
        deep = tmp_path / "a" / "b" / "c"

        outcome = only(rig(clip_bytes(), GOOD_PROBE), a_job(deep))

        assert isinstance(outcome, Fetched)
        assert names(deep) == ["call.mp4"]

    def test_a_signed_link_is_shown_and_logged_without_its_query(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG)
        fetching = rig(clip_bytes(), GOOD_PROBE)

        outcome = only(fetching, a_job(folder, SIGNED_URL))

        assert isinstance(outcome, Fetched)
        assert outcome.url == CLIP_URL
        assert SECRET not in repr(outcome)
        assert SECRET not in caplog.text
        assert fetching.transport.requests[0].url == SIGNED_URL

    @pytest.mark.parametrize(
        ("url", "kind", "content_type", "probe", "name"),
        [
            (
                "https://v3.fal.media/files/a/out.webm",
                "video",
                "video/webm",
                GOOD_PROBE,
                "call.webm",
            ),
            ("https://v3.fal.media/files/a/out", "video", "video/mp4", GOOD_PROBE, "call.mp4"),
            ("https://v3.fal.media/files/a/out", "image", "image/png", STILL_PICTURE, "call.png"),
            ("https://v3.fal.media/files/a/out", "music", "audio/mpeg", SOUND_ONLY, "call.mp3"),
            ("https://v3.fal.media/files/a/out", None, "video/mp4", GOOD_PROBE, "call.bin"),
            ("https://v3.fal.media/files/a/out", "sound", "audio/wav", SOUND_ONLY, "call.wav"),
            (
                "https://v3.fal.media/files/a/out.flac",
                "sound",
                "audio/wav",
                SOUND_ONLY,
                "call.flac",
            ),
            (
                "https://v3.fal.media/files/a/out",
                "sound",
                "application/octet-stream",
                SOUND_ONLY,
                "call.bin",
            ),
        ],
    )
    def test_the_name_follows_the_suffix_of_the_link_then_the_kind(
        self,
        folder: Path,
        url: str,
        kind: str | None,
        content_type: str,
        probe: ProcessResult,
        name: str,
    ) -> None:
        only(rig([media_reply(CLIP_BODY, content_type)], probe), a_job(folder, url, kind=kind))

        assert names(folder) == [name]

    def test_a_file_that_agrees_with_what_the_plan_expects_is_kept(self, folder: Path) -> None:
        expected = Expect(duration_s=1.0, width=128, height=72, fps=24.0, has_audio=True)

        outcome = only(rig(clip_bytes(), GOOD_PROBE), a_job(folder, kind="video", expect=expected))

        assert isinstance(outcome, Fetched)

    def test_the_result_is_logged_without_the_query(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch")

        only(rig(clip_bytes(), GOOD_PROBE), a_job(folder, SIGNED_URL))

        assert log_messages(caplog) == [
            f"fetching 1 file(s) into {folder}",
            f"{CLIP_URL} verified as call.mp4 ({len(CLIP_BODY)} bytes)",
            "fetched 1 of 1 file(s)",
        ]


class TestSeveralFiles:
    def test_the_files_are_numbered_in_order(self, folder: Path) -> None:
        fetching = rig(
            [media_reply(CLIP_BODY), media_reply(CLIP_BODY), media_reply(CLIP_BODY)],
            GOOD_PROBE,
            GOOD_PROBE,
            GOOD_PROBE,
        )

        outcomes = list(fetching.fetcher.fetch(a_job(folder, CLIP_URL, NEXT_URL, CLIP_URL)))

        assert [o.path.name for o in outcomes if isinstance(o, Fetched)] == [
            "call-1.mp4",
            "call-2.mp4",
            "call-3.mp4",
        ]
        assert names(folder) == ["call-1.mp4", "call-2.mp4", "call-3.mp4"]

    def test_a_file_that_fails_does_not_stop_the_others(self, folder: Path) -> None:
        fetching = rig(
            [media_reply(CLIP_BODY), FakeReply(404), media_reply(CLIP_BODY)], GOOD_PROBE, GOOD_PROBE
        )

        outcomes = list(fetching.fetcher.fetch(a_job(folder, CLIP_URL, NEXT_URL, CLIP_URL)))

        assert [type(o) for o in outcomes] == [Fetched, Failed, Fetched]
        assert names(folder) == ["call-1.mp4", "call-3.mp4"]

    def test_a_refused_link_is_never_requested_and_the_others_go_on(self, folder: Path) -> None:
        fetching = rig([media_reply(CLIP_BODY), media_reply(CLIP_BODY)], GOOD_PROBE, GOOD_PROBE)
        bad = "http://v3.fal.media/files/abc/bad.mp4"

        outcomes = list(fetching.fetcher.fetch(a_job(folder, CLIP_URL, bad, NEXT_URL)))

        assert [type(o) for o in outcomes] == [Fetched, Failed, Fetched]
        assert len(fetching.transport.requests) == 2

    def test_each_file_gets_the_name_of_its_own_target(self, folder: Path) -> None:
        fetching = rig([media_reply(CLIP_BODY), media_reply(CLIP_BODY)], GOOD_PROBE, GOOD_PROBE)
        job = Job((Target(CLIP_URL, "second"), Target(NEXT_URL, "first")), folder)

        outcomes = list(fetching.fetcher.fetch(job))

        assert [o.path.name for o in outcomes if isinstance(o, Fetched)] == [
            "second.mp4",
            "first.mp4",
        ]
        assert names(folder) == ["first.mp4", "second.mp4"]

    def test_a_single_file_keeps_the_whole_name(self, folder: Path) -> None:
        only(rig(clip_bytes(), GOOD_PROBE), a_job(folder, stem="a" * 80))

        assert names(folder) == ["a" * 80 + ".mp4"]


class TestOneByOne:
    def test_files_are_fetched_one_at_a_time_as_the_caller_asks(self, folder: Path) -> None:
        fetching = rig([media_reply(CLIP_BODY), media_reply(CLIP_BODY)], GOOD_PROBE, GOOD_PROBE)
        outcomes = fetching.fetcher.fetch(a_job(folder, CLIP_URL, NEXT_URL))

        first = next(outcomes)

        assert isinstance(first, Fetched)
        assert len(fetching.transport.requests) == 1
        assert names(folder) == ["call-1.mp4"]
        assert [type(outcome) for outcome in outcomes] == [Fetched]

    def test_an_interrupt_on_the_second_file_leaves_the_first_one_delivered_and_kept(
        self, folder: Path
    ) -> None:
        fetching = rig(
            [media_reply(CLIP_BODY), media_reply(CLIP_BODY)], GOOD_PROBE, KeyboardInterrupt()
        )
        outcomes = fetching.fetcher.fetch(a_job(folder, CLIP_URL, NEXT_URL))

        first = next(outcomes)

        with pytest.raises(KeyboardInterrupt):
            next(outcomes)
        assert isinstance(first, Fetched)
        assert names(folder) == ["call-1.mp4"]


class TestWhatIsRefused:
    @pytest.mark.parametrize(
        ("url", "why"),
        [
            ("http://v3.fal.media/files/abc/out.mp4", "only https is allowed"),
            ("https://evil.example/files/abc/out.mp4", "is not one of fal's download hosts"),
            ("https://user:pw@v3.fal.media/files/abc/out.mp4", "it carries credentials"),
        ],
    )
    def test_a_link_the_policy_does_not_allow_is_refused_before_anything_happens(
        self, folder: Path, url: str, why: str
    ) -> None:
        fetching = rig([])

        outcome = only(fetching, a_job(folder, url))

        assert isinstance(outcome, Failed)
        assert outcome.refused
        assert why in outcome.problem
        assert not folder.exists()
        assert fetching.transport.requests == []

    def test_a_file_over_the_size_cap_is_refused(self, folder: Path) -> None:
        big = b"x" * 5000

        outcome = only(rig([media_reply(big)]), a_job(folder))

        assert outcome == Failed(
            CLIP_URL, f"{CLIP_URL} announces 5000 B, over the cap of 1000 B", refused=True
        )
        assert names(folder) == []

    def test_a_disk_without_room_is_refused(self, folder: Path) -> None:
        fetching = fetch_rig(clip_bytes(), FakeRunner(TOOL_VERSION), disk=FakeDisk(free=0))

        outcome = only(fetching, a_job(folder))

        assert isinstance(outcome, Failed)
        assert outcome.refused
        assert "only 0 B free" in outcome.problem
        assert names(folder) == []

    @pytest.mark.parametrize("taken", ["call.mp4", "call.mp4.part"])
    def test_a_name_that_is_taken_is_refused_before_any_request(
        self, folder: Path, taken: str
    ) -> None:
        folder.mkdir()
        (folder / taken).write_bytes(b"somebody's file")
        fetching = rig([])

        outcome = only(fetching, a_job(folder))

        assert isinstance(outcome, Failed)
        assert outcome.refused
        assert "already exists and is never replaced" in outcome.problem
        assert (folder / taken).read_bytes() == b"somebody's file"
        assert fetching.transport.requests == []

    def test_a_file_where_the_folder_should_be_is_refused(self, tmp_path: Path) -> None:
        (tmp_path / "out").write_bytes(b"not a folder")

        outcome = only(rig([]), a_job(tmp_path / "out"))

        assert isinstance(outcome, Failed)
        assert outcome.refused
        assert outcome.problem.endswith("exists and is not a folder")


class TestWhenTheNetworkOrDiskFails:
    def test_a_link_that_has_expired_is_a_failure_and_leaves_nothing(self, folder: Path) -> None:
        outcome = only(rig([FakeReply(404)]), a_job(folder))

        assert outcome == Failed(
            CLIP_URL,
            "the server answered 404; the link has probably expired or was never valid",
            refused=False,
        )
        assert names(folder) == []

    def test_a_connection_that_cannot_be_made_is_a_failure(self, folder: Path) -> None:
        failing = TransportError("the request failed: timed out")

        outcome = only(rig([failing]), a_job(folder))

        assert outcome == Failed(CLIP_URL, "the request failed: timed out", refused=False)

    def test_a_connection_cut_in_the_middle_removes_the_part(self, folder: Path) -> None:
        cut = ok_reply(b"half", ConnectionResetError("connection reset"))

        outcome = only(rig([cut]), a_job(folder))

        assert outcome == Failed(CLIP_URL, "connection reset", refused=False)
        assert names(folder) == []

    @pytest.mark.skipif(os.geteuid() == 0, reason="root writes anywhere")
    def test_a_folder_that_cannot_be_made_is_a_failure(self, tmp_path: Path) -> None:
        locked = tmp_path / "locked"
        locked.mkdir()
        locked.chmod(0o500)

        outcome = only(rig([]), a_job(locked / "out"))

        locked.chmod(0o700)
        assert isinstance(outcome, Failed)
        assert not outcome.refused
        assert "Permission denied" in outcome.problem


class TestWhatIsSetAside:
    def test_a_file_ffprobe_cannot_read_is_kept_under_a_name_no_glob_catches(
        self, folder: Path
    ) -> None:
        unreadable = ProcessResult(1, "", "Invalid data found when processing input")

        outcome = only(rig(clip_bytes(), unreadable), a_job(folder, kind="video"))

        assert outcome == Rejected(
            url=CLIP_URL,
            path=folder / "call.mp4.rejected",
            size=len(CLIP_BODY),
            sha256=CLIP_SHA256,
            content_type="video/mp4",
            problems=(
                "ffprobe cannot read 'call.mp4.part': Invalid data found when processing input",
            ),
            probe=None,
        )
        assert (folder / "call.mp4.rejected").read_bytes() == CLIP_BODY
        assert names(folder) == ["call.mp4.rejected"]
        assert list(folder.glob("*.mp4")) == []

    def test_a_tool_that_hangs_sets_the_file_aside_too(self, folder: Path) -> None:
        hung = ToolError("ffprobe did not finish within 30 s")

        outcome = only(rig(clip_bytes(), hung), a_job(folder))

        assert isinstance(outcome, Rejected)
        assert outcome.problems == ("ffprobe did not finish within 30 s",)
        assert names(folder) == ["call.mp4.rejected"]

    def test_sound_where_a_video_was_asked_for_is_set_aside_with_the_reason(
        self, folder: Path
    ) -> None:
        outcome = only(rig(clip_bytes(), SOUND_ONLY), a_job(folder, kind="video"))

        assert isinstance(outcome, Rejected)
        assert outcome.problems == ("it has no picture, but a video was asked for",)
        assert outcome.probe is not None

    def test_a_still_picture_where_a_video_was_asked_for_is_set_aside(self, folder: Path) -> None:
        outcome = only(rig(clip_bytes(), STILL_PICTURE), a_job(folder, kind="video"))

        assert isinstance(outcome, Rejected)
        assert outcome.problems == (
            "it is a still picture or has no length, but a video was asked for",
        )

    def test_a_page_where_media_was_asked_for_is_set_aside(self, folder: Path) -> None:
        page = [media_reply(CLIP_BODY, "text/html; charset=utf-8")]

        outcome = only(rig(page, GOOD_PROBE), a_job(folder, kind="video"))

        assert isinstance(outcome, Rejected)
        assert outcome.problems == ("the server calls it 'text/html', but a video file is video/*",)

    def test_every_difference_from_the_plan_is_listed(self, folder: Path) -> None:
        wanted = Expect(duration_s=8.0, width=1280, has_audio=False)

        outcome = only(rig(clip_bytes(), GOOD_PROBE), a_job(folder, kind="video", expect=wanted))

        assert isinstance(outcome, Rejected)
        assert outcome.problems == (
            "length is 1.00 s, the plan expects 8 s (at most 0.50 s apart)",
            "width is 128, the plan expects 1280",
            "it has sound, but the plan expects none",
        )
        assert outcome.probe == CLIP_PROBE

    def test_a_second_rejection_of_the_same_name_is_numbered_and_the_first_is_kept(
        self, folder: Path
    ) -> None:
        unreadable = ProcessResult(1, "", "bad")
        first = only(rig(clip_bytes(), unreadable), a_job(folder))
        second = only(rig([media_reply(b"another body")], unreadable), a_job(folder))

        assert isinstance(first, Rejected)
        assert isinstance(second, Rejected)
        assert names(folder) == ["call.mp4.rejected", "call.mp4.rejected.2"]
        assert (folder / "call.mp4.rejected").read_bytes() == CLIP_BODY
        assert (folder / "call.mp4.rejected.2").read_bytes() == b"another body"

    def test_a_file_that_cannot_be_set_aside_stays_as_its_part(self, folder: Path) -> None:
        fill_rejected_copies(folder)

        outcome = only(rig(clip_bytes(), ProcessResult(1, "", "bad")), a_job(folder))

        assert isinstance(outcome, Failed)
        assert outcome.refused
        assert outcome.problem.startswith("it could not be set aside: ")
        assert outcome.kept == folder / "call.mp4.part"
        assert (folder / "call.mp4.part").read_bytes() == CLIP_BODY

    def test_the_rejection_is_logged_as_a_warning_with_the_reasons(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch")

        only(rig(clip_bytes(), SOUND_ONLY), a_job(folder, kind="video"))

        assert log_messages(caplog) == [
            "download kept as call.mp4.rejected because it failed verification",
            f"{CLIP_URL} was rejected: it has no picture, but a video was asked for",
        ]


class TestWhenTheNameIsTakenMeanwhile:
    def test_the_verified_file_stays_as_its_part_and_the_other_file_is_not_touched(
        self, folder: Path
    ) -> None:
        runner = TakingTheName(folder / "call.mp4", TOOL_VERSION, GOOD_PROBE)

        outcome = only(fetch_rig(clip_bytes(), runner), a_job(folder))

        assert isinstance(outcome, Failed)
        assert outcome.refused
        assert outcome.problem.startswith("it could not be named: ")
        assert outcome.kept == folder / "call.mp4.part"
        assert (folder / "call.mp4").read_bytes() == b"a stranger's file"
        assert (folder / "call.mp4.part").read_bytes() == CLIP_BODY

    def test_a_sound_whose_typed_name_is_taken_stays_as_its_part(self, folder: Path) -> None:
        folder.mkdir()
        (folder / "call.wav").write_bytes(b"a stranger's file")
        reply = media_reply(CLIP_BODY, "audio/wav")

        outcome = only(rig([reply], SOUND_ONLY), a_job(folder, BARE_URL, kind="sound"))

        assert isinstance(outcome, Failed)
        assert outcome.problem.startswith("it could not be named: ")
        assert outcome.kept == folder / "call.bin.part"
        assert (folder / "call.wav").read_bytes() == b"a stranger's file"


class TestASoundWithoutSound:
    def test_a_file_with_no_audio_stream_is_set_aside(self, folder: Path) -> None:
        reply = media_reply(CLIP_BODY, "audio/wav")

        outcome = only(rig([reply], STILL_PICTURE), a_job(folder, BARE_URL, kind="sound"))

        assert isinstance(outcome, Rejected)
        assert outcome.problems == ("it has no sound, but sound was asked for",)
        assert names(folder) == ["call.wav.rejected"]


class TestTheTools:
    def test_a_missing_ffprobe_is_found_before_anything_is_downloaded(self, folder: Path) -> None:
        missing = ToolMissingError("ffprobe is not installed or is not on PATH")
        runner = FakeRunner(missing)
        fetching = fetch_rig(clip_bytes(), runner)

        with pytest.raises(ToolMissingError, match="ffprobe is not installed"):
            fetching.fetcher.fetch(a_job(folder))

        assert fetching.transport.requests == []
        assert not folder.exists()

    def test_a_tool_that_does_not_run_is_named_with_the_reason(self, folder: Path) -> None:
        broken = ProcessResult(127, "", "error while\nloading shared libraries")
        fetching = fetch_rig(clip_bytes(), FakeRunner(broken))

        with pytest.raises(ToolError, match=r"^ffprobe does not run: error while loading shared"):
            fetching.fetcher.fetch(a_job(folder))

        assert fetching.transport.requests == []

    @pytest.mark.parametrize("status", [3, -9])
    def test_a_tool_that_fails_without_words_is_named_with_its_status(
        self, folder: Path, status: int
    ) -> None:
        fetching = fetch_rig(clip_bytes(), FakeRunner(ProcessResult(status, "", "")))

        with pytest.raises(ToolError, match=f"ffprobe does not run: exit status {status}"):
            fetching.fetcher.fetch(a_job(folder))

    def test_the_check_has_the_short_limit_of_a_probe(self, folder: Path) -> None:
        fetching = rig(clip_bytes(), GOOD_PROBE)

        only(fetching, a_job(folder))

        assert fetching.runner.calls[0] == (("ffprobe", "-version"), PROBE_TIMEOUT_SECONDS)

    def test_ffmpeg_is_only_checked_when_a_frame_is_wanted(self, folder: Path) -> None:
        without = rig(clip_bytes(), GOOD_PROBE)
        asked_for_a_frame = [TOOL_VERSION, TOOL_VERSION, GOOD_PROBE, ProcessResult(1, "", "no")]
        wanting = fetch_rig(clip_bytes(), FakeRunner(*asked_for_a_frame))

        only(without, a_job(folder / "plain"))
        list(wanting.fetcher.fetch(a_job(folder / "framed", last_frame=True)))

        assert [args[0] for args, _ in without.runner.calls] == ["ffprobe", "ffprobe"]
        assert [args[:2] for args, _ in wanting.runner.calls][:2] == [
            ("ffprobe", "-version"),
            ("ffmpeg", "-version"),
        ]

    def test_a_missing_ffmpeg_is_found_before_anything_is_downloaded(self, folder: Path) -> None:
        missing = ToolMissingError("ffmpeg is not installed or is not on PATH")
        fetching = fetch_rig(clip_bytes(), FakeRunner(TOOL_VERSION, missing))

        with pytest.raises(ToolMissingError, match="ffmpeg is not installed"):
            fetching.fetcher.fetch(a_job(folder, last_frame=True))

        assert fetching.transport.requests == []


class TestTheLastFrame:
    def test_a_frame_that_cannot_be_taken_does_not_undo_the_verified_file(
        self, folder: Path
    ) -> None:
        refused = ProcessResult(1, "", "Invalid data found")
        runner = FakeRunner(TOOL_VERSION, TOOL_VERSION, GOOD_PROBE, refused)

        outcome = only(
            fetch_rig(clip_bytes(), runner), a_job(folder, kind="video", last_frame=True)
        )

        assert isinstance(outcome, Fetched)
        assert outcome.frame is None
        assert (
            outcome.frame_problem == "ffmpeg took no last frame from 'call.mp4': Invalid data found"
        )
        assert names(folder) == ["call.mp4"]

    def test_a_still_picture_has_no_last_frame_and_ffmpeg_is_not_asked(self, folder: Path) -> None:
        fetching = fetch_rig(
            [media_reply(CLIP_BODY, "image/png")],
            FakeRunner(TOOL_VERSION, TOOL_VERSION, STILL_PICTURE),
        )

        outcome = only(fetching, a_job(folder, kind="image", last_frame=True))

        assert isinstance(outcome, Fetched)
        assert outcome.frame_problem == "only a video has a last frame"
        assert len(fetching.runner.calls) == 3

    def test_no_frame_is_taken_unless_asked_for(self, folder: Path) -> None:
        outcome = only(rig(clip_bytes(), GOOD_PROBE), a_job(folder))

        assert isinstance(outcome, Fetched)
        assert (outcome.frame, outcome.frame_problem) == (None, None)


class TestAnInterrupt:
    def test_ctrl_c_while_probing_removes_the_part_and_goes_on(self, folder: Path) -> None:
        fetching = rig(clip_bytes(), KeyboardInterrupt())

        with pytest.raises(KeyboardInterrupt):
            list(fetching.fetcher.fetch(a_job(folder)))

        assert names(folder) == []

    def test_an_unexpected_error_while_probing_removes_the_part_too(self, folder: Path) -> None:
        fetching = rig(clip_bytes(), RuntimeError("a bug"))

        with pytest.raises(RuntimeError, match="a bug"):
            list(fetching.fetcher.fetch(a_job(folder)))

        assert names(folder) == []


class TestWhatTheFetcherTakes:
    @pytest.mark.parametrize("bad", [None, "job", {}])
    def test_the_fetcher_takes_nothing_but_a_job(self, bad: object) -> None:
        fetching = rig([])

        with pytest.raises(ValueError, match="job must be a Job"):
            fetching.fetcher.fetch(bad)  # type: ignore[arg-type]

        assert fetching.runner.calls == []
