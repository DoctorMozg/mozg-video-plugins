"""The two JSON files a plan reads, the manifest and the prepare report, each read once."""

from __future__ import annotations

import hashlib
import logging
import os
import stat
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Literal, TypeGuard, get_args

from dvrkit.cli_io import MAX_JSON_BYTES, FileTooLargeError, read_capped
from dvrkit.conform_run import refusal, shown_path
from dvrkit.report import clipped, quoted
from dvrkit.sizes import MIB
from dvrkit.strict_json import loads_strict
from dvrkit.validate import require_text

LOG = logging.getLogger(__name__)

# The names of the dvr-prepare report that are read: if it renames one, only these change.
REPORT_ITEMS = "items"
REPORT_MANIFEST = "manifest"
REPORT_DUCK = "duck"
ReportKind = Literal["shot", "stem", "file", "bed"]
ReportStatus = Literal["prepared", "unchanged", "refused", "failed"]
REPORT_KINDS: tuple[str, ...] = get_args(ReportKind)
REPORT_STATUSES: tuple[str, ...] = get_args(ReportStatus)
USABLE_STATUSES = ("prepared", "unchanged")
# The actions of dvr-prepare that make a clip in place of a shot without a picture of its own.
STAND_IN_ACTIONS = frozenset({"hold_clip", "title_card"})
_HEX = frozenset("0123456789abcdef")


@dataclass(frozen=True)
class LoadedJson:
    """A JSON file as it was read: where it is, the hash of its bytes, its text and its value."""

    path: Path
    sha256: str
    text: str
    document: object


def _read_bytes(path: Path, shown: str) -> bytes:
    try:
        info = path.stat()
    except FileNotFoundError:
        raise refusal(f"{shown} does not exist") from None
    except OSError as error:
        raise refusal(f"{shown} cannot be read ({error.strerror or error})") from error
    if stat.S_ISDIR(info.st_mode):
        raise refusal(f"{shown} is a folder, not a file")
    if not stat.S_ISREG(info.st_mode):
        raise refusal(f"{shown} is not a regular file; a pipe or a device could block the read")
    try:
        return read_capped(path, MAX_JSON_BYTES)
    except FileTooLargeError:
        raise refusal(f"{shown} is larger than {MAX_JSON_BYTES // MIB} MiB") from None
    except OSError as error:
        raise refusal(f"{shown} cannot be read ({error.strerror or error})") from error


def load_json(path: Path, what: str) -> LoadedJson:
    """Reads a JSON file in one go, so the hash is of the very bytes that were parsed."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {quoted(path)}")
    require_text(what, "what")
    absolute = Path(os.path.abspath(path))
    shown = f"{what} {shown_path(absolute)}"
    raw = _read_bytes(absolute, shown)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise refusal(f"{shown} is not UTF-8 text") from None
    try:
        document = loads_strict(text)
    except ValueError as error:
        raise refusal(f"{shown} is not valid JSON: {clipped(str(error))}") from error
    LOG.debug("read %s, %d bytes", shown, len(raw))
    return LoadedJson(absolute, hashlib.sha256(raw).hexdigest(), text, document)


@dataclass(frozen=True)
class BakedDips:
    """Where dvr-prepare lowered a bed, in timeline frames of a layout that starts its stem at
    `start_frame`; the conform places the bed only when its own layout gives the same."""

    windows: tuple[tuple[int, int], ...]
    start_frame: int
    fps: int


@dataclass(frozen=True)
class ReportItem:
    """What dvr-prepare did with one shot or stem, as far as the conform needs to know."""

    kind: str
    key: str
    status: str
    source_sha256: str | None
    prepared: Path | None
    prepared_sha256: str | None
    reason: str
    actions: frozenset[str] = frozenset()
    dips: BakedDips | None = None

    @property
    def stands_in(self) -> bool:
        """True for a held frame or a title card, made from another file than the shot names."""
        return bool(self.actions & STAND_IN_ACTIONS)

    @property
    def target(self) -> tuple[Path, str] | None:
        """The prepared file and the hash it should have; None when dvr-prepare produced none."""
        if self.status not in USABLE_STATUSES or self.prepared is None:
            return None
        if self.prepared_sha256 is None:
            return None
        return self.prepared, self.prepared_sha256


@dataclass(frozen=True)
class PreparedReport:
    """The prepare report: its own hash, the manifest it came from and its items by kind and key."""

    path: Path
    sha256: str
    manifest_path: str | None
    manifest_sha256: str | None
    items: dict[tuple[str, str], ReportItem]

    def item(self, kind: str, key: str) -> ReportItem | None:
        return self.items.get((kind, key))


def _is_hash(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _HEX


def _hash_or_none(entry: dict[str, object], name: str, where: str) -> str | None:
    value = entry.get(name)
    if value is not None and not _is_hash(value):
        raise refusal(
            f"{where}: {name} must be 64 lowercase hex digits or null, got {quoted(value)}"
        )
    return None if value is None else str(value)


def _reason_of(entry: dict[str, object]) -> str:
    """Why dvr-prepare did not make a file: its own reason, else its first finding's message."""
    reason = entry.get("reason")
    if isinstance(reason, str) and reason.strip():
        return clipped(reason)
    findings = entry.get("findings")
    if isinstance(findings, list):
        for finding in findings:
            message = finding.get("message") if isinstance(finding, dict) else None
            if isinstance(message, str) and message.strip():
                return clipped(message)
    return "the report gives no reason"


def _prepared_path(entry: dict[str, object], where: str) -> Path | None:
    value = entry.get("prepared")
    if value is None:
        return None
    if not isinstance(value, str) or not PurePath(value).is_absolute():
        raise refusal(f"{where}: prepared must be an absolute path or null, got {quoted(value)}")
    return Path(value)


def _action_codes(entry: dict[str, object], where: str) -> frozenset[str]:
    actions = entry.get("actions", [])
    if not isinstance(actions, list):
        raise refusal(f"{where}: actions must be a list, got {quoted(actions)}")
    codes = [action.get("code") if isinstance(action, dict) else None for action in actions]
    if not all(isinstance(code, str) and code for code in codes):
        raise refusal(f"{where}: every action needs a code, got {clipped(repr(actions))}")
    return frozenset(str(code) for code in codes)


def _whole(value: object, least: int) -> TypeGuard[int]:
    return type(value) is int and value >= least


def _dips_of(entry: dict[str, object], where: str) -> BakedDips | None:
    """The dips of a bed; a bed that names none is read as one without them, never placed."""
    duck = entry.get(REPORT_DUCK)
    if duck is None:
        return None
    named = f"{where}: {REPORT_DUCK}"
    if not isinstance(duck, dict):
        raise refusal(f"{named} must be an object or null, got {quoted(duck)}")
    windows, start, fps = duck.get("windows"), duck.get("start_frame"), duck.get("fps")
    pairs = windows if isinstance(windows, list) else []
    if not pairs or not all(
        isinstance(pair, list)
        and len(pair) == 2
        and _whole(pair[0], 0)
        and _whole(pair[1], pair[0] + 1)
        for pair in pairs
    ):
        raise refusal(
            f"{named} windows must be [first, end] frame pairs, got {clipped(repr(windows))}"
        )
    if not _whole(start, 0) or not _whole(fps, 1):
        raise refusal(f"{named} needs a start_frame of 0 or more and an fps of 1 or more")
    return BakedDips(tuple((int(pair[0]), int(pair[1])) for pair in pairs), start, fps)


def _item_of(entry: object, where: str) -> ReportItem:
    if not isinstance(entry, dict):
        raise refusal(f"{where} must be an object, got {quoted(entry)}")
    kind, key, status = entry.get("kind"), entry.get("key"), entry.get("status")
    if kind not in REPORT_KINDS:
        raise refusal(f"{where}: kind must be one of {', '.join(REPORT_KINDS)}, got {quoted(kind)}")
    if not isinstance(key, str) or not key:
        raise refusal(f"{where}: key must be a non-empty text, got {quoted(key)}")
    if status not in REPORT_STATUSES:
        raise refusal(
            f"{where}: status must be one of {', '.join(REPORT_STATUSES)}, got {quoted(status)}"
        )
    item = ReportItem(
        kind=str(kind),
        key=key,
        status=str(status),
        source_sha256=_hash_or_none(entry, "source_sha256", where),
        prepared=_prepared_path(entry, where),
        prepared_sha256=_hash_or_none(entry, "prepared_sha256", where),
        reason=_reason_of(entry),
        actions=_action_codes(entry, where),
        dips=_dips_of(entry, where) if kind == "bed" else None,
    )
    if item.status in USABLE_STATUSES and item.target is None:
        raise refusal(f"{where}: a {item.status} item needs prepared and prepared_sha256")
    return item


def _manifest_of(root: dict[str, object], shown: str) -> tuple[str | None, str | None]:
    value = root.get(REPORT_MANIFEST)
    if value is None:
        return None, None
    path = value.get("path") if isinstance(value, dict) else None
    sha = value.get("sha256") if isinstance(value, dict) else None
    if not isinstance(path, str) or not _is_hash(sha):
        raise refusal(f"{shown}: {REPORT_MANIFEST} must be null or hold a path and a sha256")
    return path, str(sha)


def read_report(path: Path) -> PreparedReport:
    """Reads a prepare report; one that is not a report, or is not understood, is refused."""
    loaded = load_json(path, "the prepare report")
    shown = f"the prepare report {shown_path(loaded.path)}"
    root = loaded.document
    if not isinstance(root, dict) or not isinstance(root.get(REPORT_ITEMS), list):
        raise refusal(f"{shown} has no '{REPORT_ITEMS}' list; is it a prepare_report.json?")
    items: dict[tuple[str, str], ReportItem] = {}
    for number, entry in enumerate(root[REPORT_ITEMS]):
        item = _item_of(entry, f"{shown} item {number}")
        if (item.kind, item.key) in items:
            raise refusal(f"{shown} lists the {item.kind} {quoted(item.key)} twice")
        items[(item.kind, item.key)] = item
    manifest_path, manifest_sha256 = _manifest_of(root, shown)
    LOG.info("read the prepare report: %d item(s)", len(items))
    return PreparedReport(loaded.path, loaded.sha256, manifest_path, manifest_sha256, items)
