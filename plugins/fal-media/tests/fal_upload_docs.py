"""Builders for the upload tests: a transport that takes a body the way a server does."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from fal_fetch_docs import (
    TOOL_VERSION,
    FakeReply,
    FakeRunner,
    audio_stream,
    probe_document,
    probed,
)
from falkit.config import UPLOAD_MAX_BYTES
from falkit.fetch_http import Readable, Request
from falkit.fetch_process import ProcessResult
from falkit.upload import Uploader, UploadJob

SECRET = "SECRETSIG"
HOST = "uploads.example.com"
# A host of fal's needs no name, a host of any other kind has to be named.
FAL_URL = f"https://v3.fal.media/files/upload/obj?X-Signature={SECRET}"
NAMED_URL = f"https://{HOST}/put/obj?X-Signature={SECRET}"
BLOCK = 4096
CONTENT = bytes(range(256)) * 80

CLIP_AND_SOUND = probed(probe_document())
SOUND_ONLY = probed(probe_document([audio_stream()]))
UNREADABLE = probed("", 1, "Invalid data found when processing input")
NO_STREAMS = probed(probe_document([]))


@dataclass(frozen=True)
class Put:
    """What the server received: where, with which headers, how long it was told, and the bytes."""

    url: str
    headers: dict[str, str]
    length: int | None
    body: bytes


@dataclass
class PuttingTransport:
    """Reads each body to its end, as a server does, then answers from a script.

    `during` runs once while the body is read (after its first block, or before a `whole` read),
    and `after` once the body is read. `whole` reads the body with one call and no size.
    """

    script: list[FakeReply | Exception] = field(default_factory=list)
    during: Callable[[], None] | None = None
    after: Callable[[], None] | None = None
    whole: bool = False
    puts: list[Put] = field(default_factory=list)
    replies: list[FakeReply] = field(default_factory=list)

    def send(self, request: Request) -> FakeReply:
        assert request.method == "PUT"
        assert request.body is not None
        body = self._whole(request.body) if self.whole else self._in_blocks(request.body)
        _run(self.after)
        self.puts.append(Put(request.url, dict(request.headers), request.length, body))
        if not self.script:
            raise AssertionError("unexpected request")
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        self.replies.append(step)
        return step

    def _in_blocks(self, body: Readable) -> bytes:
        blocks: list[bytes] = []
        while block := body.read(BLOCK):
            blocks.append(block)
            if len(blocks) == 1:
                _run(self.during)
        return b"".join(blocks)

    def _whole(self, body: Readable) -> bytes:
        _run(self.during)
        return body.read()

    @property
    def all_closed(self) -> bool:
        return all(reply.closed for reply in self.replies)


def _run(hook: Callable[[], None] | None) -> None:
    if hook is not None:
        hook()


def putting(
    *script: FakeReply | Exception,
    during: Callable[[], None] | None = None,
    after: Callable[[], None] | None = None,
    whole: bool = False,
) -> PuttingTransport:
    return PuttingTransport(list(script), during, after, whole)


def uploader_for(
    transport: PuttingTransport,
    *steps: ProcessResult | BaseException,
    tools: ProcessResult | BaseException = TOOL_VERSION,
    max_bytes: int = UPLOAD_MAX_BYTES,
) -> tuple[Uploader, FakeRunner]:
    """An uploader whose ffprobe says `tools` to its version check, then each of `steps`."""
    runner = FakeRunner(tools, *steps)
    return Uploader(transport, runner, max_bytes), runner


def a_file(folder: Path, content: bytes = CONTENT, name: str = "clip.mp4") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(content)
    return path


def a_job(path: Path, url: str = FAL_URL, **changes: object) -> UploadJob:
    return UploadJob(path, url, **changes)  # type: ignore[arg-type]
