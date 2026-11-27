"""Reads an upload listing, held to the upload-listing contract that pubkit ships."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Final

from pubkit.contract_schema import bundled_contract, pinned_version
from pubkit.errors import PackageError, PubError
from pubkit.fields import Fields
from pubkit.listing_model import (
    Chapter,
    InstagramReel,
    Keyword,
    Listing,
    Origin,
    Rejected,
    Series,
    Source,
    Target,
    Tiktok,
    YoutubeShort,
    YoutubeVideo,
)
from pubkit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)

CONTRACT: Final = "upload-listing"
# A listing with many breaks is mended in rounds; the first three say what is wrong with it.
_SHOWN_BREAKS: Final = 3
_VERSION: Final = re.compile(
    r"(?P<major>0|[1-9][0-9]*)\.(?P<minor>0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
)


class ListingError(PubError):
    """A listing file cannot be read or breaks its contract; the message names the file."""


def read_listing(path: Path) -> Listing:
    """The typed listing in the file at `path`, once it fits the contract."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {path!r}")
    try:
        document = read_json_file(path, "the listing")
    except (StrictJsonError, OSError) as error:
        raise ListingError(str(error)) from error
    return listing_of(document, str(path))


def listing_of(document: object, source: str) -> Listing:
    """The typed listing of a decoded document; `source` only names it in a refusal."""
    _require_readable(document, source)
    # A minor only adds fields, so an older document is held to the pinned schema as it stands.
    breaks = bundled_contract(CONTRACT).validate(
        {**document, "contract_version": pinned_version(CONTRACT)}  # type: ignore[dict-item]
    )
    if breaks:
        shown = "; ".join(f"{each.path or '$'} {each.message}" for each in breaks[:_SHOWN_BREAKS])
        more = len(breaks) - _SHOWN_BREAKS
        raise ListingError(
            f"the listing {source} breaks the {CONTRACT} contract: {shown}"
            + (f"; and {more} more" if more > 0 else "")
        )
    try:
        listing = _listing(Fields(document, ""))
    except PackageError as error:
        raise ListingError(f"the listing {source}: {error}") from error
    LOG.debug("%s: a listing for %s", source, ", ".join(target.value for target in listing.targets))
    return listing


def _require_readable(document: object, source: str) -> None:
    """Refuses a document of another major or a newer minor than the pinned contract."""
    if not isinstance(document, dict):
        raise ListingError(
            f"the listing {source} breaks the {CONTRACT} contract: $ is not an object"
        )
    version, pinned = document.get("contract_version"), pinned_version(CONTRACT)
    found = _VERSION.fullmatch(version) if isinstance(version, str) else None
    own = _VERSION.fullmatch(pinned)
    if found is None or own is None:
        raise ListingError(
            f"the listing {source} breaks the {CONTRACT} contract: contract_version must be "
            "three numbers"
        )
    if found["major"] != own["major"]:
        raise ListingError(
            f"the listing {source} is {CONTRACT} {version}, another major than this plugin "
            f"reads ({pinned}): write it again"
        )
    if int(found["minor"]) > int(own["minor"]):
        raise ListingError(
            f"the listing {source} is {CONTRACT} {version}, newer than this plugin reads "
            f"({pinned}): update the publish plugin"
        )


def _listing(fields: Fields) -> Listing:
    targets = fields.item("targets", lambda each: each)
    return Listing(
        listing_id=fields.text("listing_id"),
        package_id=fields.text("package_id"),
        language=fields.text("language"),
        series=fields.maybe_item("series", _series),
        youtube_video=targets.maybe_item(Target.YOUTUBE_VIDEO.value, _youtube_video),
        youtube_short=targets.maybe_item(Target.YOUTUBE_SHORT.value, _youtube_short),
        instagram_reel=targets.maybe_item(Target.INSTAGRAM_REEL.value, _instagram_reel),
        tiktok=targets.maybe_item(Target.TIKTOK.value, _tiktok),
        sources=fields.items("sources", _source),
        keywords=fields.items("keywords", _keyword),
        rejected=fields.items("rejected", _rejected),
    )


def _series(fields: Fields) -> Series:
    return Series(
        title=fields.text("title"),
        episode=fields.whole("episode"),
        episodes=fields.maybe_whole("episodes"),
    )


def _youtube_video(fields: Fields) -> YoutubeVideo:
    return YoutubeVideo(
        titles=fields.texts("titles"),
        description=fields.text("description"),
        chapters=fields.items("chapters", _chapter),
        hashtags=fields.texts("hashtags"),
        tags=fields.texts("tags"),
        category_id=fields.maybe_text("category_id"),
        default_language=fields.text("default_language"),
        ai_use=fields.flag("ai_use"),
    )


def _chapter(fields: Fields) -> Chapter:
    return Chapter(at_s=fields.number("at_s"), title=fields.text("title"))


def _youtube_short(fields: Fields) -> YoutubeShort:
    return YoutubeShort(
        title=fields.text("title"),
        description=fields.text("description"),
        hashtags=fields.texts("hashtags"),
        related_video=fields.maybe_text("related_video"),
        tags=fields.texts("tags"),
        category_id=fields.maybe_text("category_id"),
        ai_use=fields.flag("ai_use"),
    )


def _instagram_reel(fields: Fields) -> InstagramReel:
    return InstagramReel(
        caption=fields.text("caption"),
        hashtags=fields.texts("hashtags"),
        ai_info=fields.flag("ai_info"),
    )


def _tiktok(fields: Fields) -> Tiktok:
    return Tiktok(
        caption=fields.text("caption"),
        hashtags=fields.texts("hashtags"),
        is_aigc=fields.flag("is_aigc"),
    )


def _source(fields: Fields) -> Source:
    return Source(claim=fields.text("claim"), refs=fields.texts("refs"))


def _keyword(fields: Fields) -> Keyword:
    return Keyword(term=fields.text("term"), origin=fields.choice("origin", Origin))


def _rejected(fields: Fields) -> Rejected:
    return Rejected(
        target=fields.choice("target", Target),
        field=fields.text("field"),
        text=fields.text("text"),
        reason=fields.text("reason"),
    )
