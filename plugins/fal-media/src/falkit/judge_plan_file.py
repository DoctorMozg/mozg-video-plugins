"""The plan file that a fix edits in place: read as it is, written back in the layout it had."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from falkit.ledger_cli_write import Refusal
from falkit.strict_json import StrictJsonError, loads_strict

LOG = logging.getLogger(__name__)

_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")
EXPORTER = "exporter layout"
ASCII = "ascii layout"
OTHER = "other layout"


@dataclass(frozen=True)
class PlanFile:
    """The text of a plan file, its parsed document and the layout the text was written in."""

    path: Path
    text: str
    document: dict[str, object]
    layout: str


def dumps(document: dict[str, object], layout: str) -> str:
    """The exporter writes indent 2 with the letters as they are; the ascii variant escapes them."""
    return json.dumps(document, indent=2, ensure_ascii=layout == ASCII) + "\n"


def layout_of(text: str, document: dict[str, object]) -> str:
    for layout in (EXPORTER, ASCII):
        if dumps(document, layout) == text:
            return layout
    return OTHER


def read_plan_file(path: Path) -> PlanFile:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ValueError(f"cannot read the plan {path}: {error.strerror or error}") from error
    try:
        document = loads_strict(text)
    except (StrictJsonError, ValueError) as error:
        raise Refusal(f"the plan {path} is not strict JSON: {error}") from error
    if not isinstance(document, dict):
        raise Refusal(f"the plan {path} must hold a JSON object")
    return PlanFile(path, text, document, layout_of(text, document))


def replace_plan_file(original: PlanFile, document: dict[str, object]) -> str:
    """Writes the document over the file through a rename; refused if the file changed meanwhile.

    Returns the layout written. A file in a layout the tool does not know is rewritten in the
    exporter's, which the caller tells the person.
    """
    layout = EXPORTER if original.layout == OTHER else original.layout
    path = original.path
    try:
        current = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ValueError(f"cannot read the plan {path}: {error.strerror or error}") from error
    if current != original.text:
        raise Refusal(f"the plan {path} changed while the fix was built, so nothing was written")
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(dumps(document, layout))
        shutil.copymode(path, temporary)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        LOG.warning("writing the plan %s failed, so the temporary file is removed", path)
        raise
    LOG.info("the plan %s was replaced, in the %s", path, layout)
    return layout


def bump_contract(document: dict[str, object], minimum: str, field: str) -> str | None:
    """Raises an older contract_version to `minimum`, the first that has `field`; says so."""
    wanted = _VERSION.fullmatch(minimum)
    if wanted is None:
        raise ValueError(f"minimum must read like 0.4.0, got {minimum!r}")
    found = document.get("contract_version")
    match = _VERSION.fullmatch(found) if isinstance(found, str) else None
    if match is None or (int(match[1]), int(match[2])) >= (int(wanted[1]), int(wanted[2])):
        return None
    document["contract_version"] = minimum
    return f"contract_version was {found}; {minimum} is the first that has `{field}`, so it is now"
