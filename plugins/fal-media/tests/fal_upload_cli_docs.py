"""An upload command wired to fakes, and a way to run it the way the program does."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# One runner serves every command test; these tests import it from here.
from fal_cmd_docs import Result as Result
from fal_cmd_docs import run as run
from fal_fetch_docs import TOOL_VERSION, FakeReply, FakeRunner
from fal_upload_docs import (
    CLIP_AND_SOUND,
    FAL_URL,
    PuttingTransport,
    a_file,
    putting,
    uploader_for,
)
from falkit.config import UPLOAD_MAX_BYTES
from falkit.fetch_process import ProcessResult
from falkit.upload_cli import UploadCommand


@dataclass(frozen=True)
class Rig:
    """The command with fakes for the network and for ffprobe, and the file it is to upload."""

    command: UploadCommand
    transport: PuttingTransport
    runner: FakeRunner
    file: Path

    def upload(self, *argv: str, url: str | None = FAL_URL) -> Result:
        address = () if url is None else ("--url", url)
        return run(self.command, str(self.file), *address, *argv)


def make_rig(
    folder: Path,
    *replies: FakeReply | Exception,
    steps: tuple[ProcessResult | BaseException, ...] = (CLIP_AND_SOUND,),
    tools: ProcessResult | BaseException = TOOL_VERSION,
    max_bytes: int = UPLOAD_MAX_BYTES,
    content: bytes | None = None,
) -> Rig:
    """Answers the PUT with `replies` and ffprobe's check of the file with `steps`."""
    transport = putting(*replies)
    uploader, runner = uploader_for(transport, *steps, tools=tools, max_bytes=max_bytes)
    path = a_file(folder) if content is None else a_file(folder, content)
    return Rig(UploadCommand(lambda: uploader), transport, runner, path)
