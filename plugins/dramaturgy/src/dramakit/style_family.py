"""The medium a style line names, for a brief that predates `style_family`."""

from __future__ import annotations

import logging
import re

from dramakit.package_terms import StyleFamily

LOG = logging.getLogger(__name__)

# Only words that name a medium outright; "cinematic" and "paper" fit several, so they are left out.
_SIGNS: dict[StyleFamily, re.Pattern[str]] = {
    StyleFamily.LIVE_ACTION: re.compile(
        r"\b(photograph\w*|photoreal\w*|live[- ]action|documentary|filmed)\b", re.IGNORECASE
    ),
    StyleFamily.PAINTERLY: re.compile(
        r"\b(watercolou?rs?|gouache|oil[- ]paint\w*|painterly|painted|illustrat\w*)\b",
        re.IGNORECASE,
    ),
    StyleFamily.ANIMATION_2D: re.compile(
        r"\b(cel[- ]shad\w*|hand[- ]drawn|2d[- ]animat\w*|anime|cartoon\w*)\b", re.IGNORECASE
    ),
    StyleFamily.ANIMATION_3D: re.compile(
        r"\b(3d[- ]animat\w*|cgi|cg[- ]rendered|computer[- ]animat\w*)\b", re.IGNORECASE
    ),
    StyleFamily.STOP_MOTION: re.compile(r"\b(stop[- ]motion|claymation|puppets?)\b", re.IGNORECASE),
}


def family_named_by(style_line: str | None) -> StyleFamily | None:
    """The one family the line names; None when it names none or more than one."""
    if style_line is None:
        return None
    named = [family for family, sign in _SIGNS.items() if sign.search(style_line)]
    if len(named) > 1:
        LOG.debug("style line names %d mediums, so none is taken: %s", len(named), named)
    return named[0] if len(named) == 1 else None
