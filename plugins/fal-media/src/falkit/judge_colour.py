"""How much colour an edit kept: ffmpeg's mean saturation of the picture against its source's,
or, for an edit made from several pictures, of each person's face against their face picture.
A subject drawn on a plain ground is read over the subject only."""

from __future__ import annotations

import logging
import math
import re
import tempfile
from collections.abc import Callable, Generator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from falkit.config import COLOUR_CHECK_PATH, FRAME_TIMEOUT_SECONDS
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.face_frames import ColourFrame, face_frames
from falkit.face_identity import REFLECTION, IdentityRules, IdentityScorer, Person, sample_faces
from falkit.face_models import FaceBox, FaceModels
from falkit.fetch_frame import FFMPEG
from falkit.fetch_process import ProcessRunner
from falkit.judge_ground import HEIGHT, WIDTH, find_ground
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import clipped, quoted
from falkit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1
# Name -> (lowest, highest): a value outside is a slip of the unit, not a setting.
_BOUNDS: Mapping[str, tuple[float, float]] = {"min_share": (0.01, 1.0), "min_source": (0.0, 50.0)}
# `lavfi.signalstats.SATAVG=62.3333` is what ffmpeg's metadata filter logs for the frame.
_SATAVG = re.compile(r"lavfi\.signalstats\.SATAVG=(\S+)")
_FILTER = "signalstats,metadata=mode=print:key=lavfi.signalstats.SATAVG"
# What of a source a subject drawn on a plain ground is held against: the middle half, where a
# screenshot or a photo puts what it shows, without the sky and the floor round it (UNTESTED
# beyond three screenshots).
SUBJECT_CENTRE_SOURCE = (0.25, 0.25, 0.5, 0.5)
# Ground pixels turn grey and the rest keeps its colour, then the mean is read. All three inputs
# are planar rgb, so that the mask means the same on every plane.
_SUBJECT_GRAPH = (
    "[1:v][0:v]scale2ref=flags=bilinear[mask][edit];[mask]format=gbrp[plane];"
    "[edit]format=gbrp,split[kept][grey];[grey]hue=s=0,format=gbrp[bare];"
    f"[kept][bare][plane]maskedmerge,{_FILTER}"
)
# A region that reaches the picture's edge may sum past 1 by a rounding step.
_SLACK = 1e-9


class ColourCheckError(FalError):
    """The colour check's data file breaks a rule of its own format."""


class ColourMeasureError(FalError):
    """ffmpeg could not give the mean saturation of a picture."""


@dataclass(frozen=True)
class ColourCheck:
    """What an edit's share of its source's colour is compared with, from the data file."""

    version: str
    source: str
    decided_on: date
    min_share: float
    min_source: float

    @classmethod
    def parse(cls, document: object, origin: str = "colour check data") -> ColourCheck:
        return _Reader(origin).check(document)

    @classmethod
    def load(cls, path: Path = COLOUR_CHECK_PATH) -> ColourCheck:
        try:
            document = read_json_file(path, "colour check data")
        except (StrictJsonError, OSError) as error:
            LOG.warning("colour check data %s cannot be read: %s", path, error)
            raise ColourCheckError(str(error)) from error
        found = cls.parse(document, str(path))
        LOG.debug("colour check data %s: version %s", path, found.version)
        return found


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, ColourCheckError)

    def check(self, document: object) -> ColourCheck:
        top = self.as_object(document, "the file")
        self.require_keys(
            top,
            "the file",
            ("schema_version", "version", "decided_on", "source", "what", "thresholds"),
        )
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_text(top, "what", "the file")
        values = self._values(self.as_object(top["thresholds"], "thresholds"))
        return ColourCheck(
            version=self.require_text(top, "version", "the file"),
            source=self.require_text(top, "source", "the file"),
            decided_on=self.require_day(top, "decided_on", "the file"),
            min_share=values["min_share"],
            min_source=values["min_source"],
        )

    def _values(self, body: Mapping[str, object]) -> dict[str, float]:
        self.require_keys(body, "thresholds", tuple(_BOUNDS))
        found: dict[str, float] = {}
        for name, (low, high) in _BOUNDS.items():
            where = f"thresholds/{name}"
            entry = self.as_object(body[name], where)
            self.require_keys(entry, where, ("value", "unit", "means"))
            self.require_text(entry, "unit", where)
            self.require_text(entry, "means", where)
            value = entry["value"]
            if not is_number(value) or not low <= value <= high:
                raise self.failure(
                    f"{where}/value",
                    f"must be a number from {low:g} to {high:g}, got {quoted(value)}",
                )
            found[name] = float(value)
        return found


@lru_cache(maxsize=1)
def shipped_colour_check() -> ColourCheck:
    """The check that came with the plugin, read once per process."""
    return ColourCheck.load()


@dataclass(frozen=True)
class Region:
    """A part of a picture in shares of its width and height, from its top left corner."""

    left: float
    top: float
    width: float
    height: float

    def __post_init__(self) -> None:
        for name in ("left", "top", "width", "height"):
            if not is_number(getattr(self, name)):
                raise ValueError(f"{name} must be a number, got {quoted(getattr(self, name))}")
        ends = (self.left + self.width, self.top + self.height)
        if self.left < 0 or self.top < 0 or max(ends) > 1 + _SLACK:
            raise ValueError(f"a region lies inside its picture, got {self!r}")
        if self.width <= 0 or self.height <= 0:
            raise ValueError(f"a region has a size, got {self!r}")

    @property
    def crop(self) -> str:
        shares = (self.width, self.height, self.left, self.top)
        return "crop=w=iw*{:.6f}:h=ih*{:.6f}:x=iw*{:.6f}:y=ih*{:.6f}".format(*shares)


def face_region(frame: ColourFrame, box: FaceBox) -> Region | None:
    """The inner face, inside its eyes, nose and mouth corners; hair and background stay out."""
    xs = [min(max(x, 0.0), frame.width) for x, _ in box.points]
    ys = [min(max(y, 0.0), frame.height) for _, y in box.points]
    width, height = max(xs) - min(xs), max(ys) - min(ys)
    if width <= 0 or height <= 0:
        return None
    return Region(
        min(xs) / frame.width, min(ys) / frame.height, width / frame.width, height / frame.height
    )


def _command(picture: Path, region: Region | None) -> list[str]:
    measured = _FILTER if region is None else f"{region.crop},{_FILTER}"
    return [
        FFMPEG,
        *["-nostdin", "-nostats", "-v", "info", "-protocol_whitelist", "file"],
        *["-i", str(picture), "-map", "0:v:0", "-frames:v", "1"],
        *["-vf", measured, "-f", "null", "-"],
    ]


def _parsed(stderr: str, name: str) -> float:
    match = _SATAVG.search(stderr)
    if match is None:
        raise ColourMeasureError(f"ffmpeg gave no mean saturation for {quoted(name)}")
    try:
        value = float(match[1])
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value < 0:
        raise ColourMeasureError(
            f"ffmpeg gave {quoted(name)} a mean saturation of {quoted(match[1])}"
        )
    return value


def mean_saturation(picture: Path, runner: ProcessRunner, region: Region | None = None) -> float:
    """The mean saturation by ffmpeg's signalstats (SATAVG) of the picture or one region of it."""
    if not isinstance(picture, Path) or not picture.is_file():
        raise ValueError(f"picture must be a file, got {quoted(picture)}")
    done = runner.run(_command(picture, region), FRAME_TIMEOUT_SECONDS)
    if done.returncode != 0:
        reason = clipped(done.stderr) or f"exit status {done.returncode}"
        raise ColourMeasureError(f"ffmpeg could not measure {quoted(picture.name)}: {reason}")
    value = _parsed(done.stderr, picture.name)
    LOG.debug("%s: mean saturation %.4g", picture.name, value)
    return value


@dataclass(frozen=True)
class ColourKept:
    """The mean saturation of an edit and of the picture it was made from."""

    edit: float
    source: float
    min_share: float
    # The edit was read over its subject only, the plain ground it stands on left out.
    subject_only: bool = False

    def __post_init__(self) -> None:
        if not is_number(self.edit) or self.edit < 0:
            raise ValueError(f"edit must be a saturation, 0 or more, got {quoted(self.edit)}")
        if not is_number(self.source) or self.source <= 0:
            raise ValueError(f"source must be a positive saturation, got {quoted(self.source)}")
        if not is_number(self.min_share) or not 0 < self.min_share <= 1:
            raise ValueError(f"min_share must be above 0 and at most 1, got {self.min_share!r}")

    @property
    def share(self) -> float:
        """The share of the source's saturation the edit kept; above 1 when it gained colour."""
        return self.edit / self.source

    @property
    def lost(self) -> bool:
        return self.share < self.min_share


def colour_kept(
    edit: float, source: float, check: ColourCheck, subject_only: bool = False
) -> ColourKept | None:
    """The comparison; None when the source has too little colour for a share to mean anything."""
    if not is_number(source) or source < 0:
        raise ValueError(f"source must be a saturation, 0 or more, got {quoted(source)}")
    if source <= check.min_source:
        LOG.info("a source of mean saturation %.4g has too little colour to compare", source)
        return None
    found = ColourKept(edit, source, check.min_share, subject_only)
    LOG.info("the edit kept %.0f %% of its source's colour", found.share * 100)
    return found


def subject_saturation(picture: Path, runner: ProcessRunner) -> float | None:
    """The mean saturation over what is not the plain ground; None where it has no plain ground."""
    if not isinstance(picture, Path) or not picture.is_file():
        raise ValueError(f"picture must be a file, got {quoted(picture)}")
    with tempfile.TemporaryDirectory(prefix="falkit-ground-") as folder:
        small, mask = Path(folder, "small.rgb"), Path(folder, "mask.pgm")
        scaled = f"scale={WIDTH}:{HEIGHT}:flags=area,format=rgb24"
        read = [FFMPEG, "-nostdin", "-nostats", "-v", "error", "-i", str(picture)]
        done = runner.run(
            [*read, "-frames:v", "1", "-vf", scaled, "-f", "rawvideo", str(small)],
            FRAME_TIMEOUT_SECONDS,
        )
        if done.returncode != 0 or not small.is_file():
            reason = clipped(done.stderr) or f"exit status {done.returncode}"
            raise ColourMeasureError(f"ffmpeg could not read {quoted(picture.name)}: {reason}")
        ground = find_ground(small.read_bytes())
        if ground is None:
            return None
        mask.write_bytes(f"P5\n{WIDTH} {HEIGHT}\n255\n".encode("ascii") + ground.mask)
        command = [
            FFMPEG,
            "-nostdin",
            "-nostats",
            "-v",
            "info",
            "-i",
            str(picture),
            "-i",
            str(mask),
        ]
        command += ["-filter_complex", _SUBJECT_GRAPH, "-frames:v", "1", "-f", "null", "-"]
        done = runner.run(command, FRAME_TIMEOUT_SECONDS)
    if done.returncode != 0:
        reason = clipped(done.stderr) or f"exit status {done.returncode}"
        raise ColourMeasureError(f"ffmpeg could not measure {quoted(picture.name)}: {reason}")
    value = _parsed(done.stderr, picture.name) / (1 - ground.share)
    LOG.debug(
        "%s: subject saturation %.4g, ground %.0f %%", picture.name, value, ground.share * 100
    )
    return value


def measure_edit(
    edit: Path,
    source: Path,
    runner: ProcessRunner,
    check: ColourCheck,
    plain_ground: bool = False,
) -> ColourKept | None:
    """Both pictures measured by ffmpeg and compared; None for a source with too little colour.

    With `plain_ground` the edit is a subject on a plain ground of its own making, which would
    drag a whole-picture mean down: it is also read over the subject and the source over its
    middle half. Of the two readings the one that kept more counts, so that cutting the ground
    away never turns a picture that passed whole into a loss; an edit with no plain ground to
    cut away is read whole, like any other.
    """
    whole = colour_kept(mean_saturation(edit, runner), mean_saturation(source, runner), check)
    subject = subject_saturation(edit, runner) if plain_ground else None
    if subject is None:
        return whole
    centre = mean_saturation(source, runner, Region(*SUBJECT_CENTRE_SOURCE))
    on_subject = colour_kept(subject, centre, check, subject_only=True)
    if on_subject is None or (whole is not None and whole.share >= on_subject.share):
        return whole
    return on_subject


FrameSource = Callable[[Path, ProcessRunner], Generator[ColourFrame]]


@dataclass(frozen=True)
class FacePicture:
    """A picture an edit was made from that shows one person's face, by its label on the sheet."""

    label: str
    path: Path


@dataclass(frozen=True)
class FaceKept:
    """The colour one person's face kept against the most colourful face picture of them."""

    person: str
    label: str
    kept: ColourKept


@dataclass(frozen=True)
class _Face:
    label: str
    identity: object
    saturation: float


class FaceColours:
    """Each person's face in an edit made from several pictures, against their face pictures.

    A share of the whole picture holds for one source only: a face pasted onto a grey place
    would read as lost, and a grey face on a colourful place as kept.
    """

    def __init__(
        self,
        models: FaceModels,
        rules: IdentityRules,
        runner: ProcessRunner,
        check: ColourCheck,
        frames: FrameSource = face_frames,
    ) -> None:
        self._models = models
        self._rules = rules
        self._runner = runner
        self._check = check
        self._frames = frames

    def kept(
        self, edit: Path, people: Mapping[str, Sequence[FacePicture]]
    ) -> tuple[list[FaceKept], list[str]]:
        """What each person's face kept, and why any of them is not measured."""
        notes: list[str] = []
        known = {name: self._faces(name, pictures, notes) for name, pictures in people.items()}
        shown = [
            Person(name, tuple(face.identity for face in faces)) for name, faces in known.items()
        ]
        frame = self._first(edit)
        found: list[FaceKept] = []
        if frame is None:
            notes.append(f"{quoted(edit.name)} gave no frame to find faces in")
            return found, notes
        samples = sample_faces([frame], self._models, self._rules)
        grouped = IdentityScorer(self._models.embedder, self._rules).grouped(samples, shown)
        placed = {
            str(entry["person"]): faces[0].box
            for entry, faces in grouped
            if "person" in entry and faces and REFLECTION not in _flags(entry)
        }
        for name, faces in known.items():
            if not faces:
                continue
            box = placed.get(name)
            region = None if box is None else face_region(frame, box)
            if region is None:
                notes.append(f"the face of {name} is not found in the picture")
                continue
            source = max(faces, key=lambda face: face.saturation)
            edited = mean_saturation(edit, self._runner, region)
            kept = colour_kept(edited, source.saturation, self._check)
            if kept is None:
                notes.append(f"the face of {name} in {source.label} has too little colour")
                continue
            found.append(FaceKept(name, source.label, kept))
        return found, notes

    def _faces(self, name: str, pictures: Sequence[FacePicture], notes: list[str]) -> list[_Face]:
        faces: list[_Face] = []
        for picture in pictures:
            frame = self._first(picture.path)
            box = None if frame is None else self._largest(frame)
            region = None if frame is None or box is None else face_region(frame, box)
            if frame is None or box is None or region is None:
                continue
            saturation = mean_saturation(picture.path, self._runner, region)
            identity = self._models.embedder.embed(frame, box)
            faces.append(_Face(picture.label, identity, saturation))
        if not faces:
            labels = ", ".join(picture.label for picture in pictures)
            notes.append(f"{labels} shows no face of {name} large enough to read")
        return faces

    def _first(self, path: Path) -> ColourFrame | None:
        frames = self._frames(path, self._runner)
        try:
            return next(frames, None)
        finally:
            frames.close()

    def _largest(self, frame: ColourFrame) -> FaceBox | None:
        side = self._rules.min_face_side
        faces = [
            box for box in self._models.detector.detect(frame) if min(box.width, box.height) >= side
        ]
        return max(faces, key=lambda box: box.width * box.height, default=None)


def _flags(entry: Mapping[str, object]) -> list[object]:
    flags = entry.get("flags")
    return flags if isinstance(flags, list) else []
