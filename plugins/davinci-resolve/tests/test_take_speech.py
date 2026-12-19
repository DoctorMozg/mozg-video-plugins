"""Speech in a generated take whose sound plays as ambience: invented by the generator, or the
scripted line the take already speaks while a voice stem says it again."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from dvrkit.manifest import ManifestChecker
from dvrkit.take_speech import (
    SPEECH_DOUBLED,
    SPEECH_IN_TAKE,
    SPEECH_MIN_S,
    ScriptedLine,
    SileroVoice,
    TakeSpeechFinder,
    TakeToHear,
    VoiceDetector,
)
from dvrkit.transcribe_check import SpeechCheck
from manifest_docs import Doc, exported_lipsync_stem, fake_sha256, manifest, shot
from media_files import requires_ffmpeg
from test_transcribe_check import FakeEars, Rig, voice_over

LINE = "Lamp first. Then the log."
INVENTED = "Heidlich deutsch him das kalte, das wohl im diadach"


class FakeVoice:
    """Gives the spans of voice per file name and notes the windows it was asked about."""

    def __init__(self, spans: dict[str, list[tuple[float, float]]] | None = None) -> None:
        self.found = spans or {}
        self.asked: list[tuple[str, tuple[float, float] | None]] = []

    def spans(self, media: Path, window: tuple[float, float] | None) -> list[tuple[float, float]]:
        self.asked.append((media.name, window))
        return self.found.get(media.name, [])


class TakeEars(FakeEars):
    """Hears a stem file as the scripted line and a take as whatever `default` says."""

    def hear(self, media: Path, window: tuple[float, float] | None, language: str) -> str:
        if media.suffix == ".wav":
            self.asked.append((media.name, window, language))
            return self.said.get(media.name, LINE)
        return super().hear(media, window, language)


def ambience(shot_id: str = "s", order: int = 1, /, **fields: object) -> Doc:
    """A bound generated take of 4 s whose sound plays as ambience."""
    base: Doc = {
        "status": "ok",
        "file": f"takes/{shot_id}.mp4",
        "sha256": fake_sha256("1"),
        "audio_content": "ambience",
    }
    return shot(shot_id, order, **{**base, **fields})


def narration(text: str = LINE, shot_id: str = "s") -> Doc:
    return voice_over("narration", shot_id, voice={"text": text})


class SpeechRig(Rig):
    def __init__(self, folder: Path, voice: FakeVoice) -> None:
        super().__init__(folder)
        self.voice = voice
        self.ears = TakeEars()

    def check(self, document: Doc) -> SpeechCheck:
        self.write(document)
        voice: VoiceDetector = self.voice
        return SpeechCheck(ManifestChecker.bundled(), self.make_ears, "en", None, lambda: voice)

    def listen(self, document: Doc) -> list[str]:
        """Runs the check and gives the codes of the records on the first shot."""
        self.last = self.check(document).run(self.manifest, self.out)
        return [str(record["code"]) for record in self.qc()]


def rig_for(folder: Path, spans: dict[str, list[tuple[float, float]]] | None = None) -> SpeechRig:
    return SpeechRig(folder, FakeVoice(spans))


class TestSpeechTheGeneratorMadeUp:
    def test_speech_in_an_ambience_take_is_a_record_with_the_seconds_and_the_words(
        self, tmp_path: Path
    ) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(1.78, 6.96)]})
        rig.ears.default = INVENTED

        codes = rig.listen(manifest([ambience()]))

        assert codes == [SPEECH_IN_TAKE]
        record = rig.qc()[0]
        assert (record["category"], record["severity"], record["source"]) == (
            "speech",
            "issue",
            "check",
        )
        evidence = str(record["evidence"])
        assert "1.78-6.96 s" in evidence
        assert "ambience" in evidence
        assert f"heard: {INVENTED}" in evidence
        assert "demucs" in evidence
        assert "no-vocals" in evidence
        assert not ManifestChecker.bundled().check_document(rig.written()).failed
        assert rig.last.passed is False
        assert [item.take.shot_id for item in rig.last.takes] == ["s"]

    def test_a_silent_take_costs_no_model(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path)

        codes = rig.listen(manifest([ambience()]))

        assert (codes, rig.ears_made, rig.last.passed) == ([], 0, True)

    def test_voice_activity_under_the_bar_is_no_speech_and_costs_no_model(
        self, tmp_path: Path
    ) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(1.0, 1.0 + SPEECH_MIN_S - 0.1)]})

        assert rig.listen(manifest([ambience()])) == []
        assert rig.ears_made == 0

    def test_a_voice_the_model_reads_no_words_into_is_no_speech(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.0, 3.0)]})
        rig.ears.default = "Thanks."

        assert rig.listen(manifest([ambience()])) == []

    def test_only_the_seconds_of_the_take_that_play_are_listened_to(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path)
        window: Doc = {"in_s": 2.0, "out_s": 5.0, "planned_s": 3}

        rig.listen(manifest([ambience(**window)]))

        assert rig.voice.asked == [("s.mp4", (2.0, 5.0))]

    @pytest.mark.parametrize("content", ["ambience", "sync_sfx"])
    def test_ambience_and_effects_takes_are_both_listened_to(
        self, tmp_path: Path, content: str
    ) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.5, 3.0)]})
        rig.ears.default = INVENTED

        assert rig.listen(manifest([ambience(audio_content=content)])) == [SPEECH_IN_TAKE]


class TestATakeNobodyHears:
    def test_a_take_meant_to_speak_is_not_listened_to(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.5, 3.0)]})

        assert rig.listen(manifest([ambience(audio_content="speech_lipsync")])) == []
        assert rig.voice.asked == []

    def test_a_take_whose_sound_is_muted_is_not_listened_to(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.5, 3.0)]})

        assert rig.listen(manifest([ambience(audio_content="none")])) == []
        assert rig.voice.asked == []

    def test_a_take_that_is_not_made_yet_is_not_listened_to(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.5, 3.0)]})

        assert rig.listen(manifest([shot("s", 1, audio_content="ambience")])) == []
        assert rig.voice.asked == []

    def test_an_insert_that_plays_under_the_main_line_is_not_listened_to(
        self, tmp_path: Path
    ) -> None:
        rig = rig_for(tmp_path, {"i.mp4": [(0.0, 1.0)]})
        insert = ambience("i", 2, insert_over="s", at_s=0, insert_sound="under", planned_s=1)

        rig.listen(manifest([ambience(), insert]))

        assert [name for name, _ in rig.voice.asked] == ["s.mp4"]


class TestALineTheTakeAlreadySpeaks:
    def test_a_stem_saying_what_the_take_says_is_a_doubled_line_with_the_route(
        self, tmp_path: Path
    ) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(2.7, 5.62)]})
        rig.ears.said = {"s.mp4": "Lamp first, then the log."}

        codes = rig.listen(manifest([ambience()], [narration()]))

        assert codes == [SPEECH_DOUBLED]
        evidence = str(rig.qc()[0]["evidence"])
        assert "stem narration" in evidence
        assert "2.70-5.62 s" in evidence
        assert "speech onset, 2.70 s into the shot" in evidence
        assert "demucs" in evidence

    def test_the_onset_is_counted_from_the_start_of_the_window_that_plays(
        self, tmp_path: Path
    ) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(3.5, 5.0)]})
        rig.ears.default = LINE
        window: Doc = {"in_s": 2.0, "out_s": 6.0, "planned_s": 4}

        rig.listen(manifest([ambience(**window)], [narration()]))

        assert "1.50 s into the shot" in str(rig.qc()[0]["evidence"])

    def test_a_stem_saying_something_else_leaves_the_speech_invented(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.0, 6.5)]})
        rig.ears.default = INVENTED

        text = "Lamp lit at dusk. Wind from the west. Ask Ada how many stairs."
        rig.ears.said = {"narration.wav": text}
        codes = rig.listen(manifest([ambience()], [narration(text)]))

        assert codes == [SPEECH_IN_TAKE]

    def test_a_line_of_two_words_is_doubled_only_when_both_are_spoken(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.2, 2.1)]})
        rig.ears.default = "Lamp first."
        both = rig.listen(manifest([ambience()], [narration("Lamp first.")]))
        other = rig_for(tmp_path / "other", {"s.mp4": [(0.2, 2.1)]})
        (tmp_path / "other").mkdir()
        other.ears.default = "Lamp out."

        half = other.listen(manifest([ambience()], [narration("Lamp first.")]))

        assert (both, half) == ([SPEECH_DOUBLED], [SPEECH_IN_TAKE])

    @pytest.mark.parametrize(("heard", "code"), [(3, SPEECH_DOUBLED), (2, SPEECH_IN_TAKE)])
    def test_a_longer_line_needs_most_of_its_words_in_the_take(
        self, tmp_path: Path, heard: int, code: str
    ) -> None:
        text = "one two three four five"
        rig = rig_for(tmp_path, {"s.mp4": [(0.0, 3.0)]})
        rig.ears.default = " ".join(text.split()[:heard] + ["extra"] * (5 - heard))
        rig.ears.said = {"narration.wav": text}

        assert rig.listen(manifest([ambience()], [narration(text)])) == [code]

    def test_the_lip_sync_stem_of_a_take_is_no_doubled_line(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.0, 3.0)]})
        rig.ears.default = LINE
        line = exported_lipsync_stem("line_s", "s", voice={"text": LINE})

        assert rig.listen(manifest([ambience()], [line])) == [SPEECH_IN_TAKE]

    def test_the_model_is_loaded_once_for_the_lines_and_the_takes(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.0, 3.0)]})
        rig.ears.default = LINE

        rig.listen(manifest([ambience()], [narration()]))

        assert rig.ears_made == 1


class TestAnEarlierRun:
    def test_its_open_record_is_replaced_and_a_decided_one_stays(self, tmp_path: Path) -> None:
        rig = rig_for(tmp_path, {"s.mp4": [(0.0, 3.0)]})
        rig.ears.default = INVENTED
        rig.listen(manifest([ambience()]))
        first = rig.written()
        rig.out.unlink()

        rig.write(first)
        rig.listen(first)

        assert [record["code"] for record in rig.qc()] == [SPEECH_IN_TAKE]


class TestFinderAlone:
    def test_the_stems_are_matched_to_the_take_of_their_own_shot(self) -> None:
        voice = FakeVoice({"a.mp4": [(0.0, 3.0)], "b.mp4": [(0.0, 3.0)]})
        ears = FakeEars(default=LINE)
        finder = TakeSpeechFinder(voice, lambda: ears)
        takes = [
            TakeToHear("a", "ambience", Path("a.mp4"), None),
            TakeToHear("b", "ambience", Path("b.mp4"), None),
        ]
        found = finder.find(takes, {"a": [ScriptedLine("n", LINE)]}, "en")

        assert [(item.take.shot_id, item.code) for item in found] == [
            ("a", SPEECH_DOUBLED),
            ("b", SPEECH_IN_TAKE),
        ]


def _has_flite() -> bool:
    if shutil.which("ffmpeg") is None:
        return False
    listed = subprocess.run(
        ["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, check=False
    )
    return " flite " in listed.stdout


@pytest.mark.skipif(not _has_flite(), reason="this ffmpeg has no flite filter to synthesise speech")
@requires_ffmpeg
@pytest.mark.live_ml
class TestTheRealVoiceActivityModel:
    @pytest.fixture(scope="class")
    def clips(self, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
        folder = tmp_path_factory.mktemp("voice")
        speech = folder / "speech.wav"
        noise = folder / "noise.wav"
        mixed = folder / "mixed.wav"

        def ffmpeg(*args: str) -> None:
            subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *args], check=True)

        ffmpeg("-f", "lavfi", "-i", "flite=text='Lamp first. Then the log.':voice=slt", str(speech))
        ffmpeg("-f", "lavfi", "-i", "anoisesrc=d=6:c=pink:a=0.05", str(noise))
        ffmpeg(
            *("-f", "lavfi", "-i", "anoisesrc=d=6:c=pink:a=0.05", "-i", str(speech)),
            *("-filter_complex", "[1:a]adelay=2000|2000[s];[0:a][s]amix=inputs=2:normalize=0"),
            str(mixed),
        )
        return {"noise": noise, "mixed": mixed}

    def test_noise_alone_holds_no_voice(self, clips: dict[str, Path]) -> None:
        assert SileroVoice().spans(clips["noise"], None) == []

    def test_speech_over_noise_is_found_where_it_starts(self, clips: dict[str, Path]) -> None:
        ((start, end),) = SileroVoice().spans(clips["mixed"], None)

        assert 1.5 < start < 2.2
        assert end - start > SPEECH_MIN_S

    def test_a_window_before_the_speech_holds_none(self, clips: dict[str, Path]) -> None:
        assert SileroVoice().spans(clips["mixed"], (0.0, 1.5)) == []

    def test_times_stay_seconds_of_the_whole_file_when_a_window_is_listened_to(
        self, clips: dict[str, Path]
    ) -> None:
        (whole,) = SileroVoice().spans(clips["mixed"], None)
        (cut,) = SileroVoice().spans(clips["mixed"], (3.0, 6.0))

        assert cut[0] >= 3.0
        assert cut[1] == pytest.approx(whole[1], abs=0.1)
