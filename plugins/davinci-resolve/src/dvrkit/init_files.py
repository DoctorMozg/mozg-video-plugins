"""Reading, merging and writing the JSON files that dvr-init changes."""

from __future__ import annotations

import copy
import difflib
import hashlib
import json
import logging
import os
import re
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from dvrkit.strict_json import RepeatedKeyError, loads_strict

logger = logging.getLogger(__name__)

DIGEST_LENGTH = 16
_STAMP = re.compile(r"[0-9A-Za-z-]+")
_BACKUP_TRIES = 100


class SettingsError(ValueError):
    """A settings file, or a change to one, that dvr-init refuses to make."""


def load_object(text: str | None, source: Path) -> dict[str, Any]:
    """The JSON object in `text`; no file, or a blank one, is an empty object."""
    if text is None or not text.strip():
        return {}
    try:
        data = loads_strict(text)
    except RepeatedKeyError as error:
        # json keeps the last of two equal keys, so writing the object back would drop the first.
        raise SettingsError(f"{source} repeats the key {error.key!r}") from error
    except ValueError as error:
        raise SettingsError(f"{source} is not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise SettingsError(f"{source} does not hold a JSON object")
    return data


def dump_object(data: Mapping[str, Any]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def append_missing(
    data: Mapping[str, Any], keys: tuple[str, ...], values: Sequence[str], source: Path
) -> dict[str, Any]:
    """A copy of `data` with the values missing from the list at `keys` added to its end."""
    if not keys or not all(keys):
        raise ValueError(f"keys must name a list inside the file, got {keys!r}")
    if not all(isinstance(value, str) and value.strip() for value in values):
        raise ValueError(f"values must be non-empty strings, got {list(values)!r}")
    merged = copy.deepcopy(dict(data))
    existing = _list_at(merged, keys, source)
    present = {item for item in existing or [] if isinstance(item, str)}
    missing = [value for value in dict.fromkeys(values) if value not in present]
    if not missing:
        return merged
    holder = merged
    for key in keys[:-1]:
        holder = holder.setdefault(key, {})
    holder.setdefault(keys[-1], []).extend(missing)
    return merged


def _list_at(root: dict[str, Any], keys: tuple[str, ...], source: Path) -> list[Any] | None:
    """The list at `keys`, or None when the file has none; a part of another shape is refused."""
    node: Any = root
    for depth, key in enumerate(keys[:-1], start=1):
        if key not in node:
            return None
        node = node[key]
        if not isinstance(node, dict):
            raise SettingsError(f"{source}: {'.'.join(keys[:depth])} must be a JSON object")
    if keys[-1] not in node:
        return None
    found = node[keys[-1]]
    if not isinstance(found, list):
        raise SettingsError(f"{source}: {'.'.join(keys)} must be a JSON list")
    return found


def digest(item_id: str, path: Path, text: str) -> str:
    """Names one proposal; an approval of this digest is an approval of exactly this text."""
    return hashlib.sha256(f"{item_id}\n{path}\n{text}".encode()).hexdigest()[:DIGEST_LENGTH]


def unified_diff(path: Path, before: str | None, after: str) -> str:
    """What the change does to the file, in the unified format; empty when nothing changes."""
    old = [] if before is None else before.splitlines(keepends=True)
    lines = difflib.unified_diff(
        old,
        after.splitlines(keepends=True),
        fromfile="/dev/null" if before is None else f"{path} (current)",
        tofile=f"{path} (proposed)",
    )
    # A last line without a newline would otherwise run into the next line of the diff.
    return "".join(line if line.endswith("\n") else line + "\n" for line in lines)


def write_with_backup(path: Path, text: str, stamp: str) -> Path | None:
    """Replaces the file with `text` through a temporary file; the old one is copied aside first."""
    if not path.is_absolute():
        raise ValueError(f"path must be absolute, got {str(path)!r}")
    if not _STAMP.fullmatch(stamp):
        raise ValueError(f"stamp must be letters, digits and dashes, got {stamp!r}")
    # A link to a dotfile repository must stay a link, so the file it points to is the one changed.
    target = Path(os.path.realpath(path))
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = _copy_aside(target, stamp) if target.exists() else None
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        if backup is not None:
            shutil.copymode(target, temporary)
        os.replace(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    logger.info("wrote %s (backup: %s)", target, backup)
    return backup


def _copy_aside(target: Path, stamp: str) -> Path:
    name = f"{target.name}.bak-{stamp}"
    for attempt in range(_BACKUP_TRIES):
        backup = target.with_name(name if attempt == 0 else f"{name}-{attempt}")
        try:
            # Exclusive creation: a backup that appeared in the meantime is never overwritten.
            with target.open("rb") as source, backup.open("xb") as copy:
                shutil.copyfileobj(source, copy)
        except FileExistsError:
            continue
        shutil.copystat(target, backup)
        return backup
    raise FileExistsError(f"{_BACKUP_TRIES} backups named {name} exist already")
