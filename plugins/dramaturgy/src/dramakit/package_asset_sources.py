"""CHR-014: an asset to generate has a brief and no file; one that is supplied has its file."""

from __future__ import annotations

import logging

from dramakit.findings import FixKind, Issue
from dramakit.footage_files import FileFacts
from dramakit.package import Asset
from dramakit.package_terms import Provision
from dramakit.subject import Subject, Unavailable
from dramakit.text import MAX_MESSAGE, is_blank, shown

LOG = logging.getLogger(__name__)


def asset_sources(subject: Subject) -> list[Issue]:
    """CHR-014: what each source asks of an asset, and the file on disk once it is looked at."""
    assets = subject.package.assets
    if not assets:
        raise Unavailable("the package lists no asset")
    files = subject.files
    issues = [issue for place, asset in enumerate(assets) for issue in _faults(place, asset, files)]
    supplied = [asset for asset in assets if asset.source is not Provision.GENERATE]
    if not issues and files is None and any(asset.file is not None for asset in supplied):
        # A file named in the package says nothing of the disk, and a clean answer would claim it.
        raise Unavailable("the asset files on disk were not looked at in this run")
    LOG.debug("%d faults among %d assets (files looked at: %s)", len(issues), len(assets), files)
    return issues


def _faults(place: int, asset: Asset, files: FileFacts | None) -> list[Issue]:
    if asset.source is Provision.GENERATE:
        return _generated(place, asset)
    return _supplied(place, asset, files)


def _generated(place: int, asset: Asset) -> list[Issue]:
    issues: list[Issue] = []
    if is_blank(asset.brief):
        issues.append(_no_brief(place, asset))
    if asset.file is not None:
        issues.append(_has_file(place, asset, asset.file))
    return issues


def _supplied(place: int, asset: Asset, files: FileFacts | None) -> list[Issue]:
    if asset.file is None or is_blank(asset.file):
        return [_no_file(place, asset)]
    problem = None if files is None else files.supplied.get(asset.file)
    return [] if problem is None else [_unusable(place, asset, asset.file, problem)]


def _no_brief(place: int, asset: Asset) -> Issue:
    return Issue(
        f"assets[{place}].brief",
        f"The asset {shown(asset.id)} is to be generated and has no brief, which is its prompt.",
        f"assets[{place}].brief is not set; an asset to generate is drawn from its brief",
        FixKind.CREATIVE,
        "Write the brief: what the picture shows, and for a plate the spec of its subject word "
        "for word.",
    )


def _has_file(place: int, asset: Asset, file: str) -> Issue:
    return Issue(
        f"assets[{place}].file",
        f"The asset {shown(asset.id)} is to be generated and names the file {shown(file)}; only "
        "an asset the user or the library gives names a file.",
        f"assets[{place}].file is {shown(file)} and assets[{place}].source is {asset.source.value}",
        FixKind.CREATIVE,
        "Take the file out, or set the source to user or library if the file is the picture.",
    )


def _no_file(place: int, asset: Asset) -> Issue:
    return Issue(
        f"assets[{place}].file",
        f"The asset {shown(asset.id)} comes from the {asset.source.value} and names no file.",
        f"assets[{place}].file is not set and assets[{place}].source is {asset.source.value}",
        FixKind.CREATIVE,
        "Set file to the path of the picture, counted from the folder of the package.",
    )


def _unusable(place: int, asset: Asset, file: str, problem: str) -> Issue:
    name = shown(file, MAX_MESSAGE)
    return Issue(
        f"assets[{place}].file",
        f"The file {name} of the asset {shown(asset.id)} {problem}.",
        f"assets[{place}].file is {name}; a file the user or the library gives has to be there",
        FixKind.CREATIVE,
        "Put the file at that path, or point the asset at the file.",
    )
