"""Builders for the fetch, probe, verify and upload tests: tiny real media and scripted fakes."""

from __future__ import annotations

import atexit
import errno
import http.client
import io
import json
import os
import shutil
import struct
import subprocess
import tempfile
import urllib.request
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache, partial
from pathlib import Path
from typing import BinaryIO, NamedTuple

import pytest
from falkit.fetch import Fetcher, Job, Outcome, Target
from falkit.fetch_download import Downloaded, Downloader, Limits
from falkit.fetch_files import Slot, numbered_stems, reserve
from falkit.fetch_http import Request, Transport
from falkit.fetch_probe import Probe
from falkit.fetch_process import ProcessResult
from falkit.settle import Settlement

requires_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are not installed",
)

ACTUAL_CLIP_SECONDS = 1.0

# What probing the shared clip, the shared picture and the shared tone gives.
CLIP_PROBE = Probe(
    format_name="mov,mp4,m4a,3gp,3g2,mj2",
    has_video=True,
    has_audio=True,
    duration_s=1.0,
    width=128,
    height=72,
    fps=24.0,
    frames=24,
    video_codec="h264",
    audio_codec="aac",
)
STILL_PROBE = Probe("png_pipe", True, False, width=64, height=48, video_codec="png")
SOUND_PROBE = Probe("wav", False, True, duration_s=1.0, audio_codec="pcm_s16le")


def a_probe(base: Probe = CLIP_PROBE, /, **changes: object) -> Probe:
    """The shared clip's probe with some fields changed."""
    return replace(base, **changes)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Media:
    """Tiny files made by the real ffmpeg, once for the whole test run; tests only read them."""

    clip: Path
    silent_clip: Path
    moving_clip: Path
    picture: Path
    tone: Path
    song: Path
    covered_song: Path
    playlist: Path
    located_clip: Path
    jpeg: Path
    # At a phone photo's size ffprobe reads a JPEG through image2, not jpeg_pipe.
    photo: Path


def _ffmpeg(*args: str) -> None:
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", *args]
    subprocess.run(command, check=True, stdin=subprocess.DEVNULL, timeout=60)


def _solid(size: str, seconds: float, rate: int) -> list[str]:
    return ["-f", "lavfi", "-i", f"color=c=0x3050a0:s={size}:d={seconds}:r={rate}"]


def _sine(seconds: float) -> list[str]:
    return ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]


@lru_cache(maxsize=1)
def media() -> Media:
    """The shared media folder is made on first use and removed when the test run ends."""
    root = Path(tempfile.mkdtemp(prefix="fal-fetch-media-"))
    atexit.register(shutil.rmtree, root, True)
    video = ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    clip, silent, moving = root / "clip.mp4", root / "silent.mp4", root / "moving.mp4"
    sound = ["-c:a", "aac", "-shortest"]
    _ffmpeg(*_solid("128x72", ACTUAL_CLIP_SECONDS, 24), *_sine(1), *video, *sound, str(clip))
    _ffmpeg(*_solid("128x72", ACTUAL_CLIP_SECONDS, 24), *video, str(silent))
    _ffmpeg("-f", "lavfi", "-i", "testsrc=s=96x54:d=3:r=24", *video, str(moving))
    picture, tone, song = root / "picture.png", root / "tone.wav", root / "song.mp3"
    _ffmpeg(*_solid("64x48", 1, 1), "-frames:v", "1", str(picture))
    _ffmpeg(*_sine(1), str(tone))
    _ffmpeg(*_sine(1), "-c:a", "libmp3lame", str(song))
    covered = root / "covered.mp3"
    _ffmpeg(
        *["-i", str(tone), "-i", str(picture), "-map", "0:a", "-map", "1:v"],
        *["-c:a", "libmp3lame", "-c:v", "mjpeg", "-disposition:v", "attached_pic"],
        *["-id3v2_version", "3", str(covered)],
    )
    playlist = root / "list.m3u8"
    playlist.write_text(
        f"#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:2\n#EXTINF:1.0,\n{clip}\n"
        "#EXT-X-ENDLIST\n",
        encoding="utf-8",
    )
    located = root / "located.mp4"
    _ffmpeg(
        *["-i", str(clip), "-c", "copy", "-metadata", "location=+37.3349-122.0090/"], str(located)
    )
    jpeg = root / "picture.jpg"
    _ffmpeg(*_solid("64x48", 1, 1), "-frames:v", "1", str(jpeg))
    photo = root / "photo.jpg"
    _ffmpeg("-f", "lavfi", "-i", "testsrc=s=1152x1536", "-frames:v", "1", str(photo))
    return Media(clip, silent, moving, picture, tone, song, covered, playlist, located, jpeg, photo)


def video_stream(**changes: object) -> dict[str, object]:
    """The video stream ffprobe prints for the shared clip, with some fields changed."""
    stream: dict[str, object] = {
        "index": 0,
        "codec_name": "h264",
        "codec_type": "video",
        "width": 128,
        "height": 72,
        "r_frame_rate": "24/1",
        "avg_frame_rate": "24/1",
        "duration": "1.000000",
        "nb_frames": "24",
        "disposition": {"default": 1, "attached_pic": 0},
    }
    stream.update(changes)
    return stream


def audio_stream(**changes: object) -> dict[str, object]:
    stream: dict[str, object] = {
        "index": 1,
        "codec_name": "aac",
        "codec_type": "audio",
        "sample_rate": "44100",
        "channels": 1,
        "duration": "1.000000",
        "disposition": {"default": 1, "attached_pic": 0},
    }
    stream.update(changes)
    return stream


def probe_document(streams: Sequence[dict[str, object]] | None = None, **container: object) -> str:
    """What `ffprobe -print_format json` prints: a clip with sound unless `streams` says else."""
    fields: dict[str, object] = {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "1.000000"}
    fields.update(container)
    found = [video_stream(), audio_stream()] if streams is None else list(streams)
    return json.dumps({"streams": found, "format": fields})


def probed(stdout: str, returncode: int = 0, stderr: str = "") -> ProcessResult:
    return ProcessResult(returncode, stdout, stderr)


class FakeRunner:
    """Answers each call with the next scripted result (or raises it) and keeps the calls."""

    def __init__(self, *script: ProcessResult | BaseException) -> None:
        self._script = list(script)
        self.calls: list[tuple[tuple[str, ...], float]] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.calls.append((tuple(args), timeout))
        if not self._script:
            raise AssertionError(f"unexpected process call: {list(args)}")
        step = self._script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return step


class _RawSocket:
    """Just enough of a socket for http.client to parse a canned answer."""

    def __init__(self, raw: bytes) -> None:
        self._raw = raw

    def makefile(self, mode: str, buffering: int = -1) -> io.BytesIO:
        return io.BytesIO(self._raw)


def canned_response(raw: bytes) -> http.client.HTTPResponse:
    """A real HTTPResponse parsed from the raw bytes of an answer."""
    response = http.client.HTTPResponse(_RawSocket(raw))  # type: ignore[arg-type]
    response.begin()
    return response


def http_response(
    status: int = 200, headers: Mapping[str, str] | None = None, body: bytes = b""
) -> http.client.HTTPResponse:
    """An answer with a body and, unless the headers give one, the matching Content-Length."""
    fields = {"Content-Length": str(len(body)), **(headers or {})}
    head = f"HTTP/1.1 {status} Canned\r\n" + "".join(f"{k}: {v}\r\n" for k, v in fields.items())
    return canned_response(head.encode("ascii") + b"\r\n" + body)


@dataclass(frozen=True)
class Sent:
    """What urllib handed to the connection, which is what would go on the wire."""

    method: str
    host: str
    selector: str
    body: object
    headers: dict[str, str]
    timeout: float | None
    tunnel: str | None = None


class FakeConnection:
    """Stands in for HTTPSConnection: records the request and answers from a script."""

    def __init__(
        self,
        host: str,
        timeout: float | None = None,
        *,
        script: list[http.client.HTTPResponse | Exception],
        sent: list[Sent],
    ) -> None:
        self.host, self.timeout = host, timeout
        self.sock = None
        self._script, self._sent = script, sent
        self._tunnel: str | None = None

    def set_debuglevel(self, level: int) -> None:
        pass

    def set_tunnel(
        self, host: str, port: int | None = None, headers: dict[str, str] | None = None
    ) -> None:
        self._tunnel = host

    def request(
        self,
        method: str,
        url: str,
        body: object = None,
        headers: dict[str, str] | None = None,
        *,
        encode_chunked: bool = False,
    ) -> None:
        self._sent.append(
            Sent(method, self.host, url, body, dict(headers or {}), self.timeout, self._tunnel)
        )

    def getresponse(self) -> http.client.HTTPResponse:
        step = self._script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def close(self) -> None:
        pass


class FakeHTTPS(urllib.request.HTTPSHandler):
    """The real https handler of urllib on a fake connection, with its real header rules."""

    def __init__(self, *script: http.client.HTTPResponse | Exception) -> None:
        super().__init__()
        self.sent: list[Sent] = []
        self._script = list(script)

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        connection = partial(FakeConnection, script=self._script, sent=self.sent)
        return self.do_open(connection, req)  # type: ignore[arg-type]


class FakeReply:
    """A reply that hands out scripted chunks; an Exception in the script is raised when reached."""

    def __init__(
        self,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
        *chunks: bytes | Exception,
    ) -> None:
        self.status = status
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self._chunks = list(chunks)
        self.closed = False

    def read(self, size: int) -> bytes:
        if not self._chunks:
            return b""
        chunk = self._chunks.pop(0)
        if isinstance(chunk, Exception):
            raise chunk
        if len(chunk) > size:
            self._chunks.insert(0, chunk[size:])
            return chunk[:size]
        return chunk

    def close(self) -> None:
        self.closed = True


@dataclass
class FakeTransport:
    """Answers each request with the next scripted reply (or raises it) and keeps the requests."""

    script: list[FakeReply | Exception] = field(default_factory=list)
    requests: list[Request] = field(default_factory=list)
    replies: list[FakeReply] = field(default_factory=list)

    def send(self, request: Request) -> FakeReply:
        self.requests.append(request)
        if not self.script:
            raise AssertionError(f"unexpected request: {request.method} {request.url[:40]}")
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        self.replies.append(step)
        return step

    @property
    def all_closed(self) -> bool:
        return all(reply.closed for reply in self.replies)


# Helpers of the download tests.
CLIP_URL = "https://v3.fal.media/files/abc/out.mp4"
NEXT_URL = "https://v3.fal.media/files/abc/next.mp4"
SECRET = "SECRET-TOKEN-VALUE"
SIGNED_URL = f"{CLIP_URL}?token={SECRET}"
CLIP_BODY = b"video bytes " * 10
MIB = 1024 * 1024
SMALL_LIMITS = Limits(max_bytes=1000, margin_bytes=100, unknown_bytes=300, deadline_s=10.0)
# Digits that str.isdigit() accepts but int() would read as a number nobody sent.
FULLWIDTH_TWELVE = "\N{FULLWIDTH DIGIT ONE}\N{FULLWIDTH DIGIT TWO}"


class ManualClock:
    """A clock that only moves when a test moves it; it starts well away from zero."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeDisk:
    """A free-space probe that answers a fixed number and remembers what it was asked about."""

    def __init__(self, free: int = 10**12) -> None:
        self.free = free
        self.asked: list[Path] = []

    def __call__(self, folder: Path) -> int:
        self.asked.append(folder)
        return self.free


class RecordingReply(FakeReply):
    """A reply that remembers how much each read asked for."""

    def __init__(self, status: int, headers: Mapping[str, str] | None, *chunks: bytes) -> None:
        super().__init__(status, headers, *chunks)
        self.sizes: list[int] = []

    def read(self, size: int) -> bytes:
        self.sizes.append(size)
        return super().read(size)


class TickingReply(FakeReply):
    """A reply whose every read takes some seconds on the test clock."""

    def __init__(self, clock: ManualClock, step: float, *chunks: bytes) -> None:
        super().__init__(200, None, *chunks)
        self._clock = clock
        self._step = step

    def read(self, size: int) -> bytes:
        self._clock.now += self._step
        return super().read(size)


@dataclass
class SlowTransport:
    """Every request takes some seconds on the test clock."""

    inner: FakeTransport
    clock: ManualClock
    seconds: float

    def send(self, request: Request) -> FakeReply:
        self.clock.now += self.seconds
        return self.inner.send(request)


class InterruptingClock:
    """Reads fine once, then behaves like a person pressing Ctrl+C."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> float:
        self.calls += 1
        if self.calls > 1:
            raise KeyboardInterrupt
        return 0.0


class FailingFile:
    """Stands in for the opened part and fails every write like a full disk."""

    def __init__(self, real: BinaryIO) -> None:
        self._real = real

    def __enter__(self) -> FailingFile:
        self._real.__enter__()
        return self

    def __exit__(self, *exc: object) -> None:
        self._real.__exit__(*exc)  # type: ignore[arg-type]

    def write(self, data: bytes) -> int:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    def flush(self) -> None:
        self._real.flush()

    def fileno(self) -> int:
        return self._real.fileno()


class DiskUsage(NamedTuple):
    total: int
    used: int
    free: int


@dataclass(frozen=True)
class DownloadRig:
    transport: FakeTransport
    disk: FakeDisk
    downloader: Downloader

    def download(self, slot: Slot, url: object = CLIP_URL) -> Downloaded:
        return self.downloader.download(url, slot)  # type: ignore[arg-type]


def ok_reply(*chunks: bytes | Exception, headers: Mapping[str, str] | None = None) -> FakeReply:
    return FakeReply(200, headers, *chunks)


def redirect_reply(location: str | None, status: int = 302) -> FakeReply:
    return FakeReply(status, None if location is None else {"Location": location})


def redirect_chain(count: int, query: str = "") -> list[FakeReply]:
    return [
        redirect_reply(f"https://v3.fal.media/files/abc/hop{n}.mp4{query}") for n in range(count)
    ]


def length_header(body: bytes) -> dict[str, str]:
    return {"Content-Length": str(len(body))}


def download_rig(
    *script: FakeReply | Exception,
    disk: FakeDisk | None = None,
    clock: ManualClock | None = None,
    limits: Limits = SMALL_LIMITS,
    hop_seconds: float = 0.0,
) -> DownloadRig:
    transport = FakeTransport(list(script))
    free = disk or FakeDisk()
    time = clock or ManualClock()
    sender: Transport = SlowTransport(transport, time, hop_seconds) if hop_seconds else transport
    return DownloadRig(
        transport, free, Downloader(sender, clock=time, free_space=free, limits=limits)
    )


def log_messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [record.getMessage() for record in caplog.records]


def fetch_log(caplog: pytest.LogCaptureFixture) -> list[str]:
    """What the fetch orchestrator itself logged, apart from the modules it calls."""
    return [record.getMessage() for record in caplog.records if record.name == "falkit.fetch"]


def folder_listing(slot: Slot) -> list[str]:
    return sorted(path.name for path in slot.final.parent.iterdir())


def new_slot(tmp_path: Path) -> Slot:
    return reserve(tmp_path / "out", "clip", ".mp4")


def png_bytes(width: int = 128, height: int = 72) -> bytes:
    """A real black PNG of the given size, whole enough for a header check and an image reader."""

    def chunk(name: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
        )

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = (b"\x00" + b"\x00" * (width * 3)) * height
    body = chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + body


FRAME_PNG = png_bytes()


class FrameRunner:
    """Stands in for ffmpeg: writes a picture where it is told to, or misbehaves as scripted."""

    def __init__(
        self,
        root: Path,
        picture: bytes | None = FRAME_PNG,
        returncode: int = 0,
        stderr: str = "",
        failure: BaseException | None = None,
        meanwhile: Callable[[Path], None] | None = None,
    ) -> None:
        self._root = root
        self._picture = picture
        self._returncode = returncode
        self._stderr = stderr
        self._failure = failure
        self._meanwhile = meanwhile
        self.calls: list[tuple[tuple[str, ...], float]] = []
        self.part_was_claimed: list[bool] = []

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        self.calls.append((tuple(args), timeout))
        output = Path(args[-1])
        assert output.is_absolute(), output
        assert self._root in output.parents, output
        self.part_was_claimed.append(output.exists())
        if self._failure is not None:
            raise self._failure
        if self._picture is not None:
            output.write_bytes(self._picture)
        if self._meanwhile is not None:
            self._meanwhile(output)
        return ProcessResult(self._returncode, "", self._stderr)


def real_frame(video: Path, index: int, target: Path) -> None:
    """Frame number `index` of a video by the real ffmpeg, as a PNG: the reference for a check."""
    select = f"select=eq(n\\,{index})"
    _ffmpeg("-i", str(video), "-vf", select, "-frames:v", "1", "-f", "image2", str(target))


TOOL_VERSION = ProcessResult(0, "ffprobe version 6.1.1\n", "")


def media_reply(body: bytes, content_type: str | None = "video/mp4") -> FakeReply:
    """A 200 with the body, its length and its type, as a CDN answers."""
    headers = length_header(body)
    return ok_reply(
        body, headers=headers if content_type is None else {**headers, "Content-Type": content_type}
    )


@dataclass(frozen=True)
class FetchRig:
    transport: FakeTransport
    runner: FakeRunner
    fetcher: Fetcher


def downloader_for(
    transport: FakeTransport, disk: FakeDisk | None = None, limits: Limits = SMALL_LIMITS
) -> Downloader:
    return Downloader(transport, clock=ManualClock(), free_space=disk or FakeDisk(), limits=limits)


def fetch_rig(
    replies: Sequence[FakeReply | Exception],
    runner: FakeRunner,
    disk: FakeDisk | None = None,
    limits: Limits = SMALL_LIMITS,
) -> FetchRig:
    transport = FakeTransport(list(replies))
    return FetchRig(transport, runner, Fetcher(downloader_for(transport, disk, limits), runner))


GOOD_PROBE = probed(probe_document())
SOUND_ONLY = probed(probe_document([audio_stream()]))
STILL_PICTURE = probed(
    probe_document([video_stream(duration="N/A", nb_frames="1")], duration="N/A")
)


def names(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir())


def a_job(folder: Path, *urls: str, stem: str = "call", **settings: object) -> Job:
    """A job for these links (the clip's own when none), named `stem` or `stem-1`, `stem-2` ..."""
    links = urls or (CLIP_URL,)
    targets = tuple(
        Target(url, name) for url, name in zip(links, numbered_stems(stem, len(links)), strict=True)
    )
    return Job(targets, folder, **settings)  # type: ignore[arg-type]


def rig(
    replies: Sequence[FakeReply | Exception], *steps: ProcessResult | BaseException
) -> FetchRig:
    return fetch_rig(replies, FakeRunner(TOOL_VERSION, *steps))


def only(fetching: FetchRig, job: Job) -> Outcome:
    (outcome,) = list(fetching.fetcher.fetch(job))
    return outcome


def clip_bytes() -> list[FakeReply | Exception]:
    return [media_reply(CLIP_BODY)]


def fill_rejected_copies(folder: Path) -> None:
    """Every name `call.mp4.rejected`, `.rejected.2` ... `.rejected.99` is taken."""
    folder.mkdir()
    (folder / "call.mp4.rejected").write_bytes(b"1")
    for number in range(2, 100):
        (folder / f"call.mp4.rejected.{number}").write_bytes(b"x")


class TakingTheName(FakeRunner):
    """Somebody else creates `taken` while the first file is being probed."""

    def __init__(self, taken: Path, *script: ProcessResult | BaseException) -> None:
        super().__init__(*script)
        self._taken = taken

    def run(self, args: Sequence[str], timeout: float) -> ProcessResult:
        if args[-1].endswith(".part"):
            self._taken.write_bytes(b"a stranger's file")
        return super().run(args, timeout)


class FakePricer:
    """Prices every call with one scripted settlement and keeps what it was asked."""

    def __init__(self, settlement: Settlement) -> None:
        self._settlement = settlement
        self.calls: list[tuple[str, tuple[Probe, ...], float]] = []

    def settle(self, endpoint: str, probes: Sequence[Probe], reserved_usd: float) -> Settlement:
        self.calls.append((endpoint, tuple(probes), reserved_usd))
        return self._settlement
