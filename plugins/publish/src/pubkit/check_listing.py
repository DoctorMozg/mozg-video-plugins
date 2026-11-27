"""The listing checks as evaluators, filed under the group `listing`."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from pubkit import check_listing_facts as facts
from pubkit import check_listing_limits as limits
from pubkit import check_listing_style as style
from pubkit import check_listing_targets as offered
from pubkit.listing_subject import ListingEvaluator

EVALUATORS: Mapping[str, ListingEvaluator] = MappingProxyType(
    {
        "listing.title_limit": limits.title_limit,
        "listing.description_bytes": limits.description_bytes,
        "listing.tags_limit": limits.tags_limit,
        "listing.caption_limit": limits.caption_limit,
        "listing.hashtags": limits.hashtags,
        "listing.chapters": limits.chapters,
        "listing.ai_toggles": offered.ai_toggles,
        "listing.targets": offered.targets,
        "listing.engagement_bait": style.engagement_bait,
        "listing.ai_tone": style.ai_tone,
        "listing.clickbait": style.clickbait,
        "listing.stray_latin": style.stray_latin,
        "listing.series_sameness": style.series_sameness,
        "listing.grounding": facts.grounding,
        "listing.call_to_action": facts.call_to_action,
    }
)
