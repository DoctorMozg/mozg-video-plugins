"""Puts one media file at a signed address, once the address and the file have been checked."""

from __future__ import annotations

import hashlib
import logging
import os
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit

from falkit.config import SHA_SHOWN, UPLOAD_MAX_BYTES
from falkit.errors import FalError
from falkit.fetch_embedding import FORMAT_NAME, EmbeddingError, is_embedding, read_embedding
from falkit.fetch_http import Request, Transport, TransportError, check_header, status_message
from falkit.fetch_policy import check_upload_url, require_host
from falkit.fetch_probe import FFPROBE, Inspection, Probe, ProbeError, inspect_file
from falkit.fetch_process import ProcessRunner, require_tools
from falkit.media_files import file_problem
from falkit.media_kinds import decoding_problem
from falkit.media_places import places_in
from falkit.text import clipped, quoted
from falkit.validate import require_whole

LOG = logging.getLogger(__name__)

# A PUT of any file to an address typed in is a way to leak it, so only media is sent.
ONLY_MEDIA = "only a picture, a video or a sound is uploaded"


class UploadRefusedError(FalError):
    """A file that must not be uploaded; the message names the rule it breaks."""


class UploadFailedError(FalError):
    """The upload went wrong after the checks: the server said no, or the file changed."""


@dataclass(frozen=True)
class UploadJob:
    """The file, the signed address it goes to, and the headers that came with the address.

    A file that names a place in its metadata is refused unless `keep_metadata` is set.
    """

    path: Path
    url: str
    headers: tuple[tuple[str, str], ...] = ()
    allowed_hosts: tuple[str, ...] = ()
    keep_metadata: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path):
            raise ValueError(f"path must be a Path, got {quoted(self.path)}")
        if not isinstance(self.keep_metadata, bool):
            raise ValueError(
                f"keep_metadata must be true or false, got {quoted(self.keep_metadata)}"
            )
        if not isinstance(self.headers, tuple) or not all(
            isinstance(pair, tuple) and len(pair) == 2 for pair in self.headers
        ):
            raise ValueError("headers must be a tuple of (name, value) pairs")
        seen: set[str] = set()
        for name, value in self.headers:
            check_header(name, value)
            if name.lower() in seen:
                raise ValueError(f"the header {name} is given twice")
            seen.add(name.lower())
        if not isinstance(self.allowed_hosts, tuple):
            raise ValueError("allowed_hosts must be a tuple of host names")
        for host in self.allowed_hosts:
            require_host(host)


@dataclass(frozen=True)
class Uploaded:
    """A file that the server took: what was sent, where, and what the server answered."""

    path: Path
    size: int
    sha256: str
    status: int
    host: str
    probe: Probe


class _Source:
    """The file as a PUT body: it hands out no more than the size announced, and hashes it."""

    def __init__(self, file: BinaryIO, size: int) -> None:
        self._file = file
        self._size = size
        self._left = size
        self._digest = hashlib.sha256()

    @property
    def sent(self) -> int:
        return self._size - self._left

    @property
    def sha256(self) -> str:
        return self._digest.hexdigest()

    def read(self, size: int = -1, /) -> bytes:
        wanted = self._left if size < 0 else min(size, self._left)
        chunk = self._file.read(wanted) if wanted else b""
        self._left -= len(chunk)
        self._digest.update(chunk)
        return chunk


class Uploader:
    """Sends files to signed addresses; the transport and the runner of ffprobe are injected."""

    def __init__(
        self,
        transport: Transport,
        runner: ProcessRunner,
        max_bytes: int = UPLOAD_MAX_BYTES,
    ) -> None:
        self._transport = transport
        self._runner = runner
        self._max_bytes = require_whole(max_bytes, "max_bytes", 1)

    def upload(self, job: UploadJob) -> Uploaded:
        """Checks the address and the file, then sends the file once; a refusal sends nothing."""
        if not isinstance(job, UploadJob):
            raise ValueError(f"job must be an UploadJob, got {quoted(job)}")
        check_upload_url(job.url, job.allowed_hosts)
        host = urlsplit(job.url).hostname or ""
        before = self._file_info(job.path)
        size = before.st_size
        if is_embedding(job.path):
            probe = self._check_embedding(job.path)
        else:
            require_tools(self._runner, (FFPROBE,))
            found = self._inspect(job.path)
            self._require_decodable(job.path, found)
            self._check_location(job, found)
            probe = found.probe
        LOG.info("uploading %s (%d bytes) to %s", job.path.name, size, host)
        digest, status = self._put(job, before)
        LOG.info(
            "uploaded %s to %s: HTTP %d, sha256 %s", job.path.name, host, status, digest[:SHA_SHOWN]
        )
        return Uploaded(job.path, size, digest, status, host, probe)

    def _file_info(self, path: Path) -> os.stat_result:
        info = path.stat()
        problem = file_problem(info, self._max_bytes)
        if problem is not None:
            raise _refused(f"{_named(path)} {problem}")
        return info

    @staticmethod
    def _check_embedding(path: Path) -> Probe:
        # A cloned voice has no stream for ffprobe to read; its layout is the check.
        try:
            read_embedding(path)
        except EmbeddingError as error:
            raise _refused(f"{_named(path)} is no voice embedding: {error}") from error
        return Probe(FORMAT_NAME, has_video=False, has_audio=False)

    def _inspect(self, path: Path) -> Inspection:
        try:
            return inspect_file(path, self._runner)
        except ProbeError as error:
            raise _refused(f"{ONLY_MEDIA}, and {error}") from error

    @staticmethod
    def _require_decodable(path: Path, found: Inspection) -> None:
        # ffprobe reads text under a picture's name as a 0x0 picture, which a server cannot show.
        problem = decoding_problem(found)
        if problem is not None:
            raise _refused(f"{ONLY_MEDIA}, and {quoted(path.name)} is not one: {problem}")

    def _check_location(self, job: UploadJob, found: Inspection) -> None:
        places = places_in(job.path, found, self._max_bytes)
        if not places:
            return
        if job.keep_metadata:
            LOG.warning("%s goes up with its location (%s), as asked", job.path.name, places)
            return
        raise _refused(
            f"{_named(job.path)} carries a location ({places}), and an upload is public: "
            "remove it first, or pass --keep-metadata to upload the file as it is"
        )

    def _put(self, job: UploadJob, before: os.stat_result) -> tuple[str, int]:
        size = before.st_size
        with job.path.open("rb", buffering=0) as file:
            opened = os.fstat(file.fileno())
            if _modified(before, opened):
                raise _changed(job.path, size, 0, opened.st_size)
            source = _Source(file, size)
            request = Request("PUT", job.url, dict(job.headers), source, size)
            try:
                with closing(self._transport.send(request)) as reply:
                    status = reply.status
            except TransportError as error:
                # A file that shrank leaves the server waiting for more bytes, which the
                # client sees as a broken line.
                now = os.fstat(file.fileno())
                if _modified(before, now):
                    raise _changed(job.path, size, source.sent, now.st_size) from error
                raise
            if not 200 <= status < 300:
                LOG.warning("the server answered %d to the upload of %s", status, job.path.name)
                raise UploadFailedError(status_message(status, "2xx"))
            now = os.fstat(file.fileno())
        if source.sent != size or _modified(before, now) or _modified(before, job.path.stat()):
            raise _changed(job.path, size, source.sent, now.st_size)
        return source.sha256, status


def _named(path: Path) -> str:
    return clipped(str(path))


def _modified(before: os.stat_result, after: os.stat_result) -> bool:
    return (
        not os.path.samestat(before, after)
        or before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or before.st_ctime_ns != after.st_ctime_ns
    )


def _changed(path: Path, size: int, sent: int, now: int) -> UploadFailedError:
    LOG.warning(
        "%s changed while it was sent: %d at the start, %d sent, %d after",
        path.name,
        size,
        sent,
        now,
    )
    return UploadFailedError(
        f"{_named(path)} changed while it was sent ({size} bytes at the start, "
        f"{sent} sent, {now} after); the server holds an earlier state of it"
    )


def _refused(reason: str) -> UploadRefusedError:
    LOG.warning("upload refused: %s", reason)
    return UploadRefusedError(reason)
