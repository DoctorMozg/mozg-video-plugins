"""ASS subtitle files: named styles read from `data/text_styles.json` and a writer that puts
events on them. The typography kit adds its styles to the same data file; the writer is shared."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from ffkit.errors import FfkitError

LOG = logging.getLogger(__name__)

STYLES_FILE = Path(__file__).resolve().parents[2] / "data" / "text_styles.json"
SCHEMA = "ffkit-text-styles/1"
_COLOUR = re.compile(r"#([0-9a-fA-F]{6})([0-9a-fA-F]{2})?$")
_REQUIRED = ("font", "size", "primary", "outline_colour", "outline", "shadow", "alignment")
# Letter spacing breaks shaping: Arabic falls to isolated forms, Devanagari to dotted circles under
# complex shaping (libass, ffmpeg 6.1.1, 2026-11-19); Arabic and Indic text goes unspaced.
_SHAPED = re.compile("[\u0600-\u08ff\u0900-\u0dff\ufb50-\ufdff\ufe70-\ufeff]")
UNSPACED = r"{\fsp0}"


class StyleError(FfkitError):
    """A style file or a style name that cannot be used; the message names it."""


def ass_colour(text: str) -> str:
    """`#RRGGBB` or `#RRGGBBAA` (AA = opacity) as ASS `&HAABBGGRR`, which stores transparency."""
    match = _COLOUR.match(text)
    if match is None:
        raise StyleError(f"colour {text!r} is not #RRGGBB or #RRGGBBAA")
    rgb, opacity = match.group(1), match.group(2) or "ff"
    red, green, blue = rgb[0:2], rgb[2:4], rgb[4:6]
    return f"&H{255 - int(opacity, 16):02X}{blue}{green}{red}".upper()


def ass_override_colour(text: str) -> str:
    """The same colour for an inline `\\c` tag, which has no alpha part."""
    return "&H" + ass_colour(text)[4:] + "&"


def ass_time(seconds: float) -> str:
    centis = max(0, round(seconds * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    return f"{hours}:{minutes:02d}:{rest // 100:02d}.{rest % 100:02d}"


@dataclass(frozen=True)
class TextStyle:
    name: str
    font: str
    size: int
    primary: str
    outline_colour: str
    back: str
    outline: float
    shadow: float
    spacing: float
    alignment: int
    margin_h: int
    margin_v: int
    border_style: int = 1
    highlight: str | None = None
    pop_from: int = 100
    pop_ms: int = 0
    text_case: str = "upper"
    card_max_words: int | None = None
    card_max_chars: int | None = None

    def line(self) -> str:
        """The `Style:` line, in the column order of `Writer.STYLE_FORMAT`."""
        fields = [
            self.name,
            self.font,
            str(self.size),
            ass_colour(self.primary),
            ass_colour(self.primary),
            ass_colour(self.outline_colour),
            ass_colour(self.back),
            "0,0,0,0",
            "100,100",
            f"{self.spacing:g}",
            "0",
            str(self.border_style),
            f"{self.outline:g}",
            f"{self.shadow:g}",
            str(self.alignment),
            str(self.margin_h),
            str(self.margin_h),
            str(self.margin_v),
            "1",
        ]
        return "Style: " + ",".join(fields)


@dataclass(frozen=True)
class SafeZone:
    """Margins that keep text clear of the interface a platform draws over the picture."""

    margin_v: int
    margin_h: int


@dataclass(frozen=True)
class StyleSheet:
    play_res: tuple[int, int]
    styles: dict[str, TextStyle]
    safe_zones: dict[str, SafeZone] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path = STYLES_FILE) -> StyleSheet:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise StyleError(f"cannot read the style file {path}: {error}") from error
        if document.get("schema") != SCHEMA:
            raise StyleError(f"{path} is not {SCHEMA}")
        width, height = document["play_res"]
        zones = {
            name: SafeZone(margins["margin_v"], margins["margin_h"])
            for name, margins in document.get("safe_zones", {}).get("presets", {}).items()
        }
        styles = {}
        for name, fields in document["styles"].items():
            missing = [key for key in _REQUIRED if key not in fields]
            if missing:
                raise StyleError(f"style {name!r} in {path} lacks {', '.join(missing)}")
            if fields.get("text_case", "upper") not in ("upper", "keep"):
                raise StyleError(f"style {name!r} in {path}: text_case is 'upper' or 'keep'")
            card = _card_limits(fields.get("card", {}), name, path)
            zone = _zone(zones, fields.get("zone"), name, path)
            styles[name] = TextStyle(
                name=name,
                font=fields["font"],
                size=fields["size"],
                primary=fields["primary"],
                outline_colour=fields["outline_colour"],
                back=fields.get("back", "#00000000"),
                outline=fields["outline"],
                shadow=fields["shadow"],
                spacing=fields.get("spacing", 0),
                alignment=fields["alignment"],
                margin_h=fields.get("margin_h", zone.margin_h),
                margin_v=fields.get("margin_v", zone.margin_v),
                border_style=fields.get("border_style", 1),
                highlight=fields.get("highlight"),
                pop_from=fields.get("pop_from", 100),
                pop_ms=fields.get("pop_ms", 0),
                text_case=fields.get("text_case", "upper"),
                card_max_words=card.get("max_words"),
                card_max_chars=card.get("max_chars"),
            )
        return cls((width, height), styles, zones)

    def get(self, name: str) -> TextStyle:
        if name not in self.styles:
            raise StyleError(
                f"no style named {name!r}; the file has {', '.join(sorted(self.styles))}"
            )
        return self.styles[name]


def _card_limits(card: object, style: str, path: Path) -> dict[str, int]:
    allowed = {"max_words", "max_chars"}
    if not isinstance(card, dict) or set(card) - allowed:
        raise StyleError(f"style {style!r} in {path}: card is an object with {sorted(allowed)}")
    for key, value in card.items():
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise StyleError(f"style {style!r} in {path}: card.{key} must be a whole number >= 1")
    return card


def _zone(zones: dict[str, SafeZone], wanted: str | None, style: str, path: Path) -> SafeZone:
    if wanted is None:
        return SafeZone(0, 0)
    if wanted not in zones:
        raise StyleError(f"style {style!r} in {path} names the unknown safe zone {wanted!r}")
    return zones[wanted]


class AssWriter:
    """Collects events and renders one script that declares only the styles the events use."""

    STYLE_FORMAT = (
        "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
    )
    EVENT_FORMAT = "Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"

    def __init__(self, sheet: StyleSheet) -> None:
        self._sheet = sheet
        self._events: list[tuple[int, float, float, str, int, str]] = []

    def add(
        self, start: float, end: float, style: str, text: str, layer: int = 0, *, margin_v: int = 0
    ) -> None:
        """One event; a margin_v of 0 keeps the style's own."""
        spaced = self._sheet.get(style).spacing != 0
        if end <= start:
            raise ValueError(f"an event must end after it starts, got {start:g} to {end:g}")
        if spaced and _SHAPED.search(text):
            text = UNSPACED + text
        self._events.append((layer, start, end, style, margin_v, text))

    def render(self) -> str:
        used = list(dict.fromkeys(event[3] for event in self._events))
        width, height = self._sheet.play_res
        head = [
            "[Script Info]",
            "ScriptType: v4.00+",
            f"PlayResX: {width}",
            f"PlayResY: {height}",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            f"Format: {self.STYLE_FORMAT}",
            *(self._sheet.get(name).line() for name in used),
            "",
            "[Events]",
            f"Format: {self.EVENT_FORMAT}",
        ]
        rows = [
            f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},{style},,0,0,{margin},,{text}"
            for layer, start, end, style, margin, text in self._events
        ]
        return "\n".join([*head, *rows]) + "\n"

    def write_new(self, path: Path) -> None:
        try:
            with path.open("x", encoding="utf-8") as handle:
                handle.write(self.render())
        except FileExistsError:
            raise FfkitError(f"{path} exists; ffkit never overwrites, name a new file") from None
