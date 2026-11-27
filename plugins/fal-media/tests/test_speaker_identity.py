"""Whose voice speaks in a take: the speech read, each case that cannot tell, the replay."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import pytest
from fake_speaker import (
    LIVE_SPEAKER_METHOD,
    LIVE_SPEAKER_SIMILARITY,
    Samples,
    level,
    live_speaker_models,
)
from falkit.audio_envelope import WINDOW
from falkit.fetch_process import SubprocessRunner
from falkit.speaker_identity import (
    MIN_SPEECH_S,
    SpeakerIdentity,
    SpeakerReading,
    Speaking,
    VoiceLine,
    speech_of,
)
from falkit.speaker_models import SpeakerModels

TAKE_SHA = "a" * 64
SAME_VOICE = LIVE_SPEAKER_SIMILARITY[frozenset({"A1", "A2"})]


def windows(samples: bytes) -> int:
    return len(samples) // (2 * WINDOW)


def never() -> SpeakerModels:
    raise AssertionError("the speaker model was loaded where nothing could be read")


class Rig:
    def __init__(self, tmp_path: Path, sounds: Samples) -> None:
        self.take = tmp_path / "take.mp4"
        self.take.write_bytes(b"the take")
        self.voice = tmp_path / "voice.mp3"
        self.voice.write_bytes(b"the voice line")
        self.voice_sha = hashlib.sha256(b"the voice line").hexdigest()
        self.sounds = sounds

    def identity(self, models: Callable[[], SpeakerModels] | None = None) -> SpeakerIdentity:
        found = models or (lambda: live_speaker_models({TAKE_SHA: "A1", self.voice_sha: "A2"}))
        return SpeakerIdentity(found, SubprocessRunner(), self.sounds)

    def line(self, **changes: object) -> VoiceLine:
        return VoiceLine("@ref:voice", self.voice, **changes)  # type: ignore[arg-type]


@pytest.fixture
def speech() -> Samples:
    return Samples({"take.mp4": level(8000, 5.0), "voice.mp3": level(4000, 6.0)})


class TestTheSpeechRead:
    def test_windows_far_under_the_loud_voice_are_left_out(self) -> None:
        loud, pause = level(8000, 1.0), level(200, 0.5)
        found = speech_of(loud + pause + loud, TAKE_SHA)
        assert found is not None
        assert found.samples == loud + loud
        assert found.sha256 == TAKE_SHA

    def test_windows_within_26_db_of_it_stay(self) -> None:
        loud, quieter = level(8000, 1.0), level(500, 0.5)
        found = speech_of(loud + quieter, TAKE_SHA)
        assert found is not None
        assert windows(found.samples) == 150

    def test_a_quiet_recording_still_stops_at_minus_50_dbfs(self) -> None:
        voice, hiss = level(400, 1.0), level(40, 1.0)
        found = speech_of(voice + hiss, TAKE_SHA)
        assert found is not None
        assert windows(found.samples) == 100

    def test_silence_holds_no_speech(self) -> None:
        assert speech_of(level(0, 1.0), TAKE_SHA) is None
        assert speech_of(b"", TAKE_SHA) is None


class TestOneSpeaker:
    def test_the_take_s_speech_is_compared_with_the_voice_line(
        self, tmp_path: Path, speech: Samples
    ) -> None:
        rig = Rig(tmp_path, speech)
        identity = rig.identity()

        (found,) = identity.read(rig.take, TAKE_SHA, [Speaking("Mara", rig.line())])

        assert found == SpeakerReading("Mara", True, SAME_VOICE, 5.0, rig.voice_sha)
        assert found.as_document() == {
            "person": "Mara",
            "readable": True,
            "similarity": SAME_VOICE,
            "speech_s": 5.0,
            "reference": rig.voice_sha,
        }
        assert identity.method == LIVE_SPEAKER_METHOD

    def test_a_voice_line_cut_from_a_file_is_read_at_its_seconds(
        self, tmp_path: Path, speech: Samples
    ) -> None:
        rig = Rig(tmp_path, speech)

        (found,) = rig.identity().read(
            rig.take, TAKE_SHA, [Speaking("Mara", rig.line(start_s=1.0, length_s=4.0))]
        )

        assert found.readable
        assert ("voice.mp3", 1.0, 4.0) in speech.asked

    def test_another_voice_reads_far_lower(self, tmp_path: Path, speech: Samples) -> None:
        rig = Rig(tmp_path, speech)
        other = rig.identity(lambda: live_speaker_models({TAKE_SHA: "B1", rig.voice_sha: "A2"}))

        (found,) = other.read(rig.take, TAKE_SHA, [Speaking("Mara", rig.line())])

        assert found.similarity == LIVE_SPEAKER_SIMILARITY[frozenset({"A2", "B1"})]


class TestCannotTell:
    def test_two_speakers_in_one_take(self, tmp_path: Path, speech: Samples) -> None:
        rig = Rig(tmp_path, speech)
        identity = rig.identity(never)

        found = identity.read(
            rig.take, TAKE_SHA, [Speaking("Mara", rig.line()), Speaking("Ilya", None)]
        )

        assert [(each.person, each.readable) for each in found] == [
            ("Mara", False),
            ("Ilya", False),
        ]
        assert (
            found[0].why == "Mara, Ilya speak in one take, and one voice is not told from another"
        )
        assert speech.asked == []
        assert identity.method == ()

    def test_no_voice_line(self, tmp_path: Path, speech: Samples) -> None:
        rig = Rig(tmp_path, speech)

        (found,) = rig.identity(never).read(rig.take, TAKE_SHA, [Speaking("Mara", None)])

        assert found.as_document() == {"person": "Mara", "readable": False}
        assert found.why == "Mara has no voice line"

    def test_a_voice_line_that_is_not_on_disk(self, tmp_path: Path, speech: Samples) -> None:
        rig = Rig(tmp_path, speech)
        line = VoiceLine("@ref:voice", None, problem="voice has no fetched file")

        (found,) = rig.identity(never).read(rig.take, TAKE_SHA, [Speaking("Mara", line)])

        assert found.why == "the voice line @ref:voice is not read: voice has no fetched file"

    def test_under_3_s_of_speech_in_the_take(self, tmp_path: Path) -> None:
        sounds = Samples(
            {"take.mp4": level(8000, 2.5) + level(0, 3.0), "voice.mp3": level(4000, 6.0)}
        )
        rig = Rig(tmp_path, sounds)

        (found,) = rig.identity(never).read(rig.take, TAKE_SHA, [Speaking("Mara", rig.line())])

        assert found.as_document() == {"person": "Mara", "readable": False, "speech_s": 2.5}
        assert found.why == f"the take holds 2.5 s of speech, under the {MIN_SPEECH_S:g} s read"
        assert [name for name, _, _ in sounds.asked] == ["take.mp4"]

    def test_under_3_s_of_speech_in_the_voice_line(self, tmp_path: Path) -> None:
        sounds = Samples({"take.mp4": level(8000, 5.0), "voice.mp3": level(4000, 1.5)})
        rig = Rig(tmp_path, sounds)

        (found,) = rig.identity(never).read(rig.take, TAKE_SHA, [Speaking("Mara", rig.line())])

        assert (found.readable, found.speech_s) == (False, 5.0)
        assert found.why == "the voice line @ref:voice holds 1.5 s of speech, under the 3 s read"

    def test_a_take_without_sound(self, tmp_path: Path) -> None:
        rig = Rig(tmp_path, Samples({"voice.mp3": level(4000, 6.0)}))

        (found,) = rig.identity(never).read(rig.take, TAKE_SHA, [Speaking("Mara", rig.line())])

        assert found.why == "the take's own sound is not read: 'take.mp4' has no sound"

    def test_nobody_speaking_reads_nothing(self, tmp_path: Path, speech: Samples) -> None:
        rig = Rig(tmp_path, speech)
        assert rig.identity(never).read(rig.take, TAKE_SHA, []) == []


class TestTheReading:
    def test_a_readable_reading_carries_all_three_values(self) -> None:
        with pytest.raises(ValueError, match="a readable reading has a similarity"):
            SpeakerReading("Mara", True, 0.5, None, TAKE_SHA)

    def test_one_that_cannot_tell_says_why(self) -> None:
        with pytest.raises(ValueError, match="says why"):
            SpeakerReading("Mara", False)

    def test_a_voice_line_without_a_file_says_why(self) -> None:
        with pytest.raises(ValueError, match="without a file says why"):
            VoiceLine("@ref:voice", None)

    def test_a_similarity_is_a_cosine(self) -> None:
        with pytest.raises(ValueError, match="from -1 to 1"):
            SpeakerReading("Mara", True, 1.2, 4.0, TAKE_SHA)
