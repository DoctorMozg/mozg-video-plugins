"""The ffmpeg command of dvr-prepare, its time limit and the way a failed run is told."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from dvrkit.prepare_ffmpeg import (
    TIMEOUT_BASE_S,
    TIMEOUT_CAP_S,
    TIMEOUT_PER_MEDIA_S,
    Conversion,
    FfmpegConverter,
    FfmpegError,
    FfmpegUnavailableError,
    build_argv,
    timeout_for,
)
from dvrkit.probe import Rate
from prepare_docs import SAMPLES, copy_recipe, prores_recipe, wav_recipe

SOURCE = Path("/clips/s1.mp4")
PART = Path("/out/s1.mov.part")
FRONT = [
    "ffmpeg",
    "-nostdin",
    "-v",
    "error",
    "-y",
    "-protocol_whitelist",
    "file",
    "-i",
    str(SOURCE),
]
FIT = f"aresample=48000,apad=whole_len={SAMPLES},atrim=end_sample={SAMPLES}"
PCM = ["-c:a", "pcm_s24le", "-ar", "48000"]
TAIL = ["-map_metadata", "0", "-movflags", "+use_metadata_tags", "-f", "mov", str(PART)]


def conversion(recipe: object, seconds: float | None = 5.0) -> Conversion:
    return Conversion(SOURCE, PART, recipe, seconds)  # type: ignore[arg-type]


class TestTimeout:
    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [(0, 60.0), (0.0, 60.0), (5.0, 210.0), (121 / 24, 60 + 30 * 121 / 24), (300, 9060.0)],
    )
    def test_a_start_up_allowance_plus_thirty_seconds_for_each_second_of_media(
        self, seconds: float, expected: float
    ) -> None:
        assert timeout_for(seconds) == pytest.approx(expected)

    def test_the_constants_of_the_policy_are_what_the_comment_states(self) -> None:
        assert (TIMEOUT_BASE_S, TIMEOUT_PER_MEDIA_S, TIMEOUT_CAP_S) == (60.0, 30.0, 14400.0)

    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [(478.0, 14400.0), (478.1, 14400.0), (477.9, 14397.0), (10**6, 14400.0)],
    )
    def test_it_never_exceeds_four_hours(self, seconds: float, expected: float) -> None:
        assert timeout_for(seconds) == pytest.approx(expected)

    def test_a_length_that_is_not_known_gets_the_cap(self) -> None:
        assert timeout_for(None) == 14400.0

    @pytest.mark.parametrize(
        "seconds", [-1, -0.001, float("nan"), float("inf"), True, "5"], ids=repr
    )
    def test_a_length_that_is_no_number_of_seconds_is_refused(self, seconds: Any) -> None:  # noqa: ANN401
        with pytest.raises(ValueError, match="seconds must be a number, 0 or more"):
            timeout_for(seconds)


class TestConversion:
    def test_it_holds_what_one_run_needs(self) -> None:
        found = Conversion(SOURCE, PART, copy_recipe(), 5.0)

        assert (found.source, found.part, found.seconds) == (SOURCE, PART, 5.0)

    @pytest.mark.parametrize("name", ["source", "part"])
    @pytest.mark.parametrize("path", [Path("s1.mp4"), "/clips/s1.mp4", None], ids=repr)
    def test_a_path_that_is_not_absolute_is_refused(self, name: str, path: object) -> None:
        paths: dict[str, Any] = {"source": SOURCE, "part": PART, name: path}

        with pytest.raises(ValueError, match=f"{name} must be an absolute path"):
            Conversion(paths["source"], paths["part"], copy_recipe())

    @pytest.mark.parametrize("recipe", [None, "copy", {"video": "copy"}], ids=repr)
    def test_a_recipe_that_is_no_recipe_is_refused(self, recipe: object) -> None:
        with pytest.raises(ValueError, match="recipe must be a Recipe"):
            conversion(recipe)

    def test_a_negative_length_is_refused(self) -> None:
        with pytest.raises(ValueError, match="seconds must be a number, 0 or more"):
            conversion(copy_recipe(), seconds=-1)

    def test_a_length_may_be_unknown(self) -> None:
        assert conversion(copy_recipe(), seconds=None).seconds is None


class TestPictureCopyCommands:
    def test_aac_becomes_pcm_fitted_to_the_picture_beside_a_copied_picture(self) -> None:
        argv = build_argv(conversion(copy_recipe()))

        assert argv == [
            *FRONT,
            *["-map", "0:V:0", "-map", "0:a:0"],
            *["-c:v", "copy"],
            *["-af", FIT, *PCM],
            *TAIL,
        ]

    def test_a_clip_without_sound_gets_silence_from_a_second_input_cut_to_length(self) -> None:
        argv = build_argv(conversion(copy_recipe(audio="silence")))

        assert argv == [
            *FRONT,
            *["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"],
            *["-map", "0:V:0", "-map", "1:a:0"],
            *["-c:v", "copy"],
            *["-af", f"atrim=end_sample={SAMPLES}", *PCM],
            *TAIL,
        ]

    def test_a_clip_that_is_to_stay_silent_has_no_sound_in_the_output(self) -> None:
        recipe = copy_recipe(audio="none", audio_samples=None, audio_channels=0)

        argv = build_argv(conversion(recipe))

        assert argv == [*FRONT, *["-map", "0:V:0"], *["-c:v", "copy"], *TAIL]

    def test_hevc_is_tagged_hvc1_so_that_a_mov_player_reads_it(self) -> None:
        argv = build_argv(conversion(copy_recipe(hevc_tag=True)))

        assert argv[argv.index("-c:v") : argv.index("-c:v") + 4] == [
            "-c:v",
            "copy",
            "-tag:v",
            "hvc1",
        ]

    def test_a_picture_that_is_not_hevc_gets_no_tag(self) -> None:
        assert "-tag:v" not in build_argv(conversion(copy_recipe()))

    def test_the_rate_of_the_silence_and_of_the_resampler_follow_the_recipe(self) -> None:
        silent = build_argv(conversion(copy_recipe(audio="silence", audio_rate=44100)))
        sound = build_argv(conversion(copy_recipe(audio_rate=44100)))

        assert "anullsrc=r=44100:cl=stereo" in silent
        assert silent[silent.index("-ar") + 1] == "44100"
        assert f"aresample=44100,apad=whole_len={SAMPLES},atrim=end_sample={SAMPLES}" in sound

    def test_the_length_in_samples_is_what_the_recipe_says(self) -> None:
        argv = build_argv(conversion(copy_recipe(audio_samples=98000)))

        assert "aresample=48000,apad=whole_len=98000,atrim=end_sample=98000" in argv


class TestTranscodeCommands:
    def test_a_drifted_clip_becomes_constant_frame_rate_prores_with_its_sound_copied(self) -> None:
        argv = build_argv(conversion(prores_recipe()))

        assert argv == [
            *FRONT,
            *["-map", "0:V:0", "-map", "0:a:0"],
            *["-vf", "fps=24/1", "-c:v", "prores_ks", "-profile:v", "2", "-pix_fmt", "yuv422p10le"],
            *["-c:a", "copy"],
            *TAIL,
        ]

    def test_the_frame_rate_is_the_exact_fraction(self) -> None:
        argv = build_argv(conversion(prores_recipe(fps=Rate(30000, 1001))))

        assert argv[argv.index("-vf") + 1] == "fps=30000/1001"

    def test_a_transcode_beside_rewritten_sound_fits_the_sound_too(self) -> None:
        argv = build_argv(conversion(prores_recipe(audio="pcm", audio_samples=SAMPLES)))

        assert argv[argv.index("-af") + 1] == FIT
        assert argv.index("-vf") < argv.index("-af")
        assert "-c:a" in argv
        assert argv[argv.index("-c:a") + 1] == "pcm_s24le"

    def test_a_transcode_beside_silence_maps_the_second_input(self) -> None:
        recipe = prores_recipe(audio="silence", audio_samples=SAMPLES)

        argv = build_argv(conversion(recipe))

        assert argv[argv.index("-map", argv.index("0:V:0")) + 1] == "1:a:0"
        assert "anullsrc=r=48000:cl=stereo" in argv

    def test_a_transcode_without_sound_maps_only_the_picture(self) -> None:
        argv = build_argv(conversion(prores_recipe(audio="none", audio_channels=0)))

        assert argv.count("-map") == 1
        assert "-c:a" not in argv


class TestSoundFileCommands:
    def test_a_sound_file_becomes_a_wav_of_pcm_with_its_first_stream_only(self) -> None:
        part = Path("/out/v1.wav.part")
        argv = build_argv(Conversion(Path("/clips/v1.m4a"), part, wav_recipe(), 3.0))

        assert argv == [
            *["ffmpeg", "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file"],
            *["-i", "/clips/v1.m4a", "-map", "0:a:0", *PCM],
            *["-map_metadata", "0", "-f", "wav", str(part)],
        ]

    def test_a_wav_has_no_mov_flags_and_no_fit_filter(self) -> None:
        argv = build_argv(Conversion(Path("/clips/v1.m4a"), Path("/out/v1.wav.part"), wav_recipe()))

        assert "-movflags" not in argv
        assert "-af" not in argv


class TestEveryCommand:
    RECIPES = (
        copy_recipe(),
        copy_recipe(audio="silence"),
        copy_recipe(hevc_tag=True),
        prores_recipe(),
        prores_recipe(audio="pcm", audio_samples=SAMPLES),
        wav_recipe(),
    )

    @pytest.mark.parametrize(
        "recipe", RECIPES, ids=lambda recipe: f"{recipe.container}-{recipe.audio}"
    )
    def test_it_runs_quietly_without_a_terminal_and_overwrites_only_the_claimed_part(
        self,
        recipe: Any,  # noqa: ANN401
    ) -> None:
        argv = build_argv(conversion(recipe))

        assert argv[:5] == ["ffmpeg", "-nostdin", "-v", "error", "-y"]
        assert "-n" not in argv

    @pytest.mark.parametrize(
        "recipe", RECIPES, ids=lambda recipe: f"{recipe.container}-{recipe.audio}"
    )
    def test_only_plain_files_may_be_opened_as_the_source(self, recipe: Any) -> None:  # noqa: ANN401
        argv = build_argv(conversion(recipe))

        first_input = argv.index("-i")
        assert argv[first_input - 2 : first_input + 2] == [
            "-protocol_whitelist",
            "file",
            "-i",
            str(SOURCE),
        ]

    @pytest.mark.parametrize(
        "recipe", RECIPES, ids=lambda recipe: f"{recipe.container}-{recipe.audio}"
    )
    def test_the_streams_are_chosen_by_hand_and_the_part_comes_last(
        self,
        recipe: Any,  # noqa: ANN401
    ) -> None:
        argv = build_argv(conversion(recipe))

        assert "-map" in argv
        assert argv[-3:-1] == ["-f", recipe.container]
        assert argv[-1] == str(PART)

    @pytest.mark.parametrize(
        "recipe", RECIPES, ids=lambda recipe: f"{recipe.container}-{recipe.audio}"
    )
    def test_the_container_tags_of_the_source_are_carried(self, recipe: Any) -> None:  # noqa: ANN401
        argv = build_argv(conversion(recipe))

        assert argv[argv.index("-map_metadata") + 1] == "0"

    @pytest.mark.parametrize(
        "recipe", RECIPES, ids=lambda recipe: f"{recipe.container}-{recipe.audio}"
    )
    def test_every_word_is_text(self, recipe: Any) -> None:  # noqa: ANN401
        assert all(isinstance(word, str) for word in build_argv(conversion(recipe)))

    def test_a_mov_keeps_container_tags_only_with_the_flag_that_says_so(self) -> None:
        argv = build_argv(conversion(copy_recipe()))

        assert argv[argv.index("-movflags") + 1] == "+use_metadata_tags"

    def test_the_program_may_be_named(self) -> None:
        assert build_argv(conversion(copy_recipe()), program="/opt/ffmpeg/bin/ffmpeg")[0] == (
            "/opt/ffmpeg/bin/ffmpeg"
        )

    def test_a_name_with_spaces_and_unicode_stays_one_word(self) -> None:
        source = Path("/clips/кадр 1 é.mp4")
        part = Path("/out dir/кадр 1.mov.part")

        argv = build_argv(Conversion(source, part, copy_recipe()))

        assert str(source) in argv
        assert argv[-1] == str(part)

    def test_a_name_that_looks_like_an_option_cannot_pass_for_one(self) -> None:
        source = Path("/clips/-i.mp4")

        argv = build_argv(Conversion(source, PART, copy_recipe()))

        assert argv[argv.index("-i") + 1] == "/clips/-i.mp4"


class _Runner:
    """A stand-in for subprocess.run: answers from a script and remembers what it was asked."""

    def __init__(self, reply: object = b"") -> None:
        self.reply = reply
        self.calls: list[tuple[tuple[str, ...], dict[str, Any]]] = []

    def __call__(self, argv: Sequence[str], **options: Any) -> subprocess.CompletedProcess[bytes]:  # noqa: ANN401
        self.calls.append((tuple(argv), options))
        if isinstance(self.reply, BaseException):
            raise self.reply
        stderr = self.reply if isinstance(self.reply, bytes) else b""
        return subprocess.CompletedProcess(list(argv), 0, b"", stderr)


class _Clock:
    def __init__(self, *times: float) -> None:
        self._times = iter(times)

    def __call__(self) -> float:
        return next(self._times)


def converter(reply: object = b"", *times: float) -> tuple[FfmpegConverter, _Runner]:
    runner = _Runner(reply)
    return FfmpegConverter(run=runner, clock=_Clock(*(times or (0.0, 1.5)))), runner


class TestConverterRun:
    def test_it_runs_the_command_once_with_the_time_limit_of_the_media(self) -> None:
        tool, runner = converter()

        tool.convert(conversion(copy_recipe(), seconds=5.0))

        assert [(argv, options["timeout"]) for argv, options in runner.calls] == [
            (tuple(build_argv(conversion(copy_recipe()))), 210.0)
        ]

    def test_the_runner_is_asked_to_stop_on_a_failed_exit_and_to_keep_what_is_written(self) -> None:
        tool, runner = converter()

        tool.convert(conversion(copy_recipe()))

        options = runner.calls[0][1]
        assert (options["capture_output"], options["check"]) == (True, True)

    def test_what_ffmpeg_wrote_to_stderr_in_spite_of_success_is_warned_as_its_last_lines(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        tool, _ = converter(b"one\ntwo\n\nthree\nfour\n")

        tool.convert(conversion(copy_recipe()))

        assert caplog.text.rstrip().endswith("although it succeeded: two | three | four")

    def test_the_lines_of_stderr_are_stripped_of_the_space_around_them(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="dvrkit.prepare_ffmpeg")
        tool, _ = converter(b"  one  \n\t two\t\n")

        tool.convert(conversion(copy_recipe()))

        assert caplog.text.rstrip().endswith("although it succeeded: one | two")

    def test_the_program_that_is_named_is_the_one_that_runs(self) -> None:
        runner = _Runner()
        tool = FfmpegConverter(run=runner, program="/opt/ffmpeg/bin/ffmpeg", clock=_Clock(0, 1))

        tool.convert(conversion(copy_recipe()))

        assert runner.calls[0][0][0] == "/opt/ffmpeg/bin/ffmpeg"

    def test_stderr_with_bytes_that_are_no_text_is_decoded_with_replacement(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        tool, _ = converter(b"bad \xff\xfe bytes")

        tool.convert(conversion(copy_recipe()))

        assert caplog.text.rstrip().endswith("although it succeeded: bad �� bytes")

    def test_a_conversion_that_is_no_conversion_is_refused(self) -> None:
        tool, runner = converter()

        with pytest.raises(ValueError, match="conversion must be a Conversion"):
            tool.convert(None)  # type: ignore[arg-type]

        assert runner.calls == []

    def test_the_start_and_the_end_of_a_run_are_logged_with_its_time(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.prepare_ffmpeg")
        tool, _ = converter(b"", 0.0, 2.0)

        tool.convert(conversion(copy_recipe()))

        assert [record.getMessage() for record in caplog.records] == [
            "ffmpeg starts on 's1.mp4' (time limit 210 s)",
            "ffmpeg made 's1.mov.part' in 2.0 s",
        ]

    def test_stderr_after_success_is_logged_as_a_warning(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        tool, _ = converter(b"Invalid NAL unit size\n")

        tool.convert(conversion(copy_recipe()))

        assert (
            "wrote to stderr on 's1.mp4' although it succeeded: Invalid NAL unit size"
            in caplog.text
        )


class TestConverterFailures:
    def test_a_failed_exit_names_the_file_and_the_last_lines_ffmpeg_wrote(self) -> None:
        failure = subprocess.CalledProcessError(
            234, ["ffmpeg"], stderr=b"first\nsecond\nthird\nfourth\n"
        )
        tool, _ = converter(failure)

        with pytest.raises(FfmpegError) as caught:
            tool.convert(conversion(copy_recipe()))

        assert str(caught.value) == "ffmpeg failed on 's1.mp4' (second | third | fourth)"
        assert type(caught.value) is FfmpegError

    def test_a_failed_exit_without_a_word_on_stderr_gives_the_exit_code(self) -> None:
        tool, _ = converter(subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b""))

        with pytest.raises(FfmpegError, match=r"ffmpeg failed on 's1.mp4' \(exit code 1\)"):
            tool.convert(conversion(copy_recipe()))

    def test_stderr_of_a_failure_is_decoded_with_replacement(self) -> None:
        tool, _ = converter(subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"bad \xff byte"))

        with pytest.raises(FfmpegError, match="bad � byte"):
            tool.convert(conversion(copy_recipe()))

    def test_a_run_that_takes_too_long_says_which_limit_it_broke(self) -> None:
        tool, _ = converter(subprocess.TimeoutExpired(["ffmpeg"], 210))

        with pytest.raises(FfmpegError) as caught:
            tool.convert(conversion(copy_recipe(), seconds=5.0))

        assert str(caught.value) == "ffmpeg did not finish 's1.mp4' within 210 s"
        assert type(caught.value) is FfmpegError

    def test_a_program_that_cannot_start_stops_the_whole_run_not_just_the_file(self) -> None:
        tool, _ = converter(FileNotFoundError(2, "No such file or directory", "ffmpeg"))

        with pytest.raises(FfmpegUnavailableError, match="ffmpeg could not be started") as caught:
            tool.convert(conversion(copy_recipe()))

        assert "install FFmpeg" in str(caught.value)
        assert isinstance(caught.value, FfmpegError)

    def test_the_message_of_a_program_that_cannot_start_stays_on_one_clipped_line(self) -> None:
        tool, _ = converter(FileNotFoundError(2, "no " + "such " * 100, "ffmpeg"))

        with pytest.raises(FfmpegUnavailableError) as caught:
            tool.convert(conversion(copy_recipe()))

        assert len(str(caught.value)) <= 240
        assert str(caught.value).endswith("\u2026")

    def test_a_program_that_is_not_allowed_to_start_is_unavailable_too(self) -> None:
        tool, _ = converter(PermissionError(13, "Permission denied", "ffmpeg"))

        with pytest.raises(FfmpegUnavailableError, match="Permission denied"):
            tool.convert(conversion(copy_recipe()))

    def test_the_message_of_a_failure_stays_on_one_clipped_line(self) -> None:
        noise = b"x" * 400 + b"\nerror\x1b[31m in\nthe file"
        tool, _ = converter(subprocess.CalledProcessError(1, ["ffmpeg"], stderr=noise))

        with pytest.raises(FfmpegError) as caught:
            tool.convert(conversion(copy_recipe()))

        message = str(caught.value)
        assert len(message) <= 240
        assert "\n" not in message
        assert "\x1b" not in message

    def test_a_long_cause_is_cut_but_the_name_of_the_file_stays(self) -> None:
        failure = subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"cause " + b"x" * 400)
        tool, _ = converter(failure)

        with pytest.raises(FfmpegError) as caught:
            tool.convert(conversion(copy_recipe()))

        assert str(caught.value).startswith("ffmpeg failed on 's1.mp4' (cause xxx")
        assert str(caught.value).endswith("\u2026")

    def test_a_hostile_file_name_cannot_break_the_line_of_the_message(self) -> None:
        tool, _ = converter(subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"bad"))
        hostile = Conversion(Path("/clips/a\nb.mp4"), PART, copy_recipe())

        with pytest.raises(FfmpegError) as caught:
            tool.convert(hostile)

        assert "\n" not in str(caught.value)
        assert "'a\\nb.mp4'" in str(caught.value)

    @pytest.mark.parametrize(
        ("reply", "level", "message"),
        [
            (
                subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"bad"),
                logging.WARNING,
                "ffmpeg failed on 's1.mp4' (bad)",
            ),
            (
                subprocess.TimeoutExpired(["ffmpeg"], 210),
                logging.WARNING,
                "ffmpeg did not finish 's1.mp4' within 210 s",
            ),
            (
                FileNotFoundError(2, "No such file", "ffmpeg"),
                logging.ERROR,
                "ffmpeg could not be started for 's1.mp4' ([Errno 2] No such file: 'ffmpeg'); "
                "install FFmpeg",
            ),
        ],
        ids=["failed", "timeout", "unavailable"],
    )
    def test_each_kind_of_failure_is_logged_with_its_level(
        self,
        caplog: pytest.LogCaptureFixture,
        reply: BaseException,
        level: int,
        message: str,
    ) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.prepare_ffmpeg")
        tool, _ = converter(reply)

        with pytest.raises(FfmpegError):
            tool.convert(conversion(copy_recipe()))

        failures = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert [(r.levelno, r.getMessage()) for r in failures] == [(level, message)]
