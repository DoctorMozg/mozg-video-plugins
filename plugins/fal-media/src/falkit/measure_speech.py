"""`falkit measure speech`: talk in a take's own sound where the request plans none, as H3 adds
babble to a quiet shot. Each finding is for the person to hear; nothing is decided from it."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from falkit.audio_envelope import AudioError, mono_samples
from falkit.estimate_render import JsonObject
from falkit.fetch_http import UrllibTransport
from falkit.judge_context import JudgeContext
from falkit.judge_files import JudgedFile, find_file
from falkit.judge_sheet import prompt_of
from falkit.metrics_file import Method, record_metrics
from falkit.ml_weights import WeightsCache, weights_home
from falkit.plan_model import Step
from falkit.speaker_identity import SamplesSource
from falkit.speech_models import SoundWindow, SpeechModels, open_speech_models

LOG = logging.getLogger(__name__)

# Seen 2026-11-14 on the 52 takes of one film run: babble a listener heard scored 0.41 and 0.99,
# and two windows nobody listened to scored 0.26 and 0.33; the floor is UNTESTED beyond them.
MIN_SPEECH_SCORE = 0.25
# The inputs that hand a take a voice, which its sound then carries on purpose.
VOICE_INPUTS = ("target_audio_url", "audio_url", "reference_audio_urls")
# A line the prompt gives someone to say: a verb of speech, then a quotation mark.
_QUOTED_LINE = re.compile(
    r"\b(?:says?|said|asks?|whispers?|calls?|answers?|replies|shouts?|murmurs?|sings?)\b"
    r"[^.!?\"“]{0,40}[\"“]",
    re.IGNORECASE,
)
_NO_SOUND_METHOD = Method("ffmpeg", "no sound stream")


def _shipped_speech() -> SpeechModels:
    return open_speech_models(WeightsCache(weights_home(), UrllibTransport()))


@dataclass(frozen=True)
class SpeechTools:
    """What classifies the sound and what decodes it; tests hand in fakes."""

    models: Callable[[], SpeechModels] = _shipped_speech
    samples: SamplesSource = mono_samples


def planned_speech(step: Step) -> str | None:
    """Why the request plans talk in its take, or None where it plans none."""
    people = () if step.shows is None or step.shows.people is None else step.shows.people
    talking = [person.name for person in people if person.speaks]
    if talking:
        return f"{', '.join(talking)} {'speaks' if len(talking) == 1 else 'speak'}"
    given = next((name for name in VOICE_INPUTS if step.input.get(name)), None)
    if given is not None:
        return f"the take was given {given}"
    prompt = prompt_of(step)
    line = None if prompt is None else _QUOTED_LINE.search(prompt)
    if line is not None:
        return f"the prompt gives a line ({line.group(0).strip()}…)"
    return None


@dataclass(frozen=True)
class SpeechReading:
    file: JudgedFile
    planned: str | None
    readable: bool
    heard: tuple[SoundWindow, ...]
    written: Path
    notes: tuple[str, ...] = field(default=())

    @property
    def unplanned(self) -> bool:
        return self.planned is None and bool(self.heard)


def heard_talk(windows: tuple[SoundWindow, ...]) -> tuple[SoundWindow, ...]:
    """The windows whose loudest class is talk, at or over the floor."""
    return tuple(
        window
        for window in windows
        if window.talk_on_top and window.speech_score >= MIN_SPEECH_SCORE
    )


def _document(planned: str | None, readable: bool, heard: tuple[SoundWindow, ...]) -> JsonObject:
    document: JsonObject = {
        "readable": readable,
        "windows": [
            {
                "from_s": round(window.start_s, 3),
                "to_s": round(window.end_s, 3),
                "class": window.speech,
                "score": round(window.speech_score, 3),
            }
            for window in heard
        ],
    }
    if planned is not None:
        document["planned"] = planned
    return document


class SpeechMeasure:
    """One request's chosen take: the talk its own sound holds, and whether the request plans it."""

    def __init__(self, ctx: JudgeContext, tools: SpeechTools) -> None:
        if not isinstance(tools, SpeechTools):
            raise ValueError(f"tools must be SpeechTools, got {type(tools).__name__}")
        self._ctx = ctx
        self._tools = tools

    def run(self) -> SpeechReading:
        ctx = self._ctx
        runner = ctx.sources.runner()
        judged = find_file(ctx.status, ctx.step.id, runner, None, None, ctx.calls, ctx.uploads)
        planned = planned_speech(ctx.step)
        try:
            samples = self._tools.samples(judged.path, runner, None, None)
        except AudioError as error:
            LOG.info("%s: no sound to read: %s", judged.path.name, error)
            written = record_metrics(
                judged.path,
                judged.sha256,
                {"speech": _document(planned, False, ())},
                (_NO_SOUND_METHOD,),
            )
            return SpeechReading(judged, planned, False, (), written, (str(error),))
        models = self._tools.models()
        heard = heard_talk(models.classifier.windows(samples))
        LOG.info("%s: talk in %d window(s), planned: %s", judged.path.name, len(heard), planned)
        written = record_metrics(
            judged.path, judged.sha256, {"speech": _document(planned, True, heard)}, models.method
        )
        return SpeechReading(judged, planned, True, heard, written)


def _stretches(heard: tuple[SoundWindow, ...]) -> list[tuple[float, float, SoundWindow]]:
    """Windows that touch joined into stretches, each with its loudest window."""
    joined: list[tuple[float, float, SoundWindow]] = []
    for window in heard:
        if joined and window.start_s <= joined[-1][1] + 0.01:
            start, _, best = joined[-1]
            loudest = window if window.speech_score > best.speech_score else best
            joined[-1] = (start, window.end_s, loudest)
        else:
            joined.append((window.start_s, window.end_s, window))
    return joined


def speech_text(reading: SpeechReading) -> str:
    name = reading.file.path.name
    lines = [f"speech in {name}: kept in {reading.written.name}"]
    if not reading.readable:
        lines += [f"  note: {note}" for note in reading.notes]
        return "\n".join(lines) + "\n"
    stretches = [
        f"{start:.1f}-{end:.1f} s ({best.speech} {best.speech_score:.2f})"
        for start, end, best in _stretches(reading.heard)
    ]
    heard = ", ".join(stretches) if stretches else "none heard"
    lines.append(f"  talk: {heard}")
    if reading.planned is not None:
        lines.append(f"  planned: {reading.planned}")
    elif reading.heard:
        lines.append(
            "  flag: the request plans no speech (nobody it shows speaks, no voice is given and "
            "the prompt quotes no line), yet the take's own sound holds talk; the person "
            "listens before the take is passed, and a cut or a mute of that stretch, or a "
            "redraw, is theirs to choose"
        )
    lines.append(f"  the floor of a window ({MIN_SPEECH_SCORE:g}) is UNTESTED")
    return "\n".join(lines) + "\n"
