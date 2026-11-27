"""The state of the ledger's first rows, kept beside it, so a read replays only the rows after."""

from __future__ import annotations

import contextlib
import functools
import hashlib
import importlib
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from falkit.ledger_file import FILE_MODE
from falkit.ledger_state import LedgerState, split_rows
from falkit.strict_json import StrictJsonError, loads_strict

LOG = logging.getLogger(__name__)

CHECKPOINT_FORMAT = 1
# A read replays at most about this many rows; past it, it keeps a new checkpoint.
CHECKPOINT_EVERY = 2000
# The modules whose code turns rows into state: a change to any of them retires every checkpoint.
FOLD_MODULES = (
    "answer_paths",
    "config",
    "cover_span",
    "errors",
    "expanded_prompt",
    "file_review",
    "flagged",
    "journal_fields",
    "ledger_derived",
    "ledger_entry",
    "ledger_events",
    "ledger_pick",
    "ledger_record",
    "ledger_state",
    "strict_json",
    "text",
    "validate",
)
# The state of a ledger of some 50,000 rows takes about 6 MB.
_MAX_BYTES = 256 * 1024 * 1024
_PART_SUFFIX = ".part"


class CheckpointMismatchError(ValueError):
    """A checkpoint that does not belong to these ledger bytes or to this falkit."""


@functools.cache
def fold_digest() -> str:
    """The hash of the code that folds rows into state, read from the modules' own files."""
    digest = hashlib.sha256()
    for name in FOLD_MODULES:
        module = importlib.import_module(f"falkit.{name}")
        digest.update(name.encode("ascii") + b"\0" + Path(str(module.__file__)).read_bytes())
    return digest.hexdigest()


@dataclass(frozen=True)
class _Start:
    state: LedgerState
    offset: int
    lines: int


class Checkpoint:
    """The checkpoint file of one ledger; any fault in it means a whole replay, never a refusal."""

    def __init__(self, path: Path, every: int = CHECKPOINT_EVERY) -> None:
        if every < 1:
            raise ValueError(f"every must be 1 or more, got {every}")
        self._path = path
        self._every = every

    def state_of(self, data: bytes) -> LedgerState:
        """The state of these ledger bytes, read on from the checkpoint where it fits them."""
        start = self._start(data) or _Start(LedgerState(), 0, 0)
        rows, tail = split_rows(data[start.offset :])
        state = start.state
        last = state.read_rows(rows, start.lines)
        if last - start.lines >= self._every:
            self._keep(state, data[: start.offset + len(rows)], last)
        state.read_cut_off(tail, last + 1)
        return state

    def _start(self, data: bytes) -> _Start | None:
        try:
            kept = self._read()
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            # Bad JSON, a bad encoding and a file too large are all ValueErrors.
            LOG.warning("the ledger checkpoint is not used, the ledger is read whole: %s", error)
            return None
        header, body = kept
        try:
            start = _verified(header, body, data)
        except (ValueError, KeyError, TypeError) as error:
            LOG.info("the ledger checkpoint does not fit, the ledger is read whole: %s", error)
            return None
        LOG.debug("the ledger is read on from line %d", start.lines)
        return start

    def _read(self) -> tuple[dict[str, object], bytes]:
        with self._path.open("rb") as handle:
            raw = handle.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            raise CheckpointMismatchError(f"it is larger than {_MAX_BYTES} bytes")
        line, _, body = raw.partition(b"\n")
        header = loads_strict(line.decode("utf-8"))
        if not isinstance(header, dict):
            raise StrictJsonError("its first line is not a JSON object")
        return header, body

    def _keep(self, state: LedgerState, rows: bytes, lines: int) -> None:
        """Writes beside the final name and renames, so a reader never meets a half-written file."""
        body = json.dumps(state.as_record(), ensure_ascii=False, allow_nan=False).encode("utf-8")
        header = {
            "format": CHECKPOINT_FORMAT,
            "fold": fold_digest(),
            "offset": len(rows),
            "lines": lines,
            "prefix_sha256": hashlib.sha256(rows).hexdigest(),
            "state_sha256": hashlib.sha256(body).hexdigest(),
        }
        part = self._path.with_name(self._path.name + _PART_SUFFIX)
        try:
            # The ledger lock is held, so a part left here can only be from a run that died.
            part.unlink(missing_ok=True)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC
            # No fsync: a checkpoint a crash garbled fails its hashes, and the ledger is read whole.
            with os.fdopen(os.open(part, flags, FILE_MODE), "wb") as handle:
                handle.write(json.dumps(header).encode("ascii") + b"\n" + body)
            os.replace(part, self._path)
        except OSError as error:
            with contextlib.suppress(OSError):
                part.unlink(missing_ok=True)
            LOG.warning("the ledger checkpoint could not be kept: %s", error.strerror or error)
            return
        LOG.info("the ledger checkpoint now holds %d lines (%d bytes)", lines, len(rows))


def _verified(header: dict[str, object], body: bytes, data: bytes) -> _Start:
    if header.get("format") != CHECKPOINT_FORMAT:
        raise CheckpointMismatchError(f"it has the format {header.get('format')!r}")
    if header.get("fold") != fold_digest():
        raise CheckpointMismatchError("it was kept by a falkit that folds rows differently")
    offset, lines = header["offset"], header["lines"]
    if not isinstance(offset, int) or not isinstance(lines, int) or lines < 0:
        raise CheckpointMismatchError(f"it names {offset!r} bytes and {lines!r} lines")
    if hashlib.sha256(body).hexdigest() != header["state_sha256"]:
        raise CheckpointMismatchError("its state is not the one it was kept with")
    # The hash pins the offset too: no other cut of these bytes has it.
    if hashlib.sha256(data[:offset]).hexdigest() != header["prefix_sha256"]:
        raise CheckpointMismatchError("the rows it covers were changed since")
    state = LedgerState.from_record(loads_strict(body.decode("utf-8")))
    return _Start(state, offset, lines)
