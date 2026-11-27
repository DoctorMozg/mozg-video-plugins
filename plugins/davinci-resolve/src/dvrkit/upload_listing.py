"""The upload text of a film, read from the `listing.json` that publish-listing writes."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from dvrkit.cli_io import MAX_JSON_BYTES, read_bounded_text, shown_path
from dvrkit.errors import ResolveError
from dvrkit.report import clipped
from dvrkit.strict_json import loads_strict

__all__ = [
    "LISTING_NAME",
    "InstagramReel",
    "Listing",
    "ListingError",
    "Tiktok",
    "YoutubeShort",
    "YoutubeVideo",
    "read_listing",
]

LOG = logging.getLogger(__name__)

T = TypeVar("T")

LISTING_NAME = "listing.json"
# Every 0.1.x document means the same; a later minor may have changed what a field means.
SUPPORTED_VERSION = "0.1."


class ListingError(ResolveError):
    """The listing exists but cannot be read as an upload listing; the message says where."""


@dataclass(frozen=True)
class YoutubeVideo:
    titles: tuple[str, ...]
    description: str
    hashtags: tuple[str, ...]
    tags: tuple[str, ...]
    default_language: str
    ai_use: bool


@dataclass(frozen=True)
class YoutubeShort:
    title: str
    description: str
    hashtags: tuple[str, ...]
    related_video: str | None
    ai_use: bool


@dataclass(frozen=True)
class InstagramReel:
    caption: str
    hashtags: tuple[str, ...]
    ai_info: bool


@dataclass(frozen=True)
class Tiktok:
    caption: str
    hashtags: tuple[str, ...]
    is_aigc: bool


@dataclass(frozen=True)
class Listing:
    """The text for each target the listing has; a target it lacks is None."""

    path: Path
    listing_id: str
    language: str
    youtube_video: YoutubeVideo | None = None
    youtube_short: YoutubeShort | None = None
    instagram_reel: InstagramReel | None = None
    tiktok: Tiktok | None = None


class _Fields:
    """Typed reads of one JSON object, each failure naming the file and the field."""

    def __init__(self, data: object, path: Path, where: str) -> None:
        if not isinstance(data, Mapping):
            raise ListingError(f"{shown_path(path)}: {where} must be an object, got {_show(data)}")
        self._data: Mapping[str, Any] = data
        self._path = path
        self._where = where

    def _fail(self, key: str, wanted: str) -> ListingError:
        got = _show(self._data.get(key))
        return ListingError(
            f"{shown_path(self._path)}: {self._where}.{key} must be {wanted}, got {got}"
        )

    def text(self, key: str) -> str:
        value = self._data.get(key)
        if not isinstance(value, str) or not value:
            raise self._fail(key, "a non-empty text")
        return value

    def optional_text(self, key: str) -> str | None:
        return None if key not in self._data else self.text(key)

    def flag(self, key: str) -> bool:
        value = self._data.get(key)
        if not isinstance(value, bool):
            raise self._fail(key, "true or false")
        return value

    def texts(self, key: str, *, required: bool = True) -> tuple[str, ...]:
        if key not in self._data and not required:
            return ()
        value = self._data.get(key)
        if not isinstance(value, list) or not all(isinstance(item, str) and item for item in value):
            raise self._fail(key, "a list of non-empty texts")
        return tuple(value)

    def child(self, key: str) -> _Fields | None:
        value = self._data.get(key)
        return None if value is None else _Fields(value, self._path, f"{self._where}.{key}")


def _show(value: object) -> str:
    return clipped(repr(value))


def _video(fields: _Fields) -> YoutubeVideo:
    return YoutubeVideo(
        titles=fields.texts("titles"),
        description=fields.text("description"),
        hashtags=fields.texts("hashtags"),
        tags=fields.texts("tags", required=False),
        default_language=fields.text("default_language"),
        ai_use=fields.flag("ai_use"),
    )


def _short(fields: _Fields) -> YoutubeShort:
    return YoutubeShort(
        title=fields.text("title"),
        description=fields.text("description"),
        hashtags=fields.texts("hashtags"),
        related_video=fields.optional_text("related_video"),
        ai_use=fields.flag("ai_use"),
    )


def _reel(fields: _Fields) -> InstagramReel:
    return InstagramReel(
        caption=fields.text("caption"),
        hashtags=fields.texts("hashtags"),
        ai_info=fields.flag("ai_info"),
    )


def _tiktok(fields: _Fields) -> Tiktok:
    return Tiktok(
        caption=fields.text("caption"),
        hashtags=fields.texts("hashtags"),
        is_aigc=fields.flag("is_aigc"),
    )


def _target(root: _Fields, key: str, build: Callable[[_Fields], T]) -> T | None:
    section = root.child(key)
    return None if section is None else build(section)


def read_listing(path: Path) -> Listing | None:
    """The listing at `path`; None when no file is there. A file that is there but is not a
    listing of a version this reads is an error, never a silent None."""
    if not isinstance(path, Path):
        raise ValueError(f"path must be a Path, got {path!r}")
    if not path.exists():
        LOG.info("no listing at %s", path)
        return None
    text = read_bounded_text(path, "the listing", MAX_JSON_BYTES)
    try:
        document = loads_strict(text)
    except ValueError as error:
        raise ListingError(f"{shown_path(path)} is not JSON: {clipped(str(error))}") from error
    top = _Fields(document, path, "the listing")
    version = top.text("contract_version")
    if not version.startswith(SUPPORTED_VERSION):
        raise ListingError(
            f"{shown_path(path)}: contract_version {version!r} is not one this reads "
            f"({SUPPORTED_VERSION}x)"
        )
    targets = top.child("targets")
    if targets is None:
        raise ListingError(f"{shown_path(path)}: the listing has no targets")
    listing = Listing(
        path=path,
        listing_id=top.text("listing_id"),
        language=top.text("language"),
        youtube_video=_target(targets, "youtube_video", _video),
        youtube_short=_target(targets, "youtube_short", _short),
        instagram_reel=_target(targets, "instagram_reel", _reel),
        tiktok=_target(targets, "tiktok", _tiktok),
    )
    LOG.info("read the listing %s from %s", listing.listing_id, path)
    return listing
