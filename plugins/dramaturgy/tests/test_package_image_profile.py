"""CHR-021: a package with an asset to generate names an image profile that the plugin ships."""

from __future__ import annotations

import pytest
from bare_docs import BARE
from dramakit.findings import FixKind
from dramakit.package_image_profile import image_profile
from issue_docs import one, skipped
from package_docs import MakeSubject

NO_PLATE = "no asset of the package is to be generated"

# What a brief that does not name a usable image profile gets told: the value, the whole message.
UNUSABLE = [
    pytest.param(
        "nope@1",
        "There is no image profile 'nope'; the image profiles are "
        "['nano-banana-2.1@1', 'nano-banana-pro@1'].",
        id="a profile the plugin lacks",
    ),
    pytest.param(
        "nano-banana-pro@9",
        "The image profile nano-banana-pro is at revision 1, not 9.",
        id="a revision the plugin lacks",
    ),
    pytest.param(
        "nano-banana-pro",
        "The image profile 'nano-banana-pro' is not written as a name, @ and a revision number.",
        id="no revision",
    ),
    pytest.param(
        "  ",
        "The image profile '  ' is not written as a name, @ and a revision number.",
        id="blanks",
    ),
]


class TestAnImageProfileThatDraws:
    def test_the_harbour_example_names_the_profile_that_draws_its_plates(
        self, make_subject: MakeSubject
    ) -> None:
        assert image_profile(make_subject()) == []

    def test_the_kitchen_example_generates_no_plate_and_is_skipped_not_passed(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: image_profile(make_subject(base="kitchen"))) == NO_PLATE

    def test_a_package_with_no_asset_is_skipped_too(self, make_subject: MakeSubject) -> None:
        assert skipped(lambda: image_profile(make_subject(BARE))) == NO_PLATE

    def test_a_supplied_asset_needs_no_profile(self, make_subject: MakeSubject) -> None:
        subject = make_subject(
            {
                "assets": lambda old: [{**old[0], "source": "user", "file": "a.png"}],
                "brief.image_profile": None,
            }
        )

        assert skipped(lambda: image_profile(subject)) == NO_PLATE


class TestNoImageProfile:
    def test_it_is_a_finding_at_the_image_profile(self, make_subject: MakeSubject) -> None:
        issue = one(image_profile(make_subject({"brief.image_profile": None})))

        assert (issue.path, issue.message) == (
            "brief.image_profile",
            "The brief names no image profile, "
            "and a package with assets to generate must name one.",
        )

    def test_the_quote_counts_the_assets_and_the_fix_names_what_the_plugin_ships(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(image_profile(make_subject({"brief.image_profile": None})))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "brief.image_profile is not set, and assets[] holds 2 assets with source generate",
            FixKind.CREATIVE,
            "Set brief.image_profile to one the plugin ships: "
            "nano-banana-2.1@1, nano-banana-pro@1.",
        )

    def test_one_asset_is_counted_in_the_singular(self, make_subject: MakeSubject) -> None:
        subject = make_subject({"assets": lambda old: old[:1], "brief.image_profile": None})

        assert one(image_profile(subject)).quote.endswith("holds 1 asset with source generate")


class TestAnImageProfileThatCannotBeUsed:
    @pytest.mark.parametrize(("named", "message"), UNUSABLE)
    def test_it_is_a_finding_at_the_image_profile_with_the_reason(
        self, make_subject: MakeSubject, named: str, message: str
    ) -> None:
        issue = one(image_profile(make_subject({"brief.image_profile": named})))

        assert (issue.path, issue.message) == ("brief.image_profile", message)

    def test_the_quote_gives_the_value_and_the_fix_names_what_the_plugin_ships(
        self, make_subject: MakeSubject
    ) -> None:
        issue = one(image_profile(make_subject({"brief.image_profile": "nope@1"})))

        assert (issue.quote, issue.fix_kind, issue.suggested_fix) == (
            "brief.image_profile is 'nope@1', and there is no image profile 'nope'; "
            "the image profiles are ['nano-banana-2.1@1', 'nano-banana-pro@1']",
            FixKind.CREATIVE,
            "Set brief.image_profile to one the plugin ships: "
            "nano-banana-2.1@1, nano-banana-pro@1.",
        )
