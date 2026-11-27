"""PKG-022: the brand kit gives a logo for a logo overlay, in formats the renderers read."""

from __future__ import annotations

import pytest
from dramakit.package_brand_kit import brand_kit
from fixtures_package import MakeSubject
from issue_docs import one, paths, skipped

KIT = {"name": "Harbour Cafe", "logo": "brand/logo.png", "font": "brand/sign.otf"}
LOGO_OVERLAY = {
    "id": "mark",
    "kind": "logo",
    "shot_id": "s01",
    "logo": {"brand": True, "position": "top_right", "size": 0.12},
}


def branded(**kit: object) -> dict[str, object]:
    return {"brief.brand": {**KIT, **kit}}


class TestAKitThatHolds:
    def test_a_logo_overlay_with_a_png_and_an_otf_passes(self, make_subject: MakeSubject) -> None:
        assert brand_kit(make_subject({**branded(), "overlays": [LOGO_OVERLAY]})) == []

    @pytest.mark.parametrize("logo", ["brand/LOGO.PNG", "brand/mark.svg", "brand/mark.webp"])
    def test_a_picture_of_any_read_kind_passes(self, make_subject: MakeSubject, logo: str) -> None:
        assert brand_kit(make_subject(branded(logo=logo))) == []


class TestAKitThatBreaks:
    def test_a_logo_overlay_without_a_brand_is_named_at_the_overlay(
        self, make_subject: MakeSubject
    ) -> None:
        issues = brand_kit(make_subject({"overlays": [LOGO_OVERLAY]}))

        assert paths(issues) == ["overlays[0].logo"]

    def test_a_brand_without_a_logo_file_cannot_show_its_logo(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"brief.brand": {"name": "Harbour Cafe"}, "overlays": [LOGO_OVERLAY]}

        assert paths(brand_kit(make_subject(edits))) == ["overlays[0].logo"]

    def test_a_logo_in_a_document_format_is_named(self, make_subject: MakeSubject) -> None:
        issue = one(brand_kit(make_subject(branded(logo="brand/logo.pdf"))))

        assert issue.path == "brief.brand.logo"
        assert issue.message.startswith("The brand's logo 'brand/logo.pdf' is not a picture")

    def test_a_web_font_is_named(self, make_subject: MakeSubject) -> None:
        assert paths(brand_kit(make_subject(branded(font="brand/sign.woff2")))) == [
            "brief.brand.font"
        ]


class TestNoBrand:
    def test_a_piece_without_a_brand_or_its_logo_is_skipped(
        self, make_subject: MakeSubject
    ) -> None:
        assert skipped(lambda: brand_kit(make_subject())) == (
            "the brief names no brand and no overlay shows the brand's logo"
        )


class TestTheClearZone:
    def test_a_clear_zone_around_a_logo_passes(self, make_subject: MakeSubject) -> None:
        assert brand_kit(make_subject(branded(clear_zone=0.5))) == []

    def test_a_clear_zone_of_nothing_passes(self, make_subject: MakeSubject) -> None:
        assert brand_kit(make_subject(branded(clear_zone=0))) == []

    def test_a_clear_zone_with_no_logo_is_a_fault_at_the_zone(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {"brief.brand": {"name": "Harbour Cafe", "clear_zone": 0.5}}

        issue = one(brand_kit(make_subject(edits)))

        assert issue.path == "brief.brand.clear_zone"
        assert "no logo file" in issue.message
