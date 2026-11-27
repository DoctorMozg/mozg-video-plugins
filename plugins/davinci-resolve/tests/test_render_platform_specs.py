"""The content of the platform specs files: rows, notes, zones, gate, sources and refusals."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest
from dvrkit.platform_specs import GATE_IDS, PLATFORMS, PlatformPreset, PlatformSpecs
from dvrkit.spec_rows import Row
from platform_docs import (
    GATE_FIELDS,
    VERIFIED_ON,
    load,
    make_doc,
    make_gate,
    make_row,
    make_zone,
    with_zones,
)
from platform_render import (
    MAIN,
    MARKER,
    PLAIN_NOTES,
    QUOTED_NOTES,
    Digest,
    Files,
    PlatformDigest,
    Script,
    cells,
    digest_of,
    files_of,
    loaded_script,
    notes,
    platform_digest_of,
    preset_doc,
    section,
    table,
    table_blocks,
    zones_doc,
)

ELLIPSIS = chr(0x2026)


@pytest.fixture(scope="module")
def script() -> Iterator[Script]:
    with loaded_script() as loaded:
        yield loaded


@pytest.fixture(scope="module")
def files(script: Script) -> Files:
    return files_of(script)


@pytest.fixture(scope="module")
def digest(script: Script) -> Digest:
    return digest_of(script)


@pytest.fixture(scope="module")
def platform(script: Script) -> PlatformDigest:
    return platform_digest_of(script)


class TestRowTables:
    def test_the_columns_are_field_value_source_and_confidence(
        self, platform: PlatformDigest
    ) -> None:
        result = table(platform(make_doc(), "instagram_reels"), "Rows")

        assert result.header == ["Field", "Value", "Source", "Conf."]

    def test_a_row_shows_what_the_page_stated(self, platform: PlatformDigest) -> None:
        doc = preset_doc(make_row("fps_range", source_id="S5", confidence="m"))

        rows = table(platform(doc, "instagram_reels"), "Rows").rows

        assert rows == [["fps_range", "`1 to 9 fps`", "S5", "m"]]

    def test_rows_follow_the_catalog_and_then_the_source_number(
        self, platform: PlatformDigest
    ) -> None:
        rows = [
            make_row("fps_range", source_id="S10"),
            make_row("closed_gop", source_id="S3"),
            make_row("fps_range", source_id="S3"),
            make_row("fps_range", source_id="S9"),
        ]

        result = table(platform(preset_doc(*rows), "instagram_reels"), "Rows")

        assert [(row[0], row[2]) for row in result.rows] == [
            ("closed_gop", "S3"),
            ("fps_range", "S3"),
            ("fps_range", "S9"),
            ("fps_range", "S10"),
        ]

    def test_every_platform_gets_its_own_table(self, platform: PlatformDigest) -> None:
        doc = make_doc()
        doc["platforms"]["linkedin"] = [make_row("file_size_min", source_id="S23")]

        linkedin = table(platform(doc, "linkedin"), "Rows").rows
        tiktok = table(platform(doc, "tiktok"), "Rows").rows

        assert [row[0] for row in linkedin] == ["file_size_min"]
        assert [row[0] for row in tiktok] == ["closed_gop", "fps_range"]

    def test_the_master_recipe_is_a_table_too(self, digest: Digest) -> None:
        result = table(digest(make_doc()), "Master recipe")

        assert result.rows == [["container_formats", "`mp4`", "S30", "h"]]

    def test_a_pipe_in_a_value_is_escaped_so_that_the_row_keeps_its_cells(
        self, platform: PlatformDigest
    ) -> None:
        text = platform(preset_doc(make_row("video_profile", value="a|b")), "instagram_reels")

        line = table(text, "Rows").lines[2]

        assert "`a\\|b`" in line
        assert cells(line) == ["video_profile", "`a|b`", "S3", "h"]

    def test_a_row_kept_from_the_report_carries_the_marker(self, platform: PlatformDigest) -> None:
        rows = [
            make_row("fps_range", evidence="report", source_id="S1"),
            make_row("closed_gop", source_id="S3"),
        ]

        result = table(platform(preset_doc(*rows), "instagram_reels"), "Rows")

        assert [row[2] for row in result.rows] == ["S3", f"S1 {MARKER}"]


class TestNotes:
    def test_a_note_is_listed_under_the_key_of_its_row(self, platform: PlatformDigest) -> None:
        rows = [make_row("fps_range", source_id="S5", note="Ads guide.")]

        found = notes(platform(preset_doc(*rows), "instagram_reels"), "Rows")

        assert found == {"fps_range[S5]": "Ads guide."}

    def test_the_notes_of_the_master_recipe_are_in_the_main_file(self, digest: Digest) -> None:
        row = make_row("container_formats", value=["mp4"], source_id="S30", note="Master note.")

        assert notes(digest(make_doc(delivery=[row])), "Master recipe") == {
            "container_formats[S30]": "Master note."
        }

    def test_rows_without_a_note_add_no_list(
        self, digest: Digest, platform: PlatformDigest
    ) -> None:
        assert "Notes:" not in section(digest(make_doc()), "Master recipe")
        assert "Notes:" not in section(platform(make_doc(), "tiktok"), "Rows")

    def test_notes_follow_the_order_of_the_rows(self, platform: PlatformDigest) -> None:
        rows = [
            make_row("fps_range", note="Later in the catalog."),
            make_row("closed_gop", note="Earlier in the catalog."),
        ]

        found = notes(platform(preset_doc(*rows), "instagram_reels"), "Rows")

        assert list(found) == ["closed_gop[S3]", "fps_range[S3]"]

    @pytest.mark.parametrize("note", PLAIN_NOTES)
    def test_a_note_that_the_formatter_leaves_alone_stays_plain(
        self, platform: PlatformDigest, note: str
    ) -> None:
        text = platform(preset_doc(make_row("fps_range", note=note)), "instagram_reels")

        assert notes(text, "Rows") == {"fps_range[S3]": note}

    @pytest.mark.parametrize("note", QUOTED_NOTES)
    def test_a_note_that_the_formatter_would_change_is_quoted_as_code(
        self, platform: PlatformDigest, note: str
    ) -> None:
        text = platform(preset_doc(make_row("fps_range", note=note)), "instagram_reels")

        assert notes(text, "Rows") == {"fps_range[S3]": f"`{note}`"}


class TestUnverifiedFields:
    def test_gate_fields_without_a_row_are_listed_in_gate_order(
        self, platform: PlatformDigest
    ) -> None:
        lines = section(platform(make_doc(), "instagram_reels"), "Rows")

        assert (
            "UNVERIFIED, no row for these gate fields: container_formats, moov_first, "
            "video_codecs, size, keyframe_gap_s, color_range, audio_codecs, "
            "loudness_target_lufs, file_size_max." in lines
        )

    def test_a_field_that_two_rules_name_is_listed_once(self, platform: PlatformDigest) -> None:
        gate = make_gate()
        gate[1]["fields"].append("moov_first")

        lines = section(platform(make_doc(qa_gate=gate), "instagram_reels"), "Rows")

        line = next(line for line in lines if line.startswith("UNVERIFIED"))
        assert line.count("moov_first") == 1

    def test_a_platform_with_a_row_for_every_gate_field_has_no_such_line(
        self, platform: PlatformDigest
    ) -> None:
        names = dict.fromkeys(name for fields in GATE_FIELDS.values() for name in fields)
        text = platform(preset_doc(*[make_row(name) for name in names]), "instagram_reels")

        assert not [line for line in section(text, "Rows") if "UNVERIFIED" in line]

    def test_the_master_recipe_is_not_held_to_the_gate(self, digest: Digest) -> None:
        assert "UNVERIFIED" not in "\n".join(section(digest(make_doc()), "Master recipe"))


class TestSafeZones:
    def test_each_zone_is_listed_with_the_platforms_it_covers(self, digest: Digest) -> None:
        lines = section(digest(zones_doc()), "Safe zones")

        assert "- `zone_a`: instagram_reels, facebook_reels" in lines
        assert "- `zone_b`: tiktok" in lines
        assert lines.index("- `zone_a`: instagram_reels, facebook_reels") < lines.index(
            "- `zone_b`: tiktok"
        )

    def test_platforms_without_a_zone_are_named(self, digest: Digest) -> None:
        lines = section(digest(make_doc()), "Safe zones")

        assert (
            "No page states a zone for: facebook_reels, tiktok, youtube_shorts, x, linkedin."
            in lines
        )

    def test_nothing_is_said_when_every_platform_has_a_zone(self, digest: Digest) -> None:
        doc = with_zones(everything=make_zone(PLATFORMS))

        assert "No page states" not in "\n".join(section(digest(doc), "Safe zones"))

    def test_the_main_file_holds_no_zone_rows(self, digest: Digest) -> None:
        text = digest(zones_doc())

        assert not [line for line in text.splitlines() if line.startswith("| Zone")]
        assert "Notes:" not in section(text, "Safe zones")

    def test_the_universal_zone_is_the_widest_margin_on_each_side(self, digest: Digest) -> None:
        lines = section(digest(zones_doc()), "Safe zones")

        assert (
            "Universal zone, the widest margin on each side over every zone above "
            "(the disclaimer margin is left out): top 300, bottom 600, left 60, right 120 px; "
            "confidence h." in lines
        )

    def test_the_universal_zone_is_as_weak_as_the_weakest_row(self, digest: Digest) -> None:
        doc = with_zones(zone_one=make_zone())
        doc["safe_zones"]["zone_one"]["rows"][2]["confidence"] = "m"

        lines = section(digest(doc), "Safe zones")

        assert any(line.endswith("px; confidence m.") for line in lines)


class TestPlatformZones:
    def test_the_table_lists_the_sides_of_the_zone_in_a_fixed_order(
        self, platform: PlatformDigest
    ) -> None:
        result = table(platform(zones_doc(), "instagram_reels"), "Safe zones")

        assert result.header == ["Zone", "Margin", "Value", "Source", "Conf."]
        assert [row[:3] for row in result.rows] == [
            ["zone_a", "top", "`200 px`"],
            ["zone_a", "bottom", "`600 px`"],
            ["zone_a", "left", "`60 px`"],
            ["zone_a", "right", "`80 px`"],
            ["zone_a", "bottom_with_disclaimer", "`700 px`"],
        ]

    def test_a_platform_is_listed_with_its_own_zone_only(self, platform: PlatformDigest) -> None:
        lines = section(platform(zones_doc(), "tiktok"), "Safe zones")

        assert "- `zone_b`: tiktok" in lines
        assert not [line for line in lines if "zone_a" in line]

    def test_a_zone_that_covers_two_platforms_is_in_both_files(
        self, platform: PlatformDigest
    ) -> None:
        first = table(platform(zones_doc(), "instagram_reels"), "Safe zones").rows
        second = table(platform(zones_doc(), "facebook_reels"), "Safe zones").rows

        assert first == second
        assert section(platform(zones_doc(), "facebook_reels"), "Safe zones")[3] == (
            "- `zone_a`: instagram_reels, facebook_reels"
        )

    def test_a_platform_without_a_zone_says_so_and_has_no_table(
        self, platform: PlatformDigest
    ) -> None:
        text = platform(make_doc(), "linkedin")

        assert section(text, "Safe zones")[1:] == ["No page states a zone for linkedin."]
        assert not [block for block in table_blocks(text) if block[0].startswith("| Zone")]

    def test_a_zone_row_from_the_report_carries_the_marker(self, platform: PlatformDigest) -> None:
        rows = table(platform(zones_doc(), "tiktok"), "Safe zones").rows

        sources = {row[1]: row[3] for row in rows}

        assert sources["top"] == f"S4 {MARKER}"
        assert sources["bottom"] == "S4"
        assert table(platform(zones_doc(), "instagram_reels"), "Safe zones").rows[0][3] == "S4"

    def test_notes_are_keyed_by_zone_field_and_source(self, platform: PlatformDigest) -> None:
        doc = with_zones(zone_one=make_zone())
        doc["safe_zones"]["zone_one"]["rows"][1]["note"] = "35% of 1920."

        found = notes(platform(doc, "instagram_reels"), "Safe zones")

        assert found == {"zone_one.bottom[S4]": "35% of 1920."}

    def test_a_platform_lists_the_notes_of_its_own_zone_only(
        self, platform: PlatformDigest
    ) -> None:
        doc = zones_doc()
        doc["safe_zones"]["zone_b"]["rows"][0]["note"] = "From the second zone."
        doc["safe_zones"]["zone_a"]["rows"][1]["note"] = "From the first zone."

        assert notes(platform(doc, "tiktok"), "Safe zones") == {
            "zone_b.top[S4]": "From the second zone."
        }
        assert notes(platform(doc, "instagram_reels"), "Safe zones") == {
            "zone_a.bottom[S4]": "From the first zone."
        }

    def test_the_notes_of_one_zone_follow_the_order_of_its_rows(
        self, platform: PlatformDigest
    ) -> None:
        doc = with_zones(zone_one=make_zone())
        doc["safe_zones"]["zone_one"]["rows"][3]["note"] = "Right."
        doc["safe_zones"]["zone_one"]["rows"][0]["note"] = "Top."

        found = notes(platform(doc, "instagram_reels"), "Safe zones")

        assert list(found) == ["zone_one.top[S4]", "zone_one.right[S4]"]


class TestQaGate:
    def test_the_eight_rules_come_in_the_canonical_order(self, digest: Digest) -> None:
        result = table(digest(make_doc()), "QA gate")

        assert result.header == ["Check", "Rule", "Fields"]
        assert [row[0] for row in result.rows] == list(GATE_IDS)

    def test_a_rule_shows_its_text_and_its_fields(self, digest: Digest) -> None:
        rows = {row[0]: row for row in table(digest(make_doc()), "QA gate").rows}

        assert rows["container"] == [
            "container",
            "The container rule.",
            "container_formats, moov_first",
        ]
        assert rows["video"][2] == "video_codecs, fps_range, size"

    def test_a_rule_without_fields_says_so(self, digest: Digest) -> None:
        rows = {row[0]: row for row in table(digest(make_doc()), "QA gate").rows}

        assert rows["decode"][2] == "(no fields)"

    def test_the_rules_are_ordered_whatever_the_order_of_the_file(self, digest: Digest) -> None:
        doc = make_doc(qa_gate=list(reversed(make_gate())))

        rows = table(digest(doc), "QA gate").rows

        assert [row[0] for row in rows] == list(GATE_IDS)

    def test_a_rule_the_formatter_would_change_is_quoted_as_code(self, digest: Digest) -> None:
        gate = make_gate()
        gate[0]["rule"] = "Check <everything> [twice]!"

        rows = table(digest(make_doc(qa_gate=gate)), "QA gate").rows

        assert rows[0][1] == "`Check <everything> [twice]!`"

    def test_the_gate_is_only_in_the_main_file(self, files: Files) -> None:
        found = files(make_doc())

        assert [file for file, text in found.items() if "## QA gate" in text] == [MAIN]


class TestSources:
    def test_the_columns_are_id_evidence_fetched_rows_and_url(self, digest: Digest) -> None:
        result = table(digest(make_doc()), "Sources")

        assert result.header == ["Id", "Evidence", "Fetched", "Rows", "URL"]

    def test_each_cited_page_is_listed_once_in_natural_order(self, digest: Digest) -> None:
        result = table(digest(make_doc()), "Sources")

        ids = ["S3", "S4", "S7", "S12", "S15", "S22", "S23", "S30"]
        assert [row[0] for row in result.rows] == ids

    def test_a_row_shows_evidence_date_count_and_the_url_as_a_link(self, digest: Digest) -> None:
        rows = {row[0]: row for row in table(digest(make_doc()), "Sources").rows}

        assert rows["S4"] == ["S4", "page", VERIFIED_ON, "4", "<https://docs.example.test/s4>"]

    def test_letters_after_the_number_sort_after_the_number(self, digest: Digest) -> None:
        rows = [make_row("fps_range", source_id=s) for s in ("S16b", "S10", "S16a", "S3")]

        result = table(digest(preset_doc(*rows)), "Sources")

        ids = ["S3", "S4", "S7", "S10", "S12", "S15", "S16a", "S16b", "S22", "S23", "S30"]
        assert [row[0] for row in result.rows] == ids

    def test_the_date_is_the_oldest_of_the_rows_that_cite_the_page(self, digest: Digest) -> None:
        rows = [
            make_row("fps_range", fetched_on="2026-10-01"),
            make_row("closed_gop", fetched_on="2026-10-19"),
        ]

        found = {row[0]: row for row in table(digest(preset_doc(*rows)), "Sources").rows}

        assert found["S3"][2] == "2026-10-01"

    def test_a_page_is_a_report_when_any_of_its_rows_is(self, digest: Digest) -> None:
        rows = [
            make_row("fps_range", evidence="report", fetched_on="2026-10-18"),
            make_row("closed_gop"),
        ]

        found = {row[0]: row for row in table(digest(preset_doc(*rows)), "Sources").rows}

        assert found["S3"][1] == "report"
        assert found["S4"][1] == "page"


class TestDeterminism:
    def test_the_same_data_gives_the_same_files(self, files: Files) -> None:
        assert files(make_doc()) == files(make_doc())

    def test_the_order_of_the_file_does_not_matter(self, files: Files) -> None:
        doc = make_doc()
        shuffled = make_doc(
            platforms={
                name: list(reversed(rows))
                for name, rows in reversed(list(doc["platforms"].items()))
            },
            qa_gate=list(reversed(make_gate())),
            safe_zones=dict(reversed(list(zones_doc()["safe_zones"].items()))),
        )

        expected = files(make_doc(safe_zones=zones_doc()["safe_zones"]))

        assert files(shuffled) == expected
        assert list(files(shuffled)) == list(expected)


def specs_with_first_row(change: Callable[[Row], Row]) -> PlatformSpecs:
    """Specs whose first Instagram row was changed after loading, as no data file could."""
    specs = load(make_doc())
    rows = specs.platform("instagram_reels").rows
    changed = PlatformPreset("instagram_reels", [change(rows[0]), *rows[1:]])
    return replace(specs, presets={**specs.presets, "instagram_reels": changed})


class TestUnsafeText:
    @pytest.mark.parametrize(
        "change",
        [lambda row: replace(row, stated="a`b"), lambda row: replace(row, note="a`b")],
        ids=["stated", "note"],
    )
    def test_a_backtick_cannot_be_quoted_and_is_refused(
        self, script: Script, change: Callable[[Row], Row]
    ) -> None:
        pattern = r"^text with a backtick cannot be quoted as code: 'a`b'$"

        with pytest.raises(ValueError, match=pattern):
            script.render(specs_with_first_row(change))

    def test_what_it_quotes_of_a_long_text_with_a_backtick_is_cut(self, script: Script) -> None:
        specs = specs_with_first_row(lambda row: replace(row, note="a`" + "x" * 100))
        pattern = f"^text with a backtick cannot be quoted as code: 'a`x{{56}}{ELLIPSIS}$"

        with pytest.raises(ValueError, match=pattern):
            script.render(specs)

    def test_text_outside_ascii_is_refused_and_the_file_is_named(self, script: Script) -> None:
        specs = specs_with_first_row(lambda row: replace(row, note="caf" + chr(0xE9)))
        pattern = f"^platform-instagram_reels.md must be ASCII, found '{chr(0xE9)}'$"

        with pytest.raises(ValueError, match=pattern):
            script.render(specs)

    def test_text_outside_ascii_in_the_main_file_is_refused_too(self, script: Script) -> None:
        specs = load(make_doc())
        rule = replace(specs.gate[0], rule="caf" + chr(0xE9))
        accented = replace(specs, gate=(rule, *specs.gate[1:]))
        pattern = f"^platform-specs.md must be ASCII, found '{chr(0xE9)}'$"

        with pytest.raises(ValueError, match=pattern):
            script.render(accented)


class TestRenderInput:
    @pytest.mark.parametrize(
        ("value", "shown"),
        [(None, "None"), ("text", "'text'"), (5, "5"), (make_doc(), "{'schema_version': 1, ")],
    )
    def test_it_needs_platform_specs(self, script: Script, value: object, shown: str) -> None:
        with pytest.raises(
            ValueError, match=f"^specs must be a PlatformSpecs, got {re.escape(shown)}"
        ):
            script.render(value)

    def test_what_it_quotes_of_a_wrong_input_is_cut(self, script: Script) -> None:
        pattern = f"^specs must be a PlatformSpecs, got 'x{{58}}{ELLIPSIS}$"

        with pytest.raises(ValueError, match=pattern):
            script.render("x" * 200)
