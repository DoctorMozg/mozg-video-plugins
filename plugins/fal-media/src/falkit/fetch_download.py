"""One download: every hop checked against the policy, the size checked first, the bytes hashed."""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urljoin

from falkit.config import (
    DOWNLOAD_DEADLINE_SECONDS,
    FREE_SPACE_MARGIN_BYTES,
    MAX_DOWNLOAD_BYTES,
    MAX_REDIRECTS,
    SHA_SHOWN,
    UNKNOWN_SIZE_BYTES,
)
from falkit.errors import FalError
from falkit.fetch_files import Slot, discard_part, open_part
from falkit.fetch_http import (
    REDIRECT_STATUSES,
    Reply,
    Request,
    Transport,
    declared_length,
    status_message,
)
from falkit.fetch_policy import (
    FAL_DOWNLOAD_HOSTS,
    DownloadHosts,
    UrlRefusedError,
    check_download_url,
    display_url,
)
from falkit.text import quoted
from falkit.validate import require_positive, require_whole

LOG = logging.getLogger(__name__)

CHUNK_BYTES = 1024 * 1024
MEBIBYTE = 1024 * 1024


class DownloadError(FalError):
    """A download that failed on the way: the server, the network or the disk."""


class SizeError(FalError):
    """A file that is over the size cap or does not fit in the free space."""


@dataclass(frozen=True)
class Limits:
    """What bounds one download: the hosts it may reach, its size and time; tests use small ones."""

    hosts: DownloadHosts = FAL_DOWNLOAD_HOSTS
    max_bytes: int = MAX_DOWNLOAD_BYTES
    margin_bytes: int = FREE_SPACE_MARGIN_BYTES
    unknown_bytes: int = UNKNOWN_SIZE_BYTES
    deadline_s: float = DOWNLOAD_DEADLINE_SECONDS

    def __post_init__(self) -> None:
        if not isinstance(self.hosts, DownloadHosts):
            raise ValueError(f"hosts must be a DownloadHosts, got {quoted(self.hosts)}")
        require_whole(self.max_bytes, "max_bytes", 1)
        require_whole(self.margin_bytes, "margin_bytes")
        require_whole(self.unknown_bytes, "unknown_bytes")
        require_positive(self.deadline_s, "deadline_s")


@dataclass(frozen=True)
class Downloaded:
    """A file that arrived whole in its `.part`; it is not yet checked or named."""

    slot: Slot
    size: int
    sha256: str
    content_type: str | None


def free_bytes(folder: Path) -> int:
    return shutil.disk_usage(folder).free


class Downloader:
    """Downloads one url into a reserved slot; the clock and the disk are injected for tests."""

    def __init__(
        self,
        transport: Transport,
        clock: Callable[[], float] = time.monotonic,
        free_space: Callable[[Path], int] = free_bytes,
        limits: Limits | None = None,
    ) -> None:
        self._transport = transport
        self._clock = clock
        self._free_space = free_space
        self._limits = limits or Limits()

    def download(self, url: str, slot: Slot) -> Downloaded:
        """Fills the slot's `.part`; the caller verifies it, then publishes or quarantines it."""
        if not isinstance(slot, Slot):
            raise ValueError(f"slot must be a Slot, got {quoted(slot)}")
        checked = check_download_url(url, self._limits.hosts)
        shown = display_url(checked)
        started = self._clock()
        try:
            return self._fetch(checked, slot, shown, started)
        except (DownloadError, SizeError) as error:
            LOG.warning("download of %s failed: %s", shown, error)
            raise

    def _fetch(self, url: str, slot: Slot, shown: str, started: float) -> Downloaded:
        with closing(self._open(url)) as reply:
            _refuse_encoding(reply)
            declared = declared_length(reply)
            self._check_room(slot.part.parent, declared, shown)
            LOG.info("downloading %s into %s", shown, slot.part.name)
            size, digest = self._receive(reply, slot, declared, started)
            content_type = reply.headers.get("content-type")
        LOG.info("downloaded %d bytes from %s, sha256 %s", size, shown, digest[:SHA_SHOWN])
        return Downloaded(slot, size, digest, content_type)

    def _open(self, url: str) -> Reply:
        """The reply of a 200, after at most MAX_REDIRECTS hops that each pass the policy."""
        current = url
        hops = 0
        while True:
            reply = self._transport.send(Request("GET", current))
            if reply.status == 200:
                return reply
            location = _redirect_location(reply, current)
            hops += 1
            if hops > MAX_REDIRECTS:
                raise DownloadError(f"more than {MAX_REDIRECTS} redirects from {display_url(url)}")
            current = _redirect_target(current, location, self._limits.hosts)
            LOG.info("redirected to %s", display_url(current))

    def _check_room(self, folder: Path, declared: int | None, shown: str) -> None:
        limits = self._limits
        if declared is not None and declared > limits.max_bytes:
            raise SizeError(
                f"{shown} announces {_size_text(declared)}, "
                f"over the cap of {_size_text(limits.max_bytes)}"
            )
        needed = (limits.unknown_bytes if declared is None else declared) + limits.margin_bytes
        free = self._free_space(folder)
        if free < needed:
            what = "a file of unknown size" if declared is None else "the file"
            raise SizeError(
                f"only {_size_text(free)} free in {folder}, but {what} needs {_size_text(needed)}"
                f" including a margin of {_size_text(limits.margin_bytes)}"
            )

    def _receive(
        self, reply: Reply, slot: Slot, declared: int | None, started: float
    ) -> tuple[int, str]:
        """Streams the body into the `.part`; whatever goes wrong, only this `.part` is removed."""
        part = open_part(slot)
        try:
            with part:
                size, digest = self._copy(reply, part, declared, started)
                _flush_to_disk(part)
        except BaseException:
            discard_part(slot)
            raise
        return size, digest

    def _copy(
        self, reply: Reply, part: BinaryIO, declared: int | None, started: float
    ) -> tuple[int, str]:
        digest = hashlib.sha256()
        size = 0
        limits = self._limits
        while chunk := reply.read(CHUNK_BYTES):
            size += len(chunk)
            if size > limits.max_bytes:
                raise SizeError(f"the body is over the cap of {_size_text(limits.max_bytes)}")
            if declared is not None and size > declared:
                raise DownloadError(f"the server sent more than the {declared} bytes it announced")
            digest.update(chunk)
            _write(part, chunk)
            if self._clock() - started > limits.deadline_s:
                raise DownloadError(f"the download did not finish within {limits.deadline_s:g} s")
        if size == 0:
            raise DownloadError("the server sent an empty body")
        if declared is not None and size != declared:
            raise DownloadError(f"the connection ended after {size} of {declared} bytes")
        return size, digest.hexdigest()


def _write(part: BinaryIO, chunk: bytes) -> None:
    try:
        part.write(chunk)
    except OSError as error:
        raise _disk_error(error) from error


def _flush_to_disk(part: BinaryIO) -> None:
    try:
        part.flush()
        os.fsync(part.fileno())
    except OSError as error:
        raise _disk_error(error) from error


def _disk_error(error: OSError) -> DownloadError:
    return DownloadError(f"the file could not be written: {error.strerror or error}")


def _redirect_location(reply: Reply, current: str) -> str:
    """The Location of a redirect; any other status is an error. The reply is closed here."""
    with closing(reply):
        if reply.status not in REDIRECT_STATUSES:
            raise DownloadError(status_message(reply.status))
        location = reply.headers.get("location", "").strip()
    if not location:
        raise DownloadError(f"the server redirected from {display_url(current)} to nowhere")
    return location


def _redirect_target(current: str, location: str, hosts: DownloadHosts) -> str:
    try:
        target = urljoin(current, location)
    except ValueError as error:
        raise UrlRefusedError("a redirect target cannot be read as a url") from error
    return check_download_url(target, hosts)


def _refuse_encoding(reply: Reply) -> None:
    encoding = reply.headers.get("content-encoding", "").strip().lower()
    if encoding not in ("", "identity"):
        raise DownloadError(
            f"the server compressed the body ({quoted(encoding)}), which is not decoded"
        )


def _size_text(count: int) -> str:
    if count < MEBIBYTE:
        return f"{count} B"
    return f"{count / MEBIBYTE:.1f} MiB"
