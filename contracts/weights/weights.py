"""Pinned model files in a per-user cache: fetched once, kept only when size and sha256 hold.

The source lives in contracts/weights/. Plugins install alone and cannot import each other, so each
plugin that fetches into the shared cache holds a copy of this module and of weights.json;
`tools/sync_contracts.py` keeps them identical. Edit the source, never a copy.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import stat
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from typing import BinaryIO, Literal, Protocol
from urllib.parse import urljoin, urlsplit

LOG = logging.getLogger(__name__)

# The package sits in <plugin>/src/<package>/, the pins in <plugin>/data/, in every plugin.
PINS_PATH = Path(__file__).resolve().parents[2] / "data" / "weights.json"
# One cache for every plugin, so whichever plugin fetches a model first fills it for the others.
CACHE_FOLDER = ("mozg-video", "davinci-resolve", "weights")
QUOTE_LIMIT = 80
PINS_VERSION = 1
# Read 2026-11-05: Hugging Face answers a file with a redirect to its CDN under hf.co. A domain
# stands for itself and its subdomains, and every redirect hop is checked against the list again.
# cloud.cp.jku.at is the Beat This! authors' own host, the one beat_this itself fetches from;
# ffkit beats reads that checkpoint from this cache and can fetch it itself.
WEIGHT_HOSTS = ("huggingface.co", "hf.co", "cloud.cp.jku.at")
MAX_REDIRECTS = 3
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
# The disk of the machine this was built on is nearly full, so a fetch leaves this much free.
FREE_SPACE_MARGIN_BYTES = 1024**3
HTTP_TIMEOUT_S = 30.0
# The whole file must arrive in this time, so a server that trickles bytes cannot hold a run.
DEADLINE_S = 3600.0
CHUNK_BYTES = 1024 * 1024
SHA256 = re.compile(r"[0-9a-f]{64}")
# One path segment: no separator, no leading dot, so a pin cannot reach outside its model folder.
SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

FileState = Literal["present", "absent", "wrong size", "wrong sha256", "not a file"]


class WeightsError(OSError):
    """A model file could not be fetched, or the cache holds a file that is not the pinned one.

    An OSError, so the commands that already report I/O failures report this too."""


def quoted(value: object) -> str:
    """A value as a message shows it: short, on one line, whatever the document holds there."""
    if isinstance(value, int) and value.bit_length() > 64:
        return f"an integer of {value.bit_length()} bits"
    if value is None or isinstance(value, str | int | float):
        text = " ".join(repr(value).split())
        return text if len(text) <= QUOTE_LIMIT else text[: QUOTE_LIMIT - 3] + "..."
    return f"a {type(value).__name__}"


def _no_repeats(pairs: list[tuple[str, object]]) -> dict[str, object]:
    found: dict[str, object] = {}
    for key, value in pairs:
        if key in found:
            raise ValueError(f"the key {key!r} appears twice in one object")
        found[key] = value
    return found


def _refuse_constant(literal: str) -> float:
    raise ValueError(f"{literal} is not a finite JSON number")


def weights_dir(env: Mapping[str, str] | None = None) -> Path:
    """`$XDG_CACHE_HOME/mozg-video/davinci-resolve/weights`: one cache per user, not per film."""
    source = os.environ if env is None else env
    cache = source.get("XDG_CACHE_HOME", "")
    # The XDG rules say a relative value is invalid and must be ignored.
    if os.path.isabs(cache):
        base = Path(cache)
    else:
        home = source.get("HOME", "")
        base = (Path(home) if os.path.isabs(home) else Path.home()) / ".cache"
    return base.joinpath(*CACHE_FOLDER)


@dataclass(frozen=True)
class PinnedFile:
    """One file of a model as its vendor published it on the day it was read."""

    file: str
    url: str
    sha256: str
    bytes: int


@dataclass(frozen=True)
class Model:
    """A model the tools run: its files, what it is for and the licence its vendor states."""

    name: str
    use: str
    licence: str
    licence_url: str
    read_on: str
    files: tuple[PinnedFile, ...]

    @property
    def total_bytes(self) -> int:
        return sum(pinned.bytes for pinned in self.files)


@dataclass(frozen=True)
class FileLook:
    """What the cache holds for one pinned file; `size` is None when no file is there."""

    pinned: PinnedFile
    path: Path
    state: FileState
    size: int | None


class Reply(Protocol):
    """The answer to one GET: a status, the redirect target if any, and the body."""

    @property
    def status(self) -> int: ...

    @property
    def location(self) -> str | None: ...

    def read(self, size: int) -> bytes: ...

    def close(self) -> None: ...


Opener = Callable[[str], Reply]


def shown_url(url: str) -> str:
    """The url without its query, which on a CDN carries a signature that helps nobody."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def url_problem(url: str) -> str | None:
    """Why a url may not be fetched from, or None when it is https on an allowed host."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        return f"{shown_url(url)} is not https"
    if parts.username is not None or parts.password is not None:
        return f"{shown_url(url)} carries a user name"
    host = (parts.hostname or "").lower()
    if not any(host == domain or host.endswith(f".{domain}") for domain in WEIGHT_HOSTS):
        return f"{host or url!r} is not a host that model files are fetched from"
    return None


def _text(entry: Mapping[str, object], key: str, where: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise WeightsError(f"{where}: {key} must be a non-empty string, got {quoted(value)}")
    return value


def _pinned_file(entry: object, where: str) -> PinnedFile:
    if not isinstance(entry, dict):
        raise WeightsError(f"{where} must be an object, got {quoted(entry)}")
    name = _text(entry, "file", where)
    url = _text(entry, "url", where)
    digest = _text(entry, "sha256", where)
    size = entry.get("bytes")
    if not SEGMENT.fullmatch(name):
        raise WeightsError(f"{where}: file must be one plain file name, got {name!r}")
    problem = url_problem(url)
    if problem is not None:
        raise WeightsError(f"{where}: {problem}")
    if not SHA256.fullmatch(digest):
        raise WeightsError(f"{where}: sha256 must be 64 lower-case hex digits, got {digest!r}")
    if not isinstance(size, int) or isinstance(size, bool) or size < 1:
        raise WeightsError(f"{where}: bytes must be a positive whole number, got {quoted(size)}")
    return PinnedFile(name, url, digest, size)


def _model(entry: object, where: str) -> Model:
    if not isinstance(entry, dict):
        raise WeightsError(f"{where} must be an object, got {quoted(entry)}")
    name = _text(entry, "name", where)
    if not SEGMENT.fullmatch(name):
        raise WeightsError(f"{where}: name must be one plain folder name, got {name!r}")
    files = entry.get("files")
    if not isinstance(files, list) or not files:
        raise WeightsError(f"{where}: files must be a non-empty list")
    pinned = tuple(_pinned_file(item, f"{where}.files[{n}]") for n, item in enumerate(files))
    if len({item.file for item in pinned}) != len(pinned):
        raise WeightsError(f"{where}: a file name appears twice")
    return Model(
        name,
        _text(entry, "for", where),
        _text(entry, "licence", where),
        _text(entry, "licence_url", where),
        _text(entry, "read_on", where),
        pinned,
    )


def load_models(path: Path = PINS_PATH) -> dict[str, Model]:
    """Every pinned model by name; a pin that breaks a rule refuses the whole file."""
    try:
        document = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_no_repeats,
            parse_constant=_refuse_constant,
        )
    except (OSError, ValueError) as error:
        raise WeightsError(f"cannot read the pins in {path}: {error}") from error
    if not isinstance(document, dict) or document.get("schema_version") != PINS_VERSION:
        raise WeightsError(f"{path} is not a pins file of version {PINS_VERSION}")
    entries = document.get("models")
    if not isinstance(entries, list):
        raise WeightsError(f"{path}: models must be a list")
    models: dict[str, Model] = {}
    for n, entry in enumerate(entries):
        model = _model(entry, f"{path.name} models[{n}]")
        if model.name in models:
            raise WeightsError(f"{path.name}: the model {model.name} is pinned twice")
        models[model.name] = model
    return models


def pinned_model(name: str, path: Path = PINS_PATH) -> Model:
    models = load_models(path)
    if name not in models:
        raise WeightsError(
            f"no model named {name!r} is pinned; pinned: {', '.join(sorted(models))}"
        )
    return models[name]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def free_bytes(folder: Path) -> int:
    return shutil.disk_usage(folder).free


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Hands every redirect back, so that each hop's host is checked before it is followed."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> None:
        return None


class _Body(Protocol):
    def read(self, size: int) -> bytes: ...

    def close(self) -> None: ...


@dataclass
class _HttpReply:
    status: int
    location: str | None
    stream: _Body

    def read(self, size: int) -> bytes:
        return self.stream.read(size)

    def close(self) -> None:
        self.stream.close()


def open_url(url: str) -> Reply:
    """One GET without following redirects; the caller decides whether a hop is allowed."""
    opener = urllib.request.build_opener(_NoRedirects)
    request = urllib.request.Request(url, headers={"User-Agent": "mozg-video-weights"})
    try:
        response = opener.open(request, timeout=HTTP_TIMEOUT_S)
    except urllib.error.HTTPError as error:
        # With redirects handed back, a 3xx arrives as an HTTPError that still has its headers.
        return _HttpReply(error.code, error.headers.get("Location"), error)
    except (urllib.error.URLError, OSError) as error:
        raise WeightsError(f"cannot reach {shown_url(url)}: {error}") from error
    return _HttpReply(response.status, None, response)


class WeightsCache:
    """Hands out a model's folder, fetching its missing files first; a file is never replaced."""

    def __init__(
        self,
        root: Path,
        opener: Opener = open_url,
        free_space: Callable[[Path], int] = free_bytes,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not isinstance(root, Path) or not root.is_absolute():
            raise ValueError(f"the weights cache must be an absolute Path, got {quoted(root)}")
        self._root = root
        self._opener = opener
        self._free_space = free_space
        self._clock = clock

    def folder(self, model: Model) -> Path:
        return self._root / model.name

    def look(self, model: Model, hashed: bool = True) -> tuple[FileLook, ...]:
        """A stat of each file, and its sha256 when the size matches; unhashed, the size decides."""
        return tuple(self._look(model, pinned, hashed) for pinned in model.files)

    def _look(self, model: Model, pinned: PinnedFile, hashed: bool) -> FileLook:
        path = self.folder(model) / pinned.file
        try:
            info = path.lstat()
        except FileNotFoundError:
            return FileLook(pinned, path, "absent", None)
        if not stat.S_ISREG(info.st_mode):
            return FileLook(pinned, path, "not a file", None)
        if info.st_size != pinned.bytes:
            return FileLook(pinned, path, "wrong size", info.st_size)
        if not hashed:
            return FileLook(pinned, path, "present", info.st_size)
        state: FileState = "present" if file_sha256(path) == pinned.sha256 else "wrong sha256"
        return FileLook(pinned, path, state, info.st_size)

    def ensure(self, model: Model) -> Path:
        """The model's folder with every pinned file in it, checked; missing files are fetched."""
        if not isinstance(model, Model):
            raise ValueError(f"model must be a Model, got {quoted(model)}")
        looks = self.look(model)
        wrong = [look for look in looks if look.state not in ("present", "absent")]
        if wrong:
            named = "; ".join(f"{look.path} ({_mismatch(look)})" for look in wrong)
            LOG.warning("model %s: the cache holds files that are not the pinned ones", model.name)
            raise WeightsError(
                f"the cache holds files that are not the model {model.name}: {named}. A file is "
                "never replaced, so remove it and it is fetched again on the next use"
            )
        missing = [look for look in looks if look.state == "absent"]
        if missing:
            self._check_room(sum(look.pinned.bytes for look in missing))
            for look in missing:
                self._fetch(model, look)
        return self.folder(model)

    def _check_room(self, needed: int) -> None:
        existing = next(folder for folder in (self._root, *self._root.parents) if folder.exists())
        free = self._free_space(existing)
        if free < needed + FREE_SPACE_MARGIN_BYTES:
            raise WeightsError(
                f"only {free} bytes are free under {existing}, but the files need {needed} bytes "
                f"and a margin of {FREE_SPACE_MARGIN_BYTES} bytes stays free"
            )

    def _fetch(self, model: Model, look: FileLook) -> None:
        pinned, final = look.pinned, look.path
        final.parent.mkdir(parents=True, exist_ok=True)
        part = final.with_name(f"{final.name}.part")
        try:
            stream = part.open("xb")
        except FileExistsError as error:
            raise WeightsError(
                f"{part} exists: another fetch may be running, or one was cut off; remove it "
                "once no fetch runs"
            ) from error
        LOG.info(
            "fetching %s of %s (%d bytes) into %s", pinned.file, model.name, pinned.bytes, part
        )
        try:
            with stream:
                digest = self._download(pinned, stream)
                os.fsync(stream.fileno())
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        if digest != pinned.sha256:
            aside = _set_aside(part, final)
            LOG.warning("%s of %s refused: the bytes do not match the pin", pinned.file, model.name)
            raise WeightsError(
                f"the download of {shown_url(pinned.url)} is not the pinned file: sha256 {digest} "
                f"where {pinned.sha256} is pinned; it was set aside as {aside} and is not used"
            )
        _publish(part, final)
        LOG.info("%s of %s is in the cache", pinned.file, model.name)

    def _download(self, pinned: PinnedFile, stream: BinaryIO) -> str:
        reply = self._open(pinned.url)
        shown = shown_url(pinned.url)
        digest = hashlib.sha256()
        size = 0
        started = self._clock()
        try:
            while chunk := reply.read(CHUNK_BYTES):
                size += len(chunk)
                if size > pinned.bytes:
                    raise WeightsError(f"{shown} sent more than the {pinned.bytes} bytes pinned")
                digest.update(chunk)
                _write(stream, chunk)
                if self._clock() - started > DEADLINE_S:
                    raise WeightsError(f"{shown} did not arrive within {DEADLINE_S:g} s")
        finally:
            reply.close()
        if size != pinned.bytes:
            raise WeightsError(f"{shown} ended after {size} of the {pinned.bytes} bytes pinned")
        return digest.hexdigest()

    def _open(self, url: str) -> Reply:
        """The reply of a 200, after at most MAX_REDIRECTS hops that each pass the host list."""
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            problem = url_problem(current)
            if problem is not None:
                raise WeightsError(f"refused to fetch from {shown_url(current)}: {problem}")
            reply = self._opener(current)
            if reply.status == 200:
                return reply
            reply.close()
            if reply.status not in REDIRECT_STATUSES or not reply.location:
                raise WeightsError(f"{shown_url(current)} answered HTTP {reply.status}")
            current = urljoin(current, reply.location)
            LOG.info("redirected to %s", shown_url(current))
        raise WeightsError(f"more than {MAX_REDIRECTS} redirects from {shown_url(url)}")


def _write(stream: BinaryIO, chunk: bytes) -> None:
    try:
        stream.write(chunk)
    except OSError as error:
        raise WeightsError(f"cannot write the model file: {error}") from error


def _set_aside(part: Path, final: Path) -> Path:
    """Keeps refused bytes for a look under a new name; nothing that exists is replaced."""
    number = 1
    while True:
        suffix = ".rejected" if number == 1 else f".rejected-{number}"
        target = final.with_name(f"{final.name}{suffix}")
        try:
            os.link(part, target)
        except FileExistsError:
            number += 1
            continue
        part.unlink()
        return target


def _publish(part: Path, final: Path) -> None:
    # A hard link fails when the name is taken, so a file that appeared meanwhile is kept as it is.
    try:
        os.link(part, final)
    except FileExistsError as error:
        part.unlink()
        raise WeightsError(f"{final} appeared during the fetch and was not replaced") from error
    part.unlink()


def _mismatch(look: FileLook) -> str:
    if look.state == "wrong size":
        return f"{look.size} bytes where {look.pinned.bytes} are pinned"
    if look.state == "wrong sha256":
        return "its sha256 differs from the pinned one"
    return "not a regular file"
