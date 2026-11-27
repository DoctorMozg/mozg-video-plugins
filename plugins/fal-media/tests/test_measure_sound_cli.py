"""`falkit measure sound`: which audio is the speech, whose mouth is read, what is kept."""

from __future__ import annotations

import ast
import io
import random
from collections.abc import Callable, Generator, Sequence
from pathlib import Path

from fake_speaker import LIVE_SPEAKER_METHOD, Samples, level, live_speaker_models
from fakes_faces import LIVE_METHOD, LIVE_SIMILARITY, ReplayDetector, TableEmbedder, live_boxes
from fakes_mouth import LIVE_MOUTH_METHOD
from fal_contract_docs import contract_schema, pinned_version
from fal_judge_docs import person, shows, still
from fal_judge_rig import JudgeRig, Laid, digest_of
from fal_media_check_docs import A_SONG
from fal_plan_docs import Json, clip_from, request
from falkit.audio_envelope import ENVELOPE_HZ, AudioError, Envelope
from falkit.cli import build_parser, execute
from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_SETUP
from falkit.config import PLUGIN_ROOT
from falkit.face_frames import ColourFrame
from falkit.face_models import FaceBox, FaceModels
from falkit.fetch_process import ProcessRunner
from falkit.ledger_export_observed import TakeFactsBuilder
from falkit.measure_cli import MeasureCommand, MeasureTools
from falkit.measure_sound import SoundTools
from falkit.metrics_file import read_metrics
from falkit.ml_packages import MissingPackageError
from falkit.mouth_models import Mouth, MouthModels
from falkit.plan_input import REF_PREFIX
from falkit.speaker_identity import SamplesSource
from falkit.speaker_models import SpeakerModels
from jsonschema import Draft202012Validator

MakeJudge = Callable[..., JudgeRig]
FULL_HD, HALF = (1920, 1280), (960, 640)
TAKE, HALF_BOXES = live_boxes(FULL_HD), live_boxes(HALF)
FACES = FaceModels(
    ReplayDetector({FULL_HD: (TAKE["A"], TAKE["B"]), HALF: (HALF_BOXES["A"],)}),
    TableEmbedder(
        {TAKE["A"]: "A1920", TAKE["B"]: "B1920", HALF_BOXES["A"]: "A960"}, LIVE_SIMILARITY
    ),
    LIVE_METHOD,
)
SLICE = "@slice:song.wav:2:8"
TAKE_S, SOUND_LATE_S, MOUTH_LATE_S = 6.0, 0.12, 0.08


def syllables(seconds: float, seed: int) -> list[float]:
    """An envelope of rounded bumps of 80 to 250 ms with pauses between, like speech."""
    chance = random.Random(seed)
    values: list[float] = []
    while len(values) < seconds * ENVELOPE_HZ:
        loud, length = chance.uniform(0.1, 0.6), chance.randint(8, 25)
        values += [loud * (1 - abs(2 * step / (length - 1) - 1)) for step in range(length)]
        values += [0.0] * chance.randint(5, 30)
    return values[: round(seconds * ENVELOPE_HZ)]


SONG = syllables(10.0, seed=21)
# The vocal at the slice's seconds; the take plays it a little late.
SUNG = SONG[200:800]
HEARD = [0.0] * round(SOUND_LATE_S * ENVELOPE_HZ) + SUNG
OTHER = syllables(TAKE_S, seed=22)


def at(values: Sequence[float], seconds: float) -> float:
    place = seconds * ENVELOPE_HZ - 0.5
    low = int(place // 1)
    if low < 0 or low + 1 >= len(values):
        return 0.0
    return values[low] + (values[low + 1] - values[low]) * (place - low)


class Lips:
    """A mouth in each face box, opening with its envelope `late_s` after it."""

    def __init__(self, *faces: tuple[FaceBox, Sequence[float]]) -> None:
        self._faces = faces

    def mouths(self, frame: ColourFrame) -> tuple[Mouth, ...]:
        return tuple(
            Mouth(
                box.x + box.width / 2,
                box.y + box.height * 0.8,
                box.width * 0.4,
                0.8 * at(values, frame.seconds - MOUTH_LATE_S),
            )
            for box, values in self._faces
        )


class Sounds:
    """The envelope of each file by name, cut at the seconds asked; a missing name has no sound."""

    def __init__(self, **by_name: Sequence[float]) -> None:
        self._by_name = {name.replace("_", "."): values for name, values in by_name.items()}
        self.asked: list[tuple[str, float | None, float | None]] = []

    def __call__(
        self, path: Path, runner: ProcessRunner, start_s: float | None, length_s: float | None
    ) -> Envelope:
        self.asked.append((path.name, start_s, length_s))
        if path.name not in self._by_name:
            raise AudioError(f"'{path.name}' has no sound")
        first = round((start_s or 0.0) * ENVELOPE_HZ)
        last = None if length_s is None else first + round(length_s * ENVELOPE_HZ)
        return Envelope(tuple(self._by_name[path.name][first:last]))


def take_frames(path: Path, runner: ProcessRunner) -> Generator[ColourFrame]:
    """The take at full HD, 25 frames a second; nothing reads their pixels."""
    for number in range(round(TAKE_S * 25)):
        yield ColourFrame(round(number * 0.04, 6), *FULL_HD, b"")


def picture_frames(path: Path, runner: ProcessRunner) -> Generator[ColourFrame]:
    """A reference picture holds the left face at half size."""
    yield ColourFrame(0.0, *HALF, bytes(3) * (HALF[0] * HALF[1]))


def no_mediapipe() -> MouthModels:
    raise MissingPackageError("falkit measure sound needs the Python package mediapipe")


def unopened() -> SpeakerModels:
    raise AssertionError("the speaker model was opened where no voice could be read")


Voices = tuple[Callable[[], SpeakerModels], SamplesSource]


class Measured:
    def __init__(
        self,
        rig: JudgeRig,
        lips: Lips,
        sounds: Sounds,
        mouths: Callable[[], MouthModels] | None = None,
        voices: Voices | None = None,
    ) -> None:
        self.rig = rig
        found = mouths or (lambda: MouthModels(lips, LIVE_MOUTH_METHOD))
        sound = SoundTools(found, take_frames, sounds, *(voices or (unopened, Samples({}))))
        tools = MeasureTools(lambda: FACES, picture_frames, sound)
        self.command = MeasureCommand(rig.sources, lambda: rig.journal, tools)

    def run(self, *extra: str, step: str = "shot") -> tuple[int, str, str]:
        argv = ["measure", "sound", str(self.rig.plan_path), "--step", step, *extra]
        args = build_parser([self.command]).parse_args(argv)
        out, err = io.StringIO(), io.StringIO()
        status = execute(self.command, args, out, err)
        return status, out.getvalue(), err.getvalue()

    def kept(self) -> Json:
        take = self.rig.files["shot#1"]
        found = read_metrics(take, digest_of(take.read_bytes()))
        assert found is not None
        return found


def film(make_judge: MakeJudge, *people: Json, **audio: str) -> JudgeRig:
    shot = clip_from("sheet", shows=shows(people=list(people)))
    shot["input"] |= audio  # type: ignore[operator]
    rig = make_judge(still("sheet", shows=shows(people=[person()])), shot)
    (rig.folder / "song.wav").write_bytes(b"not read: the sound is a fake")
    rig.answers["song.wav"] = A_SONG
    # A slice has no request hash before its upload; the journal names the call that sent it.
    rig.uploaded[SLICE] = "https://v3.fal.media/files/up/song-slice.wav"
    rig.lay(Laid("sheet"), Laid("shot", kind="video"))
    rig.journal_fetch("shot")
    return rig


def mara(**changes: object) -> Json:
    return person("Mara", references=[f"{REF_PREFIX}sheet"], **changes)


def voiced(make_judge: MakeJudge, *people: Json) -> JudgeRig:
    """A take whose speaker's voice line is the fetched file of another request."""
    shot = clip_from("sheet", shows=shows(people=list(people)))
    shot["depends_on"] = ["sheet", "voice"]
    voice = request(id="voice", kind="speech", endpoint="fal-ai/elevenlabs/tts/eleven-v3")
    voice["input"] = {"text": "Over here, all of you, before the light goes."}
    rig = make_judge(still("sheet", shows=shows(people=[person()])), voice, shot)
    rig.lay(Laid("sheet"), Laid("voice", kind="sound"), Laid("shot", kind="video"))
    return rig


# A 2.4 s line, and the take that plays it from its start and is silent after.
LINE = SUNG[:240]
PLAYED = LINE + [0.0] * (round(TAKE_S * ENVELOPE_HZ) - len(LINE))


def voiced_line(make_judge: MakeJudge) -> JudgeRig:
    """A take lip-synced to the fetched file of a voice request, given as its audio."""
    shot = clip_from("sheet", shows=shows(people=[mara(speaks=True)]))
    shot["input"] |= {"audio_url": f"{REF_PREFIX}voice"}  # type: ignore[operator]
    shot["depends_on"] = ["sheet", "voice"]
    voice = request(id="voice", kind="speech", endpoint="fal-ai/elevenlabs/tts/eleven-v3")
    voice["input"] = {"text": "Over here."}
    rig = make_judge(still("sheet", shows=shows(people=[person()])), voice, shot)
    rig.lay(Laid("sheet"), Laid("voice", kind="sound"), Laid("shot", kind="video"))
    return rig


def sha_of(rig: JudgeRig, call: str) -> str:
    return digest_of(rig.files[call].read_bytes())


def replayed(rig: JudgeRig, take: bytes, line: bytes) -> Voices:
    """The take as one reading of the poem and the voice line as the same reader's other one."""
    clips = {sha_of(rig, "shot#1"): "A1", sha_of(rig, "voice#1"): "A2"}
    samples = Samples({"shot-t1.mp4": take, "voice-t1.mp4": line})
    return lambda: live_speaker_models(clips), samples


def metrics_errors(contract: str, name: str, document: object) -> list[str]:
    defs = contract_schema(contract)["$defs"]
    fits = Draft202012Validator({"$defs": defs, "$ref": f"#/$defs/{name}"})
    return [error.message for error in fits.iter_errors(document)]


class TestTheSpeech:
    def test_the_pinned_slice_is_the_speech_and_the_take_s_sound_follows_it(
        self, make_judge: MakeJudge
    ) -> None:
        rig = film(make_judge, mara(speaks=True), target_audio_url=SLICE)
        sounds = Sounds(song_wav=SONG, **{"shot-t1_mp4": HEARD})
        measured = Measured(rig, Lips((TAKE["A"], SUNG)), sounds)

        status, out, err = measured.run()

        assert (status, err) == (EXIT_OK, "")
        assert ("song.wav", 2.0, 6.0) in sounds.asked
        kept = measured.kept()
        assert kept["audio_follow"] == {"readable": True, "peak": 1.0, "lag_s": SOUND_LATE_S}
        lip = kept["lip_offset"]
        assert isinstance(lip, dict)
        assert (lip["readable"], lip["ms"], lip["person"]) == (True, 80, "Mara")
        assert kept["method"] == [method.as_document() for method in LIVE_MOUTH_METHOD]
        assert f"speech from target_audio_url ({SLICE})" in out
        assert "the take's sound 0.12 s late" in out
        assert "lip offset of Mara: +80 ms, the sound first" in out
        assert ": acceptable (data/lip_sync.json)" in out

    def test_an_audio_url_of_another_request_is_its_fetched_file(
        self, make_judge: MakeJudge
    ) -> None:
        shot = clip_from("sheet", shows=shows(people=[mara(speaks=True)]))
        shot["input"] |= {"audio_url": f"{REF_PREFIX}voice"}  # type: ignore[operator]
        shot["depends_on"] = ["sheet", "voice"]
        voice = request(id="voice", kind="speech", endpoint="fal-ai/elevenlabs/tts/eleven-v3")
        voice["input"] = {"text": "Over here."}
        rig = make_judge(still("sheet", shows=shows(people=[person()])), voice, shot)
        rig.lay(Laid("sheet"), Laid("voice", kind="sound"), Laid("shot", kind="video"))
        sounds = Sounds(**{"voice-t1_mp4": SUNG, "shot-t1_mp4": SUNG})

        status, out, _ = Measured(rig, Lips((TAKE["A"], SUNG)), sounds).run()

        assert status == EXIT_OK
        assert ("voice-t1.mp4", None, None) in sounds.asked
        assert f"speech from audio_url ({REF_PREFIX}voice)" in out
        assert "audio-follow: peak 1.0, the take's sound on time" in out

    def test_with_no_audio_given_the_take_s_own_sound_is_the_speech(
        self, make_judge: MakeJudge
    ) -> None:
        rig = film(make_judge, mara())
        measured = Measured(rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}))

        status, out, _ = measured.run()

        assert status == EXIT_OK
        kept = measured.kept()
        assert "audio_follow" not in kept
        assert kept["lip_offset"] == {"readable": True, "ms": 80, "peak": 0.973, "person": "Mara"}
        assert "speech from the take's own sound" in out
        assert "audio-follow: not measured, the request gave the take no audio" in out

    def test_the_vocal_is_cut_at_the_slice_s_seconds(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        vocal = tmp_path / "vocal.wav"
        vocal.write_bytes(b"a fake")
        rig = film(make_judge, mara(speaks=True), target_audio_url=SLICE)
        sounds = Sounds(vocal_wav=SONG, **{"shot-t1_mp4": HEARD})

        status, out, _ = Measured(rig, Lips((TAKE["A"], SUNG)), sounds).run("--vocal", str(vocal))

        assert status == EXIT_OK
        assert ("vocal.wav", 2.0, 6.0) in sounds.asked
        assert all(name != "song.wav" for name, _, _ in sounds.asked)
        assert "speech from the vocal vocal.wav at 2-8 s" in out

    def test_a_vocal_with_no_slice_to_cut_it_is_refused(
        self, make_judge: MakeJudge, tmp_path: Path
    ) -> None:
        vocal = tmp_path / "vocal.wav"
        vocal.write_bytes(b"a fake")
        rig = film(make_judge, mara(speaks=True))

        status, _, err = Measured(rig, Lips(), Sounds()).run("--vocal", str(vocal))

        assert status == EXIT_REFUSED
        assert "--vocal is cut at the seconds of the request's @slice: sound" in err

    def test_a_link_is_not_read_and_the_take_s_own_sound_stands_in(
        self, make_judge: MakeJudge
    ) -> None:
        link = "https://v3.fal.media/files/song.wav"
        rig = film(make_judge, mara(speaks=True), target_audio_url=link)
        measured = Measured(rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}))

        status, out, _ = measured.run()

        assert status == EXIT_OK
        assert "audio_follow" not in measured.kept()
        assert "is no local sound; the measure reads files only" in out
        assert "speech from the take's own sound" in out

    def test_a_take_with_no_sound_and_none_given_cannot_tell(self, make_judge: MakeJudge) -> None:
        rig = film(make_judge, mara(speaks=True))
        measured = Measured(rig, Lips((TAKE["A"], SUNG)), Sounds())

        status, out, _ = measured.run()

        assert status == EXIT_OK
        assert measured.kept()["lip_offset"] == {"readable": False, "person": "Mara"}
        assert "the take's own sound is not read: 'shot-t1.mp4' has no sound" in out
        assert "note: no sound to read the mouth against" in out


class TestAShortLine:
    """A lip-synced line under 3 s is too short to read the mouth against on its own."""

    def test_a_take_that_plays_the_line_is_read_over_its_own_sound(
        self, make_judge: MakeJudge
    ) -> None:
        rig = voiced_line(make_judge)
        sounds = Sounds(**{"voice-t1_mp4": LINE, "shot-t1_mp4": PLAYED})
        measured = Measured(rig, Lips((TAKE["A"], PLAYED)), sounds)

        status, out, _ = measured.run()

        assert status == EXIT_OK
        lip = measured.kept()["lip_offset"]
        assert isinstance(lip, dict)
        assert (lip["readable"], lip["ms"]) == (True, 80)
        assert "is 2.40 s, under the 3 s a lip offset needs; the mouth is read against" in out
        assert "speech from the take's own sound" in out

    def test_a_take_that_does_not_play_the_line_keeps_the_line_and_cannot_tell(
        self, make_judge: MakeJudge
    ) -> None:
        rig = voiced_line(make_judge)
        sounds = Sounds(**{"voice-t1_mp4": LINE, "shot-t1_mp4": OTHER})
        measured = Measured(rig, Lips((TAKE["A"], PLAYED)), sounds)

        status, out, _ = measured.run()

        assert status == EXIT_OK
        assert measured.kept()["lip_offset"] == {"readable": False, "person": "Mara"}
        assert "under the 3 s a lip offset needs" not in out
        assert f"speech from audio_url ({REF_PREFIX}voice)" in out


class TestAMouthThatDoesNotFollow:
    def test_it_is_kept_with_its_peak_and_fits_both_contracts(self, make_judge: MakeJudge) -> None:
        rig = film(make_judge, mara(speaks=True))
        measured = Measured(rig, Lips((TAKE["A"], OTHER)), Sounds(**{"shot-t1_mp4": SUNG}))

        status, out, _ = measured.run()

        assert status == EXIT_OK
        lip = measured.kept()["lip_offset"]
        assert isinstance(lip, dict)
        assert (lip["readable"], lip["follows"], lip["person"]) == (False, False, "Mara")
        assert "lip offset of Mara: the mouth does not follow the speech within 300 ms" in out
        assert ": not_following (data/lip_sync.json)" in out
        assert metrics_errors("generation-ledger", "lip_offset", lip) == []
        assert metrics_errors("review-page", "lipOffset", lip) == []


class TestTheMouth:
    def test_the_speaker_is_told_from_another_face_by_their_references(
        self, make_judge: MakeJudge
    ) -> None:
        rig = film(make_judge, mara(speaks=True))
        lips = Lips((TAKE["A"], SUNG), (TAKE["B"], OTHER))
        measured = Measured(rig, lips, Sounds(**{"shot-t1_mp4": SUNG}))

        status, _, _ = measured.run()

        assert status == EXIT_OK
        kept = measured.kept()
        lip = kept["lip_offset"]
        assert isinstance(lip, dict)
        assert (lip["readable"], lip["ms"], lip["person"]) == (True, 80, "Mara")
        method = kept["method"]
        assert isinstance(method, list)
        names = [each["name"] for each in method]
        assert names == [m.name for m in (*LIVE_MOUTH_METHOD, *LIVE_METHOD)]

    def test_several_faces_and_no_speaker_named_cannot_tell(self, make_judge: MakeJudge) -> None:
        rig = film(make_judge, mara())
        lips = Lips((TAKE["A"], SUNG), (TAKE["B"], OTHER))
        measured = Measured(rig, lips, Sounds(**{"shot-t1_mp4": SUNG}))

        status, out, _ = measured.run()

        assert status == EXIT_OK
        assert measured.kept()["lip_offset"] == {"readable": False, "person": "Mara"}
        assert "several faces at once, and the request says none of them speaks" in out

    def test_two_speakers_cannot_tell_whose_mouth_to_read(self, make_judge: MakeJudge) -> None:
        rig = film(make_judge, mara(speaks=True), person("Ilya", speaks=True))
        measured = Measured(rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}))

        status, out, _ = measured.run()

        assert status == EXIT_OK
        assert measured.kept()["lip_offset"] == {"readable": False}
        assert "no mouth is read: Mara, Ilya all speak, and one mouth is read" in out


class TestRefusals:
    def test_without_mediapipe_the_install_line_comes_and_nothing_is_kept(
        self, make_judge: MakeJudge
    ) -> None:
        rig = film(make_judge, mara(speaks=True))
        measured = Measured(rig, Lips(), Sounds(), mouths=no_mediapipe)

        status, _, err = measured.run()

        assert status == EXIT_SETUP
        assert "mediapipe" in err
        take = rig.files["shot#1"]
        assert read_metrics(take, digest_of(take.read_bytes())) is None

    def test_a_still_has_no_sound_to_measure(self, make_judge: MakeJudge) -> None:
        rig = film(make_judge, mara(speaks=True))

        status, _, err = Measured(rig, Lips(), Sounds()).run(step="sheet")

        assert status == EXIT_REFUSED
        assert "sheet makes image; the sound is measured on takes" in err

    def test_the_text_ends_by_saying_that_it_decides_nothing(self, make_judge: MakeJudge) -> None:
        rig = film(make_judge, mara())
        sounds = Sounds(**{"shot-t1_mp4": SUNG})

        status, out, _ = Measured(rig, Lips((TAKE["A"], SUNG)), sounds).run()

        assert status == EXIT_OK
        assert out.rstrip().endswith(
            "display only: no verdict reads these values, and their floors are UNTESTED"
        )


class TestTheVoice:
    def test_the_speaker_s_voice_is_compared_with_their_voice_line(
        self, make_judge: MakeJudge
    ) -> None:
        rig = voiced(make_judge, mara(speaks=True, voice=f"{REF_PREFIX}voice"))
        voices = replayed(rig, level(8000, 5.0), level(4000, 6.0))
        measured = Measured(
            rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}), None, voices
        )

        status, out, err = measured.run("--speaker")

        assert (status, err) == (EXIT_OK, "")
        kept = measured.kept()
        assert kept["speaker"] == [
            {
                "person": "Mara",
                "readable": True,
                "similarity": 0.928,
                "speech_s": 5.0,
                "reference": sha_of(rig, "voice#1"),
            }
        ]
        method = kept["method"]
        assert isinstance(method, list)
        assert [each["name"] for each in method] == [
            m.name for m in (*LIVE_SPEAKER_METHOD, *LIVE_MOUTH_METHOD)
        ]
        assert (
            "voice: Mara 0.928 over 5 s of speech (cosine to the voice line; no threshold)" in out
        )

    def test_the_value_goes_into_the_export_as_the_contracts_hold_it(
        self, make_judge: MakeJudge
    ) -> None:
        rig = voiced(make_judge, mara(speaks=True, voice=f"{REF_PREFIX}voice"))
        voices = replayed(rig, level(8000, 5.0), level(4000, 6.0))
        measured = Measured(
            rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}), None, voices
        )
        assert measured.run("--speaker")[0] == EXIT_OK
        take = rig.files["shot#1"]

        exported = TakeFactsBuilder(()).facts(
            take.name, sha_of(rig, "shot#1"), str(take.parent), []
        )

        assert exported["metrics"] == measured.kept()
        assert pinned_version("generation-ledger") == "0.14.0"
        assert metrics_errors("generation-ledger", "metrics", exported["metrics"]) == []
        assert metrics_errors("review-page", "metrics", exported["metrics"]) == []

    def test_without_the_flag_no_voice_is_compared(self, make_judge: MakeJudge) -> None:
        rig = voiced(make_judge, mara(speaks=True, voice=f"{REF_PREFIX}voice"))
        measured = Measured(rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}))

        status, out, _ = measured.run()

        assert status == EXIT_OK
        assert "speaker" not in measured.kept()
        assert "voice:" not in out

    def test_two_speakers_cannot_tell_and_open_no_model(self, make_judge: MakeJudge) -> None:
        rig = film(make_judge, mara(speaks=True), person("Ilya", speaks=True))
        measured = Measured(rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}))

        status, out, _ = measured.run("--speaker")

        assert status == EXIT_OK
        assert measured.kept()["speaker"] == [
            {"person": "Mara", "readable": False},
            {"person": "Ilya", "readable": False},
        ]
        assert "voice: cannot tell, Mara, Ilya speak in one take" in out

    def test_nobody_speaking_keeps_an_empty_list(self, make_judge: MakeJudge) -> None:
        rig = film(make_judge, mara())
        measured = Measured(rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}))

        status, out, _ = measured.run("--speaker")

        assert status == EXIT_OK
        assert measured.kept()["speaker"] == []
        assert "voice: not compared, the request says nobody it shows speaks" in out

    def test_a_voice_line_given_as_a_link_is_not_read(self, make_judge: MakeJudge) -> None:
        link = "https://v3.fal.media/files/voice.mp3"
        rig = film(make_judge, mara(speaks=True, voice=link))
        measured = Measured(rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}))

        status, out, _ = measured.run("--speaker")

        assert status == EXIT_OK
        assert measured.kept()["speaker"] == [{"person": "Mara", "readable": False}]
        assert f"Mara cannot tell, the voice line {link} is not read: is no local sound" in out

    def test_without_speechbrain_the_install_line_comes_and_nothing_is_kept(
        self, make_judge: MakeJudge
    ) -> None:
        rig = voiced(make_judge, mara(speaks=True, voice=f"{REF_PREFIX}voice"))
        _, samples = replayed(rig, level(8000, 5.0), level(4000, 6.0))

        def no_speechbrain() -> SpeakerModels:
            raise MissingPackageError("falkit measure sound --speaker needs speechbrain==1.1.1")

        voices = (no_speechbrain, samples)
        measured = Measured(
            rig, Lips((TAKE["A"], SUNG)), Sounds(**{"shot-t1_mp4": SUNG}), None, voices
        )

        status, _, err = measured.run("--speaker")

        assert status == EXIT_SETUP
        assert "speechbrain==1.1.1" in err
        assert read_metrics(rig.files["shot#1"], sha_of(rig, "shot#1")) is None

    def test_no_reader_of_the_measures_names_the_speaker_value(self) -> None:
        """Display only: a module that reads the metrics file passes the voice on, never decides."""
        readers = []
        for path in sorted((PLUGIN_ROOT / "src" / "falkit").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
            texts = {
                node.value
                for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)
            }
            if "read_metrics" in names and path.name != "metrics_file.py":
                readers.append(path.name)
                assert "speaker" not in texts, path.name
        assert "judge_record.py" in readers
