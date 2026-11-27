#!/usr/bin/env python3
"""Rebuild data/fonts and data/font_roster.json from google/fonts at the pinned commit.

Needs network and fontTools (build time only; ffkit itself never imports it):
  python3 scripts/build_fonts.py [--cache DIR]
Sources are checked against the hashes of the last roster, so a changed upstream file stops the
build instead of changing a shipped font. Fonts with a Reserved Font Name ship unmodified."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "src"))

from ffkit.fontfile import parse_faces  # noqa: E402
from ffkit.fonts import FONTS_DIR, ROSTER_FILE, missing_codepoints  # noqa: E402

COMMIT = "c30b221beb0c1da59d563feb91ec8656a1fa972a"
RAW = "https://raw.githubusercontent.com/google/fonts"
LICENSES_DIR = PLUGIN / "data" / "font_licenses"
SIZE_BUDGET = 15 * 1024 * 1024
STYLES = {
    400: "Regular",
    500: "Medium",
    600: "SemiBold",
    700: "Bold",
    800: "ExtraBold",
    900: "Black",
}


@dataclass(frozen=True)
class Spec:
    family: str
    directory: str
    roles: tuple[str, ...]
    # Variable source: file, then instances of (weight, extra axes). Static sources: files only.
    variable: str = ""
    instances: tuple[tuple[int, dict[str, float]], ...] = ()
    statics: tuple[str, ...] = ()


def _weights(*weights: int, **axes: float) -> tuple[tuple[int, dict[str, float]], ...]:
    return tuple((weight, dict(axes)) for weight in weights)


ROSTER = (
    Spec(
        "Montserrat",
        "montserrat",
        ("caption_heavy",),
        "Montserrat[wght].ttf",
        _weights(700, 800, 900),
    ),
    Spec("Rubik", "rubik", ("caption_heavy",), "Rubik[wght].ttf", _weights(700, 800, 900)),
    Spec(
        "Inter",
        "inter",
        ("caption_heavy", "labels"),
        "Inter[opsz,wght].ttf",
        _weights(500, 700, 900, opsz=32),
    ),
    Spec(
        "Golos Text",
        "golostext",
        ("caption_heavy",),
        "GolosText[wght].ttf",
        _weights(600, 800, 900),
    ),
    Spec("Onest", "onest", ("caption_heavy",), "Onest[wght].ttf", _weights(500, 800, 900)),
    Spec(
        "Manrope",
        "manrope",
        ("caption_clean", "labels"),
        "Manrope[wght].ttf",
        _weights(500, 700, 800),
    ),
    Spec(
        "PT Sans",
        "ptsans",
        ("labels", "caption_clean"),
        statics=("PT_Sans-Web-Regular.ttf", "PT_Sans-Web-Bold.ttf"),
    ),
    Spec("Oswald", "oswald", ("condensed_title",), "Oswald[wght].ttf", _weights(500, 700)),
    Spec(
        "Roboto Condensed",
        "robotocondensed",
        ("condensed_title",),
        "RobotoCondensed[wght].ttf",
        _weights(700, 900),
    ),
    Spec(
        "Alumni Sans",
        "alumnisans",
        ("condensed_title",),
        "AlumniSans[wght].ttf",
        _weights(700, 900),
    ),
    Spec(
        "Yanone Kaffeesatz",
        "yanonekaffeesatz",
        ("condensed_title",),
        "YanoneKaffeesatz[wght].ttf",
        _weights(500, 700),
    ),
    Spec(
        "Tektur Condensed",
        "tektur",
        ("condensed_title", "display"),
        "Tektur[wdth,wght].ttf",
        _weights(900, wdth=75),
    ),
    Spec("Tektur", "tektur", ("display",), "Tektur[wdth,wght].ttf", _weights(700, wdth=100)),
    Spec("Russo One", "russoone", ("display",), statics=("RussoOne-Regular.ttf",)),
    Spec("Unbounded", "unbounded", ("display",), "Unbounded[wght].ttf", _weights(700, 900)),
    Spec("Dela Gothic One", "delagothicone", ("display",), statics=("DelaGothicOne-Regular.ttf",)),
    Spec(
        "Rubik Mono One",
        "rubikmonoone",
        ("display", "retro"),
        statics=("RubikMonoOne-Regular.ttf",),
    ),
    Spec("Press Start 2P", "pressstart2p", ("retro",), statics=("PressStart2P-Regular.ttf",)),
    Spec("Exo 2", "exo2", ("retro",), "Exo2[wght].ttf", _weights(700, 900)),
    Spec("Play", "play", ("labels", "retro"), statics=("Play-Regular.ttf", "Play-Bold.ttf")),
    Spec("Lobster", "lobster", ("script",), statics=("Lobster-Regular.ttf",)),
    Spec("Pacifico", "pacifico", ("script",), statics=("Pacifico-Regular.ttf",)),
    Spec("Caveat", "caveat", ("handwritten",), "Caveat[wght].ttf", _weights(700)),
    Spec("Amatic SC", "amaticsc", ("handwritten",), statics=("AmaticSC-Bold.ttf",)),
    Spec("Neucha", "neucha", ("handwritten",), statics=("Neucha.ttf",)),
    Spec(
        "Marck Script",
        "marckscript",
        ("handwritten", "script"),
        statics=("MarckScript-Regular.ttf",),
    ),
    Spec("Bad Script", "badscript", ("handwritten", "script"), statics=("BadScript-Regular.ttf",)),
    Spec("Pangolin", "pangolin", ("handwritten",), statics=("Pangolin-Regular.ttf",)),
    Spec(
        "Nunito",
        "nunito",
        ("caption_clean", "caption_heavy"),
        "Nunito[wght].ttf",
        _weights(800, 900),
    ),
    Spec("Jost", "jost", ("labels",), "Jost[wght].ttf", _weights(500, 700)),
    Spec(
        "PT Serif",
        "ptserif",
        ("serif",),
        statics=("PT_Serif-Web-Regular.ttf", "PT_Serif-Web-Bold.ttf"),
    ),
)

# Latin, Latin Extended, Cyrillic, Cyrillic Extended and the punctuation captions use.
KEEP_RANGES = (
    (0x20, 0x7E), (0xA0, 0x24F), (0x2B0, 0x2FF), (0x300, 0x36F), (0x400, 0x52F),
    (0x1C80, 0x1C8F), (0x1E00, 0x1EFF), (0x2000, 0x206F), (0x20A0, 0x20BF),
    (0x2116, 0x2116), (0x2122, 0x2122), (0x2190, 0x2193), (0x2212, 0x2212),
    (0x2DE0, 0x2DFF), (0xA640, 0xA69F), (0xFB00, 0xFB06),
)  # fmt: skip


def _fetch(directory: str, name: str, cache: Path) -> bytes:
    target = cache / directory / name
    if not target.exists():
        url = f"{RAW}/{COMMIT}/ofl/{directory}/{urllib.parse.quote(name)}"
        if not url.startswith(f"{RAW}/"):
            raise ValueError(f"refusing a download outside google/fonts: {url}")
        print(f"fetch {url}")
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return target.read_bytes()


def _tidy(text: str) -> str:
    """Line ends and trailing blanks only, so the repository's whitespace hooks leave it alone."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).rstrip("\n") + "\n"


def has_reserved_name(licence_text: str) -> bool:
    """The OFL header names a Reserved Font Name as '(with Reserved Font Name X)'."""
    return re.search(r"with Reserved Font Names?", licence_text, re.IGNORECASE) is not None


def _set_names(font: TTFont, family: str, style: str, weight: int) -> None:
    name = font["name"]
    full = family if style == "Regular" else f"{family} {style}"
    postscript = f"{family.replace(' ', '')}-{style}"
    for name_id in (1, 2, 3, 4, 6, 16, 17, 21, 22, 25):
        name.removeNames(nameID=name_id)
    for platform, encoding, language in ((3, 1, 0x409), (1, 0, 0)):
        name.setName(full, 1, platform, encoding, language)
        name.setName("Regular", 2, platform, encoding, language)
        name.setName(f"{full};ffkit", 3, platform, encoding, language)
        name.setName(full, 4, platform, encoding, language)
        name.setName(postscript, 6, platform, encoding, language)
    font["OS/2"].usWeightClass = weight
    font["OS/2"].fsSelection = (font["OS/2"].fsSelection & ~0b100001) | 0b1000000
    font["head"].macStyle = 0


def _instance(source: bytes, weight: int, axes: dict[str, float], family: str) -> bytes:
    font = TTFont(io.BytesIO(source), recalcTimestamp=False)
    limits = {"wght": float(weight), **axes}
    static = instantiateVariableFont(font, limits, inplace=False)
    _set_names(static, family, STYLES[weight], weight)
    return _save(static)


def _subset(source: bytes) -> bytes:
    options = subset.Options()
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    options.layout_features = ["*"]
    options.notdef_outline = True
    options.glyph_names = False
    options.hinting = False
    options.legacy_kern = True
    options.recalc_timestamp = False
    font = TTFont(io.BytesIO(source), recalcTimestamp=False)
    unicodes = [code for first, last in KEEP_RANGES for code in range(first, last + 1)]
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=unicodes)
    subsetter.subset(font)
    return _save(font)


def _save(font: TTFont) -> bytes:
    buffer = io.BytesIO()
    font.save(buffer)
    return buffer.getvalue()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _pinned_sources() -> dict[str, str]:
    if not ROSTER_FILE.exists():
        return {}
    rows = json.loads(ROSTER_FILE.read_text(encoding="utf-8"))["faces"]
    return {row["source_path"]: row["source_sha256"] for row in rows}


def _verify_source(path: str, data: bytes, pinned: dict[str, str]) -> None:
    if path in pinned and pinned[path] != _sha(data):
        raise SystemExit(f"{path} differs from the pinned hash {pinned[path]}; upstream changed")


def _face_row(spec: Spec, name: str, data: bytes, built: dict[str, Any]) -> dict[str, Any] | str:
    face = parse_faces(data, FONTS_DIR / name)[0]
    missing = missing_codepoints(face)
    if missing:
        return f"missing glyphs {''.join(missing)}"
    (FONTS_DIR / name).write_bytes(data)
    return {
        "family": spec.family,
        "weight": face.weight,
        "fontname": face.full_name,
        "ass_bold": 0,
        "file": name,
        "roles": list(spec.roles),
        "license": "OFL-1.1",
        "licence_file": f"font_licenses/{spec.directory}-OFL.txt",
        "rfn": built["rfn"],
        "source": {"repo": "google/fonts", "commit": COMMIT},
        "source_path": built["source_path"],
        "source_sha256": built["source_sha"],
        "sha256": _sha(data),
        "bytes": len(data),
        "modified": {"instanced": built["instanced"], "subset": built["subset"]},
    }


def build(cache: Path) -> int:
    pinned = _pinned_sources()
    FONTS_DIR.mkdir(parents=True, exist_ok=True)
    LICENSES_DIR.mkdir(parents=True, exist_ok=True)
    for stale in FONTS_DIR.iterdir():
        stale.unlink()
    rows: list[dict[str, Any]] = []
    dropped: list[dict[str, str]] = []
    for spec in ROSTER:
        licence = _fetch(spec.directory, "OFL.txt", cache)
        (LICENSES_DIR / f"{spec.directory}-OFL.txt").write_text(
            _tidy(licence.decode("utf-8")), encoding="utf-8"
        )
        rfn = has_reserved_name(licence.decode("utf-8", "replace"))
        outputs = _outputs(spec, cache, pinned, rfn)
        for name, data, built in outputs:
            result = _face_row(spec, name, data, {**built, "rfn": rfn})
            if isinstance(result, str):
                (FONTS_DIR / name).unlink(missing_ok=True)
                dropped.append({"family": spec.family, "file": name, "reason": result})
            else:
                rows.append(result)
    total = sum(row["bytes"] for row in rows)
    document = {
        "source": {"repo": "google/fonts", "commit": COMMIT},
        "total_bytes": total,
        "faces": rows,
        "dropped": dropped,
    }
    ROSTER_FILE.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n", "utf-8")
    print(f"{len(rows)} faces, {total / 1e6:.2f} MB, dropped {len(dropped)}")
    return 0 if total <= SIZE_BUDGET else 1


def _outputs(
    spec: Spec, cache: Path, pinned: dict[str, str], rfn: bool
) -> list[tuple[str, bytes, dict[str, Any]]]:
    results = []
    if spec.variable and rfn:
        raise SystemExit(f"{spec.family} has a Reserved Font Name and no static files to ship")
    if spec.variable:
        source = _fetch(spec.directory, spec.variable, cache)
        path = f"ofl/{spec.directory}/{spec.variable}"
        _verify_source(path, source, pinned)
        for weight, axes in spec.instances:
            style = STYLES[weight]
            static = _instance(source, weight, axes, spec.family)
            name = f"{spec.family.replace(' ', '')}-{style}.ttf"
            built = {
                "instanced": True,
                "subset": True,
                "source_path": path,
                "source_sha": _sha(source),
            }
            results.append((name, _subset(static), built))
    for each in spec.statics:
        source = _fetch(spec.directory, each, cache)
        path = f"ofl/{spec.directory}/{each}"
        _verify_source(path, source, pinned)
        data = source if rfn else _subset(source)
        built = {
            "instanced": False,
            "subset": not rfn,
            "source_path": path,
            "source_sha": _sha(source),
        }
        results.append((each, data, built))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache", type=Path, default=Path(tempfile.gettempdir()) / "ffkit-fonts-src"
    )
    return build(parser.parse_args().cache)


if __name__ == "__main__":
    raise SystemExit(main())
