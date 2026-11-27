"""The measures of a fetched file, kept beside it as `<file>.metrics.json`, keyed by sha256."""

from __future__ import annotations

import logging
import os
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.errors import FalError
from falkit.estimate_render import JsonObject
from falkit.report_json import to_json
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)

METRICS_SUFFIX = ".metrics.json"
SCHEMA_VERSION = 1
# Each measure owns one key; a run replaces the keys it measured and leaves the others alone.
MEASURE_SHAPES: Mapping[str, type] = {
    "faces": list,
    "audio_follow": dict,
    "lip_offset": dict,
    "speaker": list,
    "prefilter": dict,
    "window": dict,
    "speech": dict,
}
METHOD = "method"


class MetricsFileError(FalError):
    """A metrics file that cannot be read or written; the message names it."""


@dataclass(frozen=True)
class Method:
    """A model or tool a measure ran on, so values of two versions are not compared unawares."""

    name: str
    version: str

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.version.strip():
            raise ValueError(f"a method needs a name and a version, got {self!r}")

    def as_document(self) -> JsonObject:
        return {"name": self.name, "version": self.version}


def metrics_path(file: Path) -> Path:
    return file.with_name(file.name + METRICS_SUFFIX)


def read_metrics(file: Path, sha256: str) -> JsonObject | None:
    """The measures kept for these very bytes; None when nothing was measured on them."""
    if not is_sha256(sha256):
        raise ValueError(f"sha256 must be 64 hex digits, got {quoted(sha256)}")
    found = _entries(metrics_path(file)).get(sha256)
    return None if found is None else dict(found)


def record_metrics(
    file: Path, sha256: str, measures: Mapping[str, object], method: Sequence[Method]
) -> Path:
    """Merges the measures under the key of these bytes; a method of the same name is replaced."""
    if not is_sha256(sha256):
        raise ValueError(f"sha256 must be 64 hex digits, got {quoted(sha256)}")
    if not measures or not method:
        raise ValueError("a record needs at least one measure and the method it ran on")
    _check_measures(measures, "the new measures")
    path = metrics_path(file)
    entries = {key: dict(value) for key, value in _entries(path).items()}
    entry = entries.setdefault(sha256, {})
    entry.update(measures)
    entry[METHOD] = _merged(entry.get(METHOD), method)
    _write(path, {"schema_version": SCHEMA_VERSION, "file": file.name, "measures": entries})
    LOG.info("kept %s of %s in %s", ", ".join(sorted(measures)), file.name, path.name)
    return path


def _merged(kept: object, method: Sequence[Method]) -> list[JsonObject]:
    names = {each.name for each in method}
    earlier = (
        [dict(each) for each in kept if isinstance(each, Mapping)] if isinstance(kept, list) else []
    )
    return [
        *(each for each in earlier if each.get("name") not in names),
        *(each.as_document() for each in method),
    ]


def _entries(path: Path) -> Mapping[str, Mapping[str, object]]:
    if not path.exists():
        return {}
    try:
        document = read_json_file(path, "the metrics file")
    except (StrictJsonError, OSError) as error:
        raise MetricsFileError(f"{path} cannot be read: {error}") from error
    if not isinstance(document, Mapping) or document.get("schema_version") != SCHEMA_VERSION:
        raise MetricsFileError(f"{path} is not a metrics file of version {SCHEMA_VERSION}")
    measures = document.get("measures")
    if not isinstance(measures, Mapping):
        raise MetricsFileError(f"{path}: measures must be an object keyed by sha256")
    for sha256, entry in measures.items():
        if not is_sha256(sha256) or not isinstance(entry, Mapping):
            raise MetricsFileError(f"{path}: {quoted(sha256)} is not a sha256 with its measures")
        _check_measures({k: v for k, v in entry.items() if k != METHOD}, str(path))
        _check_method(entry.get(METHOD), str(path))
    return measures


def _check_measures(measures: Mapping[str, object], where: str) -> None:
    for name, value in measures.items():
        shape = MEASURE_SHAPES.get(name)
        if shape is None:
            raise MetricsFileError(f"{where}: {quoted(name)} is not a measure")
        if not isinstance(value, shape):
            raise MetricsFileError(f"{where}: {name} must be a {shape.__name__}")


def _check_method(method: object, where: str) -> None:
    if not isinstance(method, list) or not method:
        raise MetricsFileError(f"{where}: method must list what the measures ran on")
    for each in method:
        if not (isinstance(each, Mapping) and set(each) == {"name", "version"}):
            raise MetricsFileError(f"{where}: a method is a name and a version, got {quoted(each)}")
        if not all(isinstance(each[key], str) and each[key] for key in ("name", "version")):
            raise MetricsFileError(f"{where}: a method is a name and a version, got {quoted(each)}")


def _write(path: Path, document: Mapping[str, object]) -> None:
    try:
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    except OSError as error:
        raise MetricsFileError(f"{path} cannot be written: {error.strerror or error}") from error
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(to_json(document))
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        LOG.warning("writing %s failed, so the temporary file is removed", path.name)
        raise
