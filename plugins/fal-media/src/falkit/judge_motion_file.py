"""The scan of a take kept beside it, so `judge record` finds what `judge sheet` measured."""

from __future__ import annotations

import logging
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path

from falkit.judge_take_scan import ScanDocumentError, TakeScan, scan_from_document
from falkit.ledger_cli_write import Refusal
from falkit.report_json import to_json
from falkit.strict_json import read_json_file
from falkit.text import quoted
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)

SCHEMA_VERSION = 1
SUFFIX = ".motion.json"


def motion_path(file: Path) -> Path:
    """`shot-t1.mp4` is scanned into `shot-t1.mp4.motion.json`, beside it."""
    return file.with_name(file.name + SUFFIX)


def write_motion(file: Path, sha256: str, scan: TakeScan) -> Path:
    """Stores the scan and every frame's time, tied to the take's bytes; a new sheet replaces it."""
    if not is_sha256(sha256):
        raise ValueError(f"sha256 must be 64 hex digits, got {quoted(sha256)}")
    path = motion_path(file)
    document = {
        "schema_version": SCHEMA_VERSION,
        "file": file.name,
        "sha256": sha256,
        "scan": scan.as_document(with_times=True),
    }
    try:
        handle, temporary = tempfile.mkstemp(dir=file.parent, prefix=f".{path.name}.")
    except OSError as error:
        raise Refusal(
            f"the scan of {file.name} cannot be kept beside it: {error.strerror or error}"
        ) from error
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(to_json(document))
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        LOG.warning("writing %s failed, so the temporary file is removed", path.name)
        raise
    LOG.info("kept the scan of %s in %s", file.name, path.name)
    return path


def read_motion(file: Path, sha256: str) -> TakeScan:
    """The scan kept for these very bytes; a refusal says what to run when there is none."""
    path = motion_path(file)
    again = f"run `falkit judge sheet` for {file.name} first: its questions depend on the scan"
    try:
        document = read_json_file(path, "the scan")
    except FileNotFoundError as error:
        raise Refusal(f"there is no scan of {file.name} ({path.name}); {again}") from error
    except (OSError, ValueError) as error:
        raise Refusal(f"{path.name} cannot be read ({error}); {again}") from error
    if not isinstance(document, Mapping) or document.get("schema_version") != SCHEMA_VERSION:
        raise Refusal(f"{path.name} is not a scan this version wrote; {again}")
    if document.get("sha256") != sha256:
        raise Refusal(f"{path.name} was made for other bytes than {file.name} holds now; {again}")
    try:
        return scan_from_document(document.get("scan"))
    except ScanDocumentError as error:
        raise Refusal(f"{path.name} is damaged: {error}; {again}") from error
