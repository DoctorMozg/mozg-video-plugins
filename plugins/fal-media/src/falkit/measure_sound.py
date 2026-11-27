"""`falkit measure sound`: how a take's sound follows the audio it was given, how far the speech
is from the speaker's mouth and, asked, how close their voice is to their voice line. Display
only: their floors are UNTESTED."""

from __future__ import annotations

import logging
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.audio_envelope import ENVELOPE_HZ, AudioError, Envelope, mono_samples, speech_envelope
from falkit.audio_follow import AudioFollow, audio_follow
from falkit.estimate_relip import speakers
from falkit.estimate_render import JsonObject
from falkit.face_frames import ColourFrame, face_frames
from falkit.face_identity import REFLECTION, IdentityRules, IdentityScorer, Person, sample_faces
from falkit.face_models import FaceBox, FaceModels
from falkit.fetch_http import UrllibTransport
from falkit.fetch_process import ProcessRunner
from falkit.judge_context import JudgeContext
from falkit.judge_files import JudgedFile, find_file
from falkit.judge_sent import as_sent
from falkit.ledger_cli_write import Refusal
from falkit.lip_offset import MIN_SPAN_S, LipOffset, LipSyncRules, MouthTrack, lip_offset
from falkit.media_forms import FileForm, FormError, PartForm, SliceForm, read_form, seconds_text
from falkit.media_links import local_path
from falkit.metrics_file import Method, record_metrics
from falkit.ml_weights import WeightsCache, weights_home
from falkit.mouth_models import Mouth, MouthModels, open_mouth_models
from falkit.plan_input import REF_PREFIX, split_ref
from falkit.plan_media import TARGET_AUDIO_FIELD
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus
from falkit.speaker_identity import (
    SamplesSource,
    SpeakerIdentity,
    SpeakerReading,
    Speaking,
    VoiceLine,
)
from falkit.speaker_models import SpeakerModels, open_speaker_models
from falkit.text import clipped

LOG = logging.getLogger(__name__)

# 25 readings a second: a frame lasts 33 to 42 ms at the rates fal makes, so none is skipped.
LIP_STEP_S = 0.04
# Every frame is held on disk at once; 640 keeps 15 s at 25 a second near 260 MB (2026-11-19,
# 28 frames of 14 wide takes: it read faces 76 px wide at 640 and none of 55 px or less).
LIP_MAX_SIDE = 640
AUDIO_FIELDS = (TARGET_AUDIO_FIELD, "audio_url")
TAKE_SOUND = "the take's own sound"
ONLY_FACE = "the only face"
_FETCHED = ("fetched", "verified")

SoundSource = Callable[[Path, ProcessRunner, float | None, float | None], Envelope]
FrameSource = Callable[[Path, ProcessRunner], Generator[ColourFrame]]
# The face models and the people the request shows, with their reference faces, for one take.
FacesOf = Callable[[Step, JudgedFile, ProcessRunner], tuple[FaceModels, list[Person]]]


def lip_frames(file: Path, runner: ProcessRunner) -> Generator[ColourFrame]:
    return face_frames(file, runner, step_s=LIP_STEP_S, max_side=LIP_MAX_SIDE)


def _shipped_mouths() -> MouthModels:
    return open_mouth_models(WeightsCache(weights_home(), UrllibTransport()))


def _shipped_speakers() -> SpeakerModels:
    return open_speaker_models(WeightsCache(weights_home(), UrllibTransport()))


@dataclass(frozen=True)
class SoundTools:
    """What reads the mouths and the voices, decodes the frames and the sound; tests hand in
    fakes."""

    mouths: Callable[[], MouthModels] = _shipped_mouths
    frames: FrameSource = lip_frames
    sound: SoundSource = speech_envelope
    speakers: Callable[[], SpeakerModels] = _shipped_speakers
    samples: SamplesSource = mono_samples


@dataclass(frozen=True)
class GivenAudio:
    """The audio a take was given, and the seconds of it; `problem` says why it cannot be read."""

    source: str
    path: Path | None
    start_s: float | None = None
    length_s: float | None = None
    problem: str | None = None


def _form(text: str) -> SliceForm | FileForm | PartForm | None:
    try:
        form = read_form(text)
    except FormError:
        return None
    return form if isinstance(form, SliceForm | FileForm | PartForm) else None


def _fetched(status: PlanStatus, source: str, request: str, form: PartForm | None) -> GivenAudio:
    item = status.status_of(request)
    best = None if item is None else item.chosen
    if best is None or best.entry.state not in _FETCHED or not best.entry.files:
        return GivenAudio(source, None, problem=f"{request} has no fetched file")
    recorded = best.entry.files[0].get("path")
    if not isinstance(recorded, str) or not Path(recorded).is_file():
        return GivenAudio(source, None, problem=f"the file of {request} is not on disk")
    if form is None:
        return GivenAudio(source, Path(recorded))
    return GivenAudio(source, Path(recorded), form.start, form.length)


def _located(status: PlanStatus, source: str, text: str) -> GivenAudio:
    if text.startswith(REF_PREFIX):
        return _fetched(status, source, split_ref(text.removeprefix(REF_PREFIX))[0], None)
    form = _form(text)
    if isinstance(form, PartForm):
        return _fetched(status, source, form.source, form)
    if form is None:
        return GivenAudio(source, None, problem="is no local sound; the measure reads files only")
    path = local_path(form, status.plan.folder)
    if path is None or not path.is_file():
        return GivenAudio(source, None, problem="its file is not on disk")
    if isinstance(form, SliceForm):
        return GivenAudio(source, path, form.start, form.length)
    return GivenAudio(source, path)


def given_audio(status: PlanStatus, step: Step, vocal: Path | None) -> GivenAudio | None:
    """The vocal cut at the request's `@slice:` seconds, else its first audio input, else None."""
    texts = [
        (name, value) for name in AUDIO_FIELDS if isinstance(value := step.input.get(name), str)
    ]
    if vocal is None:
        return (
            None if not texts else _located(status, f"{texts[0][0]} ({texts[0][1]})", texts[0][1])
        )
    cuts = [form for _, text in texts if isinstance(form := _form(text), SliceForm)]
    if not cuts:
        raise Refusal(
            f"--vocal is cut at the seconds of the request's @slice: sound, and {step.id} holds "
            f"none in {' or '.join(AUDIO_FIELDS)}"
        )
    cut = cuts[0]
    where = f"{seconds_text(cut.start)}-{seconds_text(cut.end)} s"
    return GivenAudio(f"the vocal {vocal.name} at {where}", vocal, cut.start, cut.length)


@dataclass(frozen=True)
class Speaker:
    """Whose mouth is read, and whether frames with several faces must tell them apart."""

    name: str | None
    named: bool = False
    problem: str | None = None


def speaker_of(step: Step) -> Speaker:
    """The person the request says speaks, else the only face, else nobody."""
    shown = () if step.shows is None or step.shows.people is None else step.shows.people
    talking = [person.name for person in shown if person.speaks]
    if len(talking) > 1:
        return Speaker(None, problem=f"{', '.join(talking)} all speak, and one mouth is read")
    if talking:
        return Speaker(talking[0], named=True)
    if shown and all(person.speaks is False for person in shown):
        return Speaker(None, problem="the request says that nobody it shows speaks")
    return Speaker(shown[0].name if len(shown) == 1 else ONLY_FACE)


def voice_line(status: PlanStatus, text: str) -> VoiceLine:
    """A speaking person's `voice` as a file on disk, read the way the take's audio inputs are."""
    found = _located(status, text, text)
    return VoiceLine(found.source, found.path, found.start_s, found.length_s, found.problem)


@dataclass(frozen=True)
class SoundReading:
    file: JudgedFile
    speech_from: str | None
    follow: AudioFollow | None
    lip: LipOffset
    notes: tuple[str, ...]
    written: Path
    # None when the voices were not asked for; empty when nobody the request shows speaks.
    voices: tuple[SpeakerReading, ...] | None = None


def _inside(mouth: Mouth, box: FaceBox) -> bool:
    return box.x <= mouth.x <= box.x + box.width and box.y <= mouth.y <= box.y + box.height


# The take's sound stands in for a short line only where it plainly plays it: unrelated syllables
# peaked at 0.42 (95th pct., 6 s, 200 pairs, 2026-11-05); four field-report H3 Max takes read 1.0.
PLAYS_THE_LINE_PEAK = 0.9


class SoundMeasure:
    """One request's take: its sound against the audio it was given, its speaker's mouth."""

    def __init__(
        self,
        ctx: JudgeContext,
        tools: SoundTools,
        rules: tuple[LipSyncRules, IdentityRules],
        faces_of: FacesOf,
    ) -> None:
        self._ctx = ctx
        self._tools = tools
        self._lips, self._identity = rules
        self._faces_of = faces_of
        self._notes: list[str] = []
        self._method: list[Method] = []

    def run(self, vocal: Path | None, voices: bool = False) -> SoundReading:
        ctx, runner = self._ctx, self._ctx.sources.runner()
        if ctx.step.kind != "video":
            raise Refusal(f"{ctx.step.id} makes {ctx.step.kind}; the sound is measured on takes")
        if vocal is not None and not vocal.is_file():
            raise Refusal(f"--vocal {vocal} is not a file")
        judged = find_file(ctx.status, ctx.step.id, runner, None, None, ctx.calls, ctx.uploads)
        step = as_sent(ctx.step, judged.sent)
        given = given_audio(ctx.status, step, vocal)
        speaker = speaker_of(step)
        # The packages and weights come after the plan and the files, which may refuse for free.
        compared = self._voices(step, judged, runner) if voices else None
        models = self._tools.mouths()
        self._method += models.method
        track = self._openings(speaker, models, step, judged, runner)
        heard = self._sound(TAKE_SOUND, judged.path, runner)
        supplied = None
        if given is not None and given.problem is not None:
            self._notes.append(f"{given.source} is not read: {given.problem}")
        elif given is not None and given.path is not None:
            supplied = self._sound(given.source, given.path, runner, given.start_s, given.length_s)
        follow = None if supplied is None else self._follow(supplied, heard)
        speech, speech_from = (heard, TAKE_SOUND) if heard is not None else (None, None)
        if supplied is not None and given is not None:
            if self._too_short(supplied, given.source, follow):
                LOG.info(
                    "the mouth is read against the take's own sound: %s is short", given.source
                )
            else:
                speech, speech_from = supplied, given.source
        lip = self._lip(speech, track, speaker)
        measures: JsonObject = {"lip_offset": lip.as_document()}
        if follow is not None:
            measures["audio_follow"] = follow.as_document()
        if compared is not None:
            measures["speaker"] = [reading.as_document() for reading in compared]
        written = record_metrics(judged.path, judged.sha256, measures, self._method)
        notes = tuple(self._notes)
        return SoundReading(judged, speech_from, follow, lip, notes, written, compared)

    def _voices(
        self, step: Step, judged: JudgedFile, runner: ProcessRunner
    ) -> tuple[SpeakerReading, ...]:
        """Each speaking person's voice in the take against their voice line; the speaker model
        loads only when someone can be read."""
        status = self._ctx.status
        speaking = [
            Speaking(
                person.name, None if person.voice is None else voice_line(status, person.voice)
            )
            for person in speakers(step)
        ]
        identity = SpeakerIdentity(self._tools.speakers, runner, self._tools.samples)
        found = tuple(identity.read(judged.path, judged.sha256, speaking))
        self._method += identity.method
        return found

    def _sound(
        self,
        what: str,
        path: Path,
        runner: ProcessRunner,
        start_s: float | None = None,
        length_s: float | None = None,
    ) -> Envelope | None:
        try:
            return self._tools.sound(path, runner, start_s, length_s)
        except AudioError as error:
            LOG.warning("%s is not read: %s", what, error)
            self._notes.append(f"{what} is not read: {error}")
            return None

    def _too_short(self, supplied: Envelope, source: str, follow: AudioFollow | None) -> bool:
        """A line too short to read the mouth against, in a take whose sound follows it: the
        take's own sound is then the same voice, over the whole take."""
        seconds = len(supplied.values) / ENVELOPE_HZ
        plays_it = follow is not None and (follow.peak or 0.0) >= PLAYS_THE_LINE_PEAK
        if seconds >= MIN_SPAN_S or not plays_it:
            return False
        self._notes.append(
            f"{source} is {seconds:.2f} s, under the {MIN_SPAN_S:g} s a lip offset needs; the "
            "mouth is read against the take's own sound, which follows it"
        )
        return True

    def _follow(self, supplied: Envelope, heard: Envelope | None) -> AudioFollow:
        if heard is None:
            return AudioFollow(False)
        return audio_follow(supplied, heard)

    def _lip(self, speech: Envelope | None, track: MouthTrack, who: Speaker) -> LipOffset:
        if who.name is None:
            self._notes.append(f"no mouth is read: {who.problem}")
            return LipOffset(False)
        if speech is None:
            self._notes.append("no sound to read the mouth against")
            return LipOffset(False, person=who.name)
        return lip_offset(speech, track, who.name, self._lips)

    def _openings(
        self,
        who: Speaker,
        models: MouthModels,
        step: Step,
        judged: JudgedFile,
        runner: ProcessRunner,
    ) -> MouthTrack:
        if who.name is None:
            return MouthTrack((), 0)
        read = [
            (frame.seconds, models.reader.mouths(frame))
            for frame in self._tools.frames(judged.path, runner)
        ]
        if all(len(mouths) <= 1 for _, mouths in read):
            return MouthTrack(
                [(seconds, mouths[0].opening) for seconds, mouths in read if mouths], len(read)
            )
        if not who.named:
            self._notes.append(
                "the take shows several faces at once, and the request says none of them speaks"
            )
            return MouthTrack((), len(read))
        boxes = self._boxes_of(who.name, step, judged, runner)
        found = []
        for seconds, mouths in read:
            box = boxes.get(seconds)
            inside = [] if box is None else [mouth for mouth in mouths if _inside(mouth, box)]
            if len(inside) == 1:
                found.append((seconds, inside[0].opening))
        LOG.info("%s's mouth read in %d of %d frames", who.name, len(found), len(read))
        return MouthTrack(found, len(read))

    def _boxes_of(
        self, name: str, step: Step, judged: JudgedFile, runner: ProcessRunner
    ) -> dict[float, FaceBox]:
        """The speaker's face in each frame, told from the others by their reference faces."""
        models, people = self._faces_of(step, judged, runner)
        self._method += models.method
        frames = self._tools.frames(judged.path, runner)
        samples = sample_faces(frames, models, self._identity)
        boxes: dict[float, FaceBox] = {}
        for entry, faces in IdentityScorer(models.embedder, self._identity).grouped(
            samples, people
        ):
            flags = entry.get("flags")
            # A mirror moves its lips too, but the voice is the person's.
            if entry.get("person") != name or (isinstance(flags, list) and REFLECTION in flags):
                continue
            boxes.update((face.seconds, face.box) for face in faces)
        if not boxes:
            self._notes.append(f"{name}'s face is not told apart from the others in any frame")
        return boxes


def _follow_text(follow: AudioFollow | None) -> str:
    if follow is None:
        return "audio-follow: not measured, the request gave the take no audio to follow"
    if not follow.readable or follow.lag_s is None:
        return "audio-follow: cannot tell"
    lag = f"{abs(follow.lag_s):g} s {'late' if follow.lag_s > 0 else 'early'}"
    when = "on time" if follow.lag_s == 0 else lag
    return f"audio-follow: peak {follow.peak}, the take's sound {when}"


def _lip_text(lip: LipOffset, rules: LipSyncRules) -> str:
    who = f" of {lip.person}" if lip.person else ""
    if lip.follows is False:
        return (
            f"lip offset{who}: the mouth does not follow the speech within 300 ms either way, "
            f"peak {lip.peak}: {rules.reading(lip)} (data/lip_sync.json)"
        )
    if not lip.readable or lip.ms is None:
        return f"lip offset{who}: cannot tell"
    side = "the sound first" if lip.ms > 0 else "the sound late" if lip.ms < 0 else "in step"
    return (
        f"lip offset{who}: {lip.ms:+d} ms, {side}, peak {lip.peak}: "
        f"{rules.reading(lip)} (data/lip_sync.json)"
    )


def _voices_text(voices: Sequence[SpeakerReading]) -> str:
    if not voices:
        return "voice: not compared, the request says nobody it shows speaks"
    reasons = {voice.why for voice in voices}
    if len(voices) > 1 and len(reasons) == 1 and not any(voice.readable for voice in voices):
        return f"voice: cannot tell, {reasons.pop()}"
    parts = [
        f"{voice.person} {voice.similarity:g} over {voice.speech_s:g} s of speech"
        if voice.readable
        else f"{voice.person} cannot tell, {voice.why}"
        for voice in voices
    ]
    return f"voice: {'; '.join(parts)} (cosine to the voice line; no threshold)"


def sound_text(reading: SoundReading, rules: LipSyncRules) -> str:
    name = reading.file.path.name
    lines = [f"sound of {name}, kept in {reading.written.name}"]
    if reading.speech_from is not None:
        lines.append(f"  speech from {clipped(reading.speech_from, 120)}")
    lines += [f"  {_follow_text(reading.follow)}", f"  {_lip_text(reading.lip, rules)}"]
    if reading.voices is not None:
        lines.append(f"  {_voices_text(reading.voices)}")
    lines += [f"  note: {note}" for note in reading.notes]
    lines.append("display only: no verdict reads these values, and their floors are UNTESTED")
    return "\n".join(lines) + "\n"
