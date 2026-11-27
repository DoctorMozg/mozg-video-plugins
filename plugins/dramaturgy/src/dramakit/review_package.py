"""The package under review: its file, and what a judge reads of it."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from dramakit.errors import DramaError
from dramakit.fountain_cli import MAX_SCRIPT_BYTES
from dramakit.package_artifact import Artifact
from dramakit.package_edit import PackageFile
from dramakit.package_folder import path_below
from dramakit.textfile import decode_utf8, read_capped

LOG = logging.getLogger(__name__)

_WHAT = "script file"


def script_name(document: Mapping[str, object]) -> str | None:
    """The name of the script file the package points to, or None where it names none."""
    script = document.get("script")
    name = script.get("file") if isinstance(script, Mapping) else None
    return name if isinstance(name, str) and name.strip() else None


def script_text(package: PackageFile) -> str | None:
    """The text of the script file beside the package file, or None where the package names none
    or the file is not there yet: a piece still at the story stage has no script, and a review of
    it goes on. A name that leaves the folder of the package, or a file that cannot be read, is
    refused.
    """
    name = script_name(package.document)
    if name is None:
        LOG.warning("%s names no script file; a judge reads no script", package.path)
        return None
    path = path_below(package.path, name, "the script of the package")
    if not path.exists():
        LOG.warning("the script file %s is not there; a judge reads no script", path)
        return None
    data = read_capped(path, _WHAT, MAX_SCRIPT_BYTES, DramaError)
    return decode_utf8(data, _WHAT, path, DramaError)


def artifact_of(package: PackageFile) -> Artifact:
    """What a judge reads of the package: the document without its tail, and the script lines."""
    return Artifact.of(package.document, script_text(package))
