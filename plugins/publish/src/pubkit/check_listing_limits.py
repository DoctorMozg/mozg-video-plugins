"""The platform limits of a listing: title, description, tags, caption, hashtags and chapters."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final

from pubkit.findings import Issue, Severity
from pubkit.listing_cuts import calling_cuts
from pubkit.listing_issue import issue_at
from pubkit.listing_model import Chapter, Kind, Target
from pubkit.listing_prose import CHAPTER_LINE
from pubkit.listing_subject import ListingSubject

# The platforms' published limits as read on 2026-11-07; UNTESTED against a real upload.
TITLE_CHARS: Final = 100
TITLES_AT_MOST: Final = 3
DESCRIPTION_BYTES: Final = 5000
TAGS_CHARS: Final = 500
CAPTION_CHARS: Final = 2200
YOUTUBE_HASHTAGS_VOID: Final = 60
SHOWN_HASHTAGS: Final = range(3, 6)
REEL_HASHTAGS_AT_MOST: Final = 5
CHAPTERS_AT_LEAST: Final = 3
CHAPTER_LEAST_S: Final = 10.0
# How far a chapter may start from a scene start of the cut and still be said to start on it.
SCENE_TOLERANCE_S: Final = 0.5

_ANGLES = "<>"


def title_limit(subject: ListingSubject) -> list[Issue]:
    issues: list[Issue] = []
    video = subject.listing.youtube_video
    if video is not None and len(video.titles) > TITLES_AT_MOST:
        issues.append(
            issue_at(
                "targets.youtube_video.titles",
                f"{len(video.titles)} titles are offered; Test and Compare takes {TITLES_AT_MOST} "
                "at most",
                video.titles[TITLES_AT_MOST],
            )
        )
    for each in subject.listing.texts():
        if each.kind is not Kind.TITLE:
            continue
        if len(each.text) > TITLE_CHARS:
            issues.append(
                issue_at(
                    each.path,
                    f"the title is {len(each.text)} characters; the limit is {TITLE_CHARS}",
                    each.text,
                )
            )
        if any(mark in each.text for mark in _ANGLES):
            issues.append(
                issue_at(
                    each.path, "the title holds an angle bracket, which YouTube refuses", each.text
                )
            )
    return issues


def description_bytes(subject: ListingSubject) -> list[Issue]:
    issues: list[Issue] = []
    for each in subject.listing.texts():
        if each.kind is not Kind.DESCRIPTION:
            continue
        size = len(each.text.encode("utf-8"))
        if size > DESCRIPTION_BYTES:
            issues.append(
                issue_at(
                    each.path,
                    f"the description is {size} bytes in UTF-8; the limit is {DESCRIPTION_BYTES}",
                    each.text,
                )
            )
    return issues


def tags_limit(subject: ListingSubject) -> list[Issue]:
    listing = subject.listing
    held = (
        ("targets.youtube_video.tags", listing.youtube_video.tags if listing.youtube_video else ()),
        ("targets.youtube_short.tags", listing.youtube_short.tags if listing.youtube_short else ()),
    )
    issues: list[Issue] = []
    for path, tags in held:
        size = tags_size(tags)
        if tags and size > TAGS_CHARS:
            issues.append(
                issue_at(
                    path,
                    f"the tags come to {size} characters with their commas and quotes; the "
                    f"limit is {TAGS_CHARS}",
                    ", ".join(tags),
                )
            )
    return issues


def tags_size(tags: tuple[str, ...]) -> int:
    """The characters YouTube counts: each tag, a comma between tags and quotes round a tag with a
    space in it."""
    return sum(len(tag) + (2 if " " in tag else 0) for tag in tags) + max(len(tags) - 1, 0)


def caption_limit(subject: ListingSubject) -> list[Issue]:
    return [
        issue_at(
            each.path,
            f"the caption is {len(each.text)} characters; the limit is {CAPTION_CHARS}",
            each.text,
        )
        for each in subject.listing.texts()
        if each.kind is Kind.CAPTION and len(each.text) > CAPTION_CHARS
    ]


@dataclass(frozen=True)
class _Tagged:
    target: Target
    path: str
    tags: tuple[str, ...]
    text: str


def _tagged(subject: ListingSubject) -> Iterator[_Tagged]:
    listing = subject.listing
    if listing.youtube_video is not None:
        video = listing.youtube_video
        for title in video.titles:
            yield _Tagged(
                Target.YOUTUBE_VIDEO,
                "targets.youtube_video",
                video.hashtags,
                f"{title}\n{video.description}",
            )
    if listing.youtube_short is not None:
        short = listing.youtube_short
        yield _Tagged(
            Target.YOUTUBE_SHORT,
            "targets.youtube_short",
            short.hashtags,
            f"{short.title}\n{short.description}",
        )
    if listing.instagram_reel is not None:
        reel = listing.instagram_reel
        yield _Tagged(Target.INSTAGRAM_REEL, "targets.instagram_reel", reel.hashtags, reel.caption)
    if listing.tiktok is not None:
        tiktok = listing.tiktok
        yield _Tagged(Target.TIKTOK, "targets.tiktok", tiktok.hashtags, tiktok.caption)


def hashtags(subject: ListingSubject) -> list[Issue]:
    issues: list[Issue] = []
    for held in _tagged(subject):
        place = f"{held.path}.hashtags"
        written = tuple(re.findall(r"#\w+", held.text))
        actual = {tag.casefold() for tag in written}
        declared = {tag.casefold() for tag in held.tags}
        issues += _count_issue(held.target, place, written)
        for extra in sorted(actual - declared):
            issues.append(
                issue_at(place, "the text contains an unlisted hashtag", extra, Severity.WARNING)
            )
        for index, tag in enumerate(held.tags):
            if tag.casefold() not in actual:
                issues.append(
                    issue_at(
                        f"{place}[{index}]",
                        "the hashtag is listed but not written in the text it is read from",
                        tag,
                        Severity.WARNING,
                    )
                )
    return list(dict.fromkeys(issues))


def _count_issue(target: Target, place: str, tags: tuple[str, ...]) -> list[Issue]:
    count = len(tags)
    shown = f"{count} hashtags"
    if target in (Target.YOUTUBE_VIDEO, Target.YOUTUBE_SHORT):
        if count > YOUTUBE_HASHTAGS_VOID:
            return [
                issue_at(
                    place,
                    f"{shown} void every hashtag of the video; YouTube takes "
                    f"{YOUTUBE_HASHTAGS_VOID} at most",
                    " ".join(tags),
                )
            ]
        if count not in SHOWN_HASHTAGS:
            return [
                issue_at(
                    place,
                    f"{shown}; three to five relevant ones read best",
                    " ".join(tags),
                    Severity.WARNING,
                )
            ]
    elif target is Target.INSTAGRAM_REEL:
        if count > REEL_HASHTAGS_AT_MOST:
            return [
                issue_at(
                    place,
                    f"{shown}; a Reel takes {REEL_HASHTAGS_AT_MOST} at most",
                    " ".join(tags),
                )
            ]
    elif count not in SHOWN_HASHTAGS:
        return [
            issue_at(place, f"{shown}; three to five read best", " ".join(tags), Severity.WARNING)
        ]
    return []


def chapters(subject: ListingSubject) -> list[Issue]:
    video = subject.listing.youtube_video
    if video is None or not video.chapters:
        return []
    base = "targets.youtube_video"
    marks = video.chapters
    issues: list[Issue] = []
    if len(marks) < CHAPTERS_AT_LEAST:
        issues.append(
            issue_at(
                f"{base}.chapters",
                f"{len(marks)} chapters; YouTube shows chapters from {CHAPTERS_AT_LEAST} up",
                marks[-1].title,
            )
        )
    if marks[0].at_s != 0:
        issues.append(
            issue_at(
                f"{base}.chapters[0].at_s", "the first chapter starts at 00:00", marks[0].title
            )
        )
    for index in range(1, len(marks)):
        issues += _spacing(base, marks, index)
    issues += _to_the_end(subject, base, marks)
    issues += _in_description(base, marks, video.description)
    issues += _on_scenes(subject, base, marks)
    return issues


def _spacing(base: str, marks: tuple[Chapter, ...], index: int) -> list[Issue]:
    gap = marks[index].at_s - marks[index - 1].at_s
    place = f"{base}.chapters[{index}].at_s"
    if gap <= 0:
        return [issue_at(place, "a chapter starts after the one before it", marks[index].title)]
    if gap < CHAPTER_LEAST_S:
        return [
            issue_at(
                place,
                f"the chapter before it lasts {gap:g} s; a chapter lasts "
                f"{CHAPTER_LEAST_S:g} s at least",
                marks[index].title,
            )
        ]
    return []


def _to_the_end(subject: ListingSubject, base: str, marks: tuple[Chapter, ...]) -> list[Issue]:
    cuts = calling_cuts(Target.YOUTUBE_VIDEO, subject.cuts)
    if not cuts:
        return []
    last = len(marks) - 1
    left = cuts[0].duration_s - marks[last].at_s
    if left >= CHAPTER_LEAST_S:
        return []
    return [
        issue_at(
            f"{base}.chapters[{last}].at_s",
            f"the last chapter lasts {left:g} s to the end of the cut; a chapter lasts "
            f"{CHAPTER_LEAST_S:g} s at least",
            marks[last].title,
        )
    ]


def stamp(seconds: float) -> str:
    """A time as a description writes it: 00:12, or 1:02:03 from the first hour."""
    whole = round(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def _in_description(base: str, marks: tuple[Chapter, ...], description: str) -> list[Issue]:
    lines = [line.strip() for line in description.splitlines() if CHAPTER_LINE.fullmatch(line)]
    expected = [f"{stamp(mark.at_s)} {mark.title}" for mark in marks]
    if lines == expected:
        return []
    mismatch = next(
        i for i in range(max(len(lines), len(expected))) if lines[i : i + 1] != expected[i : i + 1]
    )
    return [
        issue_at(
            f"{base}.description",
            "the timestamp lines must match the declared chapters once each, in order",
            lines[mismatch] if mismatch < len(lines) else expected[mismatch],
        )
    ]


def _on_scenes(subject: ListingSubject, base: str, marks: tuple[Chapter, ...]) -> list[Issue]:
    scenes = next((cut.scenes for cut in subject.cuts if cut.scenes), ())
    if not scenes:
        return []
    starts = [each.start_s for each in scenes]
    return [
        issue_at(
            f"{base}.chapters[{index}].at_s",
            f"the chapter starts at {stamp(mark.at_s)}, which is no scene start of the bound cut",
            mark.title,
            Severity.WARNING,
        )
        for index, mark in enumerate(marks)
        if all(abs(mark.at_s - start) > SCENE_TOLERANCE_S for start in starts)
    ]
