"""The local file a stem plays: the path a manifest writes for it and the hash of what is there."""

from __future__ import annotations

import logging

from dramakit.export_context import ExportContext
from dramakit.export_model import JsonObject
from dramakit.footage_files import Unhashable, digest_of

LOG = logging.getLogger(__name__)


def planned_stem() -> JsonObject:
    """The status of a stem that has no file yet."""
    return {"status": "planned"}


def file_fields(ctx: ExportContext, name: str, where: str) -> JsonObject | None:
    """The `status`, `file` and `sha256` of a stem that plays the file `name` of the package, or
    None with a problem at `where` when it cannot be read; with no package folder it stays planned.
    """
    folders = ctx.folders
    written = folders.manifest_file(name)
    path = folders.located(name)
    if path is None:
        LOG.debug("%s: %s is not looked at, since no package folder is known", where, name)
        return {**planned_stem(), "file": written}
    try:
        digest = digest_of(path)
    except Unhashable as error:
        LOG.warning("%s: the file %s cannot be used: %s", where, name, error)
        ctx.tally.problem(where, f"{name} {error}")
        return None
    return {"status": "ok", "file": written, "sha256": digest}
