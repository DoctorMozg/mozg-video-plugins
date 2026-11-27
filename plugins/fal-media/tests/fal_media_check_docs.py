"""Builders for the checks of local media: ffprobe that answers by file name, and plans to check."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from fal_fetch_docs import audio_stream, probe_document, probed, video_stream
from fal_plan_docs import FROM_IMAGES, Json, plan_of, request
from falkit.fetch_process import ProcessResult
from falkit.plan_media import MediaChecker
from falkit.plan_model import Plan

# A picture has no length and no frame count in ffprobe's document.
_PICTURE = {"duration": "N/A", "nb_frames": "N/A", "codec_name": "png"}
A_PICTURE = probed(
    probe_document(
        [video_stream(width=64, height=48, **_PICTURE)], format_name="png_pipe", duration="N/A"
    )
)
A_CLIP = probed(probe_document())
A_SOUND = probed(probe_document([audio_stream()], format_name="wav"))
# What ffprobe makes of a text file named like a picture: a picture of 0 by 0.
TEXT_AS_PICTURE = probed(
    probe_document([video_stream(width=0, height=0, **_PICTURE)], format_name="png_pipe")
)
UNREADABLE = probed("", 1, "Invalid data found when processing input")
H3_TEXT = "minimax/h3-max/text-to-video"
SONG_SECONDS = 200.0


def a_sound_of(seconds: float) -> ProcessResult:
    """What ffprobe prints for a stereo 48 kHz WAV of this length."""
    stream = audio_stream(sample_rate="48000", channels=2, duration=f"{seconds:f}")
    return probed(probe_document([stream], format_name="wav", duration=f"{seconds:f}"))


A_SONG = a_sound_of(SONG_SECONDS)


class ProbeByName:
    """ffprobe that answers by the name of the file it is asked about, and keeps the names.

    A file with no answer gets `otherwise`, or fails the test when there is none.
    """

    def __init__(
        self,
        answers: Mapping[str, ProcessResult | BaseException],
        otherwise: ProcessResult | None = None,
    ) -> None:
        self._answers = answers
        self._otherwise = otherwise
        self.asked: list[str] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        named = Path(args[list(args).index("-i") + 1]).name
        self.asked.append(named)
        answer = self._answers.get(named, self._otherwise)
        if answer is None:
            raise AssertionError(f"ffprobe was asked about {named}, which no test expects")
        if isinstance(answer, BaseException):
            raise answer
        return answer


def holding(step_id: str = "shot", /, **fields: object) -> Json:
    """A Seedance clip whose input holds these fields besides its length."""
    return request(id=step_id, endpoint=FROM_IMAGES, input={"duration": "4", **fields})


def song_take(value: object, endpoint: str = H3_TEXT, field: str = "target_audio_url") -> Json:
    """A take whose soundtrack is pinned with a slice of a song (one string or a list)."""
    return request(id="take", endpoint=endpoint, input={"duration": 5, field: value})


def plan_in(folder: Path | None, *requests: Json) -> Plan:
    """A plan read from a file in `folder`, or from no file at all when there is none."""
    return replace(plan_of(*requests), folder=folder)


def faults_of(checker: MediaChecker, plan: Plan, step_id: str = "shot") -> tuple[str, ...]:
    step = plan.step(step_id)
    assert step is not None
    return checker.problems(plan, step)
