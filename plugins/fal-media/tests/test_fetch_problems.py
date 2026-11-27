"""How a fetch reports trouble: cut text, files kept as parts, frame problems and log lines."""

from __future__ import annotations

import errno
import logging
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

import pytest
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_URL,
    GOOD_PROBE,
    SOUND_ONLY,
    TOOL_VERSION,
    FakeReply,
    FakeRunner,
    TakingTheName,
    a_job,
    clip_bytes,
    fetch_log,
    fetch_rig,
    media_reply,
    names,
    only,
    rig,
)
from falkit.expect import Expect
from falkit.fetch import Failed, Fetched, Rejected
from falkit.fetch_http import TransportError
from falkit.fetch_process import ProcessResult, ToolError

UNREADABLE = ProcessResult(1, "", "Invalid data found when processing input")
CUT_AT = 240


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


def breaking(error: BaseException) -> Callable[..., NoReturn]:
    def raise_it(*_args: object, **_kwargs: object) -> NoReturn:
        raise error

    return raise_it


class TestLongAndOddTexts:
    def test_what_the_network_says_is_cut_to_one_short_line(self, folder: Path) -> None:
        outcome = only(rig([TransportError("x" * 5000)]), a_job(folder))

        assert isinstance(outcome, Failed)
        assert outcome.problem == "x" * (CUT_AT - 3) + "..."

    def test_what_the_network_says_is_folded_and_made_printable(self, folder: Path) -> None:
        odd = TransportError("line one\nline two\x1b[31m red")

        outcome = only(rig([odd]), a_job(folder))

        assert isinstance(outcome, Failed)
        assert outcome.problem == "line one line two?[31m red"

    def test_a_long_path_in_a_refusal_is_cut_too(self, tmp_path: Path) -> None:
        deep = tmp_path / ("d" * 200)
        deep.mkdir()
        (deep / "call.mp4").write_bytes(b"mine")

        outcome = only(rig([]), a_job(deep))

        assert isinstance(outcome, Failed)
        assert outcome.refused
        assert len(outcome.problem) == CUT_AT
        assert outcome.problem.endswith("...")

    def test_what_ffprobe_says_about_a_file_is_cut_too(self, folder: Path) -> None:
        wordy = ProcessResult(1, "", "e" * 5000)

        outcome = only(rig(clip_bytes(), wordy), a_job(folder))

        assert isinstance(outcome, Rejected)
        assert len(outcome.problems[0]) == CUT_AT
        assert outcome.problems[0].endswith("...")

    def test_what_ffmpeg_says_about_a_frame_is_cut_too(self, folder: Path) -> None:
        hung = ToolError("ffmpeg " + "y" * 5000)
        runner = FakeRunner(TOOL_VERSION, TOOL_VERSION, GOOD_PROBE, hung)

        outcome = only(fetch_rig(clip_bytes(), runner), a_job(folder, last_frame=True))

        assert isinstance(outcome, Fetched)
        assert outcome.frame_problem is not None
        assert len(outcome.frame_problem) == CUT_AT
        assert outcome.frame_problem.endswith("...")


class TestWhenTheDiskFailsLate:
    def test_a_file_that_cannot_be_set_aside_stays_as_its_part(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("falkit.fetch.quarantine", breaking(OSError(errno.EIO, "disk error")))

        outcome = only(rig(clip_bytes(), UNREADABLE), a_job(folder))

        assert outcome == Failed(
            CLIP_URL,
            "it could not be set aside: [Errno 5] disk error",
            True,
            folder / "call.mp4.part",
        )
        assert (folder / "call.mp4.part").read_bytes() == CLIP_BODY
        assert names(folder) == ["call.mp4.part"]

    def test_a_verified_file_that_cannot_be_named_stays_as_its_part(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("falkit.fetch.publish", breaking(OSError(errno.EIO, "disk error")))

        outcome = only(rig(clip_bytes(), GOOD_PROBE), a_job(folder))

        assert outcome == Failed(
            CLIP_URL, "it could not be named: [Errno 5] disk error", True, folder / "call.mp4.part"
        )
        assert names(folder) == ["call.mp4.part"]

    def test_the_reason_it_stays_is_cut_to_one_short_line(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("falkit.fetch.publish", breaking(OSError(errno.EIO, "z" * 5000)))

        outcome = only(rig(clip_bytes(), GOOD_PROBE), a_job(folder))

        assert isinstance(outcome, Failed)
        assert len(outcome.problem) == CUT_AT
        assert outcome.problem.endswith("...")

    def test_a_frame_that_cannot_be_written_is_a_frame_problem_only(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "falkit.fetch.extract_last_frame", breaking(OSError(errno.ENOSPC, "no space"))
        )
        runner = FakeRunner(TOOL_VERSION, TOOL_VERSION, GOOD_PROBE)

        outcome = only(fetch_rig(clip_bytes(), runner), a_job(folder, last_frame=True))

        assert isinstance(outcome, Fetched)
        assert outcome.frame is None
        assert outcome.frame_problem == "[Errno 28] no space"
        assert names(folder) == ["call.mp4"]

    def test_a_bug_in_the_download_is_not_hidden_and_leaves_no_part(self, folder: Path) -> None:
        fetching = rig([RuntimeError("a bug")])

        with pytest.raises(RuntimeError, match="a bug"):
            only(fetching, a_job(folder))

        assert names(folder) == []


class TestTheFrameProblems:
    def test_a_name_that_is_taken_for_the_frame_leaves_the_video_alone(self, folder: Path) -> None:
        folder.mkdir()
        (folder / "call.last.png").write_bytes(b"somebody's picture")
        runner = FakeRunner(TOOL_VERSION, TOOL_VERSION, GOOD_PROBE)

        outcome = only(fetch_rig(clip_bytes(), runner), a_job(folder, last_frame=True))

        assert isinstance(outcome, Fetched)
        assert outcome.frame is None
        assert (
            outcome.frame_problem
            == f"{folder / 'call.last.png'} already exists and is never replaced"
        )
        assert (folder / "call.last.png").read_bytes() == b"somebody's picture"
        assert names(folder) == ["call.last.png", "call.mp4"]

    def test_a_tool_that_hangs_on_the_frame_is_a_frame_problem_and_leaves_no_part(
        self, folder: Path
    ) -> None:
        hung = ToolError("ffmpeg did not finish within 60 s")
        runner = FakeRunner(TOOL_VERSION, TOOL_VERSION, GOOD_PROBE, hung)

        outcome = only(fetch_rig(clip_bytes(), runner), a_job(folder, last_frame=True))

        assert isinstance(outcome, Fetched)
        assert outcome.frame_problem == "ffmpeg did not finish within 60 s"
        assert names(folder) == ["call.mp4"]

    def test_sound_has_no_last_frame_even_though_it_has_a_length(self, folder: Path) -> None:
        runner = FakeRunner(TOOL_VERSION, TOOL_VERSION, SOUND_ONLY)
        fetching = fetch_rig([media_reply(CLIP_BODY, "audio/wav")], runner)

        outcome = only(fetching, a_job(folder, kind="speech", last_frame=True))

        assert isinstance(outcome, Fetched)
        assert outcome.frame_problem == "only a video has a last frame"
        assert len(runner.calls) == 3


class TestTheLog:
    def test_every_problem_of_a_rejected_file_is_logged_in_one_line(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING)
        wanted = Expect(duration_s=8.0, width=1280, has_audio=False)

        only(rig(clip_bytes(), GOOD_PROBE), a_job(folder, kind="video", expect=wanted))

        assert fetch_log(caplog) == [
            f"{CLIP_URL} was rejected: "
            "length is 1.00 s, the plan expects 8 s (at most 0.50 s apart); "
            "width is 128, the plan expects 1280; it has sound, but the plan expects none"
        ]

    def test_the_count_of_files_that_arrived_leaves_out_the_failures(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        fetching = rig([media_reply(CLIP_BODY), FakeReply(404)], GOOD_PROBE)

        list(fetching.fetcher.fetch(a_job(folder, CLIP_URL, CLIP_URL)))

        assert fetch_log(caplog) == [
            f"fetching 2 file(s) into {folder}",
            f"{CLIP_URL} verified as call-1.mp4 ({len(CLIP_BODY)} bytes)",
            "fetched 1 of 2 file(s)",
        ]

    def test_a_rejected_file_is_not_counted_among_those_that_arrived(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        fetching = rig([media_reply(CLIP_BODY), media_reply(CLIP_BODY)], GOOD_PROBE, UNREADABLE)

        list(fetching.fetcher.fetch(a_job(folder, CLIP_URL, CLIP_URL)))

        assert fetch_log(caplog)[-1] == "fetched 1 of 2 file(s)"

    def test_a_file_left_as_its_part_is_logged_with_the_reason_and_the_name(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING)
        runner = TakingTheName(folder / "call.mp4", TOOL_VERSION, GOOD_PROBE)

        only(fetch_rig(clip_bytes(), runner), a_job(folder))

        assert fetch_log(caplog) == [
            f"{CLIP_URL}: it could not be named: {folder / 'call.mp4'} already exists and is never "
            "replaced; the file stays as call.mp4.part"
        ]
