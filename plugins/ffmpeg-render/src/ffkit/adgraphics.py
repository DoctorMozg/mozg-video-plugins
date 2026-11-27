"""The graphics a manifest asks for by itself: each end card and legal super of an ad, drawn with
the brand kit, and each logo cue."""

from __future__ import annotations

import logging
from typing import Any

from ffkit.manifest import AdCue, Brand, LogoCue, Manifest
from ffkit.safe_area import strictest
from ffkit.templates import TEMPLATES

LOG = logging.getLogger(__name__)

# The shortest page each template runs; a shorter cue is cut by its own length.
_SHORTEST_PAGE_S = {"end_card": 1.0, "legal": 0.5}
END_CARD_PAGE = "template:end_card"
_TEMPLATES = {"end_card": END_CARD_PAGE, "legal": "template:legal_super"}


def ad_entries(manifest: Manifest) -> list[dict[str, Any]]:
    """One entry of a graphics file for each end card and legal super of the manifest, in the
    shape `load_spec` gives, so the composer renders and lays it like an entry the user wrote."""
    entries = [_entry(cue, manifest) for cue in manifest.ad_cues]
    if entries:
        LOG.info("%d end card(s) and legal super(s) drawn from the manifest", len(entries))
    logos = [_logo_entry(cue, manifest) for cue in manifest.logo_cues]
    if logos:
        LOG.info("%d logo cue(s) drawn from the manifest", len(logos))
    return entries + logos


def _logo_entry(cue: LogoCue, manifest: Manifest) -> dict[str, Any]:
    length = cue.end_s - cue.start_s
    params = {
        "logo": str(cue.file),
        "position": cue.position,
        "size": cue.size,
        "duration": length,
        "fade_in": cue.fade_in_s,
        "fade_out": cue.fade_out_s,
        "safe": strictest(manifest.project.width, manifest.project.height).percent(),
    }
    entry: dict[str, Any] = {
        "page": "template:logo",
        "params": params,
        "duration": length,
        "_where": f"{manifest.path.name} logo {cue.cue_id}",
        "_base": str(manifest.path.parent),
    }
    if cue.shot_id is None:
        entry["start"] = cue.start_s
    else:
        entry["shot"] = cue.shot_id
        entry["offset"] = cue.start_s
    return entry


def _entry(cue: AdCue, manifest: Manifest) -> dict[str, Any]:
    length = cue.end_s - cue.start_s
    page_s = max(length, _SHORTEST_PAGE_S[cue.kind])
    params = (
        _card(cue, manifest, page_s)
        if cue.kind == "end_card"
        else _super(cue, manifest.brand, page_s)
    )
    params["safe"] = strictest(manifest.project.width, manifest.project.height).percent()
    entry: dict[str, Any] = {
        "page": _TEMPLATES[cue.kind],
        "params": params,
        "duration": length,
        "_where": f"{manifest.path.name} {cue.kind} {cue.cue_id}",
        "_base": str(manifest.path.parent),
    }
    if cue.shot_id is None:
        entry["start"] = cue.start_s
    else:
        entry["shot"] = cue.shot_id
        entry["offset"] = cue.start_s
    return entry


def _card(cue: AdCue, manifest: Manifest, page_s: float) -> dict[str, Any]:
    """The brand's name leads the card and the action follows; without a brand the action leads."""
    brand = manifest.brand
    params: dict[str, Any] = {"duration": page_s}
    size = _card_size(manifest)
    if size is not None:
        params["size"] = size
    if brand is None:
        params["brand"] = cue.text
    else:
        params["brand"] = brand.name
        params["tagline"] = cue.text
        if brand.colours:
            params["accent"] = brand.colours[0]
        if brand.logo is not None:
            params["logo"] = str(brand.logo)
        if brand.font is not None:
            params["font_file"] = str(brand.font)
    if cue.link is not None:
        params["link"] = cue.link
    return params


def _card_size(manifest: Manifest) -> float | None:
    """The template's size is tuned on 16:9. A taller frame has a short side that is only its
    width, so the type grows by the height-to-width ratio (9:16 gives 16 from 9, as set by hand). A
    frame that is not taller keeps the template's own size."""
    default = float(TEMPLATES["end_card"]["size"].default)  # type: ignore[arg-type]
    width, height = manifest.project.width, manifest.project.height
    return round(default * height / width, 2) if height > width else None


def _super(cue: AdCue, brand: Brand | None, page_s: float) -> dict[str, Any]:
    """A legal super keeps its legible light-on-dark block and takes only the brand's font."""
    params: dict[str, Any] = {"text": cue.text, "duration": page_s}
    if brand is not None and brand.font is not None:
        params["font_file"] = str(brand.font)
    return params
