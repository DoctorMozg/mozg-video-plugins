"""dvr-probe on files: the arguments it takes, what it prints and the exit status it ends with."""

from __future__ import annotations

import io
import logging
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest
from dvrkit import probe_cli
from dvrkit.probe import MediaProber
from dvrkit.probe_cli import PROG, main
from media_files import ClipSpec, make_clip, requires_ffmpeg
from probe_cli_docs import (
    CLEAN_TEXT,
    DESCRIBED_FACTS,
    OPTION_RULES,
    PLAN,
    UNREADABLE_FILES,
    VERDICTS,
    fake_prober,
    headings,
    logged,
    parsed,
    project_folder,
    refusal,
    run,
    stub,
)
from probe_docs import FakeFfprobe

SOURCE_FOLDER = Path(probe_cli.__file__).resolve().parents[1]
WRAPPER = Path(__file__).resolve().parents[1] / "bin" / "dvr-probe"
TAGS = ("bt709", "bt709", "bt709")
# What a 1 s ambience shot of a 24 fps 64x36 project asks of the clips made below.
REAL_PLAN = ("--planned-s", "1", "--fps", "24", "--size", "64x36", "--audio", "ambience")


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    return project_folder(tmp_path, monkeypatch)


@pytest.fixture
def prober() -> MediaProber:
    return fake_prober()


@pytest.fixture
def recorded_logging(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Stands in for the logging set-up, so that a test does not reconfigure the real one."""
    calls: list[bool] = []
    monkeypatch.setattr(probe_cli, "configure_logging", calls.append)
    return calls


@pytest.fixture
def real_clips(folder: Path) -> Path:
    """The folder with a clip that has everything a shot may ask of it and one that has nothing."""
    make_clip(folder, ClipSpec(name="good.mp4", colour=TAGS, audio_codec="pcm_s16le"))
    make_clip(folder, ClipSpec(name="bare.mp4"))
    return folder


def of_this_tool(stderr: str) -> list[str]:
    return [line for line in stderr.splitlines() if " dvrkit.probe_cli: " in line]


def run_program(
    *args: str, env: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Runs the module in a fresh interpreter, the way the shell does but without the wrapper."""
    child_env = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER), **(env or {})}
    return subprocess.run(
        [sys.executable, "-B", "-m", "dvrkit.probe_cli", *args],
        capture_output=True,
        text=True,
        env=child_env,
        timeout=60,
        check=False,
    )


class TestFiles:
    def test_a_clean_file_ends_with_status_zero_and_says_ok(
        self, folder: Path, prober: MediaProber
    ) -> None:
        assert run(prober, "clean.mp4", *PLAN) == (
            0,
            f"clean.mp4\n{CLEAN_TEXT}1 file: 0 fail, 0 warn, 1 ok\n",
            "",
        )

    def test_a_failure_ends_with_status_one_and_is_shown_under_its_file(
        self, folder: Path, prober: MediaProber
    ) -> None:
        assert run(prober, "off_plan.mp4", *PLAN) == (
            1,
            "off_plan.mp4\n"
            "  video h264 1280x720, 24 fps, 300 frames, 5.056 s; sound pcm_s16le 48000 Hz 2 ch\n"
            "  fail frames_off_plan: 300 frames where 5 s at 24 fps is 120: 180 more, "
            "over the 1 allowed\n"
            "1 file: 1 fail, 0 warn, 0 ok\n",
            "",
        )

    def test_warnings_alone_end_with_status_zero(self, folder: Path, prober: MediaProber) -> None:
        code, out, err = run(prober, "untagged.mp4", *PLAN)

        assert (code, err) == (0, "")
        assert "  warn colour_untagged: the stream does not tag its colour primaries" in out
        assert out.endswith("1 file: 0 fail, 1 warn, 0 ok\n")

    def test_the_files_are_probed_in_the_order_given_and_counted_by_their_worst_finding(
        self, folder: Path, prober: MediaProber
    ) -> None:
        _, out, _ = run(prober, "untagged.mp4", "clean.mp4", "off_plan.mp4", *PLAN)

        assert headings(out) == [
            "untagged.mp4",
            "clean.mp4",
            "off_plan.mp4",
            "3 files: 1 fail, 1 warn, 1 ok",
        ]

    def test_a_file_with_a_fail_and_a_warn_counts_once_as_a_fail(
        self, folder: Path, prober: MediaProber
    ) -> None:
        _, out, _ = run(prober, "silent.mp4", "--audio", "ambience", "--size", "720x1280")

        assert out.endswith("1 file: 1 fail, 0 warn, 0 ok\n")
        assert "warn aspect_differs" in out

    @pytest.mark.parametrize("origin", ["title", "still"])
    def test_a_picture_file_is_described_as_a_picture_when_the_origin_allows_one(
        self, folder: Path, prober: MediaProber, origin: str
    ) -> None:
        result = run(prober, "title.png", "--origin", origin)

        assert result == (
            0,
            "title.png\n  picture png 1280x720\n  ok\n1 file: 0 fail, 0 warn, 1 ok\n",
            "",
        )

    @pytest.mark.parametrize(("name", "reason"), UNREADABLE_FILES)
    def test_a_file_that_cannot_be_probed_fails_as_unreadable_and_says_why(
        self, folder: Path, prober: MediaProber, name: str, reason: str
    ) -> None:
        assert run(prober, name) == (
            1,
            f"{name}\n  fail unreadable: {reason}\n1 file: 1 fail, 0 warn, 0 ok\n",
            "",
        )

    def test_a_frame_count_that_is_only_the_headers_claim_is_said_to_be(
        self, folder: Path, prober: MediaProber
    ) -> None:
        out = run(prober, "uncounted.mp4").out

        assert "  video h264 1280x720, 24 fps, 121 frames (the header's claim), 5.056 s; " in out

    def test_a_file_with_no_stream_at_all_is_described_as_such(
        self, folder: Path, prober: MediaProber
    ) -> None:
        assert run(prober, "nothing.mp4") == (
            1,
            "nothing.mp4\n  no picture and no sound\n"
            "  fail no_video: the file holds neither a picture nor a sound stream\n"
            "1 file: 1 fail, 0 warn, 0 ok\n",
            "",
        )

    @pytest.mark.parametrize(("name", "described"), DESCRIBED_FACTS)
    def test_the_description_leaves_out_what_the_file_does_not_state(
        self, folder: Path, prober: MediaProber, name: str, described: str
    ) -> None:
        assert run(prober, name).out.splitlines()[1] == f"  {described}"

    def test_an_unreadable_file_does_not_stop_the_files_after_it(
        self, folder: Path, prober: MediaProber
    ) -> None:
        code, out, _ = run(prober, "gone.mp4", "clean.mp4", "slow.mp4", "clean.mp4")

        assert code == 1
        assert out.endswith("4 files: 2 fail, 0 warn, 2 ok\n")

    def test_a_machine_without_ffprobe_ends_with_status_two_at_the_first_file(
        self, folder: Path
    ) -> None:
        runner = FakeFfprobe(FileNotFoundError(2, "No such file or directory"))

        result = run(MediaProber(runner=runner), "clean.mp4", "untagged.mp4")

        assert result == (
            2,
            "",
            refusal(
                "ffprobe could not be started for 'clean.mp4' ([Errno 2] No such file or "
                "directory); install FFmpeg or give the path of ffprobe"
            ),
        )
        assert len(runner.calls) == 1

    @pytest.mark.parametrize(("name", "options", "code"), OPTION_RULES)
    def test_each_option_switches_on_the_rule_that_needs_it(
        self, folder: Path, prober: MediaProber, name: str, options: list[str], code: str
    ) -> None:
        assert f"{code}: " in run(prober, name, *options).out

    def test_without_options_the_rules_that_need_an_expectation_stay_quiet(
        self, folder: Path, prober: MediaProber
    ) -> None:
        # 300 frames and no sound are only wrong against a plan that says 5 s with sound.
        assert run(prober, "off_plan.mp4", "silent.mp4").code == 0

    def test_the_sound_is_held_to_forty_eight_kilohertz_unless_told_otherwise(
        self, folder: Path, prober: MediaProber
    ) -> None:
        default = run(prober, "cd.mp4").out
        told = run(prober, "cd.mp4", "--audio-rate", "44100").out

        assert "audio_rate: the sound runs at 44100 Hz and the project at 48000 Hz" in default
        assert "audio_rate" not in told

    def test_one_expectation_serves_every_file(self, folder: Path, prober: MediaProber) -> None:
        out = run(prober, "clean.mp4", "untagged.mp4", "--fps", "30").out

        assert out.count("frame_rate_not_timeline") == 2

    def test_a_path_is_shown_as_it_was_given_whatever_it_holds(
        self, folder: Path, prober: MediaProber
    ) -> None:
        absolute = str(folder / "clean.mp4")
        unicode = str(stub(folder / "мой проект", "кадр 1.mp4").relative_to(folder))

        result = run(prober, absolute, "./clean.mp4", "sub/../clean.mp4", unicode)

        assert headings(result.out)[:4] == [absolute, "clean.mp4", "sub/../clean.mp4", unicode]

    def test_nothing_is_written_next_to_the_files(self, folder: Path, prober: MediaProber) -> None:
        before = sorted(path.name for path in folder.iterdir())

        run(prober, "clean.mp4", "untagged.mp4", *PLAN)

        assert sorted(path.name for path in folder.iterdir()) == before


class TestStrict:
    def test_a_warning_fails_the_run_when_asked_to(self, folder: Path, prober: MediaProber) -> None:
        assert run(prober, "untagged.mp4", *PLAN).code == 0
        assert run(prober, "untagged.mp4", *PLAN, "--strict").code == 1

    def test_it_changes_the_status_and_nothing_in_the_output(
        self, folder: Path, prober: MediaProber
    ) -> None:
        loose = run(prober, "untagged.mp4", "clean.mp4", *PLAN)
        strict = run(prober, "untagged.mp4", "clean.mp4", *PLAN, "--strict")

        assert (loose.out, loose.err) == (strict.out, strict.err)

    def test_a_clean_file_passes_under_strict(self, folder: Path, prober: MediaProber) -> None:
        assert run(prober, "clean.mp4", *PLAN, "--strict").code == 0

    @pytest.mark.parametrize("flags", [[], ["--strict"]])
    def test_a_failure_fails_the_run_with_or_without_it(
        self, folder: Path, prober: MediaProber, flags: list[str]
    ) -> None:
        assert run(prober, "off_plan.mp4", "clean.mp4", *PLAN, *flags).code == 1

    def test_one_warning_among_clean_files_is_enough_under_strict(
        self, folder: Path, prober: MediaProber
    ) -> None:
        assert run(prober, "clean.mp4", "clean.mp4", "untagged.mp4", "--strict").code == 1

    def test_it_does_not_turn_a_refusal_into_anything_else(
        self, folder: Path, prober: MediaProber
    ) -> None:
        assert run(prober, "--manifest", "gone.json", "--strict").code == 2


class TestJsonOutput:
    def test_the_exact_shape_of_the_result_for_a_file_that_cannot_be_read(
        self, folder: Path, prober: MediaProber
    ) -> None:
        result = run(prober, "gone.mp4", "--json")

        assert (result.code, result.err) == (1, "")
        assert parsed(result.out) == {
            "tool": "dvr-probe",
            "files": [
                {
                    "path": "gone.mp4",
                    "ok": False,
                    "facts": None,
                    "findings": [
                        {
                            "level": "fail",
                            "code": "unreadable",
                            "message": "'gone.mp4' does not exist",
                        }
                    ],
                }
            ],
            "skipped": [],
        }

    def test_the_keys_come_in_the_order_a_reader_expects(
        self, folder: Path, prober: MediaProber
    ) -> None:
        report = parsed(run(prober, "untagged.mp4", *PLAN, "--json").out)

        assert list(report) == ["tool", "files", "skipped"]
        assert list(report["files"][0]) == ["path", "ok", "facts", "findings"]
        assert list(report["files"][0]["findings"][0]) == ["level", "code", "message"]

    def test_the_facts_are_those_the_prober_found(self, folder: Path, prober: MediaProber) -> None:
        report = parsed(run(prober, "untagged.mp4", "title.png", "--json").out)

        assert [entry["facts"] for entry in report["files"]] == [
            prober.probe(Path("untagged.mp4")).as_dict(),
            prober.probe(Path("title.png")).as_dict(),
        ]

    def test_a_file_without_findings_has_an_empty_list(
        self, folder: Path, prober: MediaProber
    ) -> None:
        entry = parsed(run(prober, "clean.mp4", *PLAN, "--json").out)["files"][0]

        assert (entry["findings"], entry["ok"]) == ([], True)

    @pytest.mark.parametrize(("name", "flags", "ok"), VERDICTS)
    def test_ok_says_whether_the_file_passes(
        self, folder: Path, prober: MediaProber, name: str, flags: list[str], ok: bool
    ) -> None:
        report = parsed(run(prober, name, *PLAN, *flags, "--json").out)

        assert report["files"][0]["ok"] is ok

    def test_the_output_is_indented_text_ending_in_one_newline(
        self, folder: Path, prober: MediaProber
    ) -> None:
        out = run(prober, "clean.mp4", "--json").out

        assert out.startswith('{\n  "tool": "dvr-probe",\n  "files": [\n    {\n')
        assert out.endswith('  ],\n  "skipped": []\n}\n')

    def test_a_name_that_is_not_ascii_is_escaped_and_comes_back_whole(
        self, folder: Path, prober: MediaProber
    ) -> None:
        name = stub(folder, "кадр ☃.mp4").name

        out = run(prober, name, "--json").out

        assert out.isascii()
        assert parsed(out)["files"][0]["path"] == name

    def test_a_path_is_not_cut_in_the_json(self, folder: Path, prober: MediaProber) -> None:
        long = "d" * 250 + "/x.mp4"

        assert parsed(run(prober, long, "--json").out)["files"][0]["path"] == long

    def test_a_refusal_prints_nothing_on_stdout(self, folder: Path, prober: MediaProber) -> None:
        assert run(prober, "--manifest", "gone.json", "--json") == (
            2,
            "",
            refusal("manifest not found: gone.json"),
        )

    @pytest.mark.parametrize("name", ["clean.mp4", "off_plan.mp4", "gone.mp4", "untagged.mp4"])
    def test_json_and_text_end_with_the_same_status(
        self, folder: Path, prober: MediaProber, name: str
    ) -> None:
        assert run(prober, name, *PLAN, "--json").code == run(prober, name, *PLAN).code


class TestTextOutput:
    def test_a_file_name_of_control_characters_stays_on_one_line(
        self, folder: Path, prober: MediaProber
    ) -> None:
        hostile = stub(folder, "a\nfail forged\x1b[31m\t.mp4").name

        out = run(prober, hostile, "gone\r\n.mp4").out

        assert headings(out) == [
            "a fail forged?[31m .mp4",
            "gone .mp4",
            "2 files: 1 fail, 0 warn, 1 ok",
        ]

    def test_a_path_of_thousands_of_characters_is_cut(
        self, folder: Path, prober: MediaProber
    ) -> None:
        long = ("d" * 100 + "/") * 50 + "x.mp4"

        assert headings(run(prober, long).out)[0] == long[:199] + "…"

    def test_a_path_at_the_limit_is_shown_whole(self, folder: Path, prober: MediaProber) -> None:
        exact = "d" * 194 + "/x.mp4"  # 200 characters

        assert headings(run(prober, exact).out)[0] == exact

    def test_the_summary_comes_last_and_counts_one_file_in_the_singular(
        self, folder: Path, prober: MediaProber
    ) -> None:
        one = run(prober, "clean.mp4").out
        two = run(prober, "clean.mp4", "clean.mp4").out

        assert one.endswith("\n1 file: 0 fail, 0 warn, 1 ok\n")
        assert two.endswith("\n2 files: 0 fail, 0 warn, 2 ok\n")


class TestVerbose:
    @pytest.mark.parametrize(
        ("argv", "verbose"),
        [
            (["gone.mp4"], False),
            (["-v", "gone.mp4"], True),
            (["--verbose", "gone.mp4"], True),
            (["gone.mp4", "-v"], True),
            (["gone.mp4", "--fps", "24", "--verbose"], True),
        ],
    )
    def test_logging_is_chatty_only_when_asked_to_be(
        self, folder: Path, recorded_logging: list[bool], argv: list[str], verbose: bool
    ) -> None:
        main(argv)

        assert recorded_logging == [verbose]

    @pytest.mark.parametrize(
        ("argv", "first", "last"),
        [
            (
                ["clean.mp4"],
                "1 file(s) (strict=False)",
                "1 file(s) probed, 0 skipped: exit status 0",
            ),
            (
                ["clean.mp4", "untagged.mp4", "--strict"],
                "2 file(s) (strict=True)",
                "2 file(s) probed, 0 skipped: exit status 1",
            ),
            (
                ["clean.mp4", "off_plan.mp4", *PLAN],
                "2 file(s) (strict=False)",
                "2 file(s) probed, 0 skipped: exit status 1",
            ),
        ],
    )
    def test_the_run_logs_what_it_decided_and_not_each_finding(
        self,
        folder: Path,
        prober: MediaProber,
        caplog: pytest.LogCaptureFixture,
        argv: list[str],
        first: str,
        last: str,
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dvrkit.probe_cli"):
            run(prober, *argv)

        assert logged(caplog) == [f"probing {first}", last]

    def test_an_unreadable_file_is_logged_as_a_warning(
        self, folder: Path, prober: MediaProber, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.probe_cli"):
            run(prober, "clean.mp4", "gone.mp4")

        assert logged(caplog) == ["'gone.mp4' fails as unreadable: 'gone.mp4' does not exist"]

    def test_a_run_that_cannot_start_is_logged_as_a_warning(
        self, folder: Path, prober: MediaProber, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.probe_cli"):
            run(prober, "--manifest", "gone.json")

        assert logged(caplog) == ["the run cannot start: manifest not found: gone.json"]


class TestMain:
    def test_it_probes_and_returns_the_exit_status(
        self, folder: Path, recorded_logging: list[bool], capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main(["gone.mp4", "gone.mp4"])

        shown = capsys.readouterr()
        assert code == 1
        assert shown.out.endswith("2 files: 2 fail, 0 warn, 0 ok\n")
        assert shown.err == ""

    def test_the_arguments_default_to_the_command_line(
        self,
        folder: Path,
        recorded_logging: list[bool],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr("sys.argv", [PROG, "gone.mp4", "--json"])

        assert main() == 1
        assert parsed(capsys.readouterr().out)["files"][0]["path"] == "gone.mp4"

    def test_a_standard_output_that_is_no_text_wrapper_gets_the_text_as_it_is(
        self, folder: Path, recorded_logging: list[bool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stream = io.StringIO()
        monkeypatch.setattr(sys, "stdout", stream)

        code = main(["gone.mp4"])

        assert code == 1
        assert stream.getvalue().endswith("1 file: 1 fail, 0 warn, 0 ok\n")

    def test_a_stream_that_cannot_encode_the_text_shows_it_escaped(
        self, folder: Path, recorded_logging: list[bool], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="ascii")
        monkeypatch.setattr(sys, "stdout", stream)

        code = main(["кадр.mp4"])

        stream.flush()
        assert code == 1
        assert raw.getvalue().startswith(b"\\u043a\\u0430\\u0434\\u0440.mp4\n  fail unreadable")

    def test_a_usage_mistake_exits_before_anything_is_set_up(
        self, recorded_logging: list[bool]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main([])

        assert stop.value.code == 2
        assert recorded_logging == []

    def test_a_machine_without_ffprobe_is_told_so_and_nothing_is_printed(
        self,
        folder: Path,
        recorded_logging: list[bool],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("PATH", str(folder / "no-such-folder"))

        code = main(["clean.mp4", "untagged.mp4"])

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == refusal(
            "ffprobe could not be started for 'clean.mp4' ([Errno 2] No such file or "
            "directory: 'ffprobe'); install FFmpeg or give the path of ffprobe"
        )


@requires_ffmpeg
class TestRealClips:
    def test_a_clip_that_meets_its_plan_ends_with_status_zero(self, real_clips: Path) -> None:
        assert run(None, "good.mp4", *REAL_PLAN) == (
            0,
            "good.mp4\n"
            "  video h264 64x36, 24 fps, 24 frames, 1.000 s; sound pcm_s16le 48000 Hz 2 ch\n"
            "  ok\n"
            "1 file: 0 fail, 0 warn, 1 ok\n",
            "",
        )

    def test_a_clip_that_misses_its_plan_ends_with_status_one_and_says_how(
        self, real_clips: Path
    ) -> None:
        code, out, _ = run(None, "bare.mp4", *REAL_PLAN)

        assert code == 1
        assert "  fail audio_missing: the shot expects sound (audio_content 'ambience')" in out
        assert "  warn colour_untagged: " in out

    def test_the_facts_in_the_json_are_the_real_ones(self, real_clips: Path) -> None:
        entry = parsed(run(None, "good.mp4", "--json").out)["files"][0]

        video = entry["facts"]["video"]
        assert (video["width"], video["height"], video["frames"]) == (64, 36, 24)
        assert (video["frames_counted"], video["colour_primaries"]) == (True, "bt709")
        assert entry["facts"]["audio"]["sample_rate"] == 48000

    def test_text_that_ffprobe_cannot_read_is_an_unreadable_file(self, real_clips: Path) -> None:
        (real_clips / "fake.mp4").write_text("this is not a media file at all")

        code, out, _ = run(None, "fake.mp4", "good.mp4", *REAL_PLAN)

        assert code == 1
        assert "\n  fail unreadable: ffprobe could not read 'fake.mp4': " in out
        assert out.endswith("2 files: 1 fail, 0 warn, 1 ok\n")

    def test_the_program_gives_the_same_result(self, real_clips: Path) -> None:
        argv = ["good.mp4", "bare.mp4", "gone.mp4", *REAL_PLAN]

        done = run_program(*argv)

        assert (done.returncode, done.stdout, done.stderr) == run(None, *argv)

    def test_the_wrapper_gives_the_same_result(self, real_clips: Path) -> None:
        argv = ["good.mp4", "bare.mp4", "--json", *REAL_PLAN]

        done = subprocess.run(
            [str(WRAPPER), *argv], capture_output=True, text=True, timeout=60, check=False
        )

        assert (done.returncode, done.stdout, done.stderr) == run(None, *argv)


class TestAsProgram:
    """The module run the way the shell does: no wrapper script stands between."""

    def test_a_file_that_is_not_there_ends_with_status_one_and_says_so(self, folder: Path) -> None:
        done = run_program("gone.mp4")

        assert (done.returncode, done.stderr) == (1, "")
        assert done.stdout == (
            "gone.mp4\n  fail unreadable: 'gone.mp4' does not exist\n1 file: 1 fail, 0 warn, 0 ok\n"
        )

    def test_a_usage_mistake_ends_with_status_two_and_the_usage_on_stderr(
        self, folder: Path
    ) -> None:
        done = run_program("--manifest", "m.json", "a.mp4")

        assert (done.returncode, done.stdout) == (2, "")
        assert done.stderr.startswith("usage: dvr-probe ")

    def test_a_machine_without_ffprobe_ends_with_status_two(self, folder: Path) -> None:
        done = run_program("clean.mp4", env={"PATH": str(folder / "no-such-folder")})

        assert (done.returncode, done.stdout) == (2, "")
        assert done.stderr.startswith(f"{PROG}: ffprobe could not be started for 'clean.mp4' (")

    def test_a_stream_that_cannot_encode_the_text_shows_it_escaped_and_the_status_stays_one(
        self, folder: Path
    ) -> None:
        done = run_program("кадр.mp4", env={"PYTHONIOENCODING": "ascii"})

        assert done.returncode == 1
        assert done.stdout.startswith("\\u043a\\u0430\\u0434\\u0440.mp4\n  fail unreadable")
        assert done.stderr == ""

    def test_verbose_shows_the_decisions_on_stderr_and_keeps_stdout_clean(
        self, folder: Path
    ) -> None:
        done = run_program("-v", "gone.mp4")

        assert done.stdout.startswith("gone.mp4\n  fail unreadable")
        assert of_this_tool(done.stderr) == [
            "INFO dvrkit.probe_cli: probing 1 file(s) (strict=False)",
            "WARNING dvrkit.probe_cli: 'gone.mp4' fails as unreadable: 'gone.mp4' does not exist",
            "INFO dvrkit.probe_cli: 1 file(s) probed, 0 skipped: exit status 1",
        ]
