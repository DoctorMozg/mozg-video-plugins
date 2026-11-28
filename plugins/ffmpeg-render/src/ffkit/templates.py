"""The shipped page templates and the checks of their JSON parameters. A template is a page in
data/templates that reads window.__params; a wrong or misspelled parameter fails here, before a
browser starts."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ffkit.errors import GraphicsError
from ffkit.graphics import DATA

TEMPLATE_PREFIX = "template:"
FONT_MOUNT = "/__font/"
LOGO_MOUNT = "/__logo/"
# The curves of data/ffkit-motion.js; a test holds the two lists equal.
EASINGS = (
    "linear",
    "cubic-in",
    "cubic-out",
    "cubic-in-out",
    "expo-in",
    "expo-out",
    "expo-in-out",
    "back-out",
    "spring",
)
REVEALS = ("fade", "rise", "wipe", "mask", "blur", "track")
_COLOUR = re.compile(r"^(#[0-9a-fA-F]{3,8}|[a-zA-Z]{3,24})$")
_Check = Callable[[str, object], object]


@dataclass(frozen=True)
class Param:
    check: _Check
    default: object = None
    required: bool = False


def _text(name: str, value: object) -> str:
    if not isinstance(value, str):
        raise GraphicsError(f"{name} must be a string, got {value!r}")
    return value


def _line(name: str, value: object) -> str:
    text = _text(name, value)
    if not text.strip():
        raise GraphicsError(f"{name} must not be blank")
    return text


def _colour(name: str, value: object) -> str:
    text = _text(name, value)
    if not _COLOUR.match(text):
        raise GraphicsError(f"{name} must be a #hex or a colour name, got {value!r}")
    return text


def _number(low: float, high: float) -> Callable[[str, object], float]:
    def check(name: str, value: object) -> float:
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float)
            or not math.isfinite(value)
            or not low <= value <= high
        ):
            raise GraphicsError(f"{name} must be a number from {low:g} to {high:g}, got {value!r}")
        return float(value)

    return check


def _choice(*options: str) -> _Check:
    def check(name: str, value: object) -> str:
        if value not in options:
            raise GraphicsError(f"{name} must be one of {', '.join(options)}, got {value!r}")
        return str(value)

    return check


def _lines(name: str, value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(each, str) for each in value):
        raise GraphicsError(f"{name} must be a list of strings, got {value!r}")
    return value


def _words(name: str, value: object) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not value:
        raise GraphicsError(f"{name} must be a list of {{text, start, end}} objects")
    found: list[dict[str, Any]] = []
    for index, word in enumerate(value):
        where = f"{name}[{index}]"
        if not isinstance(word, dict) or set(word) != {"text", "start", "end"}:
            raise GraphicsError(f"{where} must have exactly text, start and end, got {word!r}")
        start = _number(0, 86400)(f"{where}.start", word["start"])
        end = _number(0, 86400)(f"{where}.end", word["end"])
        if end <= start or (found and start < found[-1]["start"]):
            raise GraphicsError(f"{where} must end after it starts and not start before the last")
        found.append({"text": _line(f"{where}.text", word["text"]), "start": start, "end": end})
    return found


def _insets(name: str, value: object) -> list[float]:
    """Top, right, bottom and left margins in percent of the frame, leaving room between them."""
    if not isinstance(value, list) or len(value) != 4:
        raise GraphicsError(f"{name} must be [top, right, bottom, left] in percent, got {value!r}")
    found = [_number(0, 50)(f"{name}[{index}]", each) for index, each in enumerate(value)]
    if found[0] + found[2] >= 90 or found[1] + found[3] >= 90:
        raise GraphicsError(f"{name} leaves under a tenth of the frame clear: {value!r}")
    return found


def _file(name: str, value: object) -> str:
    path = Path(_text(name, value)).expanduser()
    if not path.is_file():
        raise GraphicsError(f"{name} is not a file: {path}")
    return str(path.resolve())


# The 5 % graphics-safe margin of EBU R95 on every edge, for a page given no safe area.
_BROADCAST_SAFE = [5.0, 5.0, 5.0, 5.0]
_FONT = {
    "font_family": Param(_line, "sans-serif"),
    "font_file": Param(_file, None),
}


def _motion(reveal: str, split: str) -> dict[str, Param]:
    """How the units of a template come in and go out: the reveal, its curves, its seconds."""
    return {
        "reveal": Param(_choice(*REVEALS), reveal),
        "split": Param(_choice("none", "line", "word"), split),
        "ease_in": Param(_choice(*EASINGS), "expo-out"),
        "ease_out": Param(_choice(*EASINGS), "cubic-in"),
        "enter": Param(_number(0.05, 10), 0.8),
        "exit": Param(_number(0, 10), 0.5),
        "stagger": Param(_number(0, 2), 0.08),
        "delay": Param(_number(0, 60), 0.0),
    }


TEMPLATES: Mapping[str, Mapping[str, Param]] = {
    "title": {
        "text": Param(_line, required=True),
        "subtitle": Param(_text, ""),
        "duration": Param(_number(0.5, 600), 3.0),
        "size": Param(_number(1, 30), 8.0),
        "align": Param(_choice("left", "center", "right"), "center"),
        "color": Param(_colour, "#F6F2E9"),
        "background": Param(_colour, "none"),
        **_motion("mask", "line"),
        **_FONT,
    },
    "lower_third": {
        "name": Param(_line, required=True),
        "role": Param(_text, ""),
        "duration": Param(_number(1, 600), 4.0),
        "position": Param(_choice("left", "right"), "left"),
        "color": Param(_colour, "#FFFFFF"),
        "accent": Param(_colour, "#E8B04A"),
        **_motion("mask", "none"),
        **_FONT,
    },
    "kinetic_caption": {
        "words": Param(_words, required=True),
        "duration": Param(_number(0, 3600), 0.0),
        "size": Param(_number(1, 30), 8.0),
        "position": Param(_choice("top", "center", "bottom"), "bottom"),
        "color": Param(_colour, "#FFFFFF"),
        "highlight": Param(_colour, "#FFD23F"),
        "max_words": Param(_number(1, 12), 4.0),
        "gap": Param(_number(0, 10), 0.6),
        **_FONT,
    },
    "prop_card": {
        "kind": Param(_choice("document", "sign"), "document"),
        "title": Param(_line, required=True),
        "lines": Param(_lines, []),
        "duration": Param(_number(1, 600), 4.0),
        "paper": Param(_colour, "#EFE6D2"),
        "ink": Param(_colour, "#2A2420"),
        "angle": Param(_number(-15, 15), -2.0),
        "stamp": Param(_text, ""),
        "stamp_at": Param(_number(0, 600), 1.5),
        **_FONT,
    },
    "counter": {
        "to": Param(_number(-1e12, 1e12), required=True),
        "from": Param(_number(-1e12, 1e12), 0.0),
        "format": Param(_choice("number", "clock", "stopwatch"), "number"),
        "decimals": Param(_number(0, 6), 0.0),
        "prefix": Param(_text, ""),
        "suffix": Param(_text, ""),
        "label": Param(_text, ""),
        "count": Param(_number(0.1, 600), 2.0),
        "count_ease": Param(_choice(*EASINGS), "expo-out"),
        "duration": Param(_number(0.5, 600), 4.0),
        "size": Param(_number(1, 40), 16.0),
        "color": Param(_colour, "#F6F2E9"),
        "accent": Param(_colour, "#E8B04A"),
        "background": Param(_colour, "none"),
        **_motion("rise", "none"),
        **_FONT,
    },
    "end_card": {
        "brand": Param(_line, required=True),
        "tagline": Param(_text, ""),
        "link": Param(_text, ""),
        "logo": Param(_file, None),
        "duration": Param(_number(1, 600), 4.0),
        "size": Param(_number(1, 30), 9.0),
        "color": Param(_colour, "#F6F2E9"),
        "accent": Param(_colour, "#E8B04A"),
        "background": Param(_colour, "#0E0E10"),
        "safe": Param(_insets, _BROADCAST_SAFE),
        **_motion("mask", "word"),
        **_FONT,
    },
    # A slogan bar that drops in from `from_scale` times its size and overshoots as it lands, `slam`
    # seconds after its start.
    "slam_banner": {
        "text": Param(_line, required=True),
        "duration": Param(_number(0.5, 600), 3.0),
        "size": Param(_number(1, 30), 7.0),
        "position": Param(_choice("top", "center", "bottom"), "center"),
        "tilt": Param(_number(-30, 30), -6.0),
        "color": Param(_colour, "#FFFFFF"),
        "background": Param(_colour, "#D7141A"),
        "slam": Param(_number(0.05, 5), 0.3),
        "from_scale": Param(_number(1, 10), 3.0),
        "exit": Param(_number(0, 10), 0.25),
        **_FONT,
    },
    # A logo held over the film, such as a watermark; `size` is its width in frame widths.
    "logo": {
        "logo": Param(_file, required=True),
        "position": Param(
            _choice("top_left", "top_right", "bottom_left", "bottom_right", "center"), "top_right"
        ),
        "size": Param(_number(0.01, 1), 0.12),
        "duration": Param(_number(0.1, 36000), 4.0),
        "fade_in": Param(_number(0, 600), 0.0),
        "fade_out": Param(_number(0, 600), 0.0),
        "safe": Param(_insets, _BROADCAST_SAFE),
    },
    # The x-height defaults to 30 of 1080 lines of the short side (BCAP superimposed-text guidance
    # 5.5).
    "legal_super": {
        "text": Param(_line, required=True),
        "x_height": Param(_number(1, 20), 2.78),
        "safe": Param(_insets, _BROADCAST_SAFE),
        "duration": Param(_number(0.5, 600), 4.0),
        "fade": Param(_number(0, 2), 0.2),
        "color": Param(_colour, "#F6F2E9"),
        "background": Param(_colour, "#0E0E10"),
        **_FONT,
    },
}


@dataclass(frozen=True)
class TemplateJob:
    page: Path
    params: dict[str, Any]
    mounts: dict[str, Path]


def template_name(page: str) -> str | None:
    return page[len(TEMPLATE_PREFIX) :] if page.startswith(TEMPLATE_PREFIX) else None


def resolve_template(name: str, given: Mapping[str, Any] | None) -> TemplateJob:
    """The page, the full parameters and the font mount of template `name` for `given`."""
    spec = TEMPLATES.get(name)
    if spec is None:
        raise GraphicsError(f"no template {name!r}; the templates are {', '.join(TEMPLATES)}")
    given = dict(given or {})
    unknown = sorted(set(given) - set(spec))
    if unknown:
        raise GraphicsError(
            f"template {name} has no parameter {', '.join(unknown)}; it takes {', '.join(spec)}"
        )
    params: dict[str, Any] = {}
    for key, param in spec.items():
        if key in given:
            params[key] = param.check(f"{name}.{key}", given[key])
        elif param.required:
            raise GraphicsError(f"template {name} needs the parameter {key}")
        else:
            params[key] = param.default
    _fit_timing(name, params, given)
    mounts: dict[str, Path] = {}
    # The logo template draws no words, so it takes no font.
    mount_font(params, mounts)
    logo = params.pop("logo", None)
    if logo:
        mounts[LOGO_MOUNT] = Path(logo).parent
        params["logo_url"] = LOGO_MOUNT + Path(logo).name
    if name == "kinetic_caption" and not params["duration"]:
        params["duration"] = params["words"][-1]["end"] + 0.3
    return TemplateJob(DATA / "templates" / f"{name}.html", params, mounts)


def mount_font(params: dict[str, Any], mounts: dict[str, Path]) -> None:
    """Swaps `font_file` (an absolute path) for the `font_url` that `ffkit.loadFont()` reads."""
    font = params.pop("font_file", None)
    if font:
        mounts[FONT_MOUNT] = Path(font).parent
        params["font_url"] = FONT_MOUNT + Path(font).name


def custom_font_path(where: str, value: object, base: Path) -> str:
    """The font file of a custom page's `params.font_file`, taken from `base` when relative."""
    named = _text(f"{where}.params.font_file", value)
    return _file(f"{where}.params.font_file", str(base / Path(named).expanduser()))


def _fit_timing(name: str, params: dict[str, Any], given: Mapping[str, Any]) -> None:
    """Fits the default entrance and exit into a short page, as a third of it each at most; an
    entrance the caller set that ends after the exit starts is refused, since the units would leave
    before they are in."""
    if "enter" not in params:
        return
    for key in ("enter", "exit"):
        if key not in given:
            params[key] = min(params[key], params["duration"] / 3)
    entered = params["delay"] + params["enter"]
    leaves = params["duration"] - params["exit"]
    if entered > leaves:
        raise GraphicsError(
            f"template {name}: delay {params['delay']:g} s + enter {params['enter']:g} s ends at "
            f"{entered:g} s, after the exit starts at {leaves:g} s of {params['duration']:g} s"
        )
