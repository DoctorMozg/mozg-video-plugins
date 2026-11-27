"""The speech check that a plan fetch runs on an H3 take, and its limits."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from fal_judge_docs import a_clip_request, person, shows
from fal_judge_rig import JudgeRig, Laid
from fal_plan_docs import shipped_models
from falkit.fetch_render import Report, report_document, report_text
from falkit.fetch_speech import StepSpeechCheck
from falkit.measure_speech import SpeechTools
from falkit.metrics_file import Method
from falkit.ml_packages import MissingPackageError
from falkit.speech_models import SoundWindow, SpeechModels

MakeJudge = Callable[..., JudgeRig]
H3 = "minimax/h3-max/text-to-video"
BABBLE = SoundWindow(0.975, 1.95, "Babbling", "Babbling", 0.99)
QUIET_PORCH = {"duration": "5", "prompt": "Morning birdsong over a hush; nobody speaks."}


class Classifier:
    def __init__(self, windows: tuple[SoundWindow, ...]) -> None:
        self._windows = windows

    def windows(self, samples: bytes) -> tuple[SoundWindow, ...]:
        return self._windows


def hearing(*windows: SoundWindow) -> SpeechTools:
    models = SpeechModels(Classifier(windows), (Method("yamnet", "test"),))
    return SpeechTools(lambda: models, lambda *_: bytes(32))


def no_package() -> SpeechModels:
    raise MissingPackageError("mediapipe is not installed")


def an_h3_take(make_judge: MakeJudge, **changes: object) -> JudgeRig:
    rig = make_judge(a_clip_request("shot", endpoint=H3, **changes))
    rig.lay(Laid("shot", kind="video"))
    return replace(rig, sources=replace(rig.sources, models=shipped_models))


class TestAnH3Take:
    def test_babble_nobody_planned_is_flagged_by_the_check(self, make_judge: MakeJudge) -> None:
        rig = an_h3_take(make_judge, input=QUIET_PORCH, shows=shows(people=[person("Ana")]))

        text = StepSpeechCheck(rig.sources, hearing(BABBLE)).text_for(rig.plan_path, "shot")

        assert text is not None
        assert "talk: 1.0-1.9 s (Babbling 0.99)" in text
        assert "flag: the request plans no speech" in text

    def test_a_missing_package_skips_the_check_and_says_how_to_run_it_later(
        self, make_judge: MakeJudge
    ) -> None:
        rig = an_h3_take(make_judge, input=QUIET_PORCH)

        tools = SpeechTools(no_package, lambda *_: bytes(32))

        text = StepSpeechCheck(rig.sources, tools).text_for(rig.plan_path, "shot")

        assert text is not None
        assert text.startswith("speech check skipped: mediapipe is not installed")
        assert "falkit measure speech PLAN --step shot" in text


class TestAnyOtherModel:
    def test_a_take_whose_model_makes_no_sound_of_its_own_is_not_checked(
        self, make_judge: MakeJudge
    ) -> None:
        rig = make_judge(a_clip_request("shot", input=QUIET_PORCH))
        rig.lay(Laid("shot", kind="video"))

        text = StepSpeechCheck(rig.sources, hearing(BABBLE)).text_for(rig.plan_path, "shot")

        assert text is None


class TestTheReport:
    READING = "speech in clip.mp4: kept in clip.mp4.metrics.json\n  talk: none heard\n"

    def test_the_reading_closes_the_text_and_joins_the_json(self) -> None:
        report = Report("toolu_1", Path("out"), (), speech=self.READING)

        assert report_text(report).endswith(self.READING)
        assert report_document(report)["speech"] == self.READING

    def test_a_report_without_a_reading_has_no_speech_key(self) -> None:
        assert "speech" not in report_document(Report("toolu_1", Path("out"), ()))
