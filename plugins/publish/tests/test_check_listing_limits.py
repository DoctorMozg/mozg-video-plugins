"""The platform limits of a listing: title, description, tags, caption, hashtags and chapters."""

from __future__ import annotations

import pytest
from listing_check_docs import RunCheck, make_listing_subject, paths, run_check, worst
from listing_docs import make_listing, make_listing_document
from pubkit.findings import Severity
from pubkit.listing_cuts import CutShape, SceneStart

__all__ = ["make_listing", "make_listing_document", "make_listing_subject", "run_check"]

VIDEO = "targets.youtube_video"
SHORT = "targets.youtube_short"
REEL = "targets.instagram_reel"
TIKTOK = "targets.tiktok"


class TestTitleLimit:
    def test_a_title_of_a_hundred_characters_passes(self, run_check: RunCheck) -> None:
        assert run_check("listing.title_limit", {f"{SHORT}.title": "a" * 100}) == []

    def test_one_character_more_is_found_at_the_title(self, run_check: RunCheck) -> None:
        issues = run_check("listing.title_limit", {f"{SHORT}.title": "a" * 101})

        assert paths(issues) == [f"{SHORT}.title"]
        assert "101" in issues[0].message

    def test_the_limit_counts_characters_not_bytes(self, run_check: RunCheck) -> None:
        assert run_check("listing.title_limit", {f"{SHORT}.title": "я" * 100}) == []

    @pytest.mark.parametrize("mark", ["<", ">"])
    def test_an_angle_bracket_is_found(self, run_check: RunCheck, mark: str) -> None:
        issues = run_check("listing.title_limit", {f"{SHORT}.title": f"Harbour {mark} mist"})

        assert paths(issues) == [f"{SHORT}.title"]

    def test_each_title_of_the_long_video_is_held_to_it(self, run_check: RunCheck) -> None:
        edits = {f"{VIDEO}.titles": ["fine", "b" * 101]}

        assert paths(run_check("listing.title_limit", edits, whole=True)) == [f"{VIDEO}.titles[1]"]

    def test_more_than_three_titles_are_found(self, run_check: RunCheck) -> None:
        edits = {f"{VIDEO}.titles": ["one", "two", "three", "four"]}

        issues = run_check("listing.title_limit", edits, whole=True)

        assert paths(issues) == [f"{VIDEO}.titles"]


class TestDescriptionBytes:
    @pytest.mark.parametrize("target", [VIDEO, SHORT])
    def test_five_thousand_bytes_pass(self, run_check: RunCheck, target: str) -> None:
        edits = {f"{target}.description": "a" * 5000}

        assert run_check("listing.description_bytes", edits, whole=True) == []

    @pytest.mark.parametrize("target", [VIDEO, SHORT])
    def test_one_byte_more_is_found(self, run_check: RunCheck, target: str) -> None:
        edits = {f"{target}.description": "a" * 5001}

        issues = run_check("listing.description_bytes", edits, whole=True)

        assert paths(issues) == [f"{target}.description"]
        assert "5001 bytes" in issues[0].message

    def test_cyrillic_counts_two_bytes_a_letter(self, run_check: RunCheck) -> None:
        within = {f"{SHORT}.description": "я" * 2500}
        over = {f"{SHORT}.description": "я" * 2501}

        assert run_check("listing.description_bytes", within) == []
        assert paths(run_check("listing.description_bytes", over)) == [f"{SHORT}.description"]


class TestTagsLimit:
    def test_tags_within_five_hundred_characters_pass(self, run_check: RunCheck) -> None:
        assert run_check("listing.tags_limit", {f"{VIDEO}.tags": ["a" * 500]}, whole=True) == []

    def test_commas_between_tags_count(self, run_check: RunCheck) -> None:
        edits = {f"{VIDEO}.tags": ["a" * 250, "b" * 250]}

        assert paths(run_check("listing.tags_limit", edits, whole=True)) == [f"{VIDEO}.tags"]

    def test_quotes_around_a_tag_with_a_space_count(self, run_check: RunCheck) -> None:
        within = {f"{VIDEO}.tags": ["a" * 498]}
        over = {f"{VIDEO}.tags": ["a" * 249 + " " + "b" * 249]}

        assert run_check("listing.tags_limit", within, whole=True) == []
        assert paths(run_check("listing.tags_limit", over, whole=True)) == [f"{VIDEO}.tags"]

    def test_a_listing_without_tags_has_nothing_to_check(self, run_check: RunCheck) -> None:
        assert run_check("listing.tags_limit") == []

    def test_the_tags_of_a_short_are_held_to_the_limit_too(self, run_check: RunCheck) -> None:
        within = {f"{SHORT}.tags": ["a" * 500]}
        over = {f"{SHORT}.tags": ["a" * 250, "b" * 250]}

        assert run_check("listing.tags_limit", within) == []
        assert paths(run_check("listing.tags_limit", over)) == [f"{SHORT}.tags"]

    def test_each_target_is_counted_on_its_own(self, run_check: RunCheck) -> None:
        edits = {f"{SHORT}.tags": ["a" * 400], f"{VIDEO}.tags": ["b" * 400]}

        assert run_check("listing.tags_limit", edits, whole=True) == []


class TestCaptionLimit:
    @pytest.mark.parametrize("path", [f"{REEL}.caption", f"{TIKTOK}.caption"])
    def test_the_limit_is_two_thousand_two_hundred_characters(
        self, run_check: RunCheck, path: str
    ) -> None:
        assert run_check("listing.caption_limit", {path: "a" * 2200}) == []
        assert paths(run_check("listing.caption_limit", {path: "a" * 2201})) == [path]


class TestHashtags:
    def test_actual_reel_tags_count_even_when_undeclared(self, run_check: RunCheck) -> None:
        edits = {f"{REEL}.caption": "#artist #b #c #d #e #e", f"{REEL}.hashtags": ["#art"]}
        issues = run_check("listing.hashtags", edits)
        assert any(issue.at_most is None and "6 hashtags" in issue.message for issue in issues)
        assert f"{REEL}.hashtags[0]" in paths(issues)
        assert any("#artist" in issue.quote for issue in issues)

    def test_title_tags_are_complete_unicode_tokens(self, run_check: RunCheck) -> None:
        edits = {
            f"{SHORT}.title": "At #海!",
            f"{SHORT}.description": "#sea, #sky.",
            f"{SHORT}.hashtags": ["#海", "#Sea", "#sky"],
        }
        assert run_check("listing.hashtags", edits) == []

    def test_each_title_is_counted_separately(self, run_check: RunCheck) -> None:
        edits = {f"{VIDEO}.titles": ["#harbour #morning", "#shortfilm #morning"]}
        assert run_check("listing.hashtags", edits, whole=True) == []
        edits[f"{VIDEO}.titles"][1] = "#extra"
        assert run_check("listing.hashtags", edits, whole=True)

    def tags(self, count: int) -> dict[str, object]:
        chosen = [f"#tag{n}" for n in range(count)]
        return {"hashtags": chosen, "text": " ".join(chosen)}

    def test_three_to_five_in_the_text_pass_everywhere(self, run_check: RunCheck) -> None:
        assert run_check("listing.hashtags", whole=True) == []

    @pytest.mark.parametrize(
        ("count", "cap"), [(2, Severity.WARNING), (6, Severity.WARNING), (61, None)]
    )
    def test_the_youtube_count_is_three_to_five_and_sixty_one_voids_them_all(
        self, run_check: RunCheck, count: int, cap: Severity | None
    ) -> None:
        made = self.tags(count)
        edits = {f"{SHORT}.hashtags": made["hashtags"], f"{SHORT}.description": made["text"]}

        issues = run_check("listing.hashtags", edits)

        assert paths(issues) == [f"{SHORT}.hashtags"]
        assert worst(issues) == [cap]

    def test_sixty_hashtags_do_not_void_them(self, run_check: RunCheck) -> None:
        made = self.tags(60)
        edits = {f"{SHORT}.hashtags": made["hashtags"], f"{SHORT}.description": made["text"]}

        assert worst(run_check("listing.hashtags", edits)) == [Severity.WARNING]

    def test_a_reel_with_six_is_over_the_ceiling(self, run_check: RunCheck) -> None:
        made = self.tags(6)
        edits = {f"{REEL}.hashtags": made["hashtags"], f"{REEL}.caption": made["text"]}

        issues = run_check("listing.hashtags", edits)

        assert (paths(issues), worst(issues)) == ([f"{REEL}.hashtags"], [None])

    def test_a_tiktok_with_two_is_short_of_three(self, run_check: RunCheck) -> None:
        made = self.tags(2)
        edits = {f"{TIKTOK}.hashtags": made["hashtags"], f"{TIKTOK}.caption": made["text"]}

        assert worst(run_check("listing.hashtags", edits)) == [Severity.WARNING]

    def test_a_hashtag_missing_from_the_text_is_found(self, run_check: RunCheck) -> None:
        edits = {f"{REEL}.hashtags": ["#harbour", "#morning", "#shortfilm", "#unwritten"]}

        issues = run_check("listing.hashtags", edits)

        assert paths(issues) == [f"{REEL}.hashtags[3]"]


class TestChapters:
    CUT = CutShape(
        "bound.json",
        1920,
        1080,
        40.0,
        (SceneStart("sc1", 0.0), SceneStart("sc2", 12.0), SceneStart("sc3", 24.0)),
    )

    @pytest.mark.parametrize("order", [(2, 1, 0), (0, 1, 1, 2), (0, 1, 2, 3), (0, 1, 2)])
    def test_timestamp_lines_follow_the_declared_order(
        self, run_check: RunCheck, order: tuple[int, ...]
    ) -> None:
        lines = [
            "00:00 The pier at dawn",
            "00:12 The boat leaves",
            "00:24 Open water",
            "00:34 Extra",
        ]
        description = "\nInterlude\n".join(lines[index] for index in order)
        edits = {f"{VIDEO}.description": description}
        issues = run_check("listing.chapters", edits, whole=True)
        assert paths(issues) == ([] if order == (0, 1, 2) else [f"{VIDEO}.description"])

    def test_the_example_chapters_pass(self, run_check: RunCheck) -> None:
        assert run_check("listing.chapters", whole=True) == []

    def test_a_listing_without_a_long_video_has_none(self, run_check: RunCheck) -> None:
        assert run_check("listing.chapters") == []

    def test_the_first_chapter_starts_at_zero(self, run_check: RunCheck) -> None:
        edits = {f"{VIDEO}.chapters[0].at_s": 2}

        assert f"{VIDEO}.chapters[0].at_s" in paths(
            run_check("listing.chapters", edits, whole=True)
        )

    def test_fewer_than_three_are_found(self, run_check: RunCheck) -> None:
        edits = {
            f"{VIDEO}.chapters": [
                {"at_s": 0, "title": "The pier at dawn"},
                {"at_s": 8, "title": "The boat leaves"},
            ]
        }

        assert f"{VIDEO}.chapters" in paths(run_check("listing.chapters", edits, whole=True))

    def test_a_chapter_must_start_after_the_one_before(self, run_check: RunCheck) -> None:
        edits = {f"{VIDEO}.chapters[2].at_s": 8}

        assert f"{VIDEO}.chapters[2].at_s" in paths(
            run_check("listing.chapters", edits, whole=True)
        )

    def test_a_chapter_shorter_than_ten_seconds_is_found(self, run_check: RunCheck) -> None:
        edits = {f"{VIDEO}.chapters[1].at_s": 4}

        assert f"{VIDEO}.chapters[1].at_s" in paths(
            run_check("listing.chapters", edits, whole=True)
        )

    def test_the_last_chapter_runs_to_the_end_of_the_cut(self, run_check: RunCheck) -> None:
        short = CutShape("c.mp4", 1920, 1080, 30.0)

        issues = run_check("listing.chapters", whole=True, cuts=[short])

        assert paths(issues) == [f"{VIDEO}.chapters[2].at_s"]

    def test_the_description_lists_each_chapter_with_its_time(self, run_check: RunCheck) -> None:
        edits = {f"{VIDEO}.description": "A harbour at dawn.\n\n00:00 The pier at dawn"}

        assert f"{VIDEO}.description" in paths(run_check("listing.chapters", edits, whole=True))

    def test_a_start_that_is_no_scene_start_of_the_cut_is_found(self, run_check: RunCheck) -> None:
        edits = {
            f"{VIDEO}.chapters[1].at_s": 14,
            f"{VIDEO}.description": (
                "A harbour.\n\n00:00 The pier at dawn\n00:14 The boat leaves\n00:24 Open water"
            ),
        }

        issues = run_check("listing.chapters", edits, whole=True, cuts=[self.CUT])

        assert paths(issues) == [f"{VIDEO}.chapters[1].at_s"]
        assert worst(issues) == [Severity.WARNING]
