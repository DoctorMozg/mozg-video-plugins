"""A view written to a file: a new file, or one an earlier run of the same view generated."""

from __future__ import annotations

import logging
from enum import StrEnum
from pathlib import Path

from dramakit.errors import DramaError
from dramakit.queue_file import read_queue_text, write_queue_text
from dramakit.validate import require_text
from dramakit.view_part import ViewPart

LOG = logging.getLogger(__name__)


class Written(StrEnum):
    CREATED = "created"
    REPLACED = "replaced"
    UNCHANGED = "unchanged"


class ForeignFileError(DramaError):
    """The file exists and the view may not replace it: not generated, or --replace not given."""


def write_view(path: Path, part: ViewPart, text: str, *, replace: bool = False) -> Written:
    """Writes the view in one step. A file that exists must begin with the mark of the part and,
    unless it already holds the text, is replaced only when `replace` is set; any other file is
    left as it is, since a person may have written it.
    """
    require_text(text, "the text of a view")
    if not path.parent.is_dir():
        raise DramaError(f"the folder for the {part} view does not exist: {path.parent}")
    held = _generated(path, part)
    if held == text:
        LOG.info("%s already holds the %s view", path, part)
        return Written.UNCHANGED
    if held is not None and not replace:
        LOG.warning("%s already holds another %s view and is kept", path, part)
        raise ForeignFileError(
            f"{path} already exists and differs from the new {part} view, so it is not replaced; "
            "pass --replace to replace a file that the view generated"
        )
    written = Written.CREATED if held is None else Written.REPLACED
    write_queue_text(path, text, held)
    LOG.info("%s the %s view at %s", written, part, path)
    return written


def _generated(path: Path, part: ViewPart) -> str | None:
    """The text of the file when it is a view of this part, None when there is no file."""
    try:
        held = read_queue_text(path)
    except (DramaError, OSError) as error:
        LOG.warning("%s cannot be read as a view: %s", path, error)
        raise ForeignFileError(
            f"{path} cannot be read as a {part} view ({error}), so it is not replaced"
        ) from error
    if held is not None and not part.is_marked(held):
        LOG.warning("%s does not begin with the mark of the %s view", path, part)
        raise ForeignFileError(
            f"{path} does not begin with the line that the {part} view writes, "
            "so it is not replaced"
        )
    return held
