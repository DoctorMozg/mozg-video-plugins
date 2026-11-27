"""Loads the platform specs renderer and builds and reads the digests its tests share."""

from __future__ import annotations

import importlib.util
import itertools
import re
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from types import ModuleType
from typing import Any, NamedTuple

from dvrkit.paths import PLUGIN_ROOT
from dvrkit.platform_specs import PLATFORMS
from platform_docs import load, make_doc, make_row, make_zone, with_rows, with_zones

SCRIPT = PLUGIN_ROOT / "scripts" / "render_platform_specs.py"
MARKER = "(evidence: report)"
MAIN = "platform-specs.md"


def file_of(platform: str) -> str:
    """The file that holds one platform; spelled out here, so that the tests pin the naming."""
    return f"platform-{platform}.md"


FILE_NAMES = [MAIN, *(file_of(name) for name in PLATFORMS)]


class Script:
    """The renderer loaded as a module, so that its functions run inside this process."""

    def __init__(self, module: ModuleType) -> None:
        self.module = module

    def render(self, specs: object) -> dict[str, str]:
        files: dict[str, str] = self.module.render(specs)
        return files

    def run(self, *args: str) -> int:
        code: int = self.module.main(list(args))
        return code


Files = Callable[[dict[str, Any]], dict[str, str]]
Digest = Callable[[dict[str, Any]], str]
PlatformDigest = Callable[[dict[str, Any], str], str]


@contextmanager
def loaded_script() -> Iterator[Script]:
    # The script puts the plugin's sources first on sys.path; the copy keeps that to itself.
    saved = list(sys.path)
    try:
        spec = importlib.util.spec_from_file_location("render_platform_specs_under_test", SCRIPT)
        assert spec is not None
        assert spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        yield Script(module)
    finally:
        sys.path[:] = saved


def files_of(script: Script) -> Files:
    """Renders a spec document built by the platform_docs builders into the whole file set."""

    def render_doc(doc: dict[str, Any]) -> dict[str, str]:
        return script.render(load(doc))

    return render_doc


def digest_of(script: Script) -> Digest:
    """Renders a spec document and returns its main file."""

    def render_doc(doc: dict[str, Any]) -> str:
        return script.render(load(doc))[MAIN]

    return render_doc


def platform_digest_of(script: Script) -> PlatformDigest:
    """Renders a spec document and returns the file of one platform."""

    def render_doc(doc: dict[str, Any], platform: str) -> str:
        return script.render(load(doc))[file_of(platform)]

    return render_doc


class Table(NamedTuple):
    header: list[str]
    rows: list[list[str]]
    lines: list[str]


def section(text: str, title: str) -> list[str]:
    lines = text.splitlines()
    start = lines.index(f"## {title}") + 1
    stop = next((n for n in range(start, len(lines)) if lines[n].startswith("## ")), len(lines))
    return lines[start:stop]


def cells(line: str) -> list[str]:
    inner = line.removeprefix("| ").removesuffix(" |")
    return [cell.strip().replace("\\|", "|") for cell in inner.split(" | ")]


def table(text: str, title: str) -> Table:
    lines = [line for line in section(text, title) if line.startswith("|")]
    return Table(cells(lines[0]), [cells(line) for line in lines[2:]], lines)


def notes(text: str, title: str) -> dict[str, str]:
    lines = section(text, title)
    after = lines[lines.index("Notes:") + 1 :] if "Notes:" in lines else []
    found = (re.fullmatch(r"- `([^`]+)`: (.*)", line) for line in after)
    return {match[1]: match[2] for match in found if match}


def table_blocks(text: str) -> list[list[str]]:
    groups = itertools.groupby(text.splitlines(), key=lambda line: line.startswith("|"))
    return [list(lines) for is_table, lines in groups if is_table]


PLAIN_NOTES = [
    "Ads guide; narrower than the Graph API list.",
    "H.264 / HEVC at 4:2:0, 1080x1920 (see S1).",
    "The page says 50% of 1920 = 960, 'half' or \"half\".",
    "snake_case_inside is fine",
    "a+b=c, 3-5 s",
]
# Each of these is outside the safe alphabet for one reason only, so it is quoted. An underscore
# at a word edge, a backslash and a double space would even change under the formatter.
QUOTED_NOTES = [
    "-14 LUFS is louder",
    "open [ only",
    "close ] only",
    "uses * stars",
    "less < than",
    "more > than",
    "double  space",
    "_leading underscore",
    "trailing underscore_",
    "mid _lead underscore",
    "mid trail_ underscore",
    "ends with a bang!",
    "what?",
    "a | b",
    "salt & pepper",
    "x ~ y",
    "back\\slash",
    "see #5",
    "x^2",
    "open { only",
    "close } only",
    "dollar $5",
    "mail me @ home",
]


def preset_doc(*rows: dict[str, Any], platform: str = "instagram_reels") -> dict[str, Any]:
    return with_rows(*rows, platform=platform)


def single_digit_doc() -> dict[str, Any]:
    """Every row cites a one-digit source id, so no Id cell passes the three-character minimum."""
    doc = make_doc()
    doc["platforms"] = {
        name: [make_row("fps_range", source_id="S1"), make_row("closed_gop", source_id="S1")]
        for name in PLATFORMS
    }
    doc["delivery"] = [make_row("container_formats", value=["mp4"], source_id="S2")]
    return doc


def special_doc() -> dict[str, Any]:
    """Notes that need quoting, a pipe in a value and a row kept from the report."""
    texts = [*PLAIN_NOTES, *QUOTED_NOTES]
    rows = [
        make_row("fps_range", source_id=f"S{n}", note=note) for n, note in enumerate(texts, start=2)
    ]
    rows.append(make_row("video_profile", value="a|b"))
    rows.append(make_row("closed_gop", evidence="report", source_id="S1"))
    return preset_doc(*rows)


def zones_doc() -> dict[str, Any]:
    reported = make_zone(("tiktok",), top=300, right_below_y840=120)
    reported["rows"][0]["evidence"] = "report"
    return with_zones(
        zone_b=reported,
        zone_a=make_zone(("instagram_reels", "facebook_reels"), bottom_with_disclaimer=700),
    )


DOCS = {
    "plain": make_doc(),
    "single_digit_sources": single_digit_doc(),
    "special_text": special_doc(),
    "zones": zones_doc(),
}
