"""PKG-022: the brand kit gives the files the renderers draw with, in formats they read, and a clear
zone only around a logo."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Sequence
from pathlib import PurePosixPath

from dramakit.findings import FixKind, Issue
from dramakit.package import Brand, Overlay, Package
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)

# The fonts both renderers read: libass for burned-in text and Chrome for the page templates.
FONT_SUFFIXES = (".ttf", ".otf", ".ttc", ".otc")
PICTURE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".svg")


def brand_kit(subject: Subject) -> list[Issue]:
    """PKG-022: an overlay of the brand's logo needs the brief's logo file; the logo is a picture
    and the font a font file of a kind both renderers read; a clear zone needs the logo it
    surrounds."""
    brand = subject.brief.brand
    shows_logo = [
        place
        for place, overlay in enumerate(_overlays(subject.package))
        if overlay.logo is not None and overlay.logo.brand
    ]
    if brand is None and not shows_logo:
        raise Unavailable("the brief names no brand and no overlay shows the brand's logo")
    issues = [_no_logo(place) for place in shows_logo if brand is None or brand.logo is None]
    if brand is not None:
        issues.extend(_formats(brand))
        if brand.clear_zone is not None and brand.logo is None:
            issues.append(_zone_without_logo(brand.clear_zone))
    LOG.debug("brand kit: %d overlays show the logo, %d faults", len(shows_logo), len(issues))
    return issues


def _overlays(package: Package) -> Sequence[Overlay]:
    """The overlays, none before the audio stage writes them; the kit is checked from the brief."""
    try:
        return package.overlays
    except Unavailable as unwritten:
        LOG.debug("the brand kit is read before the overlays: %s", unwritten)
        return ()


def _no_logo(place: int) -> Issue:
    path = f"overlays[{place}].logo"
    return Issue(
        path,
        "The overlay shows the brand's logo, and the brief's brand gives no logo file to show.",
        f"{path}.brand is true; brief.brand.logo is not set",
        FixKind.CREATIVE,
        "Ask the user for the logo file and name it in brief.brand.logo, or take the overlay out.",
    )


def _zone_without_logo(zone: float) -> Issue:
    path = "brief.brand.clear_zone"
    return Issue(
        path,
        "The brand gives a clear zone for a logo and no logo file.",
        f"{path} is {zone:g}; brief.brand.logo is not set",
        FixKind.CREATIVE,
        "Ask the user for the logo file and name it in brief.brand.logo, or leave the clear zone "
        "out.",
    )


def _formats(brand: Brand) -> Iterator[Issue]:
    wanted = (
        ("logo", brand.logo, PICTURE_SUFFIXES, "a picture"),
        ("font", brand.font, FONT_SUFFIXES, "a font file"),
    )
    for key, name, suffixes, what in wanted:
        if name is None or PurePosixPath(name).suffix.lower() in suffixes:
            continue
        path = f"brief.brand.{key}"
        yield Issue(
            path,
            f"The brand's {key} {shown(name)} is not {what} the renderers read "
            f"({', '.join(suffixes)}).",
            f"{path} is {name}",
            FixKind.CREATIVE,
            f"Ask the user for the {key} as {', '.join(suffixes)}, or convert it, and name the "
            "new file.",
        )
