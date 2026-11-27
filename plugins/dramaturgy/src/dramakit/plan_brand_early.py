"""TIM-022: an ad shows its product or brand within the family's first seconds of every cut."""

from __future__ import annotations

import logging
from collections.abc import Iterator

from dramakit.audio_timing import PLACEMENT_TOLERANCE_S, Timeline
from dramakit.budget_common import seconds
from dramakit.findings import FixKind, Issue
from dramakit.package import Overlay, Package, Shot, VersionCut
from dramakit.package_terms import OverlayKind
from dramakit.subject import Subject, Unavailable
from dramakit.text import shown

LOG = logging.getLogger(__name__)


def brand_early(subject: Subject) -> list[Issue]:
    """TIM-022: the first shot that shows the product, a packshot or a brand logo starts by the
    family's `brand_by_s` in the master and in each version.
    """
    floor = subject.params.brand_by_s
    if floor is None:
        raise Unavailable("the family table gives no second for the brand to show by")
    package = subject.package
    products = frozenset(prop.id for prop in package.props if prop.product)
    if not products and subject.brief.brand is None:
        raise Unavailable("the piece sells no product and the brief names no brand")
    marks = _Marks(package, products)
    issues = list(_late("shots", "the master", marks.master(), floor))
    for place, cut in enumerate(package.versions):
        where = f"the version {shown(cut.id)}"
        issues.extend(_late(f"versions[{place}]", where, marks.version(cut), floor))
    LOG.debug("brand by %g s: %d cuts late", floor, len(issues))
    return issues


class _Marks:
    """The seconds at which a cut first shows what it sells."""

    def __init__(self, package: Package, products: frozenset[str]) -> None:
        self._timeline = Timeline(package)
        self._products = products
        self._logos = [
            overlay
            for overlay in package.overlays
            if overlay.kind is OverlayKind.LOGO and overlay.logo is not None and overlay.logo.brand
        ]

    def master(self) -> float | None:
        shots = (each.start_s for each in self._timeline.placed if self._sells(each.shot))
        logos = (self._logo_start(logo) for logo in self._logos if logo.version is None)
        return min((s for s in (*shots, *logos) if s is not None), default=None)

    def version(self, cut: VersionCut) -> float | None:
        found: list[float] = []
        at = 0.0
        for kept in cut.shots:
            placed = self._timeline.place(kept.shot_id, None)
            if placed is None:
                continue
            first = kept.in_s or 0.0
            last = placed.shot.planned_s if kept.out_s is None else kept.out_s
            if self._sells(placed.shot):
                found.append(at)
            for logo in self._logos:
                if logo.version == cut.id and logo.shot_id == kept.shot_id:
                    # The range of a version's own overlay counts on the timeline of the version.
                    found.append(at if logo.range_s is None else logo.range_s.start_s)
                elif logo.version is None and logo.shot_id == kept.shot_id:
                    offset = 0.0 if logo.range_s is None else logo.range_s.start_s - placed.start_s
                    if offset < last:
                        found.append(at + max(0.0, offset - first))
            at += max(0.0, last - first)
        return min(found, default=None)

    def _sells(self, shot: Shot) -> bool:
        return shot.packshot or bool(self._products & set(shot.props))

    def _logo_start(self, logo: Overlay) -> float | None:
        placed = self._timeline.place(logo.shot_id, logo.range_s)
        if placed is None:
            return None
        return placed.start_s if logo.range_s is None else logo.range_s.start_s


def _late(path: str, cut: str, first: float | None, floor: float) -> Iterator[Issue]:
    if first is not None and first <= floor + PLACEMENT_TOLERANCE_S:
        return
    when = "never shows" if first is None else f"first shows at {seconds(first)}"
    yield Issue(
        path,
        f"In {cut} the product or the brand {when}, after the first {seconds(floor)} in which "
        "the family has an ad show what it sells.",
        f"{path}: first product, packshot or brand logo at {first}; family brand_by_s is {floor:g}",
        FixKind.CREATIVE,
        f"Show the product or the brand's logo within the first {seconds(floor)}: open on a shot "
        "of the product, or lay the brand logo over an early shot.",
    )
