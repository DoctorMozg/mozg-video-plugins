"""The voice-identity judge: references, scores, the bar and the weak-evidence case."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from dvrkit.voice_embedding import RATE, Speech, Vector, Window, centroid, cosine, unit
from dvrkit.voice_identity import (
    LOW_CONFIDENCE_S,
    MAX_REFERENCES,
    SIMILARITY_MIN,
    VOICE_DRIFT,
    VoiceJudge,
    VoiceScore,
)


class FakeVoices:
    """Stands in for the trimmer and the model: a file name is a direction and a length in seconds.

    The speech it returns is that many seconds of zeros whose first sample carries the file's
    number, which the embedder turns back into the direction."""

    def __init__(self, files: dict[str, tuple[Vector, float]]) -> None:
        self.files = files
        self.asked: list[tuple[str, Window | None]] = []

    def speech(self, media: Path, window: Window | None = None) -> Speech:
        self.asked.append((media.name, window))
        _, seconds = self.files[media.name]
        samples = np.zeros(round(seconds * RATE), dtype=np.float32)
        samples[0] = list(self.files).index(media.name)
        return samples

    def embed(self, speech: Speech) -> Vector:
        name = list(self.files)[int(speech[0])]
        return self.files[name][0]


def direction(*parts: float) -> Vector:
    return unit(np.array(parts, dtype=np.float32))


ANNA = direction(1.0, 0.1, 0.0)
OTHER = direction(0.0, 0.2, 1.0)


def judge_of(
    files: dict[str, tuple[Vector, float]], threshold: float = SIMILARITY_MIN
) -> tuple[VoiceJudge, FakeVoices]:
    voices = FakeVoices(files)
    return VoiceJudge(voices, voices, threshold), voices


class TestScore:
    def test_a_line_in_the_reference_direction_is_the_same_voice(self) -> None:
        judge, _ = judge_of({"ref.wav": (ANNA, 6.0), "line.wav": (direction(1.0, 0.2, 0.1), 5.0)})
        reference = judge.reference("anna", [Path("ref.wav")])
        score = judge.score(reference, Path("line.wav"))
        assert score.similarity > 0.95
        assert score.code is None

    def test_a_line_in_another_direction_drifts(self) -> None:
        judge, _ = judge_of({"ref.wav": (ANNA, 6.0), "line.wav": (OTHER, 5.0)})
        score = judge.score(judge.reference("anna", [Path("ref.wav")]), Path("line.wav"))
        assert score.similarity < SIMILARITY_MIN
        assert score.code == VOICE_DRIFT

    def test_a_short_line_is_scored_but_never_judged(self) -> None:
        short = LOW_CONFIDENCE_S - 0.5
        judge, _ = judge_of({"ref.wav": (ANNA, 6.0), "line.wav": (OTHER, short)})
        score = judge.score(judge.reference("anna", [Path("ref.wav")]), Path("line.wav"))
        assert score.similarity < SIMILARITY_MIN
        assert score.low_confidence
        assert score.code is None
        assert score.speech_s == pytest.approx(short)

    def test_the_bar_is_inclusive(self) -> None:
        assert VoiceScore(0.45, 5.0, threshold=0.45).code is None
        assert VoiceScore(0.44, 5.0, threshold=0.45).code == VOICE_DRIFT

    def test_the_window_reaches_the_trimmer(self) -> None:
        judge, voices = judge_of({"ref.wav": (ANNA, 6.0), "take.mp4": (ANNA, 5.0)})
        judge.score(judge.reference("anna", [Path("ref.wav")]), Path("take.mp4"), (1.0, 3.0))
        assert voices.asked[-1] == ("take.mp4", (1.0, 3.0))


class TestReference:
    def test_it_is_the_centroid_of_its_lines(self) -> None:
        first, second = direction(1.0, 0.0, 0.0), direction(0.0, 1.0, 0.0)
        judge, _ = judge_of({"a.wav": (first, 5.0), "b.wav": (second, 5.0)})
        reference = judge.reference("anna", [Path("a.wav"), Path("b.wav")])
        assert cosine(reference.vector, centroid([first, second])) == pytest.approx(1.0)
        assert reference.speech_s == (5.0, 5.0)

    def test_lines_past_the_cap_are_left_out_and_said_so(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        names = [f"r{n}.wav" for n in range(MAX_REFERENCES + 2)]
        judge, voices = judge_of({name: (ANNA, 5.0) for name in names})
        with caplog.at_level("WARNING", logger="dvrkit.voice_identity"):
            reference = judge.reference("anna", [Path(name) for name in names])
        assert [path.name for path in reference.files] == names[:MAX_REFERENCES]
        assert len(voices.asked) == MAX_REFERENCES
        assert f"first {MAX_REFERENCES} are used" in caplog.text

    def test_short_references_are_flagged_as_a_weak_anchor(self) -> None:
        judge, _ = judge_of({"a.wav": (ANNA, 1.0)})
        assert judge.reference("anna", [Path("a.wav")]).short

    @pytest.mark.parametrize(("speaker", "files"), [("", ["a.wav"]), ("anna", [])])
    def test_a_reference_needs_a_speaker_and_a_line(self, speaker: str, files: list[str]) -> None:
        judge, _ = judge_of({"a.wav": (ANNA, 5.0)})
        with pytest.raises(ValueError, match=r"speaker|reference line"):
            judge.reference(speaker, [Path(name) for name in files])


def test_a_threshold_outside_a_cosine_is_refused() -> None:
    voices = FakeVoices({})
    with pytest.raises(ValueError, match="threshold must be a cosine"):
        VoiceJudge(voices, voices, 1.5)


class TestVectors:
    def test_unit_scales_to_length_one(self) -> None:
        scaled = unit(np.array([3.0, 4.0], dtype=np.float32))
        assert float(np.linalg.norm(scaled)) == pytest.approx(1.0)

    def test_a_zero_vector_has_no_direction(self) -> None:
        with pytest.raises(ValueError, match="zero vector"):
            unit(np.zeros(3, dtype=np.float32))

    def test_cosine_ignores_length(self) -> None:
        vector = np.array([1.0, 2.0, 3.0], dtype=np.float32)
        assert cosine(vector, vector * 7) == pytest.approx(1.0)

    def test_a_centroid_of_nothing_is_refused(self) -> None:
        with pytest.raises(ValueError, match="at least one"):
            centroid([])
