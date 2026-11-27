"""Model weights in a per-user cache: fetched once from the vendor, kept only when the pin holds."""

from __future__ import annotations

import hashlib
import logging
import os
import stat
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from falkit.errors import FalError
from falkit.fetch_download import Downloader, Limits, free_bytes
from falkit.fetch_files import PathTakenError, Slot, discard_part, publish, reserve
from falkit.fetch_http import Transport
from falkit.fetch_policy import DownloadHosts
from falkit.ml_packages import Weight
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# Read 2026-11-05: Hugging Face answers a file with a redirect to its CDN under hf.co, GitHub
# serves LFS files from media.githubusercontent.com, and MediaPipe's bundles sit in one bucket of
# the host that also holds fal's, so that host is allowed for that bucket's path only.
WEIGHT_HOSTS = DownloadHosts(
    ("huggingface.co", "hf.co"),
    (("media.githubusercontent.com", "/media/"), ("storage.googleapis.com", "/mediapipe-models/")),
    "a host that model weights are fetched from",
)
HASH_CHUNK_BYTES = 1024 * 1024

Found = Literal["missing", "ready", "not a file", "wrong size", "wrong sha256"]


class WeightsError(FalError):
    """A weight could not be fetched, or the file in the cache does not match its pin."""


@dataclass(frozen=True)
class WeightState:
    """What the cache holds for one weight; `size` is None when nothing is there."""

    weight: Weight
    path: Path
    found: Found
    size: int | None


def weights_home(env: Mapping[str, str] | None = None) -> Path:
    """One cache per user, not per film: AuraFace alone is 261 MB."""
    source = os.environ if env is None else env
    cache = source.get("XDG_CACHE_HOME", "").strip()
    # The XDG rules say a relative value is invalid and must be ignored.
    if os.path.isabs(cache):
        base = Path(cache)
    else:
        home = source.get("HOME", "").strip()
        base = (Path(home) if os.path.isabs(home) else Path.home()) / ".cache"
    return base / "mozg-video" / "fal-media" / "weights"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


class WeightsCache:
    """Hands out a weight's file, fetching it on first use; a file is never replaced."""

    def __init__(
        self,
        home: Path,
        transport: Transport,
        free_space: Callable[[Path], int] = free_bytes,
    ) -> None:
        if not isinstance(home, Path) or not home.is_absolute():
            raise ValueError(f"the weights cache must be an absolute Path, got {quoted(home)}")
        self._home = home
        self._transport = transport
        self._free_space = free_space

    def path_of(self, weight: Weight) -> Path:
        return self._home / weight.file

    def look(self, weight: Weight) -> WeightState:
        """A stat, and the sha256 only when the size already matches; nothing is written."""
        path = self.path_of(weight)
        try:
            info = path.lstat()
        except FileNotFoundError:
            return WeightState(weight, path, "missing", None)
        if not stat.S_ISREG(info.st_mode):
            return WeightState(weight, path, "not a file", None)
        if info.st_size != weight.size:
            return WeightState(weight, path, "wrong size", info.st_size)
        found: Found = "ready" if file_sha256(path) == weight.sha256 else "wrong sha256"
        return WeightState(weight, path, found, info.st_size)

    def ensure(self, weight: Weight) -> Path:
        """The weight's file, checked against its pin; a missing one is fetched first."""
        if not isinstance(weight, Weight):
            raise ValueError(f"weight must be a Weight, got {quoted(weight)}")
        state = self.look(weight)
        if state.found == "ready":
            return state.path
        if state.found != "missing":
            LOG.warning("weight %s in the cache: %s", weight.name, state.found)
            raise WeightsError(
                f"{state.path} is not the weight {weight.name} ({_mismatch(state)}); it is never "
                "replaced, so remove it and the weight is fetched again on the next use"
            )
        return self._fetch(weight)

    def _fetch(self, weight: Weight) -> Path:
        stem, suffix = os.path.splitext(weight.file)
        try:
            slot = reserve(self._home, stem, suffix)
        except PathTakenError as error:
            raise WeightsError(
                f"{error}: another fetch of {weight.name} may be running, or one was cut off; "
                "remove the .part file once no fetch runs"
            ) from error
        limits = Limits(hosts=WEIGHT_HOSTS, max_bytes=weight.size)
        downloader = Downloader(self._transport, free_space=self._free_space, limits=limits)
        LOG.info("fetching the weight %s (%d bytes) into %s", weight.name, weight.size, self._home)
        downloaded = downloader.download(weight.url, slot)
        if downloaded.sha256 != weight.sha256:
            discard_part(slot)
            LOG.warning("weight %s refused: the bytes do not match the pin", weight.name)
            raise WeightsError(
                f"the download of {weight.name} is not the pinned file: {downloaded.size} bytes "
                f"with sha256 {downloaded.sha256}, where data/ml.json pins {weight.size} bytes "
                f"with sha256 {weight.sha256}; nothing was kept"
            )
        return _published(slot)


def _published(slot: Slot) -> Path:
    try:
        return publish(slot)
    except PathTakenError:
        discard_part(slot)
        raise


def _mismatch(state: WeightState) -> str:
    if state.found == "wrong size":
        return f"{state.size} bytes where {state.weight.size} are pinned"
    if state.found == "wrong sha256":
        return "its sha256 differs from the pinned one"
    return "it is not a regular file"
