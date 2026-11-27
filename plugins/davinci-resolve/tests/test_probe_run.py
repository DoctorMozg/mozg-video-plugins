"""Running ffprobe: the call that is made, every refusal, and the real runner on stand-ins."""

from __future__ import annotations

import logging
import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from dvrkit.errors import ResolveError
from dvrkit.probe import FfprobeUnavailableError, MediaProber, ProbeError, run_ffprobe
from probe_docs import (
    FakeFfprobe,
    Reply,
    audio_stream,
    completed,
    printed,
    probe_document,
    video_stream,
)

NAME = "clip.mp4"
ARGV_TAIL = ["-v", "error", "-protocol_whitelist", "file", "-count_packets"]
ARGV_TAIL += ["-show_format", "-show_streams", "-of", "json"]


@pytest.fixture
def media_file(tmp_path: Path) -> Path:
    """A non-empty file for the fake ffprobe to be asked about; its bytes are never read."""
    path = tmp_path / NAME
    path.write_bytes(b"not really media")
    return path


@pytest.fixture
def runner() -> FakeFfprobe:
    return FakeFfprobe(printed(probe_document(video_stream(), audio_stream())))


@pytest.fixture
def prober(runner: FakeFfprobe) -> MediaProber:
    return MediaProber(runner=runner)


@pytest.fixture
def closed_folder(tmp_path: Path) -> Iterator[Path]:
    folder = tmp_path / "closed"
    folder.mkdir()
    (folder / NAME).write_bytes(b"x")
    folder.chmod(0)
    yield folder
    folder.chmod(0o755)


@pytest.fixture
def silent_terminal() -> Iterator[None]:
    """Fd 0 becomes a pipe that nobody writes to or closes, like a terminal left unanswered."""
    read_end, write_end = os.pipe()
    saved = os.dup(0)
    os.dup2(read_end, 0)
    yield
    os.dup2(saved, 0)
    for descriptor in (read_end, write_end, saved):
        os.close(descriptor)


def answering(reply: Reply) -> MediaProber:
    return MediaProber(runner=FakeFfprobe(reply))


def stand_in(folder: Path, body: str) -> Path:
    """A program for the real runner to start in place of ffprobe."""
    path = folder / "ffprobe-stand-in"
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


class TestTheCall:
    def test_one_call_reads_the_format_the_streams_and_the_packet_counts(
        self, prober: MediaProber, runner: FakeFfprobe, media_file: Path
    ) -> None:
        prober.probe(media_file)

        ((argv, _),) = runner.calls
        assert argv == ("ffprobe", *ARGV_TAIL, str(media_file))

    def test_the_default_limit_is_a_minute(
        self, prober: MediaProber, runner: FakeFfprobe, media_file: Path
    ) -> None:
        prober.probe(media_file)

        assert runner.calls[0][1] == 60.0

    def test_the_program_and_the_limit_can_be_chosen(
        self, runner: FakeFfprobe, media_file: Path
    ) -> None:
        MediaProber(runner=runner, timeout_s=2.5, ffprobe="/opt/ff/ffprobe").probe(media_file)

        ((argv, limit),) = runner.calls
        assert (argv[0], limit) == ("/opt/ff/ffprobe", 2.5)

    def test_a_relative_path_reaches_ffprobe_in_full_but_is_kept_as_written(
        self,
        prober: MediaProber,
        runner: FakeFfprobe,
        media_file: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(media_file.parent)

        facts = prober.probe(NAME)

        assert runner.calls[0][0][-1] == str(media_file)
        assert facts.path == Path(NAME)

    @pytest.mark.parametrize("name", ["-show_data.mp4", "-version", "http:clip.mp4", "pipe:0"])
    def test_a_name_that_looks_like_an_option_or_a_protocol_stays_a_plain_file(
        self,
        prober: MediaProber,
        runner: FakeFfprobe,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        name: str,
    ) -> None:
        (tmp_path / name).write_bytes(b"x")
        monkeypatch.chdir(tmp_path)

        prober.probe(name)

        assert runner.calls[0][0][-1] == str(tmp_path / name)

    def test_spaces_and_unicode_stay_in_one_argument(
        self, prober: MediaProber, runner: FakeFfprobe, tmp_path: Path
    ) -> None:
        folder = tmp_path / "dossier cinéma 世界"
        folder.mkdir()
        target = folder / "clip ünï 日本語 1.mp4"
        target.write_bytes(b"x")

        prober.probe(target)

        argv = runner.calls[0][0]
        assert argv[len(ARGV_TAIL) + 1 :] == (str(target),)

    def test_a_text_path_and_a_path_object_are_both_taken(
        self, prober: MediaProber, media_file: Path
    ) -> None:
        assert prober.probe(str(media_file)) == prober.probe(media_file)

    def test_a_symbolic_link_is_probed_under_its_own_name(
        self, prober: MediaProber, runner: FakeFfprobe, media_file: Path
    ) -> None:
        link = media_file.with_name("link.mp4")
        link.symlink_to(media_file)

        facts = prober.probe(link)

        assert runner.calls[0][0][-1] == str(link)
        assert (facts.path, facts.size_bytes) == (link, 16)

    def test_every_probe_is_a_fresh_call(
        self, prober: MediaProber, runner: FakeFfprobe, media_file: Path
    ) -> None:
        prober.probe(media_file)
        prober.probe(media_file)

        assert len(runner.calls) == 2

    def test_a_probe_is_logged_with_what_was_found(
        self, prober: MediaProber, media_file: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.probe")

        prober.probe(media_file)

        assert caplog.messages == ["probed 'clip.mp4': video, 1 video and 1 audio stream(s)"]

    def test_the_log_counts_each_kind_of_stream_on_its_own(
        self, media_file: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        document = probe_document(video_stream(), audio_stream(), audio_stream(index=2))
        caplog.set_level(logging.INFO, logger="dvrkit.probe")

        answering(printed(document)).probe(media_file)

        assert caplog.messages == ["probed 'clip.mp4': video, 1 video and 2 audio stream(s)"]

    def test_the_command_is_logged_for_a_person_to_repeat(
        self, prober: MediaProber, media_file: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.DEBUG, logger="dvrkit.probe")

        prober.probe(media_file)

        expected = f"running ffprobe {' '.join(ARGV_TAIL)} {media_file}"
        assert expected in caplog.messages


class TestArguments:
    @pytest.mark.parametrize("limit", [0, -1, float("nan"), float("inf"), "60", None, True])
    def test_a_time_limit_must_be_a_positive_number(self, limit: object) -> None:
        with pytest.raises(ValueError, match="timeout_s must be a positive number"):
            MediaProber(timeout_s=limit)  # type: ignore[arg-type]

    @pytest.mark.parametrize("program", ["", "   ", None, 5])
    def test_the_program_must_be_named(self, program: object) -> None:
        with pytest.raises(ValueError, match="ffprobe must be a non-empty text"):
            MediaProber(ffprobe=program)  # type: ignore[arg-type]

    @pytest.mark.parametrize("path", [None, "", 42, b"clip.mp4", ["clip.mp4"]])
    def test_the_path_must_be_a_text_or_a_path(self, prober: MediaProber, path: object) -> None:
        with pytest.raises(ValueError, match="path must be a non-empty text or a path"):
            prober.probe(path)  # type: ignore[arg-type]


class TestFileRefusals:
    def test_a_missing_file_is_refused_by_name_without_calling_ffprobe(
        self, prober: MediaProber, runner: FakeFfprobe, tmp_path: Path
    ) -> None:
        with pytest.raises(ProbeError, match=r"^'gone\.mp4' does not exist$"):
            prober.probe(tmp_path / "gone.mp4")

        assert runner.calls == []

    def test_a_link_to_nothing_says_so(self, prober: MediaProber, tmp_path: Path) -> None:
        (tmp_path / "dangling.mp4").symlink_to(tmp_path / "gone.mp4")

        with pytest.raises(ProbeError, match=r"'dangling\.mp4' does not exist .*link to nothing"):
            prober.probe(tmp_path / "dangling.mp4")

    def test_a_directory_is_refused(
        self, prober: MediaProber, runner: FakeFfprobe, tmp_path: Path
    ) -> None:
        (tmp_path / "shots").mkdir()

        with pytest.raises(ProbeError, match=r"^'shots' is a directory, not a media file$"):
            prober.probe(tmp_path / "shots")

        assert runner.calls == []

    def test_a_link_to_a_directory_is_refused(self, prober: MediaProber, tmp_path: Path) -> None:
        (tmp_path / "shots").mkdir()
        (tmp_path / "shots.mp4").symlink_to(tmp_path / "shots")

        with pytest.raises(ProbeError, match=r"'shots\.mp4' is a directory"):
            prober.probe(tmp_path / "shots.mp4")

    def test_an_empty_file_is_refused(
        self, prober: MediaProber, runner: FakeFfprobe, tmp_path: Path
    ) -> None:
        (tmp_path / "empty.mp4").write_bytes(b"")

        with pytest.raises(ProbeError, match=r"^'empty\.mp4' is empty \(0 bytes\)$"):
            prober.probe(tmp_path / "empty.mp4")

        assert runner.calls == []

    def test_a_pipe_is_refused_before_ffprobe_can_block_on_it(
        self, prober: MediaProber, runner: FakeFfprobe, tmp_path: Path
    ) -> None:
        os.mkfifo(tmp_path / "pipe.mp4")

        with pytest.raises(ProbeError, match=r"^'pipe\.mp4' is not a regular file"):
            prober.probe(tmp_path / "pipe.mp4")

        assert runner.calls == []

    def test_a_null_byte_in_the_name_is_a_refusal_not_a_crash(self, prober: MediaProber) -> None:
        with pytest.raises(ProbeError, match=r"cannot be read \(.*null.*\)"):
            prober.probe("a\0b.mp4")

    def test_a_path_through_a_file_cannot_be_read(
        self, prober: MediaProber, media_file: Path
    ) -> None:
        with pytest.raises(ProbeError, match=r"^'inside\.mp4' cannot be read \(Not a directory\)"):
            prober.probe(media_file / "inside.mp4")

    def test_a_link_to_itself_cannot_be_read(self, prober: MediaProber, tmp_path: Path) -> None:
        (tmp_path / "loop.mp4").symlink_to(tmp_path / "loop.mp4")

        with pytest.raises(ProbeError, match=r"^'loop\.mp4' cannot be read \(Too many levels"):
            prober.probe(tmp_path / "loop.mp4")

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can read a folder that is closed")
    def test_a_closed_folder_cannot_be_read(self, prober: MediaProber, closed_folder: Path) -> None:
        with pytest.raises(ProbeError, match=r"cannot be read \(Permission denied\)"):
            prober.probe(closed_folder / NAME)

    def test_a_long_name_is_cut_in_the_message(self, prober: MediaProber, tmp_path: Path) -> None:
        with pytest.raises(ProbeError) as refusal:
            prober.probe(tmp_path / ("n" * 200 + ".mp4"))

        assert len(str(refusal.value)) < 150

    def test_a_refusal_is_logged_before_it_is_raised(
        self, prober: MediaProber, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="dvrkit.probe")

        with pytest.raises(ProbeError) as refusal:
            prober.probe(tmp_path / "gone.mp4")

        assert caplog.messages == [str(refusal.value)]


class TestFfprobeFailures:
    def test_a_missing_program_is_its_own_kind_of_refusal(self, media_file: Path) -> None:
        missing = FileNotFoundError(2, "No such file or directory", "ffprobe")
        expected = f"ffprobe could not be started for 'clip.mp4' ({missing}); "
        expected += "install FFmpeg or give the path of ffprobe"

        with pytest.raises(FfprobeUnavailableError) as refusal:
            answering(missing).probe(media_file)

        assert str(refusal.value) == expected
        assert isinstance(refusal.value, ProbeError)

    @pytest.mark.parametrize("error", [PermissionError(13, "Permission denied"), OSError("busy")])
    def test_a_program_that_cannot_start_is_unavailable_too(
        self, media_file: Path, error: OSError
    ) -> None:
        with pytest.raises(FfprobeUnavailableError, match=re.escape(str(error))):
            answering(error).probe(media_file)

    @pytest.mark.parametrize(("limit", "shown"), [(60.0, "60"), (2.5, "2.5")])
    def test_a_timeout_names_the_file_and_the_limit(
        self, media_file: Path, limit: float, shown: str
    ) -> None:
        prober = MediaProber(
            runner=FakeFfprobe(subprocess.TimeoutExpired(["ffprobe"], limit)), timeout_s=limit
        )

        with pytest.raises(ProbeError) as refusal:
            prober.probe(media_file)

        assert not isinstance(refusal.value, FfprobeUnavailableError)
        assert str(refusal.value) == f"ffprobe did not finish 'clip.mp4' within {shown} s"

    def test_a_failed_run_gives_ffprobes_last_lines_with_the_name_not_the_folder(
        self, media_file: Path
    ) -> None:
        text = f"[mov @ 0x1] moov atom not found\n{media_file}: Invalid data found\n"

        with pytest.raises(ProbeError) as refusal:
            answering(completed(returncode=1, stderr=text)).probe(media_file)

        assert str(refusal.value) == (
            "ffprobe could not read 'clip.mp4': "
            "[mov @ 0x1] moov atom not found | clip.mp4: Invalid data found"
        )

    def test_only_the_last_three_lines_are_kept_and_blank_ones_do_not_count(
        self, media_file: Path
    ) -> None:
        text = "one\ntwo\nthree\n\n  \nfour\n \t \nfive\n\n"

        with pytest.raises(ProbeError, match=r"read 'clip\.mp4': three \| four \| five$"):
            answering(completed(returncode=1, stderr=text)).probe(media_file)

    @pytest.mark.parametrize("code", [1, 7, -11])
    def test_a_failure_without_a_message_gives_the_exit_code(
        self, media_file: Path, code: int
    ) -> None:
        with pytest.raises(ProbeError) as refusal:
            answering(completed(returncode=code)).probe(media_file)

        assert str(refusal.value) == f"ffprobe could not read 'clip.mp4': exit code {code}"

    def test_each_line_of_the_reason_is_trimmed(self, media_file: Path) -> None:
        text = "   first line \t\n\n  second line  \n"

        with pytest.raises(ProbeError, match=r"clip\.mp4': first line \| second line$"):
            answering(completed(returncode=1, stderr=text)).probe(media_file)

    def test_a_failure_with_no_stderr_at_all_gives_the_exit_code(self, media_file: Path) -> None:
        silent = subprocess.CompletedProcess(["ffprobe"], 3, "", None)

        with pytest.raises(ProbeError, match=r"exit code 3$"):
            answering(silent).probe(media_file)

    def test_a_flood_of_messages_is_cut(self, media_file: Path) -> None:
        with pytest.raises(ProbeError) as refusal:
            answering(completed(returncode=1, stderr="x" * 5000)).probe(media_file)

        assert len(str(refusal.value)) < 300

    def test_a_failure_wins_over_the_json_ffprobe_printed_anyway(self, media_file: Path) -> None:
        with pytest.raises(ProbeError, match="boom"):
            answering(completed("{}", returncode=1, stderr="boom")).probe(media_file)

    def test_warnings_on_stderr_do_not_fail_a_run_that_exited_cleanly(
        self, media_file: Path
    ) -> None:
        reply = completed(printed(probe_document(video_stream())).stdout, stderr="warning: x")

        assert answering(reply).probe(media_file).kind == "video"

    @pytest.mark.parametrize("text", ["", "garbage", "{", '{"streams": [', "\0", "{'a': 1}"])
    def test_output_that_is_not_json_is_refused(self, media_file: Path, text: str) -> None:
        with pytest.raises(ProbeError, match=r"^ffprobe did not print JSON for 'clip\.mp4'$"):
            answering(completed(text)).probe(media_file)

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            ('{"streams": [], "streams": []}', "the key 'streams' appears twice in one object"),
            ('{"format": {"duration": NaN}}', "NaN is not a finite JSON number"),
            ('{"streams": [{"width": Infinity}]}', "Infinity is not a finite JSON number"),
            ('{"format": {"size": 1e999}}', "1e999 is not a finite JSON number"),
            (
                '{"format": {"duration": 1' + "0" * 400 + "}}",
                "100000000000... (401 characters) is not a finite JSON number",
            ),
        ],
        ids=["key-twice", "nan", "infinity", "1e999", "huge-int"],
    )
    def test_loose_json_is_refused_with_its_reason(
        self, media_file: Path, text: str, reason: str
    ) -> None:
        with pytest.raises(ProbeError) as refusal:
            answering(completed(text)).probe(media_file)

        expected = f"ffprobe printed JSON that is refused for 'clip.mp4': {reason}"
        assert str(refusal.value) == expected

    def test_a_long_repeated_key_is_clipped_in_the_refusal(self, media_file: Path) -> None:
        key = "k" * 5000
        with pytest.raises(ProbeError) as refusal:
            answering(completed(f'{{"{key}": 1, "{key}": 2}}')).probe(media_file)

        assert str(refusal.value).endswith("…")
        assert len(str(refusal.value)) < 300

    def test_json_nested_beyond_reason_is_not_json_either(self, media_file: Path) -> None:
        with pytest.raises(ProbeError, match="did not print JSON"):
            answering(completed("[" * 100_000)).probe(media_file)

    @pytest.mark.parametrize("text", ["[]", "null", "42", '"text"', "true", '[{"streams": []}]'])
    def test_json_that_is_not_an_object_is_refused(self, media_file: Path, text: str) -> None:
        message = r"^ffprobe printed JSON that is not an object for 'clip\.mp4'$"

        with pytest.raises(ProbeError, match=message):
            answering(completed(text)).probe(media_file)

    def test_an_empty_object_is_a_file_with_nothing_in_it(self, media_file: Path) -> None:
        assert answering(completed("{}")).probe(media_file).kind == "none"

    @pytest.mark.parametrize(
        "reply",
        [
            FileNotFoundError("x"),
            subprocess.TimeoutExpired("ffprobe", 1),
            completed(returncode=1),
            completed("garbage"),
            completed("[]"),
        ],
    )
    def test_every_failure_can_be_caught_as_a_resolve_error(
        self, media_file: Path, reply: Reply
    ) -> None:
        with pytest.raises(ResolveError):
            answering(reply).probe(media_file)


class TestTheRealRunner:
    @pytest.mark.usefixtures("silent_terminal")
    def test_a_program_that_reads_its_input_meets_the_end_of_it_and_not_the_terminal(self) -> None:
        done = run_ffprobe(["cat"], 5.0)

        assert (done.returncode, done.stdout) == (0, "")

    def test_a_program_is_started_and_its_output_read(self, media_file: Path) -> None:
        body = 'echo \'{"streams": [], "format": {"format_name": "stand-in"}}\''

        facts = MediaProber(ffprobe=str(stand_in(media_file.parent, body))).probe(media_file)

        assert facts.container == "stand-in"

    def test_unicode_in_the_output_survives(self, media_file: Path) -> None:
        body = 'echo \'{"streams": [], "format": {"tags": {"title": "ünï 日本語"}}}\''

        facts = MediaProber(ffprobe=str(stand_in(media_file.parent, body))).probe(media_file)

        assert facts.tags["title"] == "ünï 日本語"

    def test_the_program_gets_the_arguments_in_order(self, media_file: Path) -> None:
        body = 'printf \'{"streams": [], "format": {"tags": {"argv": "%s"}}}\' "$*"'

        facts = MediaProber(ffprobe=str(stand_in(media_file.parent, body))).probe(media_file)

        assert facts.tags["argv"] == " ".join([*ARGV_TAIL, str(media_file)])

    def test_a_program_that_runs_too_long_is_stopped(self, media_file: Path) -> None:
        prober = MediaProber(ffprobe=str(stand_in(media_file.parent, "sleep 30")), timeout_s=0.3)

        with pytest.raises(ProbeError, match=r"did not finish 'clip\.mp4' within 0\.3 s"):
            prober.probe(media_file)

    def test_a_program_that_is_not_there_is_unavailable(self, media_file: Path) -> None:
        prober = MediaProber(ffprobe=str(media_file.parent / "no-such-ffprobe"))

        with pytest.raises(FfprobeUnavailableError, match="could not be started"):
            prober.probe(media_file)

    def test_a_program_that_is_not_executable_is_unavailable(self, media_file: Path) -> None:
        program = stand_in(media_file.parent, "echo '{}'")
        program.chmod(0o644)

        with pytest.raises(FfprobeUnavailableError, match="could not be started"):
            MediaProber(ffprobe=str(program)).probe(media_file)

    def test_bytes_that_are_not_text_are_replaced_not_raised(self, media_file: Path) -> None:
        program = stand_in(media_file.parent, "printf '\\377\\376 broken' >&2; exit 1")

        with pytest.raises(ProbeError, match="�� broken"):
            MediaProber(ffprobe=str(program)).probe(media_file)
