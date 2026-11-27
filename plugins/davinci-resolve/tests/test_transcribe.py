"""Transcripts: what the model's segments become, what is written, and what is refused."""

from __future__ import annotations

import contextlib
import errno
import importlib.abc
import logging
import math
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import FrozenInstanceError, dataclass, field, replace
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import IO, NoReturn

import numpy as np
import numpy.typing as npt
import pytest
from dvrkit import optional, transcribe
from dvrkit.errors import ResolveError
from dvrkit.optional import MissingPackageError, install_text
from dvrkit.transcribe import (
    Segment,
    Transcriber,
    Word,
    require_media,
    require_new_file,
    write_transcript,
)

LOGGER = "dvrkit.transcribe"
Samples = npt.NDArray[np.float32]
SOURCE_FOLDER = Path(transcribe.__file__).resolve().parents[1]
NO_BREAK_SPACE = chr(0xA0)
ZERO_WIDTH_SPACE = chr(0x200B)
INSTALL_ADVICE = (
    "faster_whisper is not installed, but transcription needs it; "
    f"install it with: {install_text('faster_whisper')}"
)


@dataclass(frozen=True)
class FakeWord:
    """A word as the model reports it, with the space it puts before the text."""

    word: str
    start: float
    end: float
    probability: float


@dataclass(frozen=True)
class FakeSegment:
    start: float
    end: float
    text: str
    words: Sequence[FakeWord] | None


@dataclass(frozen=True)
class FakeInfo:
    language: str = "en"
    duration: float = 12.5


HELLO = FakeSegment(
    0.0,
    1.5,
    " Hello there.",
    (FakeWord(" Hello", 0.0, 0.6, 0.98), FakeWord(" there.", 0.7, 1.5, 0.91)),
)
SECOND = FakeSegment(
    2.0,
    3.25,
    " Second line ",
    (FakeWord(" Second", 2.0, 2.5, 0.88), FakeWord(" line ", 2.5, 3.25, 0.76)),
)
SPEECH = (HELLO, SECOND)
# Written out apart from SPEECH, so the conversion is judged against numbers, not against itself.
HEARD = [
    Segment(
        0.0,
        1.5,
        "Hello there.",
        (Word("Hello", 0.0, 0.6, 0.98), Word("there.", 0.7, 1.5, 0.91)),
    ),
    Segment(
        2.0,
        3.25,
        "Second line",
        (Word("Second", 2.0, 2.5, 0.88), Word("line", 2.5, 3.25, 0.76)),
    ),
]
PINNED_JSON = """\
[
  {
    "start": 0.0,
    "end": 1.5,
    "text": "Hello there.",
    "words": [
      {
        "text": "Hello",
        "start": 0.0,
        "end": 0.6,
        "probability": 0.98
      },
      {
        "text": "there.",
        "start": 0.7,
        "end": 1.5,
        "probability": 0.91
      }
    ]
  },
  {
    "start": 2.0,
    "end": 3.25,
    "text": "Second line",
    "words": [
      {
        "text": "Second",
        "start": 2.0,
        "end": 2.5,
        "probability": 0.88
      },
      {
        "text": "line",
        "start": 2.5,
        "end": 3.25,
        "probability": 0.76
      }
    ]
  }
]
"""
GOOD_WORD = FakeWord(" Hello", 0.0, 1.0, 0.9)


def heard(
    start: float = 0.0,
    end: float = 1.0,
    text: str = " Hello",
    words: Sequence[FakeWord] | None = (GOOD_WORD,),
) -> FakeSegment:
    """One reported segment that is fine unless the test spoils a part of it."""
    return FakeSegment(start, end, text, words)


class OneShot:
    """Segments that can be walked once, as a decoder's generator can; a second walk is a bug."""

    def __init__(self, segments: Iterable[FakeSegment], then: Exception | None = None) -> None:
        self._items = iter(segments)
        self._then = then
        self.walks = 0
        self.pulled = 0

    def __iter__(self) -> OneShot:
        self.walks += 1
        if self.walks > 1:
            raise AssertionError("the segments were walked a second time")
        return self

    def __next__(self) -> FakeSegment:
        try:
            segment = next(self._items)
        except StopIteration:
            if self._then is not None:
                raise self._then from None
            raise
        self.pulled += 1
        return segment


class FakeModel:
    """Hands back prepared segments and notes how it was asked; no media is ever decoded."""

    def __init__(
        self, segments: Iterable[FakeSegment] = SPEECH, info: FakeInfo | None = None
    ) -> None:
        self.segments = segments
        self.info = info or FakeInfo()
        self.calls: list[dict[str, object]] = []
        self.failure: Exception | None = None
        self.on_call: Callable[[], None] | None = None

    def transcribe(
        self,
        audio: str | Samples,
        *,
        language: str,
        word_timestamps: bool,
        beam_size: int,
        vad_filter: bool,
    ) -> tuple[Iterable[FakeSegment], FakeInfo]:
        self.calls.append(
            {
                "audio": audio,
                "language": language,
                "word_timestamps": word_timestamps,
                "beam_size": beam_size,
                "vad_filter": vad_filter,
            }
        )
        if self.on_call is not None:
            self.on_call()
        if self.failure is not None:
            raise self.failure
        return self.segments, self.info


class FakePackage(ModuleType):
    """Stands in for the faster_whisper package: builds the fake model and notes how."""

    def __init__(self, model: FakeModel) -> None:
        super().__init__("faster_whisper")
        self.model = model
        self.loads: list[tuple[str, dict[str, object]]] = []
        self.failure: BaseException | None = None
        # Ten seconds of silence at the model's rate unless a test gives other sound.
        self.sound: Samples = np.zeros(10 * transcribe.SAMPLE_RATE, dtype=np.float32)
        self.decoded: list[tuple[str, int]] = []

    def WhisperModel(self, model_size_or_path: str, **options: object) -> FakeModel:
        self.loads.append((model_size_or_path, options))
        if self.failure is not None:
            raise self.failure
        return self.model

    def decode_audio(self, input_file: str, sampling_rate: int) -> Samples:
        self.decoded.append((input_file, sampling_rate))
        return self.sound


class Blocked(importlib.abc.MetaPathFinder):
    """Makes `import faster_whisper` fail the way it does on a machine that lacks the package."""

    def find_spec(
        self, fullname: str, path: Sequence[str] | None, target: ModuleType | None = None
    ) -> None:
        if fullname == "faster_whisper":
            raise ModuleNotFoundError(f"No module named {fullname!r}", name=fullname)


def install_package(monkeypatch: pytest.MonkeyPatch, model: FakeModel | None = None) -> FakePackage:
    package = FakePackage(model or FakeModel())
    monkeypatch.setitem(sys.modules, "faster_whisper", package)
    return package


def hide_package(monkeypatch: pytest.MonkeyPatch) -> None:
    """The package is absent whether or not it is installed on the machine running the tests."""
    monkeypatch.delitem(sys.modules, "faster_whisper", raising=False)
    monkeypatch.setattr(sys, "meta_path", [Blocked(), *sys.meta_path])


def says(call: Callable[[], object], message: str, error: type[Exception] = ValueError) -> None:
    """The call is refused with exactly this message."""
    with pytest.raises(error, match=f"^{re.escape(message)}$"):
        call()


@pytest.fixture
def log(caplog: pytest.LogCaptureFixture) -> Callable[[], list[tuple[int, str]]]:
    caplog.set_level(logging.DEBUG, logger=LOGGER)

    def lines() -> list[tuple[int, str]]:
        return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == LOGGER]

    return lines


@pytest.fixture
def media(tmp_path: Path) -> Path:
    path = tmp_path / "clip.wav"
    # The bytes are never read: the model is a fake.
    path.write_bytes(b"RIFF")
    return path


@pytest.fixture
def model_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "whisper-model"
    folder.mkdir()
    return folder


@pytest.fixture
def subfolder(tmp_path: Path) -> Path:
    folder = tmp_path / "subfolder"
    folder.mkdir()
    return folder


NOT_ROOT = pytest.mark.skipif(os.geteuid() == 0, reason="root can use any folder")


@contextlib.contextmanager
def locked(folder: Path, mode: int) -> Iterator[Path]:
    """The folder has this mode inside the block and is opened up again for the clean-up."""
    folder.chmod(mode)
    try:
        yield folder
    finally:
        folder.chmod(0o755)


@pytest.fixture
def model() -> FakeModel:
    return FakeModel()


@pytest.fixture
def package(monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> FakePackage:
    return install_package(monkeypatch, model)


@pytest.fixture
def transcriber(model: FakeModel) -> Transcriber:
    return Transcriber(model)


class TestWord:
    def test_holds_what_it_was_given(self) -> None:
        word = Word("hi", 0.5, 0.9, 0.8)

        assert (word.text, word.start, word.end, word.probability) == ("hi", 0.5, 0.9, 0.8)

    def test_cannot_be_changed_afterwards(self) -> None:
        word = Word("hi", 0.5, 0.9, 0.8)
        with pytest.raises(FrozenInstanceError):
            word.start = 0.6  # type: ignore[misc]

    def test_equal_words_are_equal_and_hash_alike(self) -> None:
        assert Word("hi", 0.5, 0.9, 0.8) == Word("hi", 0.5, 0.9, 0.8)
        assert len({Word("hi", 0.5, 0.9, 0.8), Word("hi", 0.5, 0.9, 0.8)}) == 1

    @pytest.mark.parametrize(("start", "end"), [(0.0, 0.0), (0, 1), (2.5, 2.5), (0.0, 3600.0)])
    def test_a_word_may_start_at_zero_and_may_last_no_time(self, start: float, end: float) -> None:
        word = Word("hi", start, end, 0.5)

        assert (word.start, word.end) == (start, end)

    @pytest.mark.parametrize("probability", [0.0, 1.0, 0.5, 1e-9])
    def test_a_probability_from_zero_to_one_is_taken(self, probability: float) -> None:
        assert Word("hi", 0.0, 1.0, probability).probability == probability

    @pytest.mark.parametrize(
        "probability",
        [-1e-12, -0.01, math.nextafter(1.0, 2.0), 1.5, math.nan, math.inf, None, True, "0.5"],
        ids=repr,
    )
    def test_a_probability_outside_zero_to_one_or_no_number_is_refused(
        self, probability: object
    ) -> None:
        message = f"probability of word 'hi' must be a number from 0 to 1, got {probability!r}"

        says(lambda: Word("hi", 0.0, 1.0, probability), message)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "bad", [-0.001, -1, math.nan, math.inf, -math.inf, None, "1", True], ids=repr
    )
    def test_a_start_that_is_no_time_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match=r"^start of word 'hi' must be"):
            Word("hi", bad, 5.0, 0.5)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "bad", [-0.001, -1, math.nan, math.inf, -math.inf, None, "1", True], ids=repr
    )
    def test_an_end_that_is_no_time_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match=r"^end of word 'hi' must be"):
            Word("hi", 0.0, bad, 0.5)  # type: ignore[arg-type]

    def test_a_word_that_ends_before_it_starts_is_refused(self) -> None:
        says(
            lambda: Word("hi", 0.9, 0.5, 0.5), "word 'hi' ends at 0.5 s, before it starts at 0.9 s"
        )

    def test_a_word_one_tick_short_of_its_start_is_still_backwards(self) -> None:
        start = 1.0
        end = math.nextafter(start, 0.0)

        with pytest.raises(ValueError, match="before it starts"):
            Word("hi", start, end, 0.5)

    @pytest.mark.parametrize("text", [None, 5, b"hi", ["hi"]], ids=repr)
    def test_the_text_must_be_a_string(self, text: object) -> None:
        message = f"the text of a word must be a string, got {text!r}"

        says(lambda: Word(text, 0.0, 1.0, 0.5), message)  # type: ignore[arg-type]

    def test_an_empty_text_is_still_a_text(self) -> None:
        assert Word("", 0.0, 0.0, 0.0).text == ""

    def test_a_word_with_several_faults_is_refused_for_the_first_one_in_reading_order(self) -> None:
        with pytest.raises(ValueError, match=r"^the text of a word must be"):
            Word(None, -1.0, 0.0, 5.0)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=r"^start of word 'hi' must be"):
            Word("hi", -1.0, 0.0, 5.0)
        with pytest.raises(ValueError, match=r"^probability of word 'hi' must be"):
            Word("hi", 0.0, 1.0, 5.0)

    def test_numpy_numbers_are_taken_as_numbers(self) -> None:
        word = Word("hi", np.float64(0.5), np.float64(0.75), np.float64(0.8))

        assert (word.start, word.end, word.probability) == (0.5, 0.75, 0.8)

    def test_a_copy_with_a_changed_field_is_checked_again(self) -> None:
        with pytest.raises(ValueError, match=r"^probability of word 'hi'"):
            replace(Word("hi", 0.0, 1.0, 0.5), probability=2.0)


class TestSegment:
    def test_holds_what_it_was_given(self) -> None:
        words = (Word("hi", 0.5, 0.9, 0.8),)
        segment = Segment(0.4, 1.0, "hi", words)

        assert (segment.start, segment.end, segment.text, segment.words) == (0.4, 1.0, "hi", words)

    def test_cannot_be_changed_afterwards(self) -> None:
        segment = Segment(0.0, 1.0, "hi", ())
        with pytest.raises(FrozenInstanceError):
            segment.text = "ho"  # type: ignore[misc]

    def test_a_segment_with_its_words_can_be_hashed(self) -> None:
        same = [Segment(0.0, 1.0, "hi", (Word("hi", 0.0, 1.0, 0.5),)) for _ in range(2)]

        assert len(set(same)) == 1

    def test_a_segment_may_hold_no_words(self) -> None:
        assert Segment(0.0, 1.0, "hi", ()).words == ()

    @pytest.mark.parametrize("bad", [-0.001, math.nan, math.inf, None, "1", True], ids=repr)
    def test_a_start_that_is_no_time_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match=r"^start of the segment must be"):
            Segment(bad, 5.0, "hi", ())  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad", [-0.001, math.nan, -math.inf, None, "1", True], ids=repr)
    def test_an_end_that_is_no_time_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match=r"^end of the segment must be"):
            Segment(0.0, bad, "hi", ())  # type: ignore[arg-type]

    def test_a_segment_that_ends_before_it_starts_is_refused(self) -> None:
        says(
            lambda: Segment(2.0, 1.0, "hi", ()),
            "the segment ends at 1.0 s, before it starts at 2.0 s",
        )

    def test_a_segment_may_last_no_time(self) -> None:
        assert Segment(2.0, 2.0, "", ()).end == 2.0

    @pytest.mark.parametrize("text", [None, 5, b"hi"], ids=repr)
    def test_the_text_must_be_a_string(self, text: object) -> None:
        message = f"the text of a segment must be a string, got {text!r}"

        says(lambda: Segment(0.0, 1.0, text, ()), message)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "words",
        [[Word("hi", 0.0, 1.0, 0.5)], None, "words", (Word("hi", 0.0, 1.0, 0.5), "hi"), ({},)],
        ids=repr,
    )
    def test_the_words_must_be_a_tuple_of_word_objects(self, words: object) -> None:
        message = f"the words of a segment must be a tuple of Word, got {words!r}"

        says(lambda: Segment(0.0, 1.0, "hi", words), message)  # type: ignore[arg-type]


class TestConversion:
    def test_segments_and_words_come_back_in_order_with_trimmed_text(
        self, transcriber: Transcriber, media: Path
    ) -> None:
        assert transcriber.transcribe(media, "en") == HEARD

    @pytest.mark.parametrize(
        ("raw", "kept"),
        [
            (" a ", "a"),
            ("\ta\n", "a"),
            ("  ", ""),
            ("", ""),
            (f"{NO_BREAK_SPACE}a{NO_BREAK_SPACE}", "a"),
            (" a  b ", "a  b"),
            ("a\nb", "a\nb"),
            (f"a{ZERO_WIDTH_SPACE}", f"a{ZERO_WIDTH_SPACE}"),
        ],
        ids=repr,
    )
    def test_text_is_trimmed_at_both_ends_and_nowhere_else(
        self, model: FakeModel, transcriber: Transcriber, media: Path, raw: str, kept: str
    ) -> None:
        model.segments = [heard(text=raw, words=[FakeWord(raw, 0.0, 1.0, 0.5)])]

        (segment,) = transcriber.transcribe(media, "en")

        assert segment.text == kept
        assert [word.text for word in segment.words] == [kept]

    @pytest.mark.parametrize(
        "text", ["Привет, мир", "你好世界", "café naïve", "emoji \U0001f642 ok", "עברית"]
    )
    def test_text_in_any_script_is_kept_as_it_is(
        self, model: FakeModel, transcriber: Transcriber, media: Path, text: str
    ) -> None:
        model.segments = [heard(text=f" {text}", words=[FakeWord(f" {text}", 0.0, 1.0, 0.5)])]

        (segment,) = transcriber.transcribe(media, "ru")

        assert (segment.text, segment.words[0].text) == (text, text)

    @pytest.mark.parametrize("words", [None, [], ()], ids=repr)
    def test_a_segment_without_word_times_gets_no_words(
        self,
        model: FakeModel,
        transcriber: Transcriber,
        media: Path,
        words: Sequence[FakeWord] | None,
    ) -> None:
        model.segments = [heard(words=words)]

        (segment,) = transcriber.transcribe(media, "en")

        assert segment.words == ()

    def test_a_word_of_no_length_is_kept(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        model.segments = [heard(words=[FakeWord(" a", 0.5, 0.5, 0.5)])]

        (segment,) = transcriber.transcribe(media, "en")

        assert segment.words == (Word("a", 0.5, 0.5, 0.5),)

    def test_no_segments_at_all_is_an_empty_transcript_not_an_error(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        model.segments = []

        assert transcriber.transcribe(media, "en") == []

    def test_numbers_that_are_numpy_floats_arrive_as_they_are(
        self, model: FakeModel, transcriber: Transcriber, media: Path, tmp_path: Path
    ) -> None:
        word = FakeWord(" a", np.float64(0.25), np.float64(0.75), np.float64(0.5))
        model.segments = [heard(start=np.float64(0.25), end=np.float64(0.75), words=[word])]
        out = tmp_path / "out.json"

        write_transcript(transcriber.transcribe(media, "en"), out)

        assert '"start": 0.25,' in out.read_text(encoding="utf-8")
        assert "float64" not in out.read_text(encoding="utf-8")

    def test_every_call_to_the_model_asks_for_word_times_with_a_voice_filter(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        transcriber.transcribe(media, "ru")

        (call,) = model.calls
        assert call == {
            "audio": str(media),
            "language": "ru",
            "word_timestamps": True,
            "beam_size": 5,
            "vad_filter": True,
        }
        assert call["word_timestamps"] is True
        assert call["vad_filter"] is True
        assert type(call["beam_size"]) is int

    def test_the_media_reaches_the_model_as_text_not_as_a_path(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        transcriber.transcribe(media, "en")

        assert type(model.calls[0]["audio"]) is str

    def test_two_transcriptions_in_a_row_do_not_share_anything(
        self, model: FakeModel, transcriber: Transcriber, media: Path, tmp_path: Path
    ) -> None:
        other = tmp_path / "other.wav"
        other.write_bytes(b"RIFF")

        first = transcriber.transcribe(media, "en")
        second = transcriber.transcribe(other, "fr")

        assert first == second == HEARD
        assert first is not second
        assert [(c["audio"], c["language"]) for c in model.calls] == [
            (str(media), "en"),
            (str(other), "fr"),
        ]

    def test_a_language_the_caller_chose_is_not_second_guessed(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        transcriber.transcribe(media, "yue")

        assert model.calls[0]["language"] == "yue"


class TestStreaming:
    def test_a_one_shot_stream_is_walked_exactly_once_to_its_end(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        stream = OneShot(SPEECH)
        model.segments = stream

        assert transcriber.transcribe(media, "en") == HEARD
        assert (stream.walks, stream.pulled) == (1, 2)

    def test_a_very_long_stream_is_taken_segment_by_segment(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        count = 10_000
        words = [FakeWord(f" w{n}", n * 0.01, n * 0.01 + 0.005, 0.9) for n in range(4)]
        stream = OneShot(heard(start=n * 1.0, end=n * 1.0 + 0.9, words=words) for n in range(count))
        model.segments = stream

        result = transcriber.transcribe(media, "en")

        assert len(result) == count
        assert (stream.walks, stream.pulled) == (1, count)
        assert sum(len(segment.words) for segment in result) == 4 * count
        assert result[-1].start == (count - 1) * 1.0

    def test_a_bad_segment_stops_the_work_without_waiting_for_the_rest(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        stream = OneShot([heard(), heard(start=math.nan), heard(), heard()])
        model.segments = stream

        with pytest.raises(ValueError, match=r"^segment 2 "):
            transcriber.transcribe(media, "en")

        assert stream.pulled == 2

    def test_a_model_that_fails_midway_is_not_dressed_up(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        model.segments = OneShot(SPEECH, then=RuntimeError("CUDA out of memory"))

        with pytest.raises(RuntimeError, match=r"^CUDA out of memory$"):
            transcriber.transcribe(media, "en")

    def test_a_lookup_error_while_walking_the_stream_is_a_bug_not_a_silent_file(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        model.segments = OneShot([heard()], then=IndexError("inside the decoder"))

        with pytest.raises(IndexError, match=r"^inside the decoder$"):
            transcriber.transcribe(media, "en")

    @pytest.mark.parametrize(
        "failure",
        [
            ValueError("[Errno 1094995529] Invalid data found when processing input"),
            PermissionError(13, "Permission denied"),
            RuntimeError("model busy"),
        ],
        ids=lambda failure: type(failure).__name__,
    )
    def test_a_model_that_cannot_read_the_media_is_heard_unchanged(
        self, model: FakeModel, transcriber: Transcriber, media: Path, failure: Exception
    ) -> None:
        model.failure = failure

        with pytest.raises(type(failure)) as caught:
            transcriber.transcribe(media, "en")

        assert caught.value is failure

    def test_a_file_without_an_audio_track_is_named_as_such(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        model.failure = IndexError("tuple index out of range")

        with pytest.raises(ValueError, match=r"^cannot read audio from ") as caught:
            transcriber.transcribe(media, "en")

        assert (
            str(caught.value) == f"cannot read audio from {media}; the file may have no audio track"
        )
        assert isinstance(caught.value.__cause__, IndexError)


class TestRefusedData:
    @pytest.mark.parametrize(
        ("segment", "message"),
        [
            pytest.param(
                heard(start=2.0, end=1.0),
                "segment 1 ('Hello'): the segment ends at 1.0 s, before it starts at 2.0 s",
                id="segment backwards",
            ),
            pytest.param(
                heard(words=[FakeWord(" there", 0.9, 0.5, 0.5)]),
                "segment 1 ('Hello'): word 'there' ends at 0.5 s, before it starts at 0.9 s",
                id="word backwards",
            ),
            pytest.param(
                heard(words=[GOOD_WORD, FakeWord(" odd", 0.2, 0.1, 0.5)]),
                "segment 1 ('Hello'): word 'odd' ends at 0.1 s, before it starts at 0.2 s",
                id="second word backwards",
            ),
            pytest.param(
                heard(words=[FakeWord(" Hello", 0.0, 1.0, 1.2)]),
                "segment 1 ('Hello'): probability of word 'Hello' must be a number from 0 to 1, "
                "got 1.2",
                id="probability above one",
            ),
            pytest.param(
                heard(words=[FakeWord(" Hello", 0.0, 1.0, -0.1)]),
                "segment 1 ('Hello'): probability of word 'Hello' must be a number from 0 to 1, "
                "got -0.1",
                id="probability below zero",
            ),
            pytest.param(
                heard(words=[FakeWord(" Hello", 0.0, 1.0, math.nan)]),
                "segment 1 ('Hello'): probability of word 'Hello' must be a number from 0 to 1, "
                "got nan",
                id="probability not a number",
            ),
            pytest.param(
                heard(words=[FakeWord(" Hello", 0.0, 1.0, None)]),  # type: ignore[arg-type]
                "segment 1 ('Hello'): probability of word 'Hello' must be a number from 0 to 1, "
                "got None",
                id="probability missing",
            ),
        ],
    )
    def test_data_that_would_misplace_a_caption_is_refused_by_naming_the_segment(
        self,
        model: FakeModel,
        transcriber: Transcriber,
        media: Path,
        segment: FakeSegment,
        message: str,
    ) -> None:
        model.segments = [segment]

        says(lambda: transcriber.transcribe(media, "en"), message)

    @pytest.mark.parametrize(
        ("segment", "start_of_message"),
        [
            pytest.param(
                heard(start=math.nan), "segment 1 ('Hello'): start of the segment must be", id="s0"
            ),
            pytest.param(
                heard(start=-0.5), "segment 1 ('Hello'): start of the segment must be", id="s-"
            ),
            pytest.param(
                heard(end=math.inf), "segment 1 ('Hello'): end of the segment must be", id="e inf"
            ),
            pytest.param(
                heard(end=-1.0), "segment 1 ('Hello'): end of the segment must be", id="e-"
            ),
            pytest.param(
                heard(words=[FakeWord(" a", math.nan, 1.0, 0.5)]),
                "segment 1 ('Hello'): start of word 'a' must be",
                id="word start nan",
            ),
            pytest.param(
                heard(words=[FakeWord(" a", 0.0, -2.0, 0.5)]),
                "segment 1 ('Hello'): end of word 'a' must be",
                id="word end negative",
            ),
        ],
    )
    def test_times_that_are_no_times_are_refused_by_naming_the_segment(
        self,
        model: FakeModel,
        transcriber: Transcriber,
        media: Path,
        segment: FakeSegment,
        start_of_message: str,
    ) -> None:
        model.segments = [segment]

        with pytest.raises(ValueError, match=f"^{re.escape(start_of_message)}"):
            transcriber.transcribe(media, "en")

    def test_segments_are_counted_from_one_in_the_order_the_model_gave_them(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        model.segments = [heard(), heard(text=" fine"), heard(text=" broken", start=3.0, end=1.0)]

        with pytest.raises(ValueError, match=r"^segment 3 \('broken'\): "):
            transcriber.transcribe(media, "en")

    def test_the_text_in_the_message_is_trimmed_like_the_text_in_the_result(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        model.segments = [heard(text="  padded  ", start=3.0, end=1.0)]

        with pytest.raises(ValueError, match=r"^segment 1 \('padded'\): "):
            transcriber.transcribe(media, "en")

    def test_the_refusal_keeps_the_error_of_the_part_that_was_wrong(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        model.segments = [heard(start=math.nan)]

        with pytest.raises(ValueError, match=r"^segment 1 ") as caught:
            transcriber.transcribe(media, "en")

        assert isinstance(caught.value.__cause__, ValueError)
        assert str(caught.value.__cause__).startswith("start of the segment must be")

    def test_nothing_is_returned_for_a_transcript_with_one_bad_segment(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        model.segments = [heard(), heard(start=math.nan)]
        result: list[Segment] = []

        with pytest.raises(ValueError, match="segment 2"):
            result = transcriber.transcribe(media, "en")

        assert result == []


class TestInputsOfTranscribe:
    def test_a_media_file_that_is_not_there_is_named(
        self, model: FakeModel, transcriber: Transcriber, tmp_path: Path
    ) -> None:
        gone = tmp_path / "gone.mp4"

        says(
            lambda: transcriber.transcribe(gone, "en"),
            f"media file not found: {gone}",
            FileNotFoundError,
        )
        assert model.calls == []

    def test_a_folder_is_not_a_media_file(
        self, model: FakeModel, transcriber: Transcriber, tmp_path: Path
    ) -> None:
        says(
            lambda: transcriber.transcribe(tmp_path, "en"),
            f"media path is not a file: {tmp_path}",
            FileNotFoundError,
        )
        assert model.calls == []

    @pytest.mark.parametrize("path", ["clip.wav", None, 5], ids=repr)
    def test_the_media_must_be_a_path_object(
        self, model: FakeModel, transcriber: Transcriber, path: object
    ) -> None:
        message = f"media must be a pathlib.Path, got {path!r}"

        says(lambda: transcriber.transcribe(path, "en"), message)  # type: ignore[arg-type]
        assert model.calls == []

    @pytest.mark.parametrize(
        "language", ["", " ", "\n\t", NO_BREAK_SPACE, None, 7, ["en"]], ids=repr
    )
    def test_a_language_must_be_a_code_not_nothing(
        self, model: FakeModel, transcriber: Transcriber, media: Path, language: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^language must be"):
            transcriber.transcribe(media, language)  # type: ignore[arg-type]
        assert model.calls == []

    def test_a_link_to_a_media_file_is_a_media_file(
        self, transcriber: Transcriber, media: Path, tmp_path: Path
    ) -> None:
        link = tmp_path / "link.wav"
        link.symlink_to(media)

        assert transcriber.transcribe(link, "en") == HEARD

    def test_a_link_to_nothing_is_not(self, transcriber: Transcriber, tmp_path: Path) -> None:
        link = tmp_path / "dangling.wav"
        link.symlink_to(tmp_path / "nowhere.wav")

        with pytest.raises(FileNotFoundError, match=r"^media file not found: "):
            transcriber.transcribe(link, "en")

    def test_a_model_without_a_transcribe_method_is_refused_at_once(self) -> None:
        with pytest.raises(
            ValueError, match=r"^model must have a transcribe method, got 'whisper'$"
        ):
            Transcriber("whisper")  # type: ignore[arg-type]

    def test_a_transcribe_that_cannot_be_called_is_no_method(self) -> None:
        with pytest.raises(ValueError, match=r"^model must have a transcribe method"):
            Transcriber(SimpleNamespace(transcribe="later"))


class TestRequireMedia:
    def test_an_existing_file_passes(self, media: Path) -> None:
        require_media(media)

    def test_an_empty_file_is_left_to_the_model_to_judge(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty.wav"
        empty.touch()

        require_media(empty)

    def test_a_missing_file_a_folder_and_a_string_are_told_apart(self, tmp_path: Path) -> None:
        says(
            lambda: require_media(tmp_path / "x"),
            f"media file not found: {tmp_path / 'x'}",
            FileNotFoundError,
        )
        says(
            lambda: require_media(tmp_path),
            f"media path is not a file: {tmp_path}",
            FileNotFoundError,
        )
        says(lambda: require_media("x"), "media must be a pathlib.Path, got 'x'")  # type: ignore[arg-type]


class TestLogs:
    def test_the_language_the_length_and_the_counts_are_reported(
        self, transcriber: Transcriber, media: Path, log: Callable[[], list[tuple[int, str]]]
    ) -> None:
        transcriber.transcribe(media, "en")

        assert log() == [
            (logging.INFO, "language=en duration=12.5s"),
            (logging.INFO, "2 segments, 4 words"),
        ]

    def test_the_length_is_shown_to_a_tenth_of_a_second(
        self,
        model: FakeModel,
        transcriber: Transcriber,
        media: Path,
        log: Callable[[], list[tuple[int, str]]],
    ) -> None:
        model.info = FakeInfo(language="ru", duration=61.26)

        transcriber.transcribe(media, "ru")

        assert log()[0] == (logging.INFO, "language=ru duration=61.3s")

    def test_a_transcript_of_nothing_is_a_warning(
        self,
        model: FakeModel,
        transcriber: Transcriber,
        media: Path,
        log: Callable[[], list[tuple[int, str]]],
    ) -> None:
        model.segments = []

        transcriber.transcribe(media, "en")

        assert log()[-2:] == [
            (logging.INFO, "0 segments, 0 words"),
            (logging.WARNING, f"no speech found in {media}"),
        ]

    def test_speech_does_not_raise_the_no_speech_warning(
        self, transcriber: Transcriber, media: Path, log: Callable[[], list[tuple[int, str]]]
    ) -> None:
        transcriber.transcribe(media, "en")

        assert [line for line in log() if line[0] >= logging.WARNING] == []

    def test_a_refused_segment_is_an_error_that_names_it(
        self,
        model: FakeModel,
        transcriber: Transcriber,
        media: Path,
        log: Callable[[], list[tuple[int, str]]],
    ) -> None:
        model.segments = [heard(text=" oops", start=3.0, end=1.0)]

        with pytest.raises(ValueError, match="segment 1"):
            transcriber.transcribe(media, "en")

        ((level, text),) = [line for line in log() if line[0] >= logging.WARNING]
        assert level == logging.ERROR
        assert text == (
            "segment 1 ('oops') is unusable: the segment ends at 1.0 s, before it starts at 3.0 s"
        )

    def test_a_file_without_audio_is_an_error_with_the_cause(
        self,
        model: FakeModel,
        transcriber: Transcriber,
        media: Path,
        log: Callable[[], list[tuple[int, str]]],
    ) -> None:
        model.failure = IndexError("tuple index out of range")

        with pytest.raises(ValueError, match="cannot read audio"):
            transcriber.transcribe(media, "en")

        assert log() == [
            (logging.ERROR, f"cannot read audio from {media}: tuple index out of range")
        ]

    def test_the_library_prints_nothing_of_its_own(
        self,
        transcriber: Transcriber,
        media: Path,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        write_transcript(transcriber.transcribe(media, "en"), tmp_path / "out.json")

        shown = capsys.readouterr()
        assert (shown.out, shown.err) == ("", "")


class TestLoad:
    def test_the_model_is_built_from_the_folder_on_cpu_in_int8_and_never_downloaded(
        self, package: FakePackage, model_dir: Path
    ) -> None:
        Transcriber.load(model_dir)

        assert package.loads == [
            (
                str(model_dir),
                {"device": "cpu", "compute_type": "int8", "local_files_only": True},
            )
        ]

    def test_a_device_and_a_compute_type_can_be_chosen_but_downloading_stays_off(
        self, package: FakePackage, model_dir: Path
    ) -> None:
        Transcriber.load(model_dir, device="cuda", compute_type="float16")

        ((_, options),) = package.loads
        assert options == {"device": "cuda", "compute_type": "float16", "local_files_only": True}

    def test_the_folder_is_handed_over_as_text(self, package: FakePackage, model_dir: Path) -> None:
        Transcriber.load(model_dir)

        assert type(package.loads[0][0]) is str

    def test_the_loaded_transcriber_speaks_through_that_model(
        self, package: FakePackage, model_dir: Path, media: Path
    ) -> None:
        loaded = Transcriber.load(model_dir)

        assert loaded.transcribe(media, "en") == HEARD
        assert len(package.model.calls) == 1

    def test_loading_twice_builds_two_models(self, package: FakePackage, model_dir: Path) -> None:
        Transcriber.load(model_dir)
        Transcriber.load(model_dir)

        assert len(package.loads) == 2

    def test_the_load_is_logged_with_the_folder_the_device_and_the_type(
        self, package: FakePackage, model_dir: Path, log: Callable[[], list[tuple[int, str]]]
    ) -> None:
        Transcriber.load(model_dir)

        assert log() == [(logging.INFO, f"loading {model_dir} on cpu (int8)")]


class TestWindow:
    """A window is cut from the decoded sound, and its words keep their times in the media."""

    @pytest.fixture
    def loaded(self, package: FakePackage, model_dir: Path) -> Transcriber:
        package.sound = np.arange(10 * transcribe.SAMPLE_RATE, dtype=np.float32)
        return Transcriber.load(model_dir)

    def test_the_model_hears_only_the_samples_of_the_window(
        self, loaded: Transcriber, package: FakePackage, media: Path
    ) -> None:
        loaded.transcribe(media, "en", (1.5, 4.0))

        heard_audio = package.model.calls[0]["audio"]
        assert isinstance(heard_audio, np.ndarray)
        rate = transcribe.SAMPLE_RATE
        assert (heard_audio[0], len(heard_audio)) == (1.5 * rate, 2.5 * rate)
        assert package.decoded == [(str(media), rate)]

    def test_the_times_are_seconds_from_the_start_of_the_media(
        self, loaded: Transcriber, media: Path
    ) -> None:
        (first, _) = loaded.transcribe(media, "en", (2.0, 6.0))

        assert (first.start, first.end) == (2.0, 3.5)
        assert [(word.start, word.end) for word in first.words] == [(2.0, 2.6), (2.7, 3.5)]

    def test_a_whole_file_is_handed_over_by_its_path_and_never_decoded(
        self, loaded: Transcriber, package: FakePackage, media: Path
    ) -> None:
        loaded.transcribe(media, "en")

        assert (package.model.calls[0]["audio"], package.decoded) == (str(media), [])

    def test_a_window_that_starts_after_the_sound_is_refused(
        self, loaded: Transcriber, package: FakePackage, media: Path
    ) -> None:
        says(
            lambda: loaded.transcribe(media, "en", (12.0, 14.0)),
            f"the window from 12 s starts after the sound of {media} ends, at 10.00 s",
        )
        assert package.model.calls == []

    @pytest.mark.parametrize(
        ("window", "message"),
        [
            ((2.0, 2.0), "the window from 2.0 s to 2.0 s is empty"),
            ((3.0, 1.0), "the window ends at 1.0 s, before it starts at 3.0 s"),
            ((1.0,), "window must be a (start, end) pair of seconds, got (1.0,)"),
        ],
        ids=["empty", "inverted", "one-number"],
    )
    def test_a_window_that_is_no_span_is_refused(
        self, loaded: Transcriber, media: Path, window: tuple[float, ...], message: str
    ) -> None:
        says(lambda: loaded.transcribe(media, "en", window), message)  # type: ignore[arg-type]

    def test_sound_without_an_audio_track_is_the_same_refusal_as_for_a_whole_file(
        self, package: FakePackage, media: Path
    ) -> None:
        def no_track(input_file: str, sampling_rate: int) -> Samples:
            raise IndexError("tuple index out of range")

        says(
            lambda: Transcriber(package.model, no_track).transcribe(media, "en", (0.0, 1.0)),
            f"cannot read audio from {media}; the file may have no audio track",
        )

    def test_a_transcriber_without_a_decoder_hears_no_window(
        self, model: FakeModel, transcriber: Transcriber, media: Path
    ) -> None:
        says(
            lambda: transcriber.transcribe(media, "en", (0.0, 1.0)),
            "this transcriber has no decoder, so it cannot hear a window",
        )
        assert model.calls == []


class TestRefusedModel:
    def test_a_folder_that_is_not_there_is_named(
        self, package: FakePackage, tmp_path: Path
    ) -> None:
        gone = tmp_path / "gone"

        says(lambda: Transcriber.load(gone), f"model folder not found: {gone}", FileNotFoundError)
        assert package.loads == []

    def test_a_file_is_not_a_model_folder(self, package: FakePackage, media: Path) -> None:
        says(
            lambda: Transcriber.load(media),
            f"model path is not a folder: {media}",
            FileNotFoundError,
        )
        assert package.loads == []

    @pytest.mark.parametrize("path", ["models/base", None, 3], ids=repr)
    def test_the_folder_must_be_a_path_object(self, package: FakePackage, path: object) -> None:
        message = f"model_dir must be a pathlib.Path, got {path!r}"

        says(lambda: Transcriber.load(path), message)  # type: ignore[arg-type]
        assert package.loads == []

    @pytest.mark.parametrize("device", ["", "  ", None, 0], ids=repr)
    def test_a_device_must_be_named(
        self, package: FakePackage, model_dir: Path, device: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^device must be"):
            Transcriber.load(model_dir, device=device)  # type: ignore[arg-type]
        assert package.loads == []

    @pytest.mark.parametrize("compute_type", ["", "\t", None, 8], ids=repr)
    def test_a_compute_type_must_be_named(
        self, package: FakePackage, model_dir: Path, compute_type: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^compute_type must be"):
            Transcriber.load(model_dir, compute_type=compute_type)  # type: ignore[arg-type]
        assert package.loads == []

    @pytest.mark.parametrize(
        ("load", "complaint"),
        [
            pytest.param(
                lambda folder: Transcriber.load(folder.parent / "gone"),
                r"^model folder not found",
                id="folder",
            ),
            pytest.param(
                lambda folder: Transcriber.load(folder, device=" "),
                r"^device must be",
                id="device",
            ),
            pytest.param(
                lambda folder: Transcriber.load(folder, compute_type=""),
                r"^compute_type must be",
                id="compute type",
            ),
        ],
    )
    def test_the_arguments_are_judged_before_the_package_is_even_looked_for(
        self,
        monkeypatch: pytest.MonkeyPatch,
        model_dir: Path,
        load: Callable[[Path], object],
        complaint: str,
    ) -> None:
        hide_package(monkeypatch)

        with pytest.raises((FileNotFoundError, ValueError), match=complaint):
            load(model_dir)

    @pytest.mark.parametrize(
        "failure",
        [
            RuntimeError("Unable to open file 'model.bin' in model '/models/base'"),
            ValueError("Requested int8 compute type, but the device does not support it"),
            OSError("disk gone"),
            MemoryError(),
        ],
        ids=lambda failure: type(failure).__name__,
    )
    def test_a_model_that_cannot_be_loaded_is_named_with_its_folder_and_cause(
        self, package: FakePackage, model_dir: Path, failure: Exception
    ) -> None:
        package.failure = failure

        with pytest.raises(ResolveError) as caught:
            Transcriber.load(model_dir)

        assert str(caught.value) == f"cannot load the speech model from {model_dir}: {failure}"
        assert caught.value.__cause__ is failure

    def test_the_failed_load_is_logged_as_an_error(
        self, package: FakePackage, model_dir: Path, log: Callable[[], list[tuple[int, str]]]
    ) -> None:
        package.failure = RuntimeError("no model.bin")

        with pytest.raises(ResolveError):
            Transcriber.load(model_dir)

        assert log()[-1] == (
            logging.ERROR,
            f"cannot load the speech model from {model_dir}: no model.bin",
        )

    def test_an_interrupt_while_loading_is_not_swallowed(
        self, package: FakePackage, model_dir: Path
    ) -> None:
        package.failure = KeyboardInterrupt()

        with pytest.raises(KeyboardInterrupt):
            Transcriber.load(model_dir)


class TestMissingPackage:
    def test_the_user_is_told_what_to_install(
        self, monkeypatch: pytest.MonkeyPatch, model_dir: Path
    ) -> None:
        hide_package(monkeypatch)

        with pytest.raises(MissingPackageError) as caught:
            Transcriber.load(model_dir)

        assert str(caught.value) == INSTALL_ADVICE
        assert caught.value.module == "faster_whisper"

    def test_the_package_is_asked_for_by_name_and_purpose(
        self, monkeypatch: pytest.MonkeyPatch, model_dir: Path
    ) -> None:
        asked: list[tuple[str, str]] = []

        def absent(module: str, purpose: str) -> ModuleType:
            asked.append((module, purpose))
            raise MissingPackageError(module, purpose)

        monkeypatch.setattr(optional, "require_package", absent)

        with pytest.raises(MissingPackageError, match=re.escape(INSTALL_ADVICE)):
            Transcriber.load(model_dir)

        assert asked == [("faster_whisper", "transcription")]

    def test_a_missing_package_is_an_error_of_the_toolkit(
        self, monkeypatch: pytest.MonkeyPatch, model_dir: Path
    ) -> None:
        hide_package(monkeypatch)

        with pytest.raises(ResolveError):
            Transcriber.load(model_dir)

    def test_a_package_that_fails_on_its_own_import_is_not_called_missing(
        self, monkeypatch: pytest.MonkeyPatch, model_dir: Path
    ) -> None:
        def broken(module: str, purpose: str) -> ModuleType:
            raise ImportError("libcudnn.so.8: cannot open shared object file")

        monkeypatch.setattr(optional, "require_package", broken)

        with pytest.raises(ImportError, match="libcudnn") as caught:
            Transcriber.load(model_dir)

        assert not isinstance(caught.value, MissingPackageError)


class TestImporting:
    def test_importing_the_modules_never_imports_the_package(self) -> None:
        code = (
            "import sys; sys.modules['faster_whisper'] = None; "
            "import dvrkit.transcribe, dvrkit.transcribe_cli"
        )
        done = subprocess.run(
            [sys.executable, "-B", "-c", code],
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONPATH": str(SOURCE_FOLDER)},
            timeout=60,
            check=False,
        )

        assert (done.returncode, done.stderr) == (0, "")


class TestRequireNewFile:
    def test_a_free_name_in_a_folder_that_exists_passes(self, tmp_path: Path) -> None:
        require_new_file(tmp_path / "out.json")

    def test_a_bare_file_name_is_judged_in_the_working_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        require_new_file(Path("out.json"))
        (tmp_path / "out.json").write_text("{}", encoding="utf-8")
        with pytest.raises(
            FileExistsError, match=r"^refusing to overwrite existing file: out\.json$"
        ):
            require_new_file(Path("out.json"))

    @pytest.mark.parametrize(
        "kind", ["file", "empty file", "folder", "link to a file", "dangling link"]
    )
    def test_whatever_is_there_already_is_refused(self, tmp_path: Path, kind: str) -> None:
        out = tmp_path / "out.json"
        match kind:
            case "file":
                out.write_text("keep me", encoding="utf-8")
            case "empty file":
                out.touch()
            case "folder":
                out.mkdir()
            case "link to a file":
                (tmp_path / "real.json").write_text("{}", encoding="utf-8")
                out.symlink_to(tmp_path / "real.json")
            case _:
                out.symlink_to(tmp_path / "nowhere.json")

        says(
            lambda: require_new_file(out),
            f"refusing to overwrite existing file: {out}",
            FileExistsError,
        )

    def test_a_folder_that_does_not_exist_is_named(self, tmp_path: Path) -> None:
        out = tmp_path / "missing" / "out.json"

        says(
            lambda: require_new_file(out),
            f"the folder of out.json does not exist: {tmp_path / 'missing'}",
            FileNotFoundError,
        )

    def test_a_file_in_place_of_the_folder_is_the_same_trouble(self, tmp_path: Path) -> None:
        (tmp_path / "plain").write_text("x", encoding="utf-8")
        out = tmp_path / "plain" / "out.json"

        with pytest.raises(FileNotFoundError, match=r"^the folder of out\.json does not exist: "):
            require_new_file(out)

    @NOT_ROOT
    @pytest.mark.parametrize("mode", [0o555, 0o600], ids=["cannot write", "cannot search"])
    def test_a_folder_that_cannot_be_written_is_named(self, subfolder: Path, mode: int) -> None:
        with locked(subfolder, mode):
            says(
                lambda: require_new_file(subfolder / "out.json"),
                f"the folder of out.json is not writable: {subfolder}",
                PermissionError,
            )

    @NOT_ROOT
    def test_a_file_that_exists_in_such_a_folder_is_the_trouble_of_the_folder(
        self, subfolder: Path
    ) -> None:
        (subfolder / "out.json").write_text("{}", encoding="utf-8")

        with locked(subfolder, 0o555):
            says(
                lambda: require_new_file(subfolder / "out.json"),
                f"the folder of out.json is not writable: {subfolder}",
                PermissionError,
            )

    @pytest.mark.parametrize("out", ["out.json", None, 5], ids=repr)
    def test_the_output_must_be_a_path_object(self, out: object) -> None:
        message = f"out must be a pathlib.Path, got {out!r}"

        says(lambda: require_new_file(out), message)  # type: ignore[arg-type]

    def test_the_check_creates_nothing(self, tmp_path: Path) -> None:
        require_new_file(tmp_path / "out.json")

        assert list(tmp_path.iterdir()) == []


def disk_full() -> OSError:
    return OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))


@dataclass
class FailingDisk:
    """A disk that takes the new file but fails on its contents, until it is repaired."""

    repair: Callable[[], None]
    failure: BaseException = field(default_factory=disk_full)
    loses_the_file: bool = False


class FailingFile:
    def __init__(self, real: IO[bytes], path: Path, disk: FailingDisk) -> None:
        self._real = real
        self._path = path
        self._disk = disk

    def __enter__(self) -> FailingFile:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._real.close()

    def write(self, data: bytes) -> int:
        if self._disk.loses_the_file:
            self._path.unlink()
        raise self._disk.failure


@pytest.fixture
def disk(monkeypatch: pytest.MonkeyPatch) -> FailingDisk:
    real_open = Path.open
    failing = FailingDisk(repair=lambda: monkeypatch.setattr(Path, "open", real_open))

    def open_on_a_failing_disk(self: Path, mode: str = "r", encoding: str | None = None) -> object:
        handle = real_open(self, mode, encoding=encoding)
        return FailingFile(handle, self, failing) if mode == "xb" else handle

    monkeypatch.setattr(Path, "open", open_on_a_failing_disk)
    return failing


class TestWriteTranscript:
    def test_the_json_is_exactly_this(self, tmp_path: Path) -> None:
        out = tmp_path / "out.json"

        write_transcript(HEARD, out)

        assert out.read_text(encoding="utf-8") == PINNED_JSON

    def test_the_whole_way_from_the_model_to_the_file_gives_the_same_json(
        self, package: FakePackage, model_dir: Path, media: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "out.json"

        write_transcript(Transcriber.load(model_dir).transcribe(media, "en"), out)

        assert out.read_text(encoding="utf-8") == PINNED_JSON

    def test_an_empty_transcript_is_an_empty_list(self, tmp_path: Path) -> None:
        out = tmp_path / "out.json"

        write_transcript([], out)

        assert out.read_text(encoding="utf-8") == "[]\n"

    def test_a_segment_without_words_has_an_empty_word_list(self, tmp_path: Path) -> None:
        out = tmp_path / "out.json"

        write_transcript([Segment(0.0, 1.0, "hi", ())], out)

        assert '"words": []' in out.read_text(encoding="utf-8")

    def test_non_english_text_is_written_as_utf8_not_as_escapes(self, tmp_path: Path) -> None:
        out = tmp_path / "out.json"
        word = Word("Привет", 0.0, 1.0, 0.9)

        write_transcript([Segment(0.0, 1.0, "Привет, мир \U0001f642", (word,))], out)

        data = out.read_bytes()
        assert "Привет, мир \U0001f642".encode() in data
        assert b"\\u" not in data

    def test_the_file_ends_with_one_newline(self, tmp_path: Path) -> None:
        out = tmp_path / "out.json"

        write_transcript(HEARD, out)

        text = out.read_text(encoding="utf-8")
        assert text.endswith("]\n")
        assert not text.endswith("\n\n")

    @pytest.mark.parametrize("name", ["расшифровка 1.json", "a b.json", ".hidden.json", "x.JSON"])
    def test_any_file_name_that_is_free_will_do(self, tmp_path: Path, name: str) -> None:
        write_transcript(HEARD, tmp_path / name)

        assert (tmp_path / name).read_text(encoding="utf-8") == PINNED_JSON

    def test_a_relative_path_is_written_in_the_working_folder(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        write_transcript(HEARD, Path("out.json"))

        assert (tmp_path / "out.json").read_text(encoding="utf-8") == PINNED_JSON

    def test_a_file_that_exists_is_never_replaced(self, tmp_path: Path) -> None:
        out = tmp_path / "out.json"
        out.write_text("keep me", encoding="utf-8")

        says(
            lambda: write_transcript(HEARD, out),
            f"refusing to overwrite existing file: {out}",
            FileExistsError,
        )

        assert out.read_text(encoding="utf-8") == "keep me"

    def test_a_file_that_appears_after_the_check_is_not_replaced_either(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        out = tmp_path / "out.json"
        check = transcribe.require_new_file

        def lose_the_race(path: Path) -> None:
            check(path)
            path.write_text("the other run's transcript", encoding="utf-8")

        monkeypatch.setattr(transcribe, "require_new_file", lose_the_race)

        message = f"refusing to overwrite existing file: {out}"
        with pytest.raises(FileExistsError, match=f"^{re.escape(message)}$") as caught:
            write_transcript(HEARD, out)

        assert out.read_text(encoding="utf-8") == "the other run's transcript"
        assert isinstance(caught.value.__cause__, FileExistsError)
        assert caught.value.__cause__ is not caught.value

    def test_a_missing_folder_is_not_created(self, tmp_path: Path) -> None:
        out = tmp_path / "new" / "out.json"

        with pytest.raises(FileNotFoundError, match=r"^the folder of out\.json does not exist: "):
            write_transcript(HEARD, out)

        assert list(tmp_path.iterdir()) == []

    @NOT_ROOT
    def test_a_folder_that_cannot_be_written_leaves_nothing_behind(self, subfolder: Path) -> None:
        with locked(subfolder, 0o555):
            with pytest.raises(PermissionError, match="is not writable"):
                write_transcript(HEARD, subfolder / "out.json")
            assert list(subfolder.iterdir()) == []

    def test_something_that_is_no_segment_is_refused_and_nothing_is_created(
        self, tmp_path: Path
    ) -> None:
        out = tmp_path / "out.json"

        says(
            lambda: write_transcript([HEARD[0], "oops"], out),  # type: ignore[list-item]
            "segments must hold Segment objects, got 'oops'",
        )

        assert list(tmp_path.iterdir()) == []

    def test_a_plain_dict_is_no_segment(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match=r"^segments must hold Segment objects, got \{"):
            write_transcript([{"start": 0.0}], tmp_path / "out.json")  # type: ignore[list-item]

    @pytest.mark.parametrize("out", ["out.json", None], ids=repr)
    def test_the_output_must_be_a_path_object(self, out: object) -> None:
        with pytest.raises(ValueError, match=r"^out must be a pathlib\.Path"):
            write_transcript(HEARD, out)  # type: ignore[arg-type]

    def test_the_write_is_logged_with_the_count_and_the_file(
        self, tmp_path: Path, log: Callable[[], list[tuple[int, str]]]
    ) -> None:
        out = tmp_path / "out.json"

        write_transcript(HEARD, out)

        assert log() == [(logging.INFO, f"wrote 2 segments to {out}")]

    def test_a_disk_that_fills_up_midway_leaves_no_half_file_to_block_the_next_run(
        self, tmp_path: Path, disk: FailingDisk
    ) -> None:
        out = tmp_path / "out.json"

        says(lambda: write_transcript(HEARD, out), f"cannot write {out}: {disk_full()}", OSError)

        assert list(tmp_path.iterdir()) == []
        disk.repair()
        write_transcript(HEARD, out)
        assert out.read_text(encoding="utf-8") == PINNED_JSON

    def test_a_failed_write_keeps_the_error_of_the_disk(
        self, tmp_path: Path, disk: FailingDisk
    ) -> None:
        with pytest.raises(OSError, match=r"^cannot write ") as caught:
            write_transcript(HEARD, tmp_path / "out.json")

        assert isinstance(caught.value.__cause__, OSError)
        assert caught.value.__cause__.errno == errno.ENOSPC

    def test_a_failed_write_is_logged_once_as_an_error_with_the_file_and_the_reason(
        self, tmp_path: Path, disk: FailingDisk, log: Callable[[], list[tuple[int, str]]]
    ) -> None:
        out = tmp_path / "out.json"

        with pytest.raises(OSError, match=r"^cannot write "):
            write_transcript(HEARD, out)

        assert log() == [(logging.ERROR, f"cannot write {out}: {disk_full()}")]

    def test_a_file_that_is_gone_by_the_time_of_the_clean_up_does_not_hide_the_disk_error(
        self, tmp_path: Path, disk: FailingDisk
    ) -> None:
        disk.loses_the_file = True

        with pytest.raises(OSError, match=r"^cannot write "):
            write_transcript(HEARD, tmp_path / "out.json")

    @pytest.mark.parametrize(
        "failure", [RuntimeError("boom"), KeyboardInterrupt()], ids=lambda f: type(f).__name__
    )
    def test_whatever_else_stops_the_write_leaves_no_file_and_is_passed_on_as_it_is(
        self, tmp_path: Path, disk: FailingDisk, failure: BaseException
    ) -> None:
        disk.failure = failure

        with pytest.raises(type(failure)) as caught:
            write_transcript(HEARD, tmp_path / "out.json")

        assert caught.value is failure
        assert list(tmp_path.iterdir()) == []

    def test_an_error_on_creating_the_file_other_than_one_that_exists_is_not_called_a_refusal(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def deny(self: Path, mode: str = "r", encoding: str | None = None) -> NoReturn:
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES))

        monkeypatch.setattr(Path, "open", deny)

        with pytest.raises(PermissionError, match=r"^\[Errno 13\] Permission denied$"):
            write_transcript(HEARD, tmp_path / "out.json")

    def test_text_that_cannot_be_encoded_is_refused_before_any_file_is_created(
        self, tmp_path: Path
    ) -> None:
        half_a_pair = Segment(0.0, 1.0, "half a pair \ud800", ())

        with pytest.raises(UnicodeEncodeError):
            write_transcript([half_a_pair], tmp_path / "out.json")

        assert list(tmp_path.iterdir()) == []

    def test_a_wrong_segment_is_reported_even_when_the_file_is_there_too(
        self, tmp_path: Path
    ) -> None:
        out = tmp_path / "out.json"
        out.write_text("keep me", encoding="utf-8")

        says(
            lambda: write_transcript(["oops"], out),  # type: ignore[list-item]
            "segments must hold Segment objects, got 'oops'",
        )

        assert out.read_text(encoding="utf-8") == "keep me"
