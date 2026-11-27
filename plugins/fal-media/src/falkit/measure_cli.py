"""`falkit measure`: what the measures read in a fetched file, kept beside it; display only."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable, Generator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK, EXIT_REFUSED, EXIT_SETUP, PROG, refuse
from falkit.estimate_render import JsonObject
from falkit.face_frames import ColourFrame, face_frames
from falkit.face_identity import (
    REFLECTION,
    IdentityRules,
    IdentityScorer,
    Person,
    SampledFace,
    sample_faces,
    shipped_identity_rules,
)
from falkit.face_models import FaceBox, FaceDetector, FaceModels, open_face_models
from falkit.face_skin import Skin, face_skin, skin_entry
from falkit.fetch_http import UrllibTransport
from falkit.fetch_process import ProcessRunner, ToolMissingError
from falkit.journal_store import Journal, JournalFactory
from falkit.judge_context import JudgeContext, load_context
from falkit.judge_files import JudgedFile, ReferenceFile, find_file, reference_files
from falkit.judge_record import record_path
from falkit.judge_sent import as_sent
from falkit.judge_sheet import person_references
from falkit.ledger_cli_args import call_id
from falkit.ledger_cli_write import Refusal
from falkit.lip_offset import shipped_lip_sync
from falkit.measure_sound import SoundMeasure, SoundTools, sound_text
from falkit.measure_speech import MIN_SPEECH_SCORE, SpeechMeasure, SpeechTools, speech_text
from falkit.metrics_file import record_metrics
from falkit.ml_packages import MissingPackageError
from falkit.ml_weights import WeightsCache, WeightsError, weights_home
from falkit.plan_model import Step
from falkit.plan_shows import ShownPerson
from falkit.plan_sources import PlanSources
from falkit.plan_status import StepStatus
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.trim_window import measured_window, window_text

LOG = logging.getLogger(__name__)

FrameSource = Callable[[Path, ProcessRunner], Generator[ColourFrame]]
_FETCHED = ("fetched", "verified")
DISPLAY_ONLY = (
    "display only: no verdict reads these values, and their floors are UNTESTED "
    "(data/face_identity.json)"
)


def _image_number(text: str) -> int:
    try:
        number = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"--image is a number from 1, got {text!r}") from None
    if number < 1:
        raise argparse.ArgumentTypeError(f"--image counts from 1, got {number}")
    return number


def _shipped_models() -> FaceModels:
    return open_face_models(WeightsCache(weights_home(), UrllibTransport()))


@dataclass(frozen=True)
class MeasureTools:
    """What decodes frames and what reads faces; tests replay a live run instead."""

    models: Callable[[], FaceModels] = _shipped_models
    frames: FrameSource = face_frames
    sound: SoundTools = field(default_factory=SoundTools)
    speech: SpeechTools = field(default_factory=SpeechTools)


@dataclass(frozen=True)
class FaceReading:
    file: JudgedFile
    entries: list[JsonObject]
    samples: int
    notes: tuple[str, ...]
    written: Path


def _key(name: str) -> str:
    return name.strip().casefold()


class _SkinReader:
    """Reads the skin of each face found while its frame's pixels are still at hand."""

    def __init__(self, detector: FaceDetector) -> None:
        self._detector = detector
        self.skins: dict[tuple[float, FaceBox], Skin] = {}

    def detect(self, frame: ColourFrame) -> tuple[FaceBox, ...]:
        boxes = self._detector.detect(frame)
        for box in boxes:
            skin = face_skin(frame, box)
            if skin is not None:
                self.skins[frame.seconds, box] = skin
        return boxes


class FaceMeasure:
    """One request's file, its people with their reference faces, the faces scored and kept."""

    def __init__(
        self,
        ctx: JudgeContext,
        tools: MeasureTools,
        rules: IdentityRules,
        image: int | None = None,
    ) -> None:
        self._ctx = ctx
        self._tools = tools
        self._rules = rules
        self._image = image
        self._notes: list[str] = []
        self._sheet_skins: dict[str, list[Skin]] = {}

    def run(self) -> FaceReading:
        ctx, runner = self._ctx, self._ctx.sources.runner()
        judged = find_file(
            ctx.status, ctx.step.id, runner, None, None, ctx.calls, ctx.uploads, self._image
        )
        step = as_sent(ctx.step, judged.sent)
        # The packages and weights come after the plan and the file, which may refuse for free.
        models = self._tools.models()
        people = self.people(step, judged, models, runner)
        reader = _SkinReader(models.detector)
        frames = self._tools.frames(judged.path, runner)
        samples = sample_faces(frames, replace(models, detector=reader), self._rules)
        scorer = IdentityScorer(models.embedder, self._rules)
        entries = [
            self._with_skin(entry, faces, reader.skins)
            for entry, faces in scorer.grouped(samples, people)
        ]
        written = record_metrics(judged.path, judged.sha256, {"faces": entries}, models.method)
        LOG.info(
            "faces of %s: %d samples, %d entries", judged.path.name, len(samples), len(entries)
        )
        return FaceReading(judged, entries, len(samples), tuple(self._notes), written)

    def people(
        self, step: Step, judged: JudgedFile, models: FaceModels, runner: ProcessRunner
    ) -> list[Person]:
        """Each person the request shows, with their sheet's faces and their accepted takes'."""
        shown = () if step.shows is None or step.shows.people is None else step.shows.people
        labels = person_references(self._ctx.plan, step)
        files = {
            ref.label: ref
            for ref in reference_files(self._ctx.status, step, judged.sent, self._ctx.uploads)
        }
        found: list[Person] = []
        for person in shown:
            listed = [files[label] for label in labels.get(_key(person.name), ())]
            sheet = [self._reference(person.name, ref, models, runner) for ref in listed]
            # With an identity master the faces are compared with it alone, not with takes.
            accepted = [] if person.identity is not None else self._accepted(person, models, runner)
            identities = tuple(each for each in [*sheet, *accepted] if each is not None)
            found.append(Person(person.name, identities))
        return found

    def _reference(
        self, name: str, ref: ReferenceFile, models: FaceModels, runner: ProcessRunner
    ) -> object | None:
        if ref.path is None or ref.problem is not None:
            self._notes.append(f"{ref.label} ({ref.source}) is not read: {ref.problem}")
            return None
        frame = self._first_frame(ref.path, runner)
        face = None if frame is None else self._largest(frame, models)
        if frame is None or face is None:
            self._notes.append(f"{ref.label} ({ref.source}) shows no face large enough to score")
            return None
        skin = face_skin(frame, face)
        if skin is not None:
            self._sheet_skins.setdefault(name, []).append(skin)
        return models.embedder.embed(frame, face)

    def _with_skin(
        self,
        entry: JsonObject,
        faces: Sequence[SampledFace],
        skins: Mapping[tuple[float, FaceBox], Skin],
    ) -> JsonObject:
        # A face cut by the frame's edge has no skin reading, and is left out of the colour only.
        found = [
            (face.seconds, skins[face.seconds, face.box])
            for face in faces
            if (face.seconds, face.box) in skins
        ]
        flags = entry.get("flags")
        # A mirror's colour is the glass's as much as the skin's, so no sheet is held against it.
        mirrored = isinstance(flags, list) and REFLECTION in flags
        person = entry.get("person")
        sheet = (
            self._sheet_skins.get(person, []) if isinstance(person, str) and not mirrored else []
        )
        skin = skin_entry(found, sheet)
        return entry if skin is None else {**entry, "skin": skin}

    def _accepted(
        self, person: ShownPerson, models: FaceModels, runner: ProcessRunner
    ) -> list[object]:
        """The first frame of each other take that shows this person alone and passed its judge."""
        found: list[object] = []
        for item in self._ctx.status.steps:
            if not _alone_in(item.step, person) or item.step.id == self._ctx.step.id:
                continue
            path = _passed_file(item)
            frame = None if path is None else self._first_frame(path, runner)
            if frame is None:
                continue
            faces = self._readable(frame, models)
            if len(faces) == 1:
                found.append(models.embedder.embed(frame, faces[0]))
            else:
                self._notes.append(
                    f"{item.step.id} passed, but its first frame holds {len(faces)} faces to "
                    f"score, so it is not one of {person.name}'s"
                )
        return found

    def _first_frame(self, path: Path, runner: ProcessRunner) -> ColourFrame | None:
        frames = self._tools.frames(path, runner)
        try:
            return next(frames, None)
        finally:
            frames.close()

    def _readable(self, frame: ColourFrame, models: FaceModels) -> list[FaceBox]:
        side = self._rules.min_face_side
        return [box for box in models.detector.detect(frame) if min(box.width, box.height) >= side]

    def _largest(self, frame: ColourFrame, models: FaceModels) -> FaceBox | None:
        faces = self._readable(frame, models)
        return max(faces, key=lambda box: box.width * box.height, default=None)


def _alone_in(step: Step, person: ShownPerson) -> bool:
    if step.kind != "video" or step.shows is None or step.shows.people is None:
        return False
    people = step.shows.people
    return len(people) == 1 and _key(people[0].name) == _key(person.name) and people[0].face_seen


def _passed_file(item: StepStatus) -> Path | None:
    """The chosen take's one file, where the judge record beside it passed these very bytes."""
    best = item.chosen
    if best is None or best.entry.state not in _FETCHED or len(best.entry.files) != 1:
        return None
    record = best.entry.files[0]
    recorded, digest = record.get("path"), record.get("sha256")
    if not isinstance(recorded, str) or not isinstance(digest, str):
        return None
    path = Path(recorded)
    try:
        document = read_json_file(record_path(path), "the record")
    except (StrictJsonError, OSError):
        return None
    if not isinstance(document, Mapping) or document.get("sha256") != digest:
        return None
    return path if document.get("decision") == "pass" and path.is_file() else None


_STRANGER = "like nobody the request shows"


def _described(entry: Mapping[str, object], strangers: int) -> str:
    """One entry in words; `strangers` counts the scored faces that match nobody shown."""
    who = str(entry["person"]) if "person" in entry else f"an extra face, {_STRANGER}"
    if not entry.get("readable"):
        if strangers:
            # Not "unreadable": the faces were found and scored, and none is this person.
            return (
                f"{who}: no face of the file was matched to them; {strangers} "
                f"{'face matches' if strangers == 1 else 'faces match'} nobody the request shows"
            )
        return f"{who}: no face found to score (none in view, or too small)"
    flags = entry.get("flags")
    shown = [] if not isinstance(flags, list) else [str(flag) for flag in flags]
    similarity = entry.get("similarity")
    if isinstance(similarity, Mapping):
        shown.insert(0, f"similarity median {similarity['median']}, min {similarity['min']}")
    skin = entry.get("skin")
    if isinstance(skin, Mapping):
        shown.append(_skin_text(skin))
    return f"{who}: {', '.join(shown)}" if shown else who


def _skin_text(skin: Mapping[str, object]) -> str:
    parts = [f"skin a* {skin['a']} b* {skin['b']}"]
    if "drift" in skin:
        parts.append(f"drift {skin['drift']} in the take")
    if "sheet_drift" in skin:
        parts.append(f"{skin['sheet_drift']} from the sheet")
    return ", ".join(parts)


def faces_text(reading: FaceReading) -> str:
    name = reading.file.path.name
    lines = [f"faces of {name}: {reading.samples} sampled, kept in {reading.written.name}"]
    strangers = sum(
        1 for entry in reading.entries if "person" not in entry and entry.get("readable")
    )
    lines += [f"  {_described(entry, strangers)}" for entry in reading.entries]
    lines += [f"  note: {note}" for note in reading.notes]
    lines.append(DISPLAY_ONLY)
    return "\n".join(lines) + "\n"


class MeasureCommand:
    name = "measure"
    summary = (
        "measure a request's fetched file and keep the values beside it as <file>.metrics.json: "
        "the faces against each person's references and their skin colour, or how the sound "
        "follows its audio and the lips (display only)"
    )

    def __init__(
        self,
        sources: PlanSources | None = None,
        journal: JournalFactory = Journal.at_default_home,
        tools: MeasureTools | None = None,
    ) -> None:
        self._sources = PlanSources() if sources is None else sources
        self._journal = journal
        self._tools = MeasureTools() if tools is None else tools

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        measures = parser.add_subparsers(dest="measure", required=True, metavar="measure")
        faces = measures.add_parser(
            "faces",
            help="score each face of the chosen take against each person's reference faces",
            description=(
                "Sample the request's chosen fetched file (a picture whole, a take twice a "
                "second), find the faces with YuNet and compare each with every reference face "
                "of each person the request shows (AuraFace): the pictures their references "
                "name (the identity master alone, where the request names one), and the first "
                "frame of each other take that shows them alone and passed its judge. The skin "
                "between the eyes and the mouth is read as CIELAB a* and b*, "
                "with its drift from the take's first second and from the reference pictures. "
                "The values go into <file>.metrics.json beside the file; no verdict and no sheet "
                "reads them. Needs numpy, opencv-contrib-python and the weights."
            ),
        )
        sound = measures.add_parser(
            "sound",
            help="how the take's sound follows its audio, and how far the speech is from the lips",
            description=(
                "Read the speech envelope (mono 16 kHz, the RMS of each 10 ms) of the audio the "
                "take was given: the --vocal file cut at the seconds of the request's @slice: "
                "sound, else target_audio_url, else audio_url, else the take's own sound. "
                "audio_follow is the peak of its correlation with the take's sound over a lag of "
                "up to 1 s either way. lip_offset correlates it with the opening of the mouth "
                "(Face Landmarker, 25 frames a second) over up to 300 ms either way, positive "
                "when the sound comes first; the mouth is the person the request says speaks, "
                "else the only face. A line under 3 s is read over the take's own sound instead "
                "when the take plays it (an audio-follow peak of 0.9 or more), and a mouth seen "
                "in most frames whose peak stays low does not follow the speech (follows false, "
                "data/lip_sync.json). With --speaker, the speech of the person the request says "
                "speaks is compared with their voice line: the cosine of their ECAPA speaker "
                "embeddings (speechbrain), which cannot tell with two speakers, under 3 s of "
                "speech or without a voice line. All go into <file>.metrics.json beside the "
                "take; no verdict reads them. Needs numpy and mediapipe, opencv-contrib-python "
                "when the speaker shares the frame with other faces, and torch, torchaudio and "
                "speechbrain with --speaker."
            ),
        )
        sound.add_argument(
            "--vocal",
            type=Path,
            metavar="FILE",
            help="the user's vocal, cut at the seconds of the request's @slice: sound",
        )
        sound.add_argument(
            "--speaker",
            action="store_true",
            help="also compare the speaking person's voice with their voice line (display only)",
        )
        speech = measures.add_parser(
            "speech",
            help="find talk in the take's own sound where the request plans none",
            description=(
                "Read the take's own sound (mono 16 kHz) with YAMNet on MediaPipe's audio "
                "classifier, in windows of 0.975 s, and keep each window whose loudest class "
                "is talk (Speech, Conversation, Babbling, Whispering and the like) at a score of "
                f"{MIN_SPEECH_SCORE:g} or more (UNTESTED). Where nobody the request shows "
                "speaks, no voice is given and the prompt quotes no line, such talk is flagged "
                "for the person to hear. The windows go into <file>.metrics.json beside the "
                "take; no verdict reads them. Needs numpy, mediapipe and the weights."
            ),
        )
        window = measures.add_parser(
            "window",
            help="find the padding and the drift of a take, and the window of it to keep",
            description=(
                "Read every frame of the request's chosen fetched take as the motion scan does "
                "and measure the head that only holds the first frame, the tail that only holds "
                "the last one and, on a shot planned with a still camera, the second the picture "
                "leaves the first frame for good (a camera that pulls back, or a subject that "
                "crosses the frame: the reading cannot tell them apart, so it cuts nothing). The "
                "window is the stretch clear of the head, the tail and what the scan found, "
                "nearest the request's expect.window and as long as it, else the longest. It goes "
                "into <file>.metrics.json beside the take, and `falkit ledger export` carries it "
                "as a usable stretch of source measure; the user's own --use still wins. The "
                "limits are in data/trim_window.json (UNTESTED). Free and local; needs ffmpeg."
            ),
        )
        faces.add_argument(
            "--image",
            type=_image_number,
            metavar="N",
            help="the picture to measure (from 1) when the request's call made several",
        )
        for parser_of in (faces, sound, speech, window):
            parser_of.add_argument(
                "plan", type=Path, metavar="PLAN", help="the plan.json with the request"
            )
            parser_of.add_argument(
                "--step", required=True, type=call_id, metavar="ID", help="the id of the request"
            )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        try:
            ctx = load_context(self._sources, args.plan, args.step, self._journal)
            if args.measure == "sound":
                text = self._sound(ctx, args.vocal, args.speaker)
            elif args.measure == "window":
                text = self._window(ctx)
            elif args.measure == "speech":
                text = speech_text(SpeechMeasure(ctx, self._tools.speech).run())
            else:
                text = self._faces(ctx, args.image)
        except Refusal as error:
            LOG.warning("measure %s refused: %s", args.measure, error)
            return refuse(PROG, err, error, EXIT_REFUSED)
        except (MissingPackageError, WeightsError, ToolMissingError) as error:
            LOG.warning("measure %s needs its setup: %s", args.measure, error)
            return refuse(PROG, err, error, EXIT_SETUP)
        out.write(text)
        return EXIT_OK

    def _window(self, ctx: JudgeContext) -> str:
        runner = ctx.sources.runner()
        judged = find_file(ctx.status, ctx.step.id, runner, None, None, ctx.calls, ctx.uploads)
        return window_text(judged.path.name, measured_window(ctx.step, judged, runner))

    def _faces(self, ctx: JudgeContext, image: int | None) -> str:
        return faces_text(FaceMeasure(ctx, self._tools, shipped_identity_rules(), image).run())

    def _sound(self, ctx: JudgeContext, vocal: Path | None, voices: bool) -> str:
        rules = shipped_identity_rules()

        def faces_of(
            step: Step, judged: JudgedFile, runner: ProcessRunner
        ) -> tuple[FaceModels, list[Person]]:
            models = self._tools.models()
            return models, FaceMeasure(ctx, self._tools, rules).people(step, judged, models, runner)

        lips = shipped_lip_sync()
        measure = SoundMeasure(ctx, self._tools.sound, (lips, rules), faces_of)
        reading = measure.run(vocal, voices)
        return sound_text(reading, lips)
