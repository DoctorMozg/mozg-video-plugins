"""`dvr-voice`: which lines of a manifest meet which reference, and what is reported."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from dvrkit.manifest import ManifestChecker
from dvrkit.transcribe_check import CheckRefused
from dvrkit.vocals import RATE
from dvrkit.voice_check import SEPARATED_TAKE, TAKE, VOICE_FILE, VoiceCheck, VoiceOutcome
from dvrkit.voice_embedding import NoSpeechError, Speech, Window
from dvrkit.voice_identity import SIMILARITY_MIN, VOICE_DRIFT, VoiceJudge
from manifest_docs import Doc, exported_lipsync_stem, fake_sha256, manifest, shot, stem
from test_voice_identity import ANNA, OTHER, FakeVoices

LINE = "We leave the harbour at dawn, all of us together."


def take(shot_id: str = "b", **fields: object) -> Doc:
    """A bound take of 4 s that plays ambience, so no lip-sync line is owed to it."""
    base: Doc = {
        "status": "ok",
        "file": f"takes/{shot_id}.mp4",
        "sha256": fake_sha256("1"),
        "audio_content": "ambience",
    }
    return shot(shot_id, 1, **{**base, **fields})


def voice_over(stem_id: str = "vo1", speaker: str | None = "anna", **fields: object) -> Doc:
    """A made voice-over line of a speaker, laid over the shot b."""
    voice: Doc = {"text": LINE}
    if speaker is not None:
        voice["speaker_id"] = speaker
    base: Doc = {
        "status": "ok",
        "file": f"audio/{stem_id}.wav",
        "sha256": fake_sha256("2"),
        "shot_id": "b",
        "voice": voice,
    }
    return stem(stem_id, **{**base, **fields})


def lip_take() -> Doc:
    """A bound take of 4 s that speaks a line against its lips."""
    return take(audio_content="speech_lipsync")


def lip_line(speaker: str = "anna") -> Doc:
    """A lip-sync line of the take b as exported: its voice stem planned, with no file."""
    return exported_lipsync_stem("line_b", "b", voice={"text": LINE, "speaker_id": speaker})


class FakeSeparation:
    """Gives a second of stereo and notes the windows it was asked to separate."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, Window | None]] = []

    def vocal(self, media: Path, window: Window | None) -> np.ndarray:
        self.asked.append((media.name, window))
        return np.zeros((RATE, 2), dtype=np.float32)


class Rig:
    """One manifest in a folder, a fake model and the files the fake model knows."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.manifest = folder / "manifest.json"
        self.out = folder / "voice.json"
        self.separation = FakeSeparation()
        self.judges_made = 0
        self.files = {
            "ref.wav": (ANNA, 6.0),
            "ref_bo.wav": (OTHER, 6.0),
            "vo1.wav": (ANNA, 5.0),
            "b.mp4": (ANNA, 5.0),
            "voice-0.wav": (ANNA, 5.0),
        }

    def make_judge(self) -> VoiceJudge:
        self.judges_made += 1
        voices = FakeVoices(self.files)
        self.voices = voices
        return VoiceJudge(voices, voices)

    def run(
        self,
        document: Doc,
        references: dict[str, list[str]] | None = None,
        separate: bool = False,
    ) -> VoiceOutcome:
        self.manifest.write_text(json.dumps(document), encoding="utf-8")
        wanted = references if references is not None else {"anna": ["ref.wav"]}
        paths = {name: [Path(file) for file in files] for name, files in wanted.items()}
        made = (lambda: self.separation) if separate else None
        check = VoiceCheck(ManifestChecker.bundled(), self.make_judge, made)
        return check.run(self.manifest, paths, self.out)

    def written(self) -> dict[str, Any]:
        report: dict[str, Any] = json.loads(self.out.read_text(encoding="utf-8"))
        return report


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


class TestWhichLinesAreCompared:
    def test_a_voice_over_in_its_speakers_voice_passes(self, rig: Rig) -> None:
        outcome = rig.run(manifest([take()], [voice_over()]))

        (result,) = outcome.results
        assert (result.speaker, result.source, result.score.code) == ("anna", VOICE_FILE, None)
        assert outcome.drifting == ()

    def test_a_voice_over_in_another_voice_is_a_voice_drift(self, rig: Rig) -> None:
        rig.files["vo1.wav"] = (OTHER, 5.0)

        outcome = rig.run(manifest([take()], [voice_over()]))

        (drifting,) = outcome.drifting
        assert drifting.score.code == VOICE_DRIFT
        assert drifting.score.similarity < SIMILARITY_MIN
        (line,) = rig.written()["lines"]
        assert (line["finding"], line["confidence"]) == (VOICE_DRIFT, "ok")

    def test_each_line_is_compared_with_its_own_speakers_reference(self, rig: Rig) -> None:
        rig.files["vo2.wav"] = (OTHER, 5.0)
        stems = [voice_over(), voice_over("vo2", "bo")]

        outcome = rig.run(manifest([take()], stems), {"anna": ["ref.wav"], "bo": ["ref_bo.wav"]})

        assert [(r.stem_id, r.score.code) for r in outcome.results] == [
            ("vo1", None),
            ("vo2", None),
        ]

    def test_a_lip_sync_take_is_compared_as_it_plays_without_a_separator(self, rig: Rig) -> None:
        outcome = rig.run(manifest([lip_take()], [lip_line()]))

        (result,) = outcome.results
        assert (result.source, result.score.code) == (TAKE, None)
        assert rig.voices.asked[-1] == ("b.mp4", (0.0, 4.0))

    def test_a_lip_sync_take_is_separated_first_when_asked(self, rig: Rig) -> None:
        outcome = rig.run(manifest([lip_take()], [lip_line()]), separate=True)

        (result,) = outcome.results
        assert result.source == SEPARATED_TAKE
        assert rig.separation.asked == [("b.mp4", (0.0, 4.0))]
        assert rig.voices.asked[-1][0] == "voice-0.wav"

    def test_a_voice_over_is_never_separated(self, rig: Rig) -> None:
        rig.run(manifest([take()], [voice_over()]), separate=True)

        assert rig.separation.asked == []


class TestWhatIsLeftOut:
    def test_a_line_without_a_speaker_is_named_and_not_compared(self, rig: Rig) -> None:
        outcome = rig.run(manifest([take()], [voice_over(speaker=None)]))

        assert outcome.results == ()
        assert [(n.subject, n.reason) for n in outcome.not_checked] == [
            ("stem vo1", "names no speaker_id")
        ]

    def test_a_speaker_without_a_reference_is_named(self, rig: Rig) -> None:
        outcome = rig.run(manifest([take()], [voice_over(speaker="bo")]))

        assert outcome.results == ()
        assert outcome.not_checked[0].reason == "has no reference line for speaker bo"

    def test_the_model_is_not_loaded_when_there_is_nothing_to_compare(self, rig: Rig) -> None:
        rig.run(manifest([take()], [voice_over(speaker=None)]))

        assert rig.judges_made == 0
        assert rig.written()["references"] == []

    def test_a_planned_voice_over_has_no_file_to_hear(self, rig: Rig) -> None:
        planned = stem("vo1", shot_id="b", voice={"text": LINE, "speaker_id": "anna"})

        outcome = rig.run(manifest([take()], [planned]))

        assert outcome.results == ()
        assert "has no file to hear" in outcome.not_checked[0].reason

    def test_a_file_with_no_speech_is_not_checked_and_the_rest_still_are(self, rig: Rig) -> None:
        class Silent(FakeVoices):
            def speech(self, media: Path, window: Window | None = None) -> Speech:
                if media.name == "vo2.wav":
                    raise NoSpeechError(f"{media} holds no speech")
                return super().speech(media, window)

        rig.files["vo2.wav"] = (ANNA, 5.0)
        stems = [voice_over("vo2"), voice_over("vo1")]
        rig.manifest.write_text(json.dumps(manifest([take()], stems)), encoding="utf-8")
        voices = Silent(rig.files)
        check = VoiceCheck(ManifestChecker.bundled(), lambda: VoiceJudge(voices, voices))

        outcome = check.run(rig.manifest, {"anna": [Path("ref.wav")]}, rig.out)

        assert [r.stem_id for r in outcome.results] == ["vo1"]
        assert outcome.not_checked[0].subject == "stem vo2"
        assert "holds no speech" in outcome.not_checked[0].reason

    def test_a_short_line_is_listed_with_low_confidence_and_no_finding(self, rig: Rig) -> None:
        rig.files["vo1.wav"] = (OTHER, 1.5)

        outcome = rig.run(manifest([take()], [voice_over()]))

        assert outcome.drifting == ()
        (line,) = rig.written()["lines"]
        assert (line["confidence"], line["finding"]) == ("low", None)


class TestRefusals:
    def test_a_manifest_that_fails_its_checks_is_refused_before_any_model_loads(
        self, rig: Rig
    ) -> None:
        broken = manifest([take()], [voice_over()])
        broken["shots"] = []

        with pytest.raises(CheckRefused, match="fails its checks"):
            rig.run(broken)

        assert rig.judges_made == 0
        assert not rig.out.exists()

    def test_a_report_is_never_written_over_a_file(self, rig: Rig) -> None:
        rig.out.write_text("mine", encoding="utf-8")

        with pytest.raises(FileExistsError):
            rig.run(manifest([take()], [voice_over()]))

        assert rig.out.read_text(encoding="utf-8") == "mine"


def test_the_report_carries_the_bar_and_the_references(rig: Rig) -> None:
    rig.run(manifest([take()], [voice_over()]))

    report = rig.written()
    assert report["threshold"] == SIMILARITY_MIN
    (reference,) = report["references"]
    assert (reference["speaker"], reference["files"]) == ("anna", ["ref.wav"])
