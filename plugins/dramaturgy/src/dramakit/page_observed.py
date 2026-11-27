"""The observed rows of the drama section: what `dramakit takes observe --json` wrote, held to the
package the page is written for and put in the order of the film."""

from __future__ import annotations

import logging
from pathlib import Path

from dramakit.errors import DramaError
from dramakit.package import Package
from dramakit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)


class ObservedFileError(DramaError):
    """The file of observed takes cannot be read or was written for another package."""


def observed_rows(path: Path, package: Package) -> list[dict[str, object]]:
    """The rows of the file in play order. A file of another package, or a row or a target that
    names no shot of this one, is refused, since the page links each to a shot card; the rest of
    each row is held to the review-page contract with the whole section."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {path!r}")
    if not isinstance(package, Package):
        raise ValueError(f"package must be a Package, got {package!r}")
    try:
        document = read_json_file(path, "the observed takes")
    except (StrictJsonError, OSError) as error:
        raise ObservedFileError(str(error)) from error
    if not isinstance(document, dict) or not isinstance(document.get("observed"), list):
        raise ObservedFileError(
            f"{path} has no observed list; write it with `dramakit takes observe --json`"
        )
    named = document.get("package_id")
    if named != package.package_id:
        raise ObservedFileError(
            f"{path} observes the takes of {named!r}, not those of {package.package_id!r}"
        )
    rows = [
        _row(f"{path} observed[{index}]", each, package)
        for index, each in enumerate(document["observed"])
    ]
    order = {shot.id: place for place, shot in enumerate(package.in_play_order())}
    rows.sort(key=lambda row: order[str(row["shot"])])
    LOG.info("%s: %d observed row(s) for %s", path, len(rows), package.package_id)
    return rows


def _row(where: str, row: object, package: Package) -> dict[str, object]:
    if not isinstance(row, dict):
        raise ObservedFileError(f"{where} is not an object")
    _require_shot(f"{where}.shot", row.get("shot"), package)
    proposal = row.get("proposal")
    if isinstance(proposal, dict) and "target" in proposal:
        _require_shot(f"{where}.proposal.target", proposal["target"], package)
    return row


def _require_shot(where: str, value: object, package: Package) -> None:
    if not isinstance(value, str) or package.shot(value) is None:
        raise ObservedFileError(f"{where} names {value!r}, which is no shot of the package")
