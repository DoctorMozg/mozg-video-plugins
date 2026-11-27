"""The file-system side of dvr-manifest bind: JSON inputs, hashes, path text, ids and the write."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import tempfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from dvrkit.cli_io import MAX_JSON_BYTES, FileTooLargeError, read_capped
from dvrkit.errors import ResolveError
from dvrkit.manifest_checks import Finding
from dvrkit.report import clipped, quoted
from dvrkit.strict_json import loads_strict

LOG = logging.getLogger(__name__)

MAX_ID_LENGTH = 128
ID_RULE = "letters, digits, '_', '.' and '-', starting with a letter or digit, up to 128 characters"
MANIFEST_MODE = 0o644

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
_DIGIT_RUNS = re.compile(r"([0-9]+)")


class BindInputError(ResolveError):
    """The call could not run: an input is missing, unreadable or not what it claims to be."""


class BindRefused(ResolveError):
    """The inputs read well but cannot make a manifest; `findings` are the checker's, if any."""

    def __init__(self, message: str, findings: Iterable[Finding] = ()) -> None:
        super().__init__(message)
        self.findings = tuple(findings)


def is_valid_id(value: object) -> bool:
    """True for a text the manifest schema accepts as an id."""
    return (
        isinstance(value, str) and len(value) <= MAX_ID_LENGTH and _ID.fullmatch(value) is not None
    )


def natural_key(name: str) -> tuple[tuple[int, int, str], ...]:
    """Sort key that puts s2 before s10; digit runs compare by length, so no int() is needed."""
    key = []
    for part in _DIGIT_RUNS.split(name):
        if not part:
            continue
        if part.isascii() and part.isdigit():
            digits = part.lstrip("0")
            key.append((0, len(digits), digits))
        else:
            key.append((1, 0, part))
    return tuple(key)


def safe_resolve(path: Path) -> Path:
    """The absolute path, links followed; a loop or a bad name gives the lexical path."""
    try:
        return path.resolve()
    except (OSError, RuntimeError, ValueError) as error:
        LOG.debug("cannot resolve %s (%s); using the lexical path", quoted(str(path)), error)
        return Path(os.path.abspath(path))


def present(path: Path) -> bool:
    """True when the path leads to something; a link to nothing and a locked folder say no."""
    return os.path.exists(path)


def read_json_object(path: Path, what: str, limit: int = MAX_JSON_BYTES) -> Mapping[str, object]:
    """Reads a JSON file that must hold an object; `what` names it in the refusal."""
    if not os.path.exists(path):
        raise BindInputError(f"{what} not found: {path}")
    if not os.path.isfile(path):
        raise BindInputError(f"{what} path is not a file: {path}")
    try:
        data = read_capped(path, limit)
    except FileTooLargeError:
        raise BindInputError(f"the {what} is larger than {limit} bytes: {path}") from None
    except OSError as error:
        raise BindInputError(f"cannot read the {what} {path}: {error.strerror or error}") from error
    try:
        document = loads_strict(data.decode("utf-8"))
    except UnicodeDecodeError as error:
        raise BindInputError(f"the {what} {path} is not UTF-8 text: {error.reason}") from error
    except ValueError as error:
        # A repeated key is named in the error, and that key can be as long as the file.
        raise BindInputError(f"the {what} {path} is not JSON: {clipped(str(error))}") from error
    if not isinstance(document, Mapping):
        raise BindInputError(f"the {what} {path} must hold a JSON object, got {quoted(document)}")
    return document


def pinned_version(schema_path: Path) -> str:
    """The contract_version that a shipped schema pins with const."""
    schema = loads_strict(schema_path.read_text(encoding="utf-8"))
    properties = schema.get("properties") if isinstance(schema, Mapping) else None
    pinned = properties.get("contract_version") if isinstance(properties, Mapping) else None
    version = pinned.get("const") if isinstance(pinned, Mapping) else None
    if not isinstance(version, str) or not version:
        raise ValueError(f"{schema_path} must pin properties.contract_version with const")
    return version


class FileHasher(Protocol):
    """Gives the SHA-256 of a file; it may raise OSError when the file cannot be read."""

    def digest(self, path: Path) -> str: ...


class StreamingHasher:
    """SHA-256 read from the disk in blocks, so a large plate is never held in memory."""

    def digest(self, path: Path) -> str:
        with path.open("rb") as handle:
            return hashlib.file_digest(handle, "sha256").hexdigest()


class CachedHasher:
    """Keeps what the hasher said, so a clip that several shots use is read once per run."""

    def __init__(self, hasher: FileHasher) -> None:
        self._hasher = hasher
        self._done: dict[Path, str] = {}

    def digest(self, path: Path) -> str:
        known = self._done.get(path)
        if known is None:
            known = self._done[path] = self._hasher.digest(path)
        return known


@dataclass(frozen=True)
class PathBook:
    """File names as a manifest's readers resolve them: against the media root, else the folder."""

    folder: Path
    media_root: Path | None = None

    def __post_init__(self) -> None:
        # Links are followed once here, so every later comparison is between resolved paths.
        object.__setattr__(self, "folder", safe_resolve(self.folder))
        if self.media_root is not None:
            object.__setattr__(self, "media_root", safe_resolve(self.media_root))

    @property
    def base(self) -> Path:
        return self.folder if self.media_root is None else self.media_root

    def file_text(self, path: Path) -> str:
        """Relative to the base when the file lies below it, else absolute; links are followed."""
        resolved = safe_resolve(path)
        try:
            return resolved.relative_to(self.base).as_posix()
        except ValueError:
            return str(resolved)

    def media_root_text(self) -> str | None:
        """The project media_root: relative to the manifest folder when below it, else absolute."""
        if self.media_root is None:
            return None
        try:
            return self.media_root.relative_to(self.folder).as_posix()
        except ValueError:
            return str(self.media_root)


def derive_manifest_id(shots: Iterable[tuple[str, str | None]], when: datetime) -> str:
    """bind-<UTC date>-<8 hex>: the same shot ids and hashes on the same day give the same id."""
    if when.tzinfo is None:
        raise ValueError("when must be a timezone-aware time")
    digest = hashlib.sha256()
    for shot_id, sha256 in sorted((shot_id, sha256 or "") for shot_id, sha256 in shots):
        digest.update(f"{shot_id}\t{sha256}\n".encode())
    return f"bind-{when.astimezone(UTC):%Y-%m-%d}-{digest.hexdigest()[:8]}"


def write_new_file(target: Path, text: str) -> None:
    """Writes `text` to a name not in use: a staged file, then a link that cannot replace."""
    if os.path.lexists(target):
        raise BindInputError(f"{target} already exists; bind never overwrites a file")
    data = text.encode("utf-8")
    try:
        handle, staged_name = tempfile.mkstemp(
            dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
        )
    except OSError as error:
        raise BindInputError(f"cannot write next to {target}: {error.strerror or error}") from error
    staged = Path(staged_name)
    try:
        with os.fdopen(handle, "wb") as stream:
            # mkstemp makes the file private; the mode is set here, whatever the umask says.
            os.fchmod(stream.fileno(), MANIFEST_MODE)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _publish(staged, target)
    except OSError as error:
        raise BindInputError(f"cannot write {target}: {error.strerror or error}") from error
    finally:
        staged.unlink(missing_ok=True)
    LOG.info("wrote %s (%d bytes)", target, len(data))


def _publish(staged: Path, target: Path) -> None:
    # A hard link fails when the name is taken where a rename would replace it: the run is long
    # and another process may have made the file meanwhile.
    taken = f"{target} appeared while the manifest was built; it was not overwritten"
    try:
        os.link(staged, target)
    except FileExistsError as error:
        raise BindInputError(taken) from error
    except OSError as error:
        LOG.warning("no hard link for %s (%s); renaming instead", target, error)
        if os.path.lexists(target):
            raise BindInputError(taken) from error
        os.replace(staged, target)
