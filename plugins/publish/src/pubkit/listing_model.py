"""The upload listing of a film as the upload-listing contract fixes it, one class for each part."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum


class Target(StrEnum):
    """Where a text is uploaded; the names are the members of `targets` in the contract."""

    YOUTUBE_VIDEO = "youtube_video"
    YOUTUBE_SHORT = "youtube_short"
    INSTAGRAM_REEL = "instagram_reel"
    TIKTOK = "tiktok"


class Origin(StrEnum):
    """Who supplied a search word: the user when the text was asked for, or the brief."""

    USER = "user"
    BRIEF = "brief"


class Kind(StrEnum):
    """What a stretch of listed text is for, which sets the limits and the tone it is held to."""

    TITLE = "title"
    DESCRIPTION = "description"
    CAPTION = "caption"


@dataclass(frozen=True, kw_only=True)
class Series:
    """The series a text names, as the user named it."""

    title: str
    episode: int
    episodes: int | None = None


@dataclass(frozen=True, kw_only=True)
class Chapter:
    at_s: float
    title: str


@dataclass(frozen=True, kw_only=True)
class YoutubeVideo:
    titles: tuple[str, ...]
    description: str
    hashtags: tuple[str, ...]
    default_language: str
    ai_use: bool
    chapters: tuple[Chapter, ...] = ()
    tags: tuple[str, ...] = ()
    category_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class YoutubeShort:
    title: str
    description: str
    hashtags: tuple[str, ...]
    ai_use: bool
    related_video: str | None = None
    tags: tuple[str, ...] = ()
    category_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class InstagramReel:
    caption: str
    hashtags: tuple[str, ...]
    ai_info: bool


@dataclass(frozen=True, kw_only=True)
class Tiktok:
    caption: str
    hashtags: tuple[str, ...]
    is_aigc: bool


@dataclass(frozen=True, kw_only=True)
class Source:
    claim: str
    refs: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class Keyword:
    term: str
    origin: Origin


@dataclass(frozen=True, kw_only=True)
class Rejected:
    target: Target
    field: str
    text: str
    reason: str


@dataclass(frozen=True)
class ListedText:
    """One stretch of text of a listing with the place it stands at."""

    target: Target
    kind: Kind
    path: str
    text: str


@dataclass(frozen=True, kw_only=True)
class Listing:
    listing_id: str
    package_id: str
    language: str
    series: Series | None = None
    youtube_video: YoutubeVideo | None = None
    youtube_short: YoutubeShort | None = None
    instagram_reel: InstagramReel | None = None
    tiktok: Tiktok | None = None
    sources: tuple[Source, ...] = ()
    keywords: tuple[Keyword, ...] = ()
    rejected: tuple[Rejected, ...] = ()

    @property
    def targets(self) -> tuple[Target, ...]:
        """The targets the listing holds text for, in the order of the contract."""
        present = (
            (Target.YOUTUBE_VIDEO, self.youtube_video),
            (Target.YOUTUBE_SHORT, self.youtube_short),
            (Target.INSTAGRAM_REEL, self.instagram_reel),
            (Target.TIKTOK, self.tiktok),
        )
        return tuple(target for target, held in present if held is not None)

    def texts(self) -> Iterator[ListedText]:
        """Every title, description and caption, with the place it stands at."""
        if self.youtube_video is not None:
            base = f"targets.{Target.YOUTUBE_VIDEO.value}"
            for index, title in enumerate(self.youtube_video.titles):
                yield ListedText(Target.YOUTUBE_VIDEO, Kind.TITLE, f"{base}.titles[{index}]", title)
            yield ListedText(
                Target.YOUTUBE_VIDEO,
                Kind.DESCRIPTION,
                f"{base}.description",
                self.youtube_video.description,
            )
        if self.youtube_short is not None:
            base = f"targets.{Target.YOUTUBE_SHORT.value}"
            yield ListedText(
                Target.YOUTUBE_SHORT, Kind.TITLE, f"{base}.title", self.youtube_short.title
            )
            yield ListedText(
                Target.YOUTUBE_SHORT,
                Kind.DESCRIPTION,
                f"{base}.description",
                self.youtube_short.description,
            )
        if self.instagram_reel is not None:
            path = f"targets.{Target.INSTAGRAM_REEL.value}.caption"
            yield ListedText(Target.INSTAGRAM_REEL, Kind.CAPTION, path, self.instagram_reel.caption)
        if self.tiktok is not None:
            path = f"targets.{Target.TIKTOK.value}.caption"
            yield ListedText(Target.TIKTOK, Kind.CAPTION, path, self.tiktok.caption)
