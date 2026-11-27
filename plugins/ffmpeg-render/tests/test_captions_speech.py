"""Transcription with a fake faster-whisper (no model is loaded), the device fallback, and the
`ffkit captions` commands."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from builders import make_clip, requires_ffmpeg
from ffkit import captionrun
from ffkit import transcribe as transcribing
from ffkit.captionwords import load_words
from ffkit.cli import main
from ffkit.transcribe import TranscribeError, Transcriber

CUBLAS = "Library libcublas.so.12 is not found or cannot be loaded"
SPEECH = [("Hello,", 1.0, 1.4), ("world.", 1.5, 1.9), ("Teh", 2.5, 3.0), ("here", 3.1, 3.4)]


@dataclass
class Piece:
    word: str
    start: float
    end: float
    probability: float = 0.9


@dataclass
class Segment:
    words: list[Piece]


@dataclass
class Info:
    language: str = "ru"
    duration: float = 5.0


class FakeWhisper:
    """Stands for the faster_whisper module; `broken` says where a CUDA run fails."""

    def __init__(
        self, speech: list[tuple[str, float, float]] = SPEECH, broken: str | None = None
    ) -> None:
        self.speech, self.broken = speech, broken
        self.loads: list[dict[str, object]] = []
        self.options: dict[str, object] = {}

    def WhisperModel(self, name: str, **kwargs: object) -> FakeWhisper:
        self.loads.append({"name": name, **kwargs})
        if self.broken == "load" and kwargs["device"] == "cuda":
            raise RuntimeError(CUBLAS)
        return self

    def transcribe(self, audio: str, **options: object) -> tuple[Iterator[Segment], Info]:
        self.options = options
        device = self.loads[-1]["device"]

        def segments() -> Iterator[Segment]:
            if self.broken == "run" and device == "cuda":
                raise RuntimeError(CUBLAS)
            yield Segment([Piece(f" {text}", start, end) for text, start, end in self.speech])

        return segments(), Info()


def gpu(count: int = 1) -> Callable[[], int]:
    return lambda: count


class TestTranscriber:
    def test_the_gpu_runs_first_with_words_and_vad_on(self, tmp_path: Path) -> None:
        fake = FakeWhisper()
        result = Transcriber("small", "ru", whisper=fake, cuda_devices=gpu()).transcribe(tmp_path)
        assert (result.device, result.compute_type) == ("cuda", "float16")
        assert fake.options["word_timestamps"] is True
        assert fake.options["vad_filter"] is True
        assert [each.text for each in result.words] == ["Hello,", "world.", "Teh", "here"]

    def test_auto_picks_the_large_model_on_the_gpu_and_the_small_one_on_the_cpu(
        self, tmp_path: Path
    ) -> None:
        on_gpu = Transcriber(whisper=FakeWhisper(), cuda_devices=gpu()).transcribe(tmp_path)
        on_cpu = Transcriber(whisper=FakeWhisper(), cuda_devices=gpu(0)).transcribe(tmp_path)
        assert (on_gpu.model, on_cpu.model) == ("large-v3", "small")

    def test_a_fallback_to_the_cpu_also_drops_to_the_small_model(self, tmp_path: Path) -> None:
        result = Transcriber(whisper=FakeWhisper(broken="run"), cuda_devices=gpu()).transcribe(
            tmp_path
        )
        assert (result.device, result.model) == ("cpu", "small")

    def test_a_named_model_is_kept_on_both_devices(self, tmp_path: Path) -> None:
        fake = FakeWhisper(broken="run")
        result = Transcriber("medium", whisper=fake, cuda_devices=gpu()).transcribe(tmp_path)
        assert [load["name"] for load in fake.loads] == ["medium", "medium"]
        assert result.model == "medium"

    @pytest.mark.parametrize("where", ["load", "run"])
    def test_missing_cublas_falls_back_to_cpu_int8_and_says_why(
        self, where: str, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        fake = FakeWhisper(broken=where)
        with caplog.at_level(logging.WARNING):
            result = Transcriber(whisper=fake, cuda_devices=gpu()).transcribe(tmp_path)
        assert (result.device, result.compute_type) == ("cpu", "int8")
        assert len(result.words) == 4
        warnings = [record.message for record in caplog.records]
        assert len(warnings) == 1
        assert "libcublas.so.12" in warnings[0]
        assert "CUDA 12 cuBLAS" in warnings[0]

    def test_another_runtime_error_is_not_swallowed(self, tmp_path: Path) -> None:
        fake = FakeWhisper()
        fake.transcribe = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("out of memory"))  # type: ignore[method-assign]
        with pytest.raises(RuntimeError, match="out of memory"):
            Transcriber(whisper=fake, cuda_devices=gpu()).transcribe(tmp_path)

    def test_no_cuda_device_goes_straight_to_the_cpu(self, tmp_path: Path) -> None:
        fake = FakeWhisper()
        result = Transcriber(whisper=fake, cuda_devices=gpu(0)).transcribe(tmp_path)
        assert result.device == "cpu"
        assert [load["device"] for load in fake.loads] == ["cpu"]

    def test_an_uncached_model_is_not_downloaded_unasked(self, tmp_path: Path) -> None:
        class Uncached(FakeWhisper):
            def WhisperModel(self, name: str, **kwargs: object) -> FakeWhisper:
                if kwargs["local_files_only"]:
                    raise FileNotFoundError("not cached")
                return super().WhisperModel(name, **kwargs)

        with pytest.raises(TranscribeError, match="--download-model"):
            Transcriber("large-v3", whisper=Uncached(), cuda_devices=gpu(0)).transcribe(tmp_path)
        result = Transcriber(
            "large-v3",
            download=True,
            whisper=Uncached(),
            cuda_devices=gpu(0),
        ).transcribe(tmp_path)
        assert len(result.words) == 4

    def test_the_failing_library_is_read_from_the_message(self) -> None:
        assert transcribing.missing_library(RuntimeError(CUBLAS)) == "libcublas.so.12"
        assert transcribing.missing_library(RuntimeError("out of memory")) is None


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeWhisper:
    fake = FakeWhisper()
    monkeypatch.setattr(transcribing, "need_whisper", lambda: fake)
    monkeypatch.setattr(transcribing, "cuda_device_count", lambda: 0)
    return fake


def call(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return main(["captions", *argv], out, err), out.getvalue(), err.getvalue()


@pytest.fixture
def words_file(tmp_path: Path, fake: FakeWhisper) -> Path:
    media = tmp_path / "talk.mp4"
    media.write_bytes(b"x")
    path = tmp_path / "words.json"
    assert call("transcribe", str(media), "--out", str(path), "--language", "ru")[0] == 0
    return path


class TestCommands:
    def test_transcribe_writes_the_documented_file(self, words_file: Path) -> None:
        document = json.loads(words_file.read_text(encoding="utf-8"))
        assert document["schema"] == "ffkit-words/1"
        assert (document["language"], document["model"], document["device"]) == (
            "ru",
            "small",
            "cpu",
        )
        assert document["words"][0] == {
            "text": "Hello,",
            "start": 1.0,
            "end": 1.4,
            "probability": 0.9,
        }

    def test_transcribe_never_overwrites(self, words_file: Path) -> None:
        status, _, err = call("transcribe", str(words_file), "--out", str(words_file))
        assert status == 1
        assert "never overwrites" in err

    def test_cards_apply_corrections_and_windows_and_report_unused_rules(
        self, words_file: Path, tmp_path: Path
    ) -> None:
        fixes = tmp_path / "fix.txt"
        fixes.write_text("teh -> the\nnever -> always\n", encoding="utf-8")
        windows = tmp_path / "windows.json"
        windows.write_text("[[2.4, 3.5], [0.9, 2.0]]", encoding="utf-8")
        out = tmp_path / "c.ass"
        status, text, _ = call(
            "cards", str(words_file), "--out", str(out),
            "--windows", str(windows), "--corrections", str(fixes),
        )  # fmt: skip
        ass = out.read_text(encoding="utf-8")
        assert status == 0
        assert "correction on line 2 matched nothing: never" in text
        assert "THE" in ass
        assert "TEH" not in ass
        assert ass.index("THE") < ass.index("HELLO")
        first = next(line for line in ass.splitlines() if line.startswith("Dialogue"))
        assert first.split(",")[1] == "0:00:00.10"

    @requires_ffmpeg
    def test_cards_take_their_windows_from_a_reel_edit(
        self, words_file: Path, tmp_path: Path
    ) -> None:
        (tmp_path / "talk.mp4").unlink()
        make_clip(tmp_path / "talk.mp4", frames=144, tone=440)
        shots = [
            {"id": "a", "source": "v", "in_s": 2.5, "out_s": 3.5},
            {"id": "b", "source": "v", "in_s": 0.0, "out_s": 0.5, "voice": False},
            {"id": "c", "source": "v", "in_s": 1.0, "out_s": 2.0},
        ]
        reel = tmp_path / "reel.json"
        reel.write_text(
            json.dumps(
                {
                    "schema": "ffkit-reel/1",
                    "size": [64, 36],
                    "fps": 24,
                    "sources": {"v": "talk.mp4"},
                    "shots": shots,
                }
            ),
            encoding="utf-8",
        )
        out = tmp_path / "r.ass"
        status, _, err = call("cards", str(words_file), "--out", str(out), "--reel", str(reel))
        ass = out.read_text(encoding="utf-8")
        assert status == 0, err
        assert ass.index("TEH") < ass.index("HELLO")
        starts = [ln.split(",")[1] for ln in ass.splitlines() if ln.startswith("Dialogue")]
        assert starts[0] == "0:00:00.00"
        assert "0:00:01.50" in starts

    def test_windows_and_a_reel_together_are_refused(
        self, words_file: Path, tmp_path: Path
    ) -> None:
        status, _, err = call(
            "cards", str(words_file), "--out", str(tmp_path / "x.ass"),
            "--windows", "w.json", "--reel", "r.json",
        )  # fmt: skip
        assert status == 1
        assert "--windows or --reel" in err

    def test_a_style_sets_the_card_limits_and_a_flag_overrides_it(self, tmp_path: Path) -> None:
        words = tmp_path / "words.json"
        rows = [
            {"text": t, "start": i * 0.3, "end": i * 0.3 + 0.2, "probability": 0.9}
            for i, t in enumerate(["a", "b", "c", "d"])
        ]
        words.write_text(json.dumps({"schema": "ffkit-words/1", "words": rows}), encoding="utf-8")

        def cards(style: str, *extra: str) -> str:
            made = tmp_path / f"{style}{len(extra)}.ass"
            args = ["--out", str(made), "--style", style, *extra]
            status, text, err = call("cards", str(words), *args)
            assert status == 0, err
            return text

        assert "1 cards" in cards("caption")
        assert "2 cards" in cards("caption_comic")
        assert "1 cards" in cards("caption_comic", "--max-words", "4")

    def test_the_card_limits_are_parameters(self, words_file: Path, tmp_path: Path) -> None:
        out = tmp_path / "wide.ass"
        status, text, _ = call(
            "cards", str(words_file), "--out", str(out), "--max-words", "1", "--max-chars", "40"
        )
        assert status == 0
        assert "4 cards from 4 words" in text

    def test_check_flags_a_card_the_voice_disagrees_with(
        self, words_file: Path, tmp_path: Path, fake: FakeWhisper
    ) -> None:
        ass = tmp_path / "c.ass"
        assert call("cards", str(words_file), "--out", str(ass))[0] == 0
        voice = tmp_path / "voice.wav"
        voice.write_bytes(b"x")
        assert call("check", str(ass), "--audio", str(voice))[0] == 0
        fake.speech = [
            ("Hello", 1.0, 1.4),
            ("world", 1.5, 1.9),
            ("the", 2.5, 3.0),
            ("here", 3.1, 3.4),
        ]
        status, text, _ = call("check", str(ass), "--audio", str(voice))
        assert status == 1
        assert "card 2 at 0:02.50" in text
        assert "TEH HERE" in text
        assert "the here" in text
        assert "card 1" not in text
        assert "listen" in text
        assert "final mix" in text

    def test_check_accepts_the_corrections_the_cards_used(
        self, words_file: Path, tmp_path: Path, fake: FakeWhisper
    ) -> None:
        fixes = tmp_path / "fix.txt"
        fixes.write_text("teh -> the\n", encoding="utf-8")
        ass = tmp_path / "c.ass"
        call("cards", str(words_file), "--out", str(ass), "--corrections", str(fixes))
        voice = tmp_path / "voice.wav"
        voice.write_bytes(b"x")
        assert call("check", str(ass), "--audio", str(voice), "--corrections", str(fixes))[0] == 0

    def test_a_words_file_of_another_kind_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "w.json"
        path.write_text("[]", encoding="utf-8")
        status, _, err = call("cards", str(path), "--out", str(tmp_path / "c.ass"))
        assert status == 1
        assert "ffkit-words/1" in err

    def test_the_doctor_names_the_device_and_the_fix(
        self, fake: FakeWhisper, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(transcribing, "cuda_device_count", lambda: 1)
        monkeypatch.setattr(transcribing, "cuda_library_loads", lambda name="": False)
        monkeypatch.setattr("importlib.metadata.version", lambda name: "9.9")
        monkeypatch.setattr(captionrun, "_cublas_hints", lambda: [])
        status, out, _ = call("doctor")
        assert status == 0
        assert "device: cpu (int8)" in out
        assert "libcublas.so.12" in out
        assert "CUDA 12 cuBLAS" in out

    def test_the_words_file_loads_back(self, words_file: Path) -> None:
        words, header = load_words(words_file)
        assert len(words) == 4
        assert header["device"] == "cpu"
