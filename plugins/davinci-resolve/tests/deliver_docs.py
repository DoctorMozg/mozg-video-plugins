"""Shared pieces of the deliver tests: their values, and a fake ffmpeg and ffprobe."""

from __future__ import annotations

import json
import math
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any, NamedTuple, TypeVar, cast

import numpy as np
import pytest
from dvrkit.deliver import (
    VERTICAL_1080X1920_30,
    ColourTags,
    DeliverySpec,
    Loudness,
    MediaFacts,
    Timeouts,
    X264Settings,
)
from dvrkit.deliver_run import Deliverer

_Frozen = TypeVar("_Frozen", MediaFacts, DeliverySpec, X264Settings, Timeouts)

SPEC = VERTICAL_1080X1920_30
PRESET_TAGS = ColourTags("bt709", "bt470m", "bt709", "tv")
METER = "ebur128=peak=true:framelog=quiet"
PROBE_FIELDS = (
    "stream=codec_type,codec_name,profile,pix_fmt,width,height,r_frame_rate,nb_frames,"
    "sample_rate,channels,duration_ts,time_base,"
    "color_space,color_transfer,color_primaries,color_range"
    ":format=duration"
)
# What ffmpeg 6.1.1 prints: a running log first, then the closing summary the parser must read.
SUMMARY = """\
[Parsed_ebur128_0 @ 0x1] t: 0.1  TARGET:-23 LUFS  M: -120.7 S: -120.7  I: -70.0 LUFS  LRA: 0.0 LU
[Parsed_ebur128_0 @ 0x1] Summary:

  Integrated loudness:
    I:         {integrated} LUFS
    Threshold: -24.5 LUFS

  Loudness range:
    LRA:         5.1 LU
    Threshold: -34.6 LUFS
    LRA low:   -18.0 LUFS
    LRA high:  -12.9 LUFS

  True peak:
    Peak:       {peak} dBFS
"""
GOOD_FACTS = MediaFacts(
    width=1080,
    height=1920,
    fps=30.0,
    duration=25.73,
    video_codec="h264",
    audio_codec="aac",
    sample_rate=48000,
    channels=2,
    colour=PRESET_TAGS,
)
GOOD_LOUDNESS = Loudness(integrated=-14.0, true_peak=-2.0)
# What the fake ffprobe says about a registered master unless a test changes it.
MASTER_FACTS = MediaFacts(
    width=1080,
    height=1920,
    fps=30.0,
    duration=2.0,
    video_codec="prores",
    audio_codec="pcm_s16le",
    sample_rate=48000,
    channels=2,
    video_profile="Standard",
    pix_fmt="yuv422p10le",
    frames=60,
    audio_samples=96000,
    colour=PRESET_TAGS,
)
MASTER_LOUDNESS = Loudness(integrated=-19.0, true_peak=-3.0)
# Where a limiter at the preset's ceiling leaves the peaks of a gained master.
LIMITED_PEAK = -1.4
GAIN_IN_CHAIN = re.compile(r"volume=(-?\d+(?:\.\d+)?)dB")
PNG_STUB = b"\x89PNG\r\n\x1a\n"


def changed(base: _Frozen, **changes: object) -> _Frozen:
    """`dataclasses.replace` that lets a test hand over a value of the wrong type on purpose."""
    return replace(base, **cast("dict[str, Any]", changes))


def summary(integrated: str | float, peak: str | float) -> str:
    return SUMMARY.format(integrated=integrated, peak=peak)


def loudness_text(loudness: Loudness) -> str:
    def number(value: float) -> str:
        return "-inf" if value == -math.inf else f"{value:.1f}"

    return summary(number(loudness.integrated), number(loudness.true_peak))


def probe_document(facts: MediaFacts) -> dict[str, Any]:
    """The JSON ffprobe prints for a file with these facts; unknown optional fields are left out."""
    rate = Fraction(facts.fps).limit_denominator(1001)
    video: dict[str, Any] = {
        "codec_type": "video",
        "codec_name": facts.video_codec,
        "width": facts.width,
        "height": facts.height,
        "r_frame_rate": f"{rate.numerator}/{rate.denominator}",
    }
    optional = {
        "profile": facts.video_profile,
        "pix_fmt": facts.pix_fmt,
        "nb_frames": str(facts.frames) if facts.frames else "",
        "color_space": facts.colour.matrix,
        "color_transfer": facts.colour.transfer,
        "color_primaries": facts.colour.primaries,
        "color_range": facts.colour.range,
    }
    video |= {key: value for key, value in optional.items() if value}
    audio: dict[str, Any] = {
        "codec_type": "audio",
        "codec_name": facts.audio_codec,
        "sample_rate": str(facts.sample_rate),
        "channels": facts.channels,
    }
    if facts.audio_samples:
        audio |= {"time_base": f"1/{facts.sample_rate}", "duration_ts": facts.audio_samples}
    return {"streams": [video, audio], "format": {"duration": f"{facts.duration:.6f}"}}


def probe_output(facts: MediaFacts) -> bytes:
    return json.dumps(probe_document(facts)).encode()


def exactly(message: str) -> str:
    """A `match=` pattern that takes the whole message and nothing around it."""
    return f"^{re.escape(message)}$"


def joined(*parts: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(word for part in parts for word in part)


def overwrite_refusal(path: Path) -> str:
    return f"refusing to overwrite existing file: {path}"


def missing_folder(path: Path) -> str:
    return f"the folder of {path.name} does not exist: {path.parent}"


class Call(NamedTuple):
    command: tuple[str, ...]
    timeout: float

    @property
    def kind(self) -> str:
        if self.command[0] == "ffprobe":
            return "probe"
        if self.command[-3:] == ("-f", "null", "-"):
            return "measure"
        return "cover" if "-frames:v" in self.command else "encode"


class FakeFfmpeg:
    """Stands in for subprocess.run: plays ffprobe and ffmpeg over the masters a test registers."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self.calls: list[Call] = []
        self.failures: dict[str, BaseException] = {}
        self.raw_probes: dict[Path, bytes] = {}
        self.raw_measure: bytes | None = None
        self.delivered_changes: dict[str, object] = {}
        self.writes_no_cover = False
        self.writes_no_encode = False
        self.while_encoding: Callable[[], object] | None = None
        # A limiter makes loudness follow the gain less than one for one; 1.0 means it does not.
        self.slope = 1.0
        self.limited_peak = LIMITED_PEAK
        self._masters: dict[Path, tuple[MediaFacts, Loudness]] = {}
        self._encoded: dict[str, tuple[Path, str, MediaFacts]] = {}

    def add_master(self, path: Path, facts: MediaFacts, loudness: Loudness) -> Path:
        path.write_bytes(b"master")
        self._masters[path] = (facts, loudness)
        return path

    def commands(self, kind: str) -> list[tuple[str, ...]]:
        return [call.command for call in self.calls if call.kind == kind]

    def kinds(self) -> list[str]:
        return [call.kind for call in self.calls]

    def __call__(
        self, command: Sequence[str], *, timeout: float, **_: object
    ) -> subprocess.CompletedProcess[bytes]:
        call = Call(tuple(command), timeout)
        self.calls.append(call)
        handlers = {
            "probe": self._probe,
            "measure": self._measure,
            "encode": self._encode,
            "cover": self._cover,
        }
        stdout, stderr = handlers[call.kind](call)
        return subprocess.CompletedProcess(command, 0, stdout, stderr)

    def _fail_if_told_to(self, kind: str) -> None:
        if kind in self.failures:
            raise self.failures[kind]

    def _output(self, command: Sequence[str]) -> Path:
        """The file a command writes; a mangled command line fails here, not as a stray file."""
        target = Path(command[-1]).resolve()
        assert self._root.resolve() in target.parents, f"{command[-1]!r} is outside {self._root}"
        return target

    def _lookup(self, path: Path) -> tuple[MediaFacts, Loudness, str | None]:
        if path in self._masters:
            return (*self._masters[path], None)
        token = path.read_text(errors="replace") if path.is_file() else ""
        if token not in self._encoded:
            problem = f"{path}: Invalid data found when processing input\n"
            raise subprocess.CalledProcessError(1, ["ffprobe"], stderr=problem.encode())
        master, chain, facts = self._encoded[token]
        return facts, self._masters[master][1], chain

    def _probe(self, call: Call) -> tuple[bytes, bytes]:
        self._fail_if_told_to("probe")
        path = Path(call.command[-1])
        if path in self.raw_probes:
            return self.raw_probes[path], b""
        return probe_output(self._lookup(path)[0]), b""

    def _measure(self, call: Call) -> tuple[bytes, bytes]:
        self._fail_if_told_to("measure")
        if self.raw_measure is not None:
            return b"", self.raw_measure
        command = call.command
        path = Path(command[command.index("-i") + 1])
        asked = command[command.index("-af") + 1].removesuffix(METER).removesuffix(",")
        _, loudness, applied = self._lookup(path)
        chain = asked or applied
        if chain:
            found = GAIN_IN_CHAIN.search(chain)
            assert found is not None, f"no gain in {chain}"
            gained = loudness.integrated + self.slope * float(found.group(1))
            loudness = Loudness(gained, self.limited_peak)
        return b"", loudness_text(loudness).encode()

    def _encode(self, call: Call) -> tuple[bytes, bytes]:
        command = call.command
        target = self._output(command)
        if self.writes_no_encode:
            self._fail_if_told_to("encode")
            return b"", b""
        master = Path(command[command.index("-i") + 1])
        chain = command[command.index("-af") + 1]
        token = f"encoded {len(self._encoded)}"
        target.write_text(token)
        self._fail_if_told_to("encode")
        facts = replace(
            self._masters[master][0],
            video_codec="h264",
            audio_codec="aac",
            video_profile="High",
            pix_fmt="yuv420p",
            colour=SPEC.colour,
            audio_samples=0,
        )
        self._encoded[token] = (master, chain, changed(facts, **self.delivered_changes))
        if self.while_encoding is not None:
            self.while_encoding()
        return b"", b""

    def _cover(self, call: Call) -> tuple[bytes, bytes]:
        self._fail_if_told_to("cover")
        target = self._output(call.command)
        if target.exists():
            problem = f"File '{target}' already exists. Exiting.\n"
            raise subprocess.CalledProcessError(1, list(call.command), stderr=problem.encode())
        if not self.writes_no_cover:
            target.write_bytes(PNG_STUB)
        return b"", b""


class Targets(NamedTuple):
    out: Path
    cover: Path


def folder_names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


NON_NUMBERS = [math.nan, math.inf, -math.inf, True, "1", None]

NOT_POSITIVE = [0, 0.0, -1, -0.1, *NON_NUMBERS]

SPELLINGS_OF_30 = [
    pytest.param(30, id="int"),
    pytest.param(30.0, id="float"),
    pytest.param(np.float32(30), id="numpy float"),
    pytest.param(np.int64(30), id="numpy int"),
]


def rule(check: Callable[[object, str], object], name: str, value: object) -> str:
    """What a shared validator says about a value: a test pins the label and not the wording."""
    try:
        check(value, name)
    except ValueError as error:
        return str(error)
    raise AssertionError(f"{value!r} passed the check of {name}")


NO_SUMMARY = "ebur128 printed no summary; the audio stream may be empty"


def with_streams(streams: object) -> dict[str, Any]:
    document = probe_document(MASTER_FACTS)
    document["streams"] = streams
    return document


PICTURE, SOUND = probe_document(MASTER_FACTS)["streams"]


class DeliveryRig:
    """Fixtures of the tests that deliver a master through a fake ffmpeg and ffprobe."""

    @pytest.fixture
    def ffmpeg(self, tmp_path: Path) -> FakeFfmpeg:
        return FakeFfmpeg(tmp_path)

    @pytest.fixture
    def deliverer(self, ffmpeg: FakeFfmpeg) -> Deliverer:
        return Deliverer(SPEC, run=ffmpeg)

    @pytest.fixture
    def make_master(self, tmp_path: Path, ffmpeg: FakeFfmpeg) -> Callable[..., Path]:
        """Adds a master to the fake; `lufs` and `peak` set its loudness, the rest its facts."""

        def make(
            *,
            name: str = "master.mov",
            lufs: float = MASTER_LOUDNESS.integrated,
            peak: float = MASTER_LOUDNESS.true_peak,
            **changes: object,
        ) -> Path:
            facts = changed(MASTER_FACTS, **changes)
            return ffmpeg.add_master(tmp_path / name, facts, Loudness(lufs, peak))

        return make

    @pytest.fixture
    def master(self, make_master: Callable[..., Path]) -> Path:
        return make_master()

    @pytest.fixture
    def targets(self, tmp_path: Path) -> Targets:
        return Targets(tmp_path / "out.mp4", tmp_path / "out_cover.png")
