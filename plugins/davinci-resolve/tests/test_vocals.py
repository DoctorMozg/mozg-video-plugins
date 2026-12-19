"""The vocal a song is heard in: a supplied stem, or a separation that is asked for by name."""

from __future__ import annotations

import importlib.metadata
import os
import sys
from pathlib import Path
from subprocess import CalledProcessError, CompletedProcess
from types import ModuleType

import numpy as np
import pytest
import soundfile
from dvrkit import vocals
from dvrkit.optional import MissingPackageError
from dvrkit.song_analysis import Tool
from dvrkit.vocal_activity import VoiceSpan
from dvrkit.vocals import (
    RATE,
    DemucsSeparator,
    StereoDecoder,
    Vocals,
    VocalsError,
    separated_vocals,
    supplied_vocals,
    write_new_wav,
)
from dvrkit.weights import Model

Stereo = np.ndarray


def sung(*parts: tuple[float, float]) -> Stereo:
    """Stereo at RATE: each part is (seconds, amplitude) of a 220 Hz tone, 0 for silence."""
    pieces = []
    for seconds, amplitude in parts:
        time = np.arange(round(seconds * RATE)) / RATE
        tone = amplitude * np.sin(2 * np.pi * 220 * time)
        pieces.append(np.stack([tone, tone], axis=1))
    audio: Stereo = np.concatenate(pieces).astype(np.float32)
    return audio


SONG = sung((1, 0), (2, 0.5), (3, 0), (2, 0.5), (1, 0))


class FixedDecoder(StereoDecoder):
    """Hands back prepared sound per file name and notes what it decoded."""

    def __init__(self, sounds: dict[str, Stereo]) -> None:
        super().__init__()
        self.sounds = sounds
        self.decoded: list[str] = []

    def decode(self, path: Path) -> Stereo:
        self.decoded.append(path.name)
        return self.sounds[path.name]


class FakeSeparator:
    tool = Tool("fake_separator", "0.1", "cd" * 32)

    def __init__(self, vocal: Stereo) -> None:
        self.vocal = vocal
        self.songs: list[Stereo] = []

    def vocals(self, song: Stereo) -> Stereo:
        self.songs.append(song)
        return self.vocal


class TestTheModel:
    @pytest.fixture
    def separation_packages(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for name in ("torch", "demucs"):
            monkeypatch.setitem(sys.modules, name, ModuleType(name))

    def test_the_six_stem_model_is_refused_by_name_before_the_cache_is_touched(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))

        with pytest.raises(VocalsError) as refused:
            DemucsSeparator.cached("htdemucs_6s")

        assert str(refused.value) == (
            "htdemucs_6s is never run: its weights are likely under a non-commercial licence "
            "(CC-BY-NC)"
        )
        assert list(tmp_path.iterdir()) == []

    def test_any_other_model_is_refused(self) -> None:
        with pytest.raises(VocalsError, match="the only separation model is htdemucs, not 'mdx'"):
            DemucsSeparator.cached("mdx")

    @pytest.mark.usefixtures("separation_packages")
    @pytest.mark.parametrize("package", ["torch", "demucs"])
    def test_a_missing_package_is_named_before_any_weight_is_fetched(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, package: str
    ) -> None:
        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        monkeypatch.setitem(sys.modules, package, None)

        with pytest.raises(MissingPackageError) as refused:
            DemucsSeparator.cached()

        assert refused.value.module == package
        assert "separating a vocal from a song needs it" in str(refused.value)
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.usefixtures("separation_packages")
    def test_htdemucs_comes_from_its_pin_in_the_cache(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        metadata = tmp_path / "demucs-1.0.dist-info"
        metadata.mkdir()
        (metadata / "METADATA").write_text("Name: demucs\nVersion: 1.0\n")
        monkeypatch.syspath_prepend(str(tmp_path))
        asked: list[Model] = []

        class Cache:
            def __init__(self, root: Path) -> None:
                assert root == tmp_path / "mozg-video" / "davinci-resolve" / "weights"

            def ensure(self, model: Model) -> Path:
                asked.append(model)
                return tmp_path / model.name

        monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
        monkeypatch.setattr(vocals, "WeightsCache", Cache)

        separator = DemucsSeparator.cached()

        ((yaml, weights),) = [model.files for model in asked]
        assert [model.name for model in asked] == ["htdemucs"]
        assert (yaml.file, weights.file) == ("htdemucs.yaml", "955717e8.safetensors")
        installed = importlib.metadata.version("demucs")
        assert separator.tool == Tool("htdemucs", installed, weights.sha256)


class TestDecoder:
    def runner(self, stdout: bytes, failure: Exception | None = None) -> object:
        calls: list[tuple[str, ...]] = []

        def run(command: tuple[str, ...], **options: object) -> CompletedProcess[bytes]:
            calls.append(command)
            if failure is not None:
                raise failure
            return CompletedProcess(command, 0, stdout, b"")

        run.calls = calls  # type: ignore[attr-defined]
        return run

    def test_the_first_sound_is_decoded_to_stereo_floats_at_the_models_rate(self) -> None:
        frames = np.array([[0.5, -0.5], [0.25, 0.0]], dtype="<f4")
        run = self.runner(frames.tobytes())

        decoded = StereoDecoder(run).decode(Path("song.mp3"))  # type: ignore[arg-type]

        assert decoded.tolist() == [[0.5, -0.5], [0.25, 0.0]]
        assert run.calls == [  # type: ignore[attr-defined]
            (
                "ffmpeg", "-v", "error", "-nostdin", "-i", "song.mp3", "-map", "0:a:0",
                "-ac", "2", "-ar", "44100", "-f", "f32le", "-",
            )
        ]  # fmt: skip

    @pytest.mark.parametrize("stdout", [b"", b"\x00" * 12], ids=["nothing", "half-a-frame"])
    def test_output_that_is_not_whole_stereo_frames_is_refused(self, stdout: bytes) -> None:
        with pytest.raises(VocalsError, match="not whole stereo frames"):
            StereoDecoder(self.runner(stdout)).decode(Path("song.mp3"))  # type: ignore[arg-type]

    def test_a_file_ffmpeg_cannot_read_is_named(self) -> None:
        failure = CalledProcessError(1, ("ffmpeg",), b"", b"Invalid data found")
        run = self.runner(b"", failure)

        with pytest.raises(VocalsError, match=r"^song\.mp3 cannot be decoded as sound: ffmpeg"):
            StereoDecoder(run).decode(Path("song.mp3"))  # type: ignore[arg-type]


class TestWriteNewWav:
    def test_the_vocal_is_written_as_a_float_wav_at_the_models_rate(self, tmp_path: Path) -> None:
        out = tmp_path / "vocal.wav"

        write_new_wav(out, SONG[:100])

        data, rate = soundfile.read(out, dtype="float32")
        assert (rate, soundfile.info(out).subtype, data.shape) == (RATE, "FLOAT", (100, 2))
        assert np.array_equal(data, SONG[:100])
        assert os.listdir(tmp_path) == ["vocal.wav"]

    def test_a_file_in_the_way_is_never_replaced_and_no_part_is_left(self, tmp_path: Path) -> None:
        out = tmp_path / "vocal.wav"
        out.write_bytes(b"mine")

        with pytest.raises(FileExistsError):
            write_new_wav(out, SONG[:100])

        assert (out.read_bytes(), os.listdir(tmp_path)) == (b"mine", ["vocal.wav"])


class TestVocals:
    def test_a_supplied_stem_is_heard_as_it_is(self) -> None:
        decoder = FixedDecoder({"stem.wav": SONG})

        found = supplied_vocals(Path("stem.wav"), decoder)

        assert (found.stem, found.source, found.separation) == (Path("stem.wav"), "stem", None)
        assert decoder.decoded == ["stem.wav"]
        assert found.activity.spans == (VoiceSpan(1.0, 3.0), VoiceSpan(6.0, 8.0))

    def test_a_separation_hears_the_vocal_it_drew_and_writes_it_to_a_new_file(
        self, tmp_path: Path
    ) -> None:
        mix = sung((9, 0.1))
        separator = FakeSeparator(SONG)
        out = tmp_path / "vocal.wav"

        found = separated_vocals(Path("song.mp3"), out, FixedDecoder({"song.mp3": mix}), separator)

        assert isinstance(found, Vocals)
        assert (found.stem, found.source, found.separation) == (
            out,
            "separated",
            FakeSeparator.tool,
        )
        assert found.activity.spans == (VoiceSpan(1.0, 3.0), VoiceSpan(6.0, 8.0))
        (heard_song,) = separator.songs
        assert heard_song is mix
        assert out.exists()
