"""Word-level transcript of a media file with a local faster-whisper model, saved as JSON."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from dvrkit import optional
from dvrkit.errors import ResolveError
from dvrkit.validate import is_number, require_non_negative, require_text
from dvrkit.weights import WeightsCache, pinned_model, weights_dir

if TYPE_CHECKING:
    from types import ModuleType

    import numpy as np
    import numpy.typing as npt

    Samples = npt.NDArray[np.float32]

logger = logging.getLogger("dvrkit.transcribe")

# The GPU belongs to Resolve, and running out of memory there can freeze its script server.
DEFAULT_DEVICE = "cpu"
# int8 is the usual compact, fast choice on a CPU.
DEFAULT_COMPUTE_TYPE = "int8"
# faster-whisper's own default, pinned so an upgrade of the package cannot change a transcript.
BEAM_SIZE = 5
# The model in the weights cache that a run without --model uses.
CACHED_MODEL = "whisper-large-v3-turbo"
# The rate faster-whisper decodes to; a window is cut from samples at this rate.
SAMPLE_RATE = 16_000


class RawWord(Protocol):
    """A word as the model reports it; its text carries the space the model puts before it."""

    @property
    def word(self) -> str: ...

    @property
    def start(self) -> float: ...

    @property
    def end(self) -> float: ...

    @property
    def probability(self) -> float: ...


class RawSegment(Protocol):
    """A segment as the model reports it; `words` is None when it gave no word times."""

    @property
    def start(self) -> float: ...

    @property
    def end(self) -> float: ...

    @property
    def text(self) -> str: ...

    @property
    def words(self) -> Sequence[RawWord] | None: ...


class RawInfo(Protocol):
    """What the model says about the whole file."""

    @property
    def language(self) -> str: ...

    @property
    def duration(self) -> float: ...


class SpeechModel(Protocol):
    """The part of faster-whisper's WhisperModel that is used; segments arrive one by one."""

    def transcribe(
        self,
        audio: str | Samples,
        *,
        language: str,
        word_timestamps: bool,
        beam_size: int,
        vad_filter: bool,
    ) -> tuple[Iterable[RawSegment], RawInfo]: ...


class Decode(Protocol):
    """faster-whisper's decode_audio: the sound of a file as mono samples at a rate."""

    def __call__(self, input_file: str, sampling_rate: int) -> Samples: ...


def _require_str(value: object, name: str) -> None:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string, got {value!r}")


def _require_probability(value: object, name: str) -> None:
    if not is_number(value) or not 0 <= value <= 1:
        raise ValueError(f"{name} must be a number from 0 to 1, got {value!r}")


def _require_span(start: object, end: object, label: str) -> None:
    first = require_non_negative(start, f"start of {label}")
    last = require_non_negative(end, f"end of {label}")
    if last < first:
        raise ValueError(f"{label} ends at {last} s, before it starts at {first} s")


@dataclass(frozen=True)
class Word:
    """One spoken word; times are seconds from the start of the media."""

    text: str
    start: float
    end: float
    probability: float

    def __post_init__(self) -> None:
        _require_str(self.text, "the text of a word")
        label = f"word {self.text!r}"
        _require_span(self.start, self.end, label)
        _require_probability(self.probability, f"probability of {label}")


@dataclass(frozen=True)
class Segment:
    """A stretch of speech and the words in it; times are seconds from the start of the media."""

    start: float
    end: float
    text: str
    words: tuple[Word, ...]

    def __post_init__(self) -> None:
        _require_str(self.text, "the text of a segment")
        _require_span(self.start, self.end, "the segment")
        if not isinstance(self.words, tuple) or not all(isinstance(w, Word) for w in self.words):
            raise ValueError(f"the words of a segment must be a tuple of Word, got {self.words!r}")


def _segment_from(raw: RawSegment, number: int, offset: float = 0.0) -> Segment:
    """`offset` is where a window starts, so the times stay seconds from the start of the media."""
    text = raw.text.strip()
    try:
        words = tuple(
            Word(word.word.strip(), word.start + offset, word.end + offset, word.probability)
            for word in raw.words or ()
        )
        return Segment(raw.start + offset, raw.end + offset, text, words)
    except ValueError as error:
        # A repaired time would put a caption at the wrong moment, so bad data is refused.
        logger.error("segment %d (%r) is unusable: %s", number, text, error)
        raise ValueError(f"segment {number} ({text!r}): {error}") from error


def _require_path(value: object, name: str) -> None:
    if not isinstance(value, Path):
        raise ValueError(f"{name} must be a pathlib.Path, got {value!r}")


def _require_model_folder(model_dir: Path) -> None:
    _require_path(model_dir, "model_dir")
    if not model_dir.exists():
        raise FileNotFoundError(f"model folder not found: {model_dir}")
    if not model_dir.is_dir():
        raise FileNotFoundError(f"model path is not a folder: {model_dir}")


def require_media(media: Path) -> None:
    """Refuses a media path that is not an existing file."""
    _require_path(media, "media")
    if not media.exists():
        raise FileNotFoundError(f"media file not found: {media}")
    if not media.is_file():
        raise FileNotFoundError(f"media path is not a file: {media}")


def _refusal(out: Path) -> FileExistsError:
    return FileExistsError(f"refusing to overwrite existing file: {out}")


def require_new_file(out: Path) -> None:
    """Refuses an output that exists, even as a dangling link, or whose folder cannot take it."""
    _require_path(out, "out")
    folder = out.parent
    if not folder.is_dir():
        raise FileNotFoundError(f"the folder of {out.name} does not exist: {folder}")
    # The folder comes first: in one that cannot be searched, even asking about the file fails.
    if not os.access(folder, os.W_OK | os.X_OK):
        raise PermissionError(f"the folder of {out.name} is not writable: {folder}")
    if out.exists() or out.is_symlink():
        raise _refusal(out)


def _speech_package() -> ModuleType:
    return optional.require_package("faster_whisper", "transcription")


def cached_model_folder() -> Path:
    """The pinned model's folder in the weights cache, its missing files fetched first."""
    # The model is 1.6 GB: without the package that loads it, none of it is fetched.
    _speech_package()
    return WeightsCache(weights_dir()).ensure(pinned_model(CACHED_MODEL))


def _require_window(window: object) -> tuple[float, float]:
    if not isinstance(window, tuple) or len(window) != 2:
        raise ValueError(f"window must be a (start, end) pair of seconds, got {window!r}")
    start, end = window
    _require_span(start, end, "the window")
    if end == start:
        raise ValueError(f"the window from {start} s to {end} s is empty")
    return float(start), float(end)


class Transcriber:
    """Turns the speech in a media file into segments with word times, using a local model."""

    def __init__(self, model: SpeechModel, decode: Decode | None = None) -> None:
        """`decode` reads the sound a window is cut from; without it only whole files are heard."""
        if not callable(getattr(model, "transcribe", None)):
            raise ValueError(f"model must have a transcribe method, got {model!r}")
        self._model = model
        self._decode = decode

    @classmethod
    def load(
        cls,
        model_dir: Path,
        device: str = DEFAULT_DEVICE,
        compute_type: str = DEFAULT_COMPUTE_TYPE,
    ) -> Transcriber:
        """Loads a converted faster-whisper model from a folder; nothing is ever downloaded."""
        _require_model_folder(model_dir)
        require_text(device, "device")
        require_text(compute_type, "compute_type")
        package = _speech_package()
        logger.info("loading %s on %s (%s)", model_dir, device, compute_type)
        try:
            # A path that stopped being a folder would otherwise be fetched from the hub by name.
            model = package.WhisperModel(
                str(model_dir), device=device, compute_type=compute_type, local_files_only=True
            )
        except Exception as error:
            logger.error("cannot load the speech model from %s: %s", model_dir, error)
            raise ResolveError(f"cannot load the speech model from {model_dir}: {error}") from error
        return cls(model, package.decode_audio)

    def transcribe(
        self, media: Path, language: str, window: tuple[float, float] | None = None
    ) -> list[Segment]:
        """The speech in `media`, or in its `window` of seconds, as segments; [] for silence."""
        require_media(media)
        require_text(language, "language")
        offset = 0.0 if window is None else _require_window(window)[0]
        try:
            audio = str(media) if window is None else self._cut(media, window)
            # Captions are timed from word times, and without the voice-activity filter Whisper
            # invents text over long stretches of non-speech sound.
            raw_segments, info = self._model.transcribe(
                audio,
                language=language,
                word_timestamps=True,
                beam_size=BEAM_SIZE,
                vad_filter=True,
            )
        except IndexError as error:
            # faster-whisper fails with a bare IndexError on a file that has no audio track.
            logger.error("cannot read audio from %s: %s", media, error)
            raise ValueError(
                f"cannot read audio from {media}; the file may have no audio track"
            ) from error
        logger.info("language=%s duration=%.1fs", info.language, info.duration)
        segments = [
            _segment_from(raw, number, offset) for number, raw in enumerate(raw_segments, start=1)
        ]
        words = sum(len(segment.words) for segment in segments)
        logger.info("%d segments, %d words", len(segments), words)
        if not segments:
            logger.warning("no speech found in %s", media)
        return segments

    def _cut(self, media: Path, window: tuple[float, float]) -> Samples:
        if self._decode is None:
            raise ValueError("this transcriber has no decoder, so it cannot hear a window")
        samples = self._decode(str(media), sampling_rate=SAMPLE_RATE)
        start, end = (round(second * SAMPLE_RATE) for second in window)
        if start >= len(samples):
            raise ValueError(
                f"the window from {window[0]:g} s starts after the sound of {media} ends, "
                f"at {len(samples) / SAMPLE_RATE:.2f} s"
            )
        logger.info("hearing %g to %g s of %s", window[0], window[1], media)
        return samples[start:end]


def _transcript_bytes(segments: Sequence[Segment]) -> bytes:
    # Non-English words stay readable in the file instead of becoming \u escapes.
    text = json.dumps([asdict(s) for s in segments], indent=2, ensure_ascii=False)
    return f"{text}\n".encode()


def write_transcript(segments: Sequence[Segment], out: Path) -> None:
    """Writes the segments as JSON to a new file; a file that exists is never replaced."""
    for segment in segments:
        if not isinstance(segment, Segment):
            raise ValueError(f"segments must hold Segment objects, got {segment!r}")
    require_new_file(out)
    # Encoding happens before the file exists, so a text that cannot be encoded leaves no file.
    data = _transcript_bytes(segments)
    try:
        handle = out.open("xb")
    except FileExistsError as error:
        # Another run created the file after the check above.
        raise _refusal(out) from error
    written = False
    try:
        with handle:
            handle.write(data)
        written = True
    except OSError as error:
        logger.error("cannot write %s: %s", out, error)
        raise OSError(f"cannot write {out}: {error}") from error
    finally:
        if not written:
            # The file is this call's own, and a half-written one would block every later run.
            out.unlink(missing_ok=True)
    logger.info("wrote %d segments to %s", len(segments), out)
