"""`falkit measure speech`: talk in a take's own sound, flagged where the request plans none."""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path

import pytest
from fal_judge_docs import a_clip_request, person, shows
from fal_judge_rig import JudgeRig, Laid, digest_of
from falkit.audio_envelope import AudioError
from falkit.cli import build_parser, execute
from falkit.command import EXIT_OK, EXIT_SETUP
from falkit.fetch_process import ProcessRunner
from falkit.measure_cli import MeasureCommand, MeasureTools
from falkit.measure_speech import SpeechTools
from falkit.metrics_file import Method, read_metrics
from falkit.ml_packages import MissingPackageError
from falkit.speech_models import SoundWindow, SpeechModels

MakeJudge = Callable[..., JudgeRig]
METHOD = (Method("yamnet", "yamnet.tflite 4d8b4a53282d"),)
QUIET = SoundWindow(0.0, 0.975, "Bird", "Speech", 0.1)
BABBLE = (
    SoundWindow(0.975, 1.95, "Silence", "Speech", 0.3),
    SoundWindow(2.925, 3.9, "Speech", "Speech", 0.85),
    SoundWindow(3.9, 4.875, "Babbling", "Babbling", 0.99),
)
UNDER_THE_FLOOR = SoundWindow(4.875, 5.184, "Speech", "Speech", 0.2)


class Classifier:
    def __init__(self, windows: tuple[SoundWindow, ...]) -> None:
        self._windows = windows

    def windows(self, samples: bytes) -> tuple[SoundWindow, ...]:
        return self._windows


def some_sound(
    file: Path, runner: ProcessRunner, start: float | None, length: float | None
) -> bytes:
    return bytes(32)


def no_sound(file: Path, runner: ProcessRunner, start: float | None, length: float | None) -> bytes:
    raise AudioError(f"'{file.name}' has no sound")


def measure(
    rig: JudgeRig, *windows: SoundWindow, samples: Callable[..., bytes] = some_sound
) -> tuple[int, str, str]:
    tools = MeasureTools(
        speech=SpeechTools(lambda: SpeechModels(Classifier(windows), METHOD), samples)
    )
    command = MeasureCommand(rig.sources, lambda: rig.journal, tools)
    args = build_parser([command]).parse_args(
        ["measure", "speech", str(rig.plan_path), "--step", "shot"]
    )
    out, err = io.StringIO(), io.StringIO()
    return execute(command, args, out, err), out.getvalue(), err.getvalue()


def take(make_judge: MakeJudge, **changes: object) -> JudgeRig:
    rig = make_judge(a_clip_request("shot", **changes))
    rig.lay(Laid("shot", kind="video"))
    return rig


def kept(rig: JudgeRig) -> object:
    file = rig.files["shot#1"]
    found = read_metrics(file, digest_of(file.read_bytes()))
    assert found is not None
    return found["speech"]


QUIET_PORCH = {"duration": "5", "prompt": "Morning birdsong over a hush; nobody speaks."}


class TestTalkThatIsNotPlanned:
    def test_it_is_flagged_with_its_stretch_and_kept_beside_the_take(
        self, make_judge: MakeJudge
    ) -> None:
        rig = take(make_judge, input=QUIET_PORCH, shows=shows(people=[person("Ana")]))

        status, out, _ = measure(rig, QUIET, *BABBLE, UNDER_THE_FLOOR)

        assert status == EXIT_OK
        assert "talk: 2.9-4.9 s (Babbling 0.99)" in out
        assert "flag: the request plans no speech" in out
        assert kept(rig) == {
            "readable": True,
            "windows": [
                {"from_s": 2.925, "to_s": 3.9, "class": "Speech", "score": 0.85},
                {"from_s": 3.9, "to_s": 4.875, "class": "Babbling", "score": 0.99},
            ],
        }

    def test_a_quiet_take_is_told_so_and_flags_nothing(self, make_judge: MakeJudge) -> None:
        rig = take(make_judge, input=QUIET_PORCH)

        _, out, _ = measure(rig, QUIET)

        assert "talk: none heard" in out
        assert "flag" not in out
        assert kept(rig) == {"readable": True, "windows": []}


class TestTalkThatIsPlanned:
    @pytest.mark.parametrize(
        ("changes", "why"),
        [
            ({"shows": shows(people=[person("Ana", speaks=True)])}, "Ana speaks"),
            (
                {
                    "input": {
                        "duration": "5",
                        "prompt": "x",
                        "target_audio_url": "https://v3.fal.media/files/up/voice.wav",
                    }
                },
                "the take was given target_audio_url",
            ),
            (
                {"input": {"duration": "5", "prompt": 'She says to him, dry, "You are late."'}},
                'the prompt gives a line (says to him, dry, "…)',
            ),
        ],
        ids=["a person who speaks", "a voice given", "a quoted line"],
    )
    def test_it_is_kept_with_the_reason_and_not_flagged(
        self, make_judge: MakeJudge, changes: dict[str, object], why: str
    ) -> None:
        rig = take(make_judge, **changes)

        _, out, _ = measure(rig, *BABBLE)

        assert f"planned: {why}" in out
        assert "flag" not in out
        assert kept(rig)["planned"] == why  # type: ignore[index]

    def test_a_verb_without_a_quoted_line_plans_no_talk(self, make_judge: MakeJudge) -> None:
        prompt = "She pans the eggs and calls the dog over with a wave."
        rig = take(make_judge, input={"duration": "5", "prompt": prompt})

        _, out, _ = measure(rig, *BABBLE)

        assert "flag: the request plans no speech" in out


class TestWhatCannotBeRead:
    def test_a_take_without_sound_is_kept_as_unreadable(self, make_judge: MakeJudge) -> None:
        rig = take(make_judge, input=QUIET_PORCH)

        status, out, _ = measure(rig, *BABBLE, samples=no_sound)

        assert status == EXIT_OK
        assert "has no sound" in out
        assert kept(rig) == {"readable": False, "windows": []}

    def test_without_mediapipe_the_measure_names_its_setup(self, make_judge: MakeJudge) -> None:
        def missing() -> SpeechModels:
            raise MissingPackageError("falkit measure speech needs mediapipe")

        rig = take(make_judge, input=QUIET_PORCH)
        tools = MeasureTools(speech=SpeechTools(missing, some_sound))
        command = MeasureCommand(rig.sources, lambda: rig.journal, tools)
        args = build_parser([command]).parse_args(
            ["measure", "speech", str(rig.plan_path), "--step", "shot"]
        )
        err = io.StringIO()

        assert execute(command, args, io.StringIO(), err) == EXIT_SETUP
        assert "needs mediapipe" in err.getvalue()
