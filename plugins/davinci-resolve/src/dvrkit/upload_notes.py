"""upload.md: what each platform's upload screen asks for, filled from the film's listing."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from dvrkit.upload_listing import Listing

__all__ = ["DECIDE", "CoverNote", "NoteFile", "UploadNotes"]

LOG = logging.getLogger(__name__)

# A choice that is the owner's to make, or a value the listing cannot know.
DECIDE = "DECIDE"
# Suite rule of 2026-11-07: every film this suite makes carries the AI label.
AI_ON = "On"

TITLES = {
    "youtube_shorts": "YouTube Shorts",
    "instagram_reels": "Instagram Reels",
    "tiktok": "TikTok",
    "youtube": "YouTube",
}
# The listing target that holds the text for each file of a delivery folder.
TARGET_OF = {
    "youtube_shorts": "youtube_short",
    "instagram_reels": "instagram_reel",
    "tiktok": "tiktok",
    "youtube": "youtube_video",
}


@dataclass(frozen=True)
class CoverNote:
    """The cover of one platform file: its name, the second a frame cover is taken at, and what
    the Instagram profile grid does to it."""

    name: str
    second: float | None = None
    grid: str | None = None
    trim: str | None = None
    # True where the cover file is a picture the caller gave and not a frame of the cut.
    given: bool = False

    def second_text(self) -> str | None:
        """Which picture a frame cover is: the frame of the cut, or what the platform takes beside
        a given file. None where the platform takes no frame."""
        if self.second is None:
            return None
        if self.given:
            return f"given picture; the platform takes the frame at {self.second:g} s of the video"
        return f"frame at {self.second:g} s"


@dataclass(frozen=True)
class NoteFile:
    """One file of the folder as the notes describe it."""

    platform: str
    name: str
    qc: str
    cover: CoverNote | None = None


@dataclass(frozen=True)
class _Row:
    label: str
    value: str
    block: bool = False


def _text_row(label: str, value: str | None) -> _Row:
    if value is None:
        return _Row(label, DECIDE)
    return _Row(label, value, block="\n" in value)


def _tags(tags: Sequence[str] | None) -> str | None:
    return None if tags is None else " ".join(tags)


def _ai(flag: bool | None) -> str:
    # No listing says nothing against the suite rule; a listing that says off is a conflict.
    if flag is None or flag:
        return AI_ON
    return f"{DECIDE} (the listing says off, the rule is on)"


class UploadNotes:
    """Writes the notes of one delivery folder from the listing, or without one."""

    def __init__(self, listing: Listing | None) -> None:
        self._listing = listing

    def render(self, video_id: str, files: Sequence[NoteFile]) -> str:
        lines = [f"# {video_id}: upload fields", "", *self._intro(), "", *self._files_table(files)]
        for each in files:
            lines += ["", *self._section(each)]
        text = "\n".join(lines) + "\n"
        LOG.info("upload notes for %s: %d platform(s)", video_id, len(files))
        return text

    def _intro(self) -> list[str]:
        lines = [
            f"- **{DECIDE}** marks a choice that is yours to make, or a value the listing "
            "cannot know. Nothing here is uploaded.",
            "- The AI toggles are switched on for every platform: this suite made the film.",
        ]
        listing = self._listing
        if listing is None:
            lines.append(
                f"- There is no listing.json beside the film, so every text field is {DECIDE}: "
                "run publish-listing and deliver again."
            )
        else:
            lines.append(
                f"- Text from the listing `{listing.listing_id}` (language {listing.language}), "
                f"read from `{listing.path.name}`."
            )
        return lines

    @staticmethod
    def _files_table(files: Sequence[NoteFile]) -> list[str]:
        lines = ["## Files", "", "| Platform | File | QC | Cover |", "| -- | -- | -- | -- |"]
        for each in files:
            cover = "none" if each.cover is None else f"`{each.cover.name}`"
            lines.append(f"| {TITLES[each.platform]} | `{each.name}` | {each.qc} | {cover} |")
        return lines

    def _section(self, each: NoteFile) -> list[str]:
        rows = [_Row("File", f"`{each.name}`"), _Row("QC", each.qc), self._cover_row(each)]
        rows += self._rows_for(each.platform)
        lines = [f"## {TITLES[each.platform]}", ""]
        for row in rows:
            if row.block:
                lines += [f"- **{row.label}:**", "", "  ```text"]
                lines += [f"  {line}".rstrip() for line in row.value.split("\n")]
                lines += ["  ```", ""]
            else:
                lines.append(f"- **{row.label}:** {row.value}")
        while lines[-1] == "":
            lines.pop()
        return lines

    @staticmethod
    def _cover_row(each: NoteFile) -> _Row:
        cover = each.cover
        if cover is None:
            return _Row("Cover", f"{DECIDE} (none was made)")
        parts = [f"`{cover.name}`"]
        if (source := cover.second_text()) is not None:
            parts.append(source)
        if cover.grid is not None:
            parts.append(cover.grid)
        return _Row("Cover", "; ".join(parts))

    def _rows_for(self, platform: str) -> list[_Row]:
        listing = self._listing
        rows = TEXT_ROWS[platform](listing)
        if listing is not None and getattr(listing, TARGET_OF[platform]) is None:
            rows.insert(0, _Row("Listing", f"no text for this platform in the listing: {DECIDE}"))
        return rows + [_Row(label, DECIDE) for label in CHOICES[platform]]


def _short_rows(listing: Listing | None) -> list[_Row]:
    short = listing.youtube_short if listing else None
    related = DECIDE if short is None else short.related_video or "none"
    return [
        _text_row("Title", short.title if short else None),
        _text_row("Description", short.description if short else None),
        _text_row("Hashtags in the text", _tags(short.hashtags) if short else None),
        _Row("Related video", related),
        _Row("Altered or synthetic content", _ai(short.ai_use if short else None)),
    ]


def _reel_rows(listing: Listing | None) -> list[_Row]:
    reel = listing.instagram_reel if listing else None
    return [
        _text_row("Caption", reel.caption if reel else None),
        _text_row("Hashtags in the text", _tags(reel.hashtags) if reel else None),
        _Row("AI label", _ai(reel.ai_info if reel else None)),
    ]


def _tiktok_rows(listing: Listing | None) -> list[_Row]:
    post = listing.tiktok if listing else None
    return [
        _text_row("Caption", post.caption if post else None),
        _text_row("Hashtags in the text", _tags(post.hashtags) if post else None),
        _Row("AI-generated content", _ai(post.is_aigc if post else None)),
    ]


def _video_rows(listing: Listing | None) -> list[_Row]:
    video = listing.youtube_video if listing else None
    return [
        _text_row("Titles", "\n".join(video.titles) if video else None),
        _text_row("Description", video.description if video else None),
        _text_row("Hashtags in the text", _tags(video.hashtags) if video else None),
        _text_row("Tags", _tags(video.tags) if video and video.tags else None),
        _text_row("Default language", video.default_language if video else None),
        _Row("Altered or synthetic content", _ai(video.ai_use if video else None)),
    ]


TEXT_ROWS: dict[str, Callable[[Listing | None], list[_Row]]] = {
    "youtube_shorts": _short_rows,
    "instagram_reels": _reel_rows,
    "tiktok": _tiktok_rows,
    "youtube": _video_rows,
}
# The fields no listing can fill: they stay the owner's.
CHOICES = {
    "youtube_shorts": (
        "Made for kids",
        "Category",
        "License",
        "Comments",
        "Shorts remixing",
        "Visibility and schedule",
    ),
    "instagram_reels": ("Comments", "Remixing", "Trial reel", "Schedule"),
    "tiktok": ("Who can watch", "Comments, Duet and Stitch", "Schedule"),
    "youtube": (
        "Made for kids",
        "Category",
        "License",
        "Comments",
        "Visibility and schedule",
    ),
}
