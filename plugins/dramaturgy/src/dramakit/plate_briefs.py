"""The assets of a package that are made from a brief, with the place each has in the list."""

from __future__ import annotations

from typing import NamedTuple

from dramakit.package import Asset, Package
from dramakit.package_terms import Provision
from dramakit.text import is_blank


class Plate(NamedTuple):
    """An asset to generate, with the brief that is its prompt and its place in the list."""

    position: int
    asset: Asset
    brief: str


def generated_plates(package: Package) -> list[Plate]:
    """The assets to generate that have a brief with words in it, in the order of the package."""
    return [
        Plate(position, asset, asset.brief)
        for position, asset in enumerate(package.assets)
        if asset.source is Provision.GENERATE
        and asset.brief is not None
        and not is_blank(asset.brief)
    ]
