"""The targets of a listing against the delivered cuts, and the labels of generated content."""

from __future__ import annotations

import pytest
from listing_check_docs import RunCheck, make_listing_subject, paths, run_check, worst
from listing_docs import make_listing, make_listing_document
from pubkit.errors import Unavailable
from pubkit.findings import Severity
from pubkit.listing_cuts import CutShape

__all__ = ["make_listing", "make_listing_document", "make_listing_subject", "run_check"]

WIDE = CutShape("wide.mp4", 1920, 1080, 90.0)
TALL = CutShape("tall.mp4", 1080, 1920, 45.0)


class TestAiToggles:
    @pytest.mark.parametrize(
        "path",
        [
            "targets.youtube_video.ai_use",
            "targets.youtube_short.ai_use",
            "targets.instagram_reel.ai_info",
            "targets.tiktok.is_aigc",
        ],
    )
    def test_a_label_that_is_off_is_found_where_it_stands(
        self, run_check: RunCheck, path: str
    ) -> None:
        assert paths(run_check("listing.ai_toggles", {path: False}, whole=True)) == [path]

    def test_labels_that_are_on_pass(self, run_check: RunCheck) -> None:
        assert run_check("listing.ai_toggles", whole=True) == []


class TestTargets:
    def test_a_text_for_a_target_no_cut_calls_for_is_found(self, run_check: RunCheck) -> None:
        issues = run_check("listing.targets", whole=True, cuts=[TALL])

        assert paths(issues) == ["targets.youtube_video"]
        assert worst(issues) == [None]

    def test_a_cut_that_calls_for_a_target_with_no_text_is_a_warning(
        self, run_check: RunCheck
    ) -> None:
        issues = run_check("listing.targets", cuts=[WIDE, TALL])

        assert paths(issues) == ["targets"]
        assert "youtube_video" in issues[0].message
        assert worst(issues) == [Severity.WARNING]

    def test_a_listing_that_follows_the_cuts_passes(self, run_check: RunCheck) -> None:
        assert run_check("listing.targets", whole=True, cuts=[WIDE, TALL]) == []

    def test_without_a_named_cut_the_check_cannot_run(self, run_check: RunCheck) -> None:
        with pytest.raises(Unavailable, match="no delivered cut"):
            run_check("listing.targets")
