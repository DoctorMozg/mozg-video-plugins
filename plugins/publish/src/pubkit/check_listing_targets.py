"""What a listing offers against what was delivered, and the labels it always sets."""

from __future__ import annotations

from pubkit.errors import Unavailable
from pubkit.findings import Issue, Severity
from pubkit.listing_cuts import targets_for
from pubkit.listing_issue import issue_at
from pubkit.listing_model import Target
from pubkit.listing_subject import ListingSubject


def targets(subject: ListingSubject) -> list[Issue]:
    if not subject.cuts:
        raise Unavailable("no delivered cut was named, so no target can be held to one")
    wanted = set(targets_for(subject.cuts))
    present = set(subject.listing.targets)
    issues = [
        issue_at(
            f"targets.{each.value}",
            f"text for {each.value}, but no delivered cut calls for it",
            each.value,
        )
        for each in Target
        if each in present - wanted
    ]
    issues += [
        issue_at(
            "targets",
            f"a delivered cut calls for {each.value}, and the listing has no text for it",
            each.value,
            Severity.WARNING,
        )
        for each in Target
        if each in wanted - present
    ]
    return issues


def ai_toggles(subject: ListingSubject) -> list[Issue]:
    listing = subject.listing
    toggles = (
        (listing.youtube_video, "targets.youtube_video.ai_use", "ai_use"),
        (listing.youtube_short, "targets.youtube_short.ai_use", "ai_use"),
        (listing.instagram_reel, "targets.instagram_reel.ai_info", "ai_info"),
        (listing.tiktok, "targets.tiktok.is_aigc", "is_aigc"),
    )
    return [
        issue_at(
            path, f"{name} is off; the label of generated content is always on", f"{name}: false"
        )
        for held, path, name in toggles
        if held is not None and getattr(held, name) is not True
    ]
