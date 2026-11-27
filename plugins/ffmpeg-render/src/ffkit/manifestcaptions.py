"""The caption cues of a bound manifest as an ASS file that the render burns over the picture."""

from __future__ import annotations

import hashlib
import logging
import math
from dataclasses import dataclass
from pathlib import Path

from ffkit.assfile import AssWriter, StyleSheet
from ffkit.captionplaces import ALIGNMENT, CaptionPlaces, Place
from ffkit.cards import shown
from ffkit.compose import start_of
from ffkit.errors import FfkitError
from ffkit.fonts import FONTS_DIR
from ffkit.manifest import CaptionCue, Manifest
from ffkit.plan import Captions, RenderPlan

LOG = logging.getLogger(__name__)

# The style the reel captions use, so a film and its cut-downs read alike.
CAPTION_STYLE = "caption"
# A caption moved to the top sits where titles do.
TOP_ZONE = "title_top_third"
# Rough advance of an upper-case letter and the height of a row, in font sizes; estimates for the
# shipped caption face, UNTESTED. They only place the band a face is tested against.
CHAR_WIDTH_EM = 0.62
ROW_HEIGHT_EM = 1.2


@dataclass(frozen=True)
class CaptionBand:
    """Where one caption is drawn: its seconds on the timeline and its rows as shares of the
    frame height, 0 at the top."""

    cue_id: str
    shot_id: str
    start_s: float
    end_s: float
    top: float
    bottom: float


@dataclass(frozen=True)
class _Laid:
    cue: CaptionCue
    shot_id: str
    start_s: float
    end_s: float
    words: str
    place: Place | None
    margin_v: int


_DIGEST_CHARS = 16


def _timeline_s(plan: RenderPlan, cue: CaptionCue) -> float:
    """Where a cue starts in the film: its own seconds, or the start of its shot plus them."""
    if cue.shot_id is None:
        return cue.start_s
    entry = {"_where": f"caption {cue.cue_id}", "shot": cue.shot_id, "offset": cue.start_s}
    return start_of(plan, entry)


def _shot_of(plan: RenderPlan, cue: CaptionCue, start: float) -> str:
    """The shot a cue names, else the one on screen when it starts."""
    if cue.shot_id is not None:
        return cue.shot_id
    for piece in plan.pieces:
        if piece.start / plan.rate <= start < piece.end / plan.rate:
            return piece.shot_id
    return plan.pieces[-1].shot_id


def _margin(place: Place | None, sheet: StyleSheet) -> int:
    """The event's margin: 0 keeps the style's own."""
    if place is None:
        return 0
    margin = place.margin_v
    if margin is None and place.position == "top":
        margin = sheet.safe_zones[TOP_ZONE].margin_v
    height = sheet.play_res[1]
    if margin is not None and margin >= height:
        raise FfkitError(f"a caption margin_v of {margin} is off a frame {height} high")
    return margin or 0


def _laid(
    manifest: Manifest, plan: RenderPlan, sheet: StyleSheet, places: CaptionPlaces | None
) -> list[_Laid]:
    if not isinstance(manifest, Manifest):
        raise ValueError(f"manifest must be a Manifest, got {manifest!r}")
    style = sheet.get(CAPTION_STYLE)
    laid = []
    for cue in manifest.captions:
        start = _timeline_s(plan, cue)
        shot = _shot_of(plan, cue, start)
        place = None if places is None else places.of(cue.cue_id, shot)
        words = _ass_text(cue.text, style.text_case != "keep")
        end = start + cue.end_s - cue.start_s
        laid.append(_Laid(cue, shot, start, end, words, place, _margin(place, sheet)))
    return laid


def _ass_text(text: str, upper: bool) -> str:
    """The words as libass shows them: braces would open an override and a backslash an escape."""
    line = " ".join(text.split())
    bare = shown(line, upper=False)
    start = line.find(bare)
    plain = _whole_pairs(bare, line[:start], line[start + len(bare) :])
    plain = plain.upper() if upper else plain
    return plain.replace("\\", "/").replace("{", "(").replace("}", ")")


# The apostrophe is left out: it is far more often part of a word than a quote.
_PAIRS = {'"': '"', "\u201c": "\u201d", "\u00ab": "\u00bb", "(": ")", "[": "]"}
_CLOSERS = {close: opener for opener, close in _PAIRS.items()}


def _whole_pairs(bare: str, head: str, tail: str) -> str:
    """Puts back a quote or bracket cut from an edge whose partner stayed, so none shows alone."""
    for mark in tail:
        opener = _CLOSERS.get(mark)
        if opener is not None and _lone(bare, opener, mark) == opener:
            bare += mark
    for mark in reversed(head):
        close = _PAIRS.get(mark)
        if close is not None and _lone(bare, mark, close) == close:
            bare = mark + bare
    return bare


def _lone(text: str, opener: str, close: str) -> str | None:
    """The mark of the pair that shows without its partner, if one does."""
    if opener == close:
        return opener if text.count(opener) % 2 else None
    balance = text.count(opener) - text.count(close)
    return opener if balance > 0 else close if balance < 0 else None


def caption_script(
    manifest: Manifest,
    plan: RenderPlan,
    sheet: StyleSheet,
    places: CaptionPlaces | None = None,
) -> str | None:
    """The ASS script of the manifest's caption cues, moved where `places` says; None where it
    has none."""
    laid = _laid(manifest, plan, sheet, places)
    if not laid:
        return None
    writer = AssWriter(sheet)
    for each in laid:
        override = "" if each.place is None else f"{{\\an{ALIGNMENT[each.place.position]}}}"
        text = override + each.words
        writer.add(each.start_s, each.end_s, CAPTION_STYLE, text, margin_v=each.margin_v)
    return writer.render()


def caption_bands(
    manifest: Manifest,
    plan: RenderPlan,
    sheet: StyleSheet,
    places: CaptionPlaces | None = None,
) -> list[CaptionBand]:
    """Where each caption is drawn, its rows estimated from its length and the style."""
    style = sheet.get(CAPTION_STYLE)
    width, height = sheet.play_res
    usable = width - 2 * style.margin_h
    row = style.size * ROW_HEIGHT_EM + 2 * style.outline
    bands = []
    for each in _laid(manifest, plan, sheet, places):
        rows = max(1, math.ceil(len(each.words) * CHAR_WIDTH_EM * style.size / usable))
        margin = each.margin_v or style.margin_v
        at_top = each.place is not None and each.place.position == "top"
        top = margin if at_top else height - margin - rows * row
        bands.append(
            CaptionBand(
                each.cue.cue_id,
                each.shot_id,
                each.start_s,
                each.end_s,
                max(0.0, top / height),
                min(1.0, (top + rows * row) / height),
            )
        )
    return bands


def burned_captions(
    manifest: Manifest, plan: RenderPlan, folder: Path, places: CaptionPlaces | None = None
) -> Captions | None:
    """The captions to burn, written once into `folder` under the hash of their script, so a
    render again with the same cues uses the same file and nothing is overwritten."""
    script = caption_script(manifest, plan, StyleSheet.load(), places)
    if script is None:
        return None
    digest = hashlib.sha256(script.encode("utf-8")).hexdigest()[:_DIGEST_CHARS]
    path = folder / f"captions-{digest}.ass"
    if not path.exists():
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as handle:
                handle.write(script)
        except FileExistsError:
            LOG.debug("captions %s appeared meanwhile; it holds the same script", path)
        except OSError as error:
            raise FfkitError(f"cannot write the captions to {path}: {error}") from error
    LOG.info("%d caption cue(s) of the manifest burned from %s", len(manifest.captions), path)
    return Captions(path, FONTS_DIR)
