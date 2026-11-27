"""Helpers for the cutter tests: fixtures, ffprobe and ffmpeg in one fake, and what they answer."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from fal_fetch_docs import probe_document, probed, video_stream
from fal_slice_docs import RecordingRunner
from falkit.fetch_process import ProcessResult
from falkit.media_cut import FFMPEG, MediaCutter
from falkit.media_files import sha256_of
from falkit.media_links import FetchedSource

MADE = b"the bytes ffmpeg made"
OK = ProcessResult(0, "", "")
PLACE = "+37.3349-122.0090/"


@pytest.fixture
def folder(fal_home: Path) -> Path:
    """A folder of the test home for the cutter, which it makes when it first needs it."""
    return fal_home / "prepared"


@pytest.fixture
def runner() -> RecordingRunner:
    return RecordingRunner()


@pytest.fixture
def cutter(runner: RecordingRunner, folder: Path) -> MediaCutter:
    """A cutter on the real ffmpeg and ffprobe that writes down every call."""
    return MediaCutter(runner, folder)


def fetched(path: Path) -> FetchedSource:
    """The file as the ledger knows it after a fetch: its path and the hash of its bytes."""
    return FetchedSource(sha256_of(path)[0], str(path))


def files_in(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


def a_video(seconds: float = 4.0, **container: object) -> ProcessResult:
    """What ffprobe prints for a silent video of this length."""
    text = f"{seconds:.6f}"
    stream = video_stream(duration=text, nb_frames=str(round(seconds * 24)))
    return probed(probe_document([stream], duration=text, **container))


def a_video_at(place: str = PLACE) -> ProcessResult:
    """A video of 2 s whose container names a place, as a bad copy would."""
    return a_video(2.0, tags={"location": place})


def a_sound() -> ProcessResult:
    return probed(
        probe_document(
            [{"codec_type": "audio", "sample_rate": "44100", "channels": 1}], duration="1.0"
        )
    )


class ScriptedTools:
    """ffprobe and ffmpeg in one: probes answer from a script, and ffmpeg writes what it is given.

    A probe nobody scripted fails the test, and so does a program that is neither of the two.
    """

    def __init__(
        self,
        *probes: ProcessResult | BaseException,
        made: bytes = MADE,
        ffmpeg: ProcessResult | BaseException = OK,
    ) -> None:
        self._probes = list(probes)
        self._made = made
        self._ffmpeg = ffmpeg
        self.calls: list[tuple[tuple[str, ...], float]] = []

    @property
    def ffmpeg_args(self) -> list[tuple[str, ...]]:
        return [args for args, _ in self.calls if args[0] == FFMPEG]

    @property
    def probed(self) -> list[str]:
        """The names of the files ffprobe was asked about, in order."""
        return [
            Path(args[args.index("-i") + 1]).name for args, _ in self.calls if args[0] == "ffprobe"
        ]

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.calls.append((tuple(args), timeout))
        if args[0] == "ffprobe":
            return self._answer(self._probes, args)
        if args[0] != FFMPEG:
            raise AssertionError(f"unexpected program: {list(args)}")
        if isinstance(self._ffmpeg, BaseException):
            raise self._ffmpeg
        if self._ffmpeg.returncode == 0:
            Path(args[-1]).write_bytes(self._made)
        return self._ffmpeg

    @staticmethod
    def _answer(script: list[ProcessResult | BaseException], args: Sequence[str]) -> ProcessResult:
        if not script:
            raise AssertionError(f"unexpected probe: {list(args)}")
        step = script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step
