"""A logo or a title template of the series library on a manifest cue: file, hash and place come
from the bible the brief names."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from dramakit.contract_schema import bundled_contract
from dramakit.export_model import Export
from dramakit.export_refs import Folders
from dramakit.series_write import bible_text
from export_docs import (
    IN_A_SERIES,
    SERIES_BIBLE,
    Json,
    MakeSubject,
    entry,
    left_out_paths,
    manifest_of,
    problem_lines,
)
from fixtures_export import beside as beside  # the fixture
from fixtures_export import pack as pack  # the fixture
from series_docs import example_bible

KITCHEN = "kitchen"
LOGO_SHA = example_bible("fiction")["library"]["graphics"][0]["sha256"]
TITLE_SHA = example_bible("fiction")["library"]["graphics"][1]["sha256"]
LOGO: Json = {"library_id": "ferry-logo", "position": "bottom_right", "size": 0.2}


def overlay(**more: object) -> Json:
    return {"id": "mark", "kind": "logo", "shot_id": "f01", "logo": LOGO, **more}


def with_overlays(*overlays: Json) -> Json:
    return {**IN_A_SERIES, "overlays": list(overlays)}


@pytest.fixture
def series_pack(pack: Path) -> Path:
    path = pack / SERIES_BIBLE
    path.parent.mkdir()
    path.write_text(bible_text(example_bible("fiction")), encoding="utf-8")
    return pack


def exported(make_subject: MakeSubject, edits: Json, folders: Folders | None) -> Export:
    return manifest_of(make_subject, edits, base=KITCHEN, folders=folders)


def cue_of(export: Export, cue_id: str) -> Json:
    return entry(export, "cues", "cue_id", cue_id)


class TestALogo:
    def test_a_logo_cue_has_no_text_and_the_file_hash_place_and_fade_of_the_overlay(
        self, make_subject: MakeSubject, series_pack: Path, beside: Folders
    ) -> None:
        fade = {"fade": {"in_s": 0.4, "out_s": 0.25}}
        edits = with_overlays(overlay(logo={**LOGO, **fade}))

        export = exported(make_subject, edits, beside)

        assert export.problems == ()
        assert cue_of(export, "mark") == {
            "cue_id": "mark",
            "kind": "logo",
            "shot_id": "f01",
            "logo": {
                "file": "library/graphics/ferry-logo.png",
                "sha256": LOGO_SHA,
                "position": "bottom_right",
                "size": 0.2,
                "fade": {"in_s": 0.4, "out_s": 0.25},
            },
            "start_s": 0,
            "end_s": 5,
            "timing_source": "shot",
        }
        assert bundled_contract("assembly-manifest").validate(export.document) == []

    def test_a_logo_that_does_not_fade_has_no_fade_block(
        self, make_subject: MakeSubject, series_pack: Path, beside: Folders
    ) -> None:
        export = exported(make_subject, with_overlays(overlay()), beside)

        assert "fade" not in cue_of(export, "mark")["logo"]

    def test_a_logo_may_fade_on_one_side_only(
        self, make_subject: MakeSubject, series_pack: Path, beside: Folders
    ) -> None:
        edits = with_overlays(overlay(logo={**LOGO, "fade": {"out_s": 1}}))

        export = exported(make_subject, edits, beside)

        assert cue_of(export, "mark")["logo"]["fade"] == {"out_s": 1}

    def test_a_name_that_is_a_title_template_is_no_logo(
        self, make_subject: MakeSubject, series_pack: Path, beside: Folders
    ) -> None:
        edits = with_overlays(overlay(logo={**LOGO, "library_id": "ferry-title"}))

        export = exported(make_subject, edits, beside)

        assert problem_lines(export) == [
            "overlays[0]: 'ferry-title' is a library title template, not a logo"
        ]

    def test_a_name_the_library_does_not_hold_is_a_problem(
        self, make_subject: MakeSubject, series_pack: Path, beside: Folders
    ) -> None:
        edits = with_overlays(overlay(logo={**LOGO, "library_id": "gone"}))

        export = exported(make_subject, edits, beside)

        assert problem_lines(export) == ["overlays[0]: the series library has no logo 'gone'"]


TEMPLATE: Json = {"library_id": "ferry-title", "fields": {"place": "The quay"}}


class TestATitleTemplate:
    def title(self, **more: object) -> Json:
        return {"id": "head", "kind": "title", "shot_id": "f01", "text": "Last ferry", **more}

    def test_a_title_cue_keeps_its_text_and_names_the_template_with_its_other_slots(
        self, make_subject: MakeSubject, series_pack: Path, beside: Folders
    ) -> None:
        edits = with_overlays(self.title(template=TEMPLATE))

        export = exported(make_subject, edits, beside)

        assert export.problems == ()
        cue = cue_of(export, "head")
        assert cue["text"] == "Last ferry"
        assert cue["template"] == {
            "file": "library/graphics/ferry-title.setting",
            "sha256": TITLE_SHA,
            "fields": {"place": "The quay"},
        }
        assert bundled_contract("assembly-manifest").validate(export.document) == []

    def test_a_template_filled_by_the_first_slot_alone_has_no_fields(
        self, make_subject: MakeSubject, series_pack: Path, beside: Folders
    ) -> None:
        edits = with_overlays(self.title(template={"library_id": "ferry-title"}))

        export = exported(make_subject, edits, beside)

        assert "fields" not in cue_of(export, "head")["template"]

    def test_the_first_slot_takes_the_text_so_it_is_no_field(
        self, make_subject: MakeSubject, series_pack: Path, beside: Folders
    ) -> None:
        template = {**TEMPLATE, "fields": {"headline": "twice"}}

        export = exported(make_subject, with_overlays(self.title(template=template)), beside)

        assert problem_lines(export) == [
            "overlays[0]: the title template 'ferry-title' has no slot headline after its "
            "first; its slots: headline, place"
        ]


BRAND_LOGO: Json = {"brand": True, "position": "top_right", "size": 0.12}


def with_brand(**brand: object) -> Json:
    brief_brand = {"name": "Harbour Cafe", **brand}
    return {"brief.brand": brief_brand, "overlays": [overlay(logo=BRAND_LOGO)]}


class TestTheBrandLogo:
    """A brand logo comes from the brief's own file, so a package of no series can show one."""

    def test_the_cue_has_the_file_and_hash_of_the_brief_s_logo(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        (pack / "brand").mkdir()
        (pack / "brand" / "logo.png").write_bytes(b"logo")

        export = exported(make_subject, with_brand(logo="brand/logo.png"), beside)

        assert export.problems == ()
        assert cue_of(export, "mark")["logo"] == {
            "file": "brand/logo.png",
            "sha256": hashlib.sha256(b"logo").hexdigest(),
            "position": "top_right",
            "size": 0.12,
        }

    def test_a_brand_without_a_logo_file_is_a_problem(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, with_brand(), beside)

        assert problem_lines(export) == [
            "overlays[0]: shows the brand's logo, and the brief's brand gives no logo file"
        ]

    def test_without_a_package_folder_the_cue_is_left_out(self, make_subject: MakeSubject) -> None:
        export = exported(make_subject, with_brand(logo="brand/logo.png"), None)

        assert left_out_paths(export) == ["brief.brand.logo", "overlays[0]"]
        assert export.problems == ()


class TestWithoutTheBible:
    def test_without_a_package_folder_the_cue_is_left_out(self, make_subject: MakeSubject) -> None:
        export = exported(make_subject, with_overlays(overlay()), None)

        assert left_out_paths(export) == ["brief.series.bible", "overlays[0]"]
        assert export.problems == ()
        assert "cues" not in export.document

    def test_an_overlay_that_names_a_library_item_in_a_package_of_no_series_is_a_problem(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, {"overlays": [overlay()]}, beside)

        assert problem_lines(export) == [
            "overlays[0]: names a library item, and the brief names no series"
        ]

    def test_an_overlay_of_plain_text_needs_no_bible(
        self, make_subject: MakeSubject, beside: Folders
    ) -> None:
        export = exported(make_subject, {}, beside)

        assert export.problems == ()
        assert "logo" not in cue_of(export, "end_card")
