"""The files stay as the formatter would write them, and together they cover the shipped data."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from dvrkit.platform_specs import PLATFORMS, PlatformSpecs
from platform_render import (
    DOCS,
    FILE_NAMES,
    MAIN,
    MARKER,
    Files,
    Script,
    file_of,
    files_of,
    loaded_script,
    section,
    table,
    table_blocks,
)

SHIPPED = "shipped"
SAMPLE_NAMES = [f"{sample}/{file}" for sample in [*DOCS, SHIPPED] for file in FILE_NAMES]


@pytest.fixture(scope="module")
def script() -> Iterator[Script]:
    with loaded_script() as loaded:
        yield loaded


@pytest.fixture(scope="module")
def files(script: Script) -> Files:
    return files_of(script)


def unverified_lines(specs: PlatformSpecs, name: str) -> list[str]:
    gate_fields = dict.fromkeys(field for rule in specs.qa_gate() for field in rule.fields)
    lacking = specs.platform(name).absent(gate_fields)
    return [f"UNVERIFIED, no row for these gate fields: {', '.join(lacking)}."] if lacking else []


def assert_tables_are_padded(text: str) -> None:
    """Every cell is as wide as the widest one of its column, and no column is under three."""
    for block in table_blocks(text):
        rows = [line.removeprefix("| ").removesuffix(" |").split(" | ") for line in block]
        for column in range(len(rows[0])):
            content = [row[column].rstrip() for row in (rows[0], *rows[2:])]
            width = max(3, *(len(cell) for cell in content))
            assert {len(row[column]) for row in rows} == {width}
            assert rows[1][column] == "-" * width
            assert [row[column] for row in rows] == [row[column].lstrip() for row in rows]


@pytest.fixture(scope="module")
def samples(script: Script, files: Files) -> dict[str, str]:
    """Every file of every sample document and of the shipped data, by `sample/file`."""
    rendered = {name: files(doc) for name, doc in DOCS.items()}
    rendered[SHIPPED] = script.render(PlatformSpecs.load())
    return {
        f"{sample}/{file}": text
        for sample, found in rendered.items()
        for file, text in found.items()
    }


class TestFormatterSafety:
    @pytest.mark.parametrize("name", SAMPLE_NAMES)
    def test_tables_are_padded_the_way_the_formatter_pads_them(
        self, samples: dict[str, str], name: str
    ) -> None:
        assert_tables_are_padded(samples[name])

    @pytest.mark.parametrize("name", SAMPLE_NAMES)
    def test_no_line_ends_in_a_space_or_holds_a_tab(
        self, samples: dict[str, str], name: str
    ) -> None:
        lines = samples[name].splitlines()

        assert [line for line in lines if line != line.rstrip() or "\t" in line] == []

    @pytest.mark.parametrize("name", SAMPLE_NAMES)
    def test_blocks_are_separated_by_exactly_one_blank_line(
        self, samples: dict[str, str], name: str
    ) -> None:
        text = samples[name]

        assert "\n\n\n" not in text
        assert not text.startswith("\n")

    @pytest.mark.parametrize("name", SAMPLE_NAMES)
    def test_the_text_is_ascii(self, samples: dict[str, str], name: str) -> None:
        assert samples[name].isascii()

    def test_a_column_is_never_narrower_than_three_characters(
        self, samples: dict[str, str]
    ) -> None:
        sources = table(samples[f"single_digit_sources/{MAIN}"], "Sources")

        assert sources.lines[0].startswith("| Id  | Evidence |")
        assert sources.lines[1].startswith("| --- | -------- |")

    def test_a_column_is_as_wide_as_its_widest_cell(self, samples: dict[str, str]) -> None:
        sources = table(samples[f"plain/{MAIN}"], "Sources")
        widest = len("<https://docs.example.test/s12>")

        assert sources.lines[0].startswith("| Id  | Evidence |")
        assert sources.lines[0].endswith(f"| URL{' ' * (widest - 3)} |")


class TestShippedData:
    @pytest.fixture(scope="class")
    def shipped(self) -> PlatformSpecs:
        return PlatformSpecs.load()

    @pytest.fixture(scope="class")
    def shipped_files(self, samples: dict[str, str]) -> dict[str, str]:
        return {name: samples[f"{SHIPPED}/{name}"] for name in FILE_NAMES}

    def test_every_row_of_the_data_is_in_a_table(
        self, shipped_files: dict[str, str], shipped: PlatformSpecs
    ) -> None:
        listed = len(table(shipped_files[MAIN], "Master recipe").rows)
        listed += sum(len(table(shipped_files[file_of(n)], "Rows").rows) for n in PLATFORMS)
        # A zone is in the file of every platform it covers, so each one is counted once.
        for zone in shipped.zones.values():
            listed += len(table(shipped_files[file_of(zone.applies_to[0])], "Safe zones").rows)

        assert listed == len(shipped.rows())

    def test_every_zone_is_in_the_file_of_each_platform_it_covers(
        self, shipped_files: dict[str, str], shipped: PlatformSpecs
    ) -> None:
        for zone in shipped.zones.values():
            for name in zone.applies_to:
                rows = table(shipped_files[file_of(name)], "Safe zones").rows

                assert [(row[0], row[1]) for row in rows] == [
                    (zone.name, row.field) for row in zone.rows
                ]

    def test_a_platform_without_a_zone_says_so(
        self, shipped_files: dict[str, str], shipped: PlatformSpecs
    ) -> None:
        bare = [name for name in PLATFORMS if shipped.safe_zone_for(name) is None]

        assert bare
        for name in bare:
            lines = section(shipped_files[file_of(name)], "Safe zones")

            assert f"No page states a zone for {name}." in lines

    def test_every_row_kept_from_the_report_is_marked(
        self, shipped_files: dict[str, str], shipped: PlatformSpecs
    ) -> None:
        marked = [
            line
            for text in shipped_files.values()
            for line in text.splitlines()
            if line.startswith("|")
        ]
        expected = sum(row.evidence == "report" for row in shipped.delivery.rows)
        for name in PLATFORMS:
            zone = shipped.safe_zone_for(name)
            rows = (*shipped.platform(name).rows, *(zone.rows if zone else ()))
            expected += sum(row.evidence == "report" for row in rows)

        assert sum(MARKER in line for line in marked) == expected
        assert expected >= sum(row.evidence == "report" for row in shipped.rows())

    def test_every_cited_page_is_listed_with_its_link(
        self, shipped_files: dict[str, str], shipped: PlatformSpecs
    ) -> None:
        listed = table(shipped_files[MAIN], "Sources").rows

        assert [(row[0], row[4]) for row in listed] == [
            (source.source_id, f"<{source.url}>") for source in shipped.sources()
        ]

    @pytest.mark.parametrize("name", PLATFORMS)
    def test_the_unverified_line_of_a_platform_lists_what_its_rows_lack(
        self, shipped_files: dict[str, str], shipped: PlatformSpecs, name: str
    ) -> None:
        text = shipped_files[file_of(name)]
        found = [line for line in section(text, "Rows") if "UNVERIFIED" in line]

        assert found == unverified_lines(shipped, name)

    def test_the_universal_zone_line_repeats_the_derived_margins(
        self, shipped_files: dict[str, str], shipped: PlatformSpecs
    ) -> None:
        zone = shipped.universal_safe_zone()
        tail = (
            f"top {zone.top}, bottom {zone.bottom}, left {zone.left}, right {zone.right} px; "
            f"confidence {zone.confidence}."
        )

        assert any(line.endswith(tail) for line in section(shipped_files[MAIN], "Safe zones"))

    @pytest.mark.parametrize("name", FILE_NAMES)
    def test_the_age_limit_line_is_there(self, shipped_files: dict[str, str], name: str) -> None:
        assert "- Re-verify rows older than 90 days." in shipped_files[name].splitlines()
