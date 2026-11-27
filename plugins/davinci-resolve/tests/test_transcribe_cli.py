"""dvr-transcribe: the arguments it takes, the file it writes and the exit status it ends with."""

from __future__ import annotations

import contextlib
import io
import json
import logging
import math
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from dvrkit import transcribe_cli
from dvrkit.transcribe_cli import build_parser, execute, main
from dvrkit.weights import WeightsCache, WeightsError
from manifest_docs import exported_lipsync_stem, fake_sha256, manifest, shot, stem
from test_transcribe import (
    INSTALL_ADVICE,
    PINNED_JSON,
    FakeModel,
    FakePackage,
    OneShot,
    heard,
    hide_package,
    install_package,
)

PROG = "dvr-transcribe"
SOURCE_FOLDER = Path(transcribe_cli.__file__).resolve().parents[1]
# The package is blocked inside the child process, so the run is the same on any machine.
WITHOUT_PACKAGE = (
    "import sys; sys.modules['faster_whisper'] = None; "
    "from dvrkit.transcribe_cli import main; sys.exit(main(sys.argv[1:]))"
)


@dataclass(frozen=True)
class Job:
    """The files of one run: the media and the model folder exist, the output does not."""

    media: Path
    model_dir: Path
    out: Path

    def argv(self, *extra: str) -> list[str]:
        return [str(self.media), "--model", str(self.model_dir), "--out", str(self.out), *extra]


@pytest.fixture
def job(tmp_path: Path) -> Job:
    media = tmp_path / "clip.wav"
    media.write_bytes(b"RIFF")
    model_dir = tmp_path / "whisper-model"
    model_dir.mkdir()
    return Job(media, model_dir, tmp_path / "out.json")


@pytest.fixture
def model() -> FakeModel:
    return FakeModel()


@pytest.fixture
def package(monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> FakePackage:
    return install_package(monkeypatch, model)


def run(argv: Sequence[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = execute(build_parser().parse_args(argv), out, err)
    return code, out.getvalue(), err.getvalue()


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def assert_refused(result: tuple[int, str, str], message: str) -> None:
    code, out, err = result
    assert (code, out) == (2, "")
    assert err == f"{PROG}: {message}\n"


@pytest.fixture
def help_text(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> str:
    """What --help prints, on one line, so that the width of the terminal does not matter."""
    monkeypatch.setenv("COLUMNS", "1000")
    with pytest.raises(SystemExit) as stop:
        build_parser().parse_args(["--help"])
    assert stop.value.code == 0
    return " ".join(capsys.readouterr().out.split())


def get_name(function: Callable[[FakeModel], None]) -> str:
    return function.__name__


def no_audio_track(model: FakeModel) -> None:
    model.failure = IndexError("tuple index out of range")


def unreadable_media(model: FakeModel) -> None:
    model.failure = ValueError("Invalid data found when processing input")


def impossible_times(model: FakeModel) -> None:
    model.segments = [heard(start=math.nan)]


def unencodable_text(model: FakeModel) -> None:
    model.segments = [heard(text=" half a pair \ud800")]


def crash_midway(model: FakeModel) -> None:
    model.segments = OneShot([heard()], then=RuntimeError("boom"))


class TestExecute:
    def test_a_good_run_writes_the_json_and_prints_only_where_it_went(
        self, package: FakePackage, job: Job
    ) -> None:
        code, out, err = run(job.argv())

        assert (code, out, err) == (0, f"{job.out}\n", "")
        assert job.out.read_text(encoding="utf-8") == PINNED_JSON

    def test_the_run_leaves_the_inputs_and_the_new_file_and_nothing_else(
        self, package: FakePackage, job: Job, tmp_path: Path
    ) -> None:
        run(job.argv())

        assert names(tmp_path) == ["clip.wav", "out.json", "whisper-model"]

    def test_a_path_is_printed_as_it_was_given(
        self, package: FakePackage, job: Job, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        argv = [str(job.media), "--model", str(job.model_dir), "--out", "relative.json"]

        assert run(argv)[1] == "relative.json\n"
        assert (tmp_path / "relative.json").is_file()

    def test_without_options_the_model_runs_on_cpu_in_int8_for_english(
        self, package: FakePackage, model: FakeModel, job: Job
    ) -> None:
        run(job.argv())

        assert package.loads == [
            (
                str(job.model_dir),
                {"device": "cpu", "compute_type": "int8", "local_files_only": True},
            )
        ]
        assert [(call["audio"], call["language"]) for call in model.calls] == [
            (str(job.media), "en")
        ]

    def test_every_option_reaches_the_model(
        self, package: FakePackage, model: FakeModel, job: Job
    ) -> None:
        run(job.argv("--language", "ru", "--device", "cuda", "--compute-type", "float16"))

        ((_, options),) = package.loads
        assert options == {"device": "cuda", "compute_type": "float16", "local_files_only": True}
        assert model.calls[0]["language"] == "ru"

    def test_a_recording_with_no_speech_gives_an_empty_list_and_still_succeeds(
        self, package: FakePackage, model: FakeModel, job: Job
    ) -> None:
        model.segments = []

        code, _, err = run(job.argv())

        assert (code, err) == (0, "")
        assert job.out.read_text(encoding="utf-8") == "[]\n"


class TestRefusals:
    def test_a_media_file_that_is_not_there(self, package: FakePackage, job: Job) -> None:
        gone = job.media.parent / "gone.mp4"

        assert_refused(run(replace(job, media=gone).argv()), f"media file not found: {gone}")
        assert package.loads == []

    def test_a_folder_given_as_the_media(
        self, package: FakePackage, job: Job, tmp_path: Path
    ) -> None:
        assert_refused(
            run(replace(job, media=tmp_path).argv()), f"media path is not a file: {tmp_path}"
        )

    def test_a_model_folder_that_is_not_there(self, package: FakePackage, job: Job) -> None:
        gone = job.media.parent / "no-model"

        assert_refused(run(replace(job, model_dir=gone).argv()), f"model folder not found: {gone}")
        assert package.loads == []

    def test_a_file_given_as_the_model_folder(self, package: FakePackage, job: Job) -> None:
        assert_refused(
            run(replace(job, model_dir=job.media).argv()),
            f"model path is not a folder: {job.media}",
        )

    def test_an_output_that_exists_is_left_alone_and_the_model_is_never_loaded(
        self, package: FakePackage, job: Job
    ) -> None:
        job.out.write_text("keep me", encoding="utf-8")

        assert_refused(run(job.argv()), f"refusing to overwrite existing file: {job.out}")

        assert job.out.read_text(encoding="utf-8") == "keep me"
        assert package.loads == []

    def test_an_output_in_a_folder_that_does_not_exist(
        self, package: FakePackage, job: Job, tmp_path: Path
    ) -> None:
        out = tmp_path / "missing" / "out.json"

        assert_refused(
            run(replace(job, out=out).argv()),
            f"the folder of out.json does not exist: {out.parent}",
        )

        assert package.loads == []
        assert not out.parent.exists()

    @pytest.mark.parametrize("language", ["", "  ", "\n"])
    def test_a_blank_language_is_refused_before_the_model_is_loaded(
        self, package: FakePackage, job: Job, language: str
    ) -> None:
        code, out, err = run(job.argv("--language", language))

        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: language must be ")
        assert package.loads == []

    @pytest.mark.parametrize("option", ["--device", "--compute-type"])
    def test_a_blank_device_or_compute_type_is_refused_before_the_model_is_loaded(
        self, package: FakePackage, job: Job, option: str
    ) -> None:
        code, out, err = run(job.argv(option, " "))

        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: {option.removeprefix('--').replace('-', '_')} must be ")
        assert package.loads == []

    def test_a_missing_package_says_what_to_install(
        self, monkeypatch: pytest.MonkeyPatch, job: Job
    ) -> None:
        hide_package(monkeypatch)

        assert_refused(run(job.argv()), INSTALL_ADVICE)

    def test_a_model_that_will_not_load_is_named_with_its_folder(
        self, package: FakePackage, job: Job
    ) -> None:
        package.failure = RuntimeError("Unable to open file 'model.bin' in model 'x'")

        assert_refused(
            run(job.argv()),
            f"cannot load the speech model from {job.model_dir}: "
            "Unable to open file 'model.bin' in model 'x'",
        )

    @pytest.mark.parametrize(
        "failure",
        [
            ValueError("[Errno 1094995529] Invalid data found when processing input: 'clip.wav'"),
            PermissionError(13, "Permission denied"),
            FileNotFoundError(2, "No such file or directory"),
        ],
        ids=lambda failure: type(failure).__name__,
    )
    def test_media_the_model_cannot_read_is_a_refusal_with_the_models_own_words(
        self, package: FakePackage, model: FakeModel, job: Job, failure: Exception
    ) -> None:
        model.failure = failure

        assert_refused(run(job.argv()), str(failure))

    def test_a_file_without_an_audio_track(
        self, package: FakePackage, model: FakeModel, job: Job
    ) -> None:
        model.failure = IndexError("tuple index out of range")

        assert_refused(
            run(job.argv()),
            f"cannot read audio from {job.media}; the file may have no audio track",
        )

    def test_a_segment_with_impossible_times_names_itself(
        self, package: FakePackage, model: FakeModel, job: Job
    ) -> None:
        model.segments = [heard(), heard(text=" Oops", start=5.0, end=4.0)]

        assert_refused(
            run(job.argv()),
            "segment 2 ('Oops'): the segment ends at 4.0 s, before it starts at 5.0 s",
        )

    def test_text_that_cannot_be_encoded_is_a_refusal_and_creates_no_file(
        self, package: FakePackage, model: FakeModel, job: Job
    ) -> None:
        unencodable_text(model)

        code, out, err = run(job.argv())

        assert (code, out) == (2, "")
        assert err.startswith(f"{PROG}: 'utf-8' codec can't encode character")
        assert not job.out.exists()

    def test_a_file_that_appears_while_the_model_works_is_not_overwritten(
        self, package: FakePackage, model: FakeModel, job: Job
    ) -> None:
        def another_run_finishes_first() -> None:
            job.out.write_text("another run", encoding="utf-8")

        model.on_call = another_run_finishes_first

        assert_refused(run(job.argv()), f"refusing to overwrite existing file: {job.out}")

        assert job.out.read_text(encoding="utf-8") == "another run"

    @pytest.mark.parametrize(
        "spoil",
        [no_audio_track, unreadable_media, impossible_times, unencodable_text, crash_midway],
        ids=get_name,
    )
    def test_whatever_goes_wrong_during_the_work_leaves_no_output_behind(
        self,
        package: FakePackage,
        model: FakeModel,
        job: Job,
        tmp_path: Path,
        spoil: Callable[[FakeModel], None],
    ) -> None:
        spoil(model)
        before = names(tmp_path)

        with contextlib.suppress(RuntimeError):
            run(job.argv())

        assert names(tmp_path) == before

    def test_a_crash_of_the_model_is_not_dressed_up_as_a_refusal(
        self, package: FakePackage, model: FakeModel, job: Job
    ) -> None:
        crash_midway(model)

        with pytest.raises(RuntimeError, match=r"^boom$"):
            run(job.argv())


class TestCachedModel:
    def test_without_a_model_folder_the_cached_model_is_fetched_and_loaded(
        self, package: FakePackage, job: Job, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fetched: list[str] = []

        def cached() -> Path:
            fetched.append("whisper")
            return job.model_dir

        monkeypatch.setattr(transcribe_cli, "cached_model_folder", cached)

        code, _, _ = run([str(job.media), "--out", str(job.out)])

        assert (code, fetched, package.loads[0][0]) == (0, ["whisper"], str(job.model_dir))

    def test_a_given_folder_never_touches_the_cache(
        self, package: FakePackage, job: Job, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def cached() -> Path:
            raise AssertionError("the cache was asked")

        monkeypatch.setattr(transcribe_cli, "cached_model_folder", cached)

        assert run(job.argv())[0] == 0

    @pytest.mark.parametrize("check", [False, True], ids=["transcribe", "check"])
    def test_a_missing_package_is_refused_before_anything_is_fetched(
        self, job: Job, monkeypatch: pytest.MonkeyPatch, check: bool
    ) -> None:
        hide_package(monkeypatch)
        fetched: list[object] = []
        monkeypatch.setattr(WeightsCache, "ensure", lambda cache, model: fetched.append(model))
        argv = [str(job.media), "--out", str(job.out)]

        code, _, err = run(
            ["--check", str(checked_manifest(job.out.parent)), *argv[1:]] if check else argv
        )

        assert (code, err, fetched) == (2, f"{PROG}: {INSTALL_ADVICE}\n", [])

    def test_a_fetch_that_is_refused_writes_nothing(
        self, package: FakePackage, job: Job, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def cached() -> Path:
            raise WeightsError("not enough free space for whisper-large-v3-turbo")

        monkeypatch.setattr(transcribe_cli, "cached_model_folder", cached)

        code, out, err = run([str(job.media), "--out", str(job.out)])

        assert (code, out) == (2, "")
        assert err == f"{PROG}: not enough free space for whisper-large-v3-turbo\n"
        assert not job.out.exists()


LINE = "Good morning to all of you."


def checked_manifest(
    folder: Path, said: str = LINE, *more: dict[str, object], sings: bool = False
) -> Path:
    """The lip-sync take b and its line as exported (no voice file), spoken or sung to the song."""
    take = folder / "takes" / "b.mp4"
    take.parent.mkdir()
    take.write_bytes(b"take")
    take_fields: dict[str, object] = {
        "status": "ok",
        "file": "takes/b.mp4",
        "sha256": fake_sha256(),
        "audio_content": "speech_lipsync",
        **({"song_sync": True} if sings else {}),
    }
    document = manifest(
        [shot("b", 1, **take_fields)],
        [exported_lipsync_stem("line_b", "b", voice={"text": said}), *more],
    )
    path = folder / "manifest.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class TestCheck:
    @pytest.fixture
    def speech(self, model: FakeModel) -> FakeModel:
        model.segments = [heard(text=" Good morning to all of you.")]
        return model

    def argv(self, folder: Path, manifest_path: Path) -> list[str]:
        model_dir = folder / "whisper-model"
        model_dir.mkdir(exist_ok=True)
        out = folder / "checked.json"
        return ["--check", str(manifest_path), "--out", str(out), "--model", str(model_dir)]

    def test_a_line_said_as_written_exits_zero_and_says_so(
        self, package: FakePackage, speech: FakeModel, tmp_path: Path
    ) -> None:
        code, out, err = run(self.argv(tmp_path, checked_manifest(tmp_path)))

        assert (code, err) == (0, "")
        assert out.splitlines() == [
            "line_b (lip-sync in shot b): 100% of the words heard in 0.00-4.00 s: passed",
            f"wrote {tmp_path / 'checked.json'} with 0 qc record(s); the word bar is 90% "
            "(UNTESTED)",
        ]

    def test_speech_in_an_ambience_take_exits_one_and_is_printed_with_its_route(
        self,
        package: FakePackage,
        speech: FakeModel,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        class Voice:
            def spans(
                self, media: Path, window: tuple[float, float] | None
            ) -> list[tuple[float, float]]:
                return [(1.0, 3.5)]

        monkeypatch.setattr(transcribe_cli, "SileroVoice", Voice)
        take = tmp_path / "takes" / "a.mp4"
        take.parent.mkdir()
        take.write_bytes(b"take")
        fields = {"status": "ok", "file": "takes/a.mp4", "sha256": fake_sha256()}
        document = manifest([shot("a", 1, audio_content="ambience", **fields)])
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text(json.dumps(document), encoding="utf-8")

        code, out, _ = run(self.argv(tmp_path, manifest_path))

        assert code == 1
        first = out.splitlines()[0]
        assert first.startswith("shot a: speech_in_take: the take holds speech at 1.00-3.50 s")
        assert "heard: Good morning to all of you." in first
        assert "keep the no-vocals part" in first
        assert out.splitlines()[-1].startswith(
            f"wrote {tmp_path / 'checked.json'} with 1 qc record"
        )

    def test_a_failed_line_exits_one_and_is_recorded_in_the_copy(
        self, package: FakePackage, speech: FakeModel, tmp_path: Path
    ) -> None:
        manifest_path = checked_manifest(tmp_path, "Good evening to all of you, friends.")

        code, out, _ = run(self.argv(tmp_path, manifest_path))

        assert code == 1
        assert out.splitlines()[0] == (
            "line_b (lip-sync in shot b): 71% of the words heard in 0.00-4.00 s (missed: evening, "
            "friends): speech_words_missed"
        )
        copy = json.loads((tmp_path / "checked.json").read_text(encoding="utf-8"))
        assert [record["code"] for record in copy["shots"][0]["qc"]] == ["speech_words_missed"]

    def test_a_line_too_short_to_judge_exits_zero_and_prints_what_was_heard(
        self, package: FakePackage, speech: FakeModel, tmp_path: Path
    ) -> None:
        speech.segments = []

        code, out, _ = run(self.argv(tmp_path, checked_manifest(tmp_path, "Bingo!")))

        assert code == 0
        assert out.splitlines()[0] == (
            "line_b (lip-sync in shot b): words not judged, 1 under 3 (UNTESTED); heard in "
            "0.00-4.00 s: (nothing)"
        )
        copy = json.loads((tmp_path / "checked.json").read_text(encoding="utf-8"))
        assert "qc" not in copy["shots"][0]

    def test_the_take_window_is_cut_from_the_decoded_sound(
        self, package: FakePackage, speech: FakeModel, tmp_path: Path
    ) -> None:
        run(self.argv(tmp_path, checked_manifest(tmp_path)))

        assert package.decoded == [(str(tmp_path / "takes" / "b.mp4"), 16_000)]
        assert len(speech.calls[0]["audio"]) == 4 * 16_000  # type: ignore[arg-type]

    def song_under(self, folder: Path) -> Path:
        song = stem("song", kind="music", status="ok", file="song.wav", sha256=fake_sha256("3"))
        return checked_manifest(folder, LINE, song, sings=True)

    def test_a_line_under_music_cannot_be_told_without_a_vocal_stem_or_separate(
        self, package: FakePackage, speech: FakeModel, tmp_path: Path
    ) -> None:
        code, out, _ = run(self.argv(tmp_path, self.song_under(tmp_path)))

        assert code == 1
        assert out.splitlines()[0] == (
            "not heard: stem line_b is sung lip-sync under the music stem song: cannot tell what "
            "was sung without project.vocal_stem or --separate"
        )
        assert package.loads == []

    def test_with_separate_the_line_is_heard_in_a_separation_of_its_take(
        self,
        package: FakePackage,
        speech: FakeModel,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        separated: list[tuple[str, tuple[float, float] | None]] = []

        class Separation:
            def vocal(self, media: Path, window: tuple[float, float] | None) -> np.ndarray:
                separated.append((media.name, window))
                return np.zeros((4_410, 2), dtype=np.float32)

        monkeypatch.setattr(transcribe_cli, "_separation", Separation)
        argv = [*self.argv(tmp_path, self.song_under(tmp_path)), "--separate"]

        code, out, _ = run(argv)

        assert (code, separated) == (0, [("b.mp4", (0.0, 4.0))])
        assert out.splitlines()[0] == (
            "line_b (lip-sync in shot b, heard in the separation): 100% of the words heard in "
            "0.00-4.00 s: passed"
        )
        assert Path(str(speech.calls[0]["audio"])).name == "voice-0.wav"

    def test_a_manifest_that_fails_its_checks_exits_two_and_loads_no_model(
        self, package: FakePackage, tmp_path: Path
    ) -> None:
        manifest_path = tmp_path / "manifest.json"
        manifest_path.write_text("{}", encoding="utf-8")

        code, out, err = run(self.argv(tmp_path, manifest_path))

        assert (code, out, package.loads) == (2, "", [])
        assert err.startswith(f"{PROG}: the manifest {manifest_path} fails its checks")
        assert not (tmp_path / "checked.json").exists()


class TestParser:
    def test_only_the_media_the_model_and_the_output_have_to_be_named(self) -> None:
        args = build_parser().parse_args(["in.mp4", "--model", "m", "--out", "o.json"])

        assert args.media == Path("in.mp4")
        assert args.model == Path("m")
        assert args.out == Path("o.json")
        assert (args.language, args.device, args.compute_type) == ("en", "cpu", "int8")

    def test_every_option_is_taken_as_it_is_given(self) -> None:
        argv = ["in.mp4", "--model", "m", "--out", "o.json"]
        argv += ["--language", "ru", "--device", "cuda", "--compute-type", "float16"]

        args = build_parser().parse_args(argv)

        assert (args.language, args.device, args.compute_type) == ("ru", "cuda", "float16")

    def test_without_a_model_folder_the_cached_model_is_meant(self) -> None:
        args = build_parser().parse_args(["in.mp4", "--out", "o.json"])

        assert (args.media, args.model, args.check) == (Path("in.mp4"), None, None)

    def test_a_check_names_the_manifest_instead_of_a_media_file(self) -> None:
        args = build_parser().parse_args(["--check", "m.json", "--out", "o.json"])

        assert (args.media, args.check, args.out) == (None, Path("m.json"), Path("o.json"))
        assert args.separate is False

    def test_separate_without_a_check_is_refused(self) -> None:
        assert_refused(
            run(["a.mp4", "--out", "o.json", "--separate"]), "--separate goes with --check"
        )

    def test_options_may_come_before_the_media(self) -> None:
        args = build_parser().parse_args(["--out", "o.json", "--model", "m", "in.mp4"])

        assert (args.media, args.model, args.out) == (Path("in.mp4"), Path("m"), Path("o.json"))

    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            ([], "the following arguments are required: --out"),
            (
                ["a.mp4", "--check", "m.json", "--out", "o.json"],
                "argument --check: not allowed with argument media",
            ),
            (["a.mp4", "--model", "m"], "the following arguments are required: --out"),
            (["--model", "m", "--out", "o.json"], "one of the arguments media --check is required"),
            (
                ["a.mp4", "b.mp4", "--model", "m", "--out", "o.json"],
                "unrecognized arguments: b.mp4",
            ),
            (
                ["a.mp4", "--model", "m", "--out", "o.json", "--beam", "9"],
                "unrecognized arguments: --beam 9",
            ),
            (["a.mp4", "--model", "m", "--out"], "expected one argument"),
            (["a.mp4", "--model", "m", "--out", "o.json", "--language"], "expected one argument"),
        ],
    )
    def test_a_usage_mistake_exits_two_with_the_usage_line(
        self, capsys: pytest.CaptureFixture[str], argv: list[str], complaint: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(argv)

        shown = capsys.readouterr()
        assert stop.value.code == 2
        assert shown.out == ""
        assert shown.err.startswith(f"usage: {PROG} ")
        assert complaint in shown.err

    def test_the_help_says_what_the_command_does_and_what_each_exit_status_means(
        self, help_text: str
    ) -> None:
        assert "Writes a word-level transcript of a video or audio file as JSON" in help_text
        assert "with --check hears every scripted voice line of an assembly manifest" in help_text
        assert "whisper-large-v3-turbo in the per-user weights cache, fetched on first use" in (
            help_text
        )
        assert (
            "The lip-sync line of a song_sync shot (its take made against the song) under a "
            "music stem is sung: it is heard in the manifest's project.vocal_stem, else with "
            "--separate in a separation of its take by htdemucs, else it cannot be told. Any other "
            "lip-sync line is heard in its take, whether its voice stem is made or still planned."
        ) in help_text
        assert (
            "When a shot states the planned place of each of its lip-sync lines, each is heard "
            "from where the line before it is planned to end to where the line after it is "
            "planned to start, and a line short of words there is heard in the whole window too, "
            "the better count kept. Digits up to 999 count as English number words. A line of "
            "fewer than 3 distinct words is heard and printed but not judged by its words "
            "(measured on one film, UNTESTED beyond it). Nothing is overwritten."
        ) in help_text
        assert "Exit status: 0 the file is written" in help_text
        assert "every line was heard and passed or was too short to judge" in help_text
        assert "1 with --check the copy is written but a line failed" in help_text
        assert "2 nothing was written." in help_text

    @pytest.mark.parametrize(
        "sentence",
        [
            "video or audio file to transcribe",
            "folder of a converted faster-whisper model",
            "JSON file to write; must not exist",
            "spoken language as a code such as en or ru (default en)",
            "where the model runs; the default cpu leaves the GPU to Resolve",
            "CTranslate2 compute type of the model (default int8)",
            "with --check, draw the voice of a song_sync take under music out with htdemucs",
        ],
    )
    def test_the_help_describes_every_argument(self, help_text: str, sentence: str) -> None:
        assert sentence in help_text


class TestMain:
    @pytest.fixture
    def logging_calls(self, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
        return calls

    def test_it_transcribes_and_returns_the_exit_status(
        self,
        package: FakePackage,
        logging_calls: list[dict[str, Any]],
        job: Job,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(job.argv())

        shown = capsys.readouterr()
        assert (code, shown.out, shown.err) == (0, f"{job.out}\n", "")
        assert job.out.read_text(encoding="utf-8") == PINNED_JSON

    def test_a_refusal_goes_to_stderr_and_makes_it_return_two(
        self,
        package: FakePackage,
        logging_calls: list[dict[str, Any]],
        job: Job,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        job.out.write_text("keep me", encoding="utf-8")

        code = main(job.argv())

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == f"{PROG}: refusing to overwrite existing file: {job.out}\n"

    def test_the_arguments_default_to_the_command_line(
        self,
        package: FakePackage,
        logging_calls: list[dict[str, Any]],
        job: Job,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("sys.argv", [PROG, *job.argv("--language", "fr")])

        assert main() == 0
        assert package.model.calls[0]["language"] == "fr"

    def test_progress_is_shown_on_stderr_plainly_without_being_asked_for(
        self, package: FakePackage, logging_calls: list[dict[str, Any]], job: Job
    ) -> None:
        main(job.argv())

        assert logging_calls == [
            {"level": logging.INFO, "format": "%(message)s", "stream": sys.stderr}
        ]

    def test_a_usage_mistake_exits_before_anything_is_set_up(
        self, package: FakePackage, logging_calls: list[dict[str, Any]]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["only-the-media.mp4"])

        assert stop.value.code == 2
        assert logging_calls == []
        assert package.loads == []


def run_program(*args: str, code: str | None = None) -> subprocess.CompletedProcess[str]:
    """Runs the module in a fresh interpreter, or `code` when the test needs to prepare it."""
    entry = ["-c", code] if code else ["-m", "dvrkit.transcribe_cli"]
    env = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER)}
    return subprocess.run(
        [sys.executable, "-B", *entry, *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )


class TestAsProgram:
    """The module run the way the shell does: no wrapper script stands between."""

    def test_a_media_file_that_is_not_there_ends_with_status_two_and_the_reason(
        self, job: Job, tmp_path: Path
    ) -> None:
        gone = tmp_path / "gone.mp4"

        done = run_program(*replace(job, media=gone).argv())

        assert done.returncode == 2
        assert done.stdout == ""
        assert done.stderr.splitlines()[-1] == f"{PROG}: media file not found: {gone}"

    def test_nothing_is_written_when_the_media_is_not_there(self, job: Job, tmp_path: Path) -> None:
        before = names(tmp_path)

        run_program(*replace(job, media=tmp_path / "gone.mp4").argv())

        assert names(tmp_path) == before

    def test_an_output_that_exists_ends_with_status_two_and_stays_as_it_was(self, job: Job) -> None:
        job.out.write_text("keep me", encoding="utf-8")

        done = run_program(*job.argv())

        assert done.returncode == 2
        assert done.stderr.splitlines()[-1] == (
            f"{PROG}: refusing to overwrite existing file: {job.out}"
        )
        assert job.out.read_text(encoding="utf-8") == "keep me"

    def test_a_machine_without_the_package_is_told_what_to_install(
        self, job: Job, tmp_path: Path
    ) -> None:
        before = names(tmp_path)

        done = run_program(*job.argv(), code=WITHOUT_PACKAGE)

        assert done.returncode == 2
        assert done.stdout == ""
        assert done.stderr.splitlines() == [
            "package faster_whisper is missing; transcription needs it",
            f"{PROG}: {INSTALL_ADVICE}",
        ]
        assert names(tmp_path) == before

    def test_a_missing_argument_ends_with_status_two_and_the_usage(self) -> None:
        done = run_program("only-the-media.mp4")

        assert done.returncode == 2
        assert done.stderr.startswith(f"usage: {PROG} ")
        assert "the following arguments are required: --out" in done.stderr

    def test_the_help_ends_with_status_zero(self) -> None:
        done = run_program("--help")

        assert done.returncode == 0
        assert done.stdout.startswith(f"usage: {PROG} ")
        assert done.stderr == ""
