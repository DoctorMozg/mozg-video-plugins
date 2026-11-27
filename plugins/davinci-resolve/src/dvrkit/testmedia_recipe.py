"""How a test clip looks and sounds, and the ffmpeg command line that makes it.

The picture is a slow gradient with a soft vignette, a text card and a progress bar. The sound is a
quiet pad. Each defect of a kind is one ffmpeg setting, measured on ffmpeg 6.1.1:

- drift: every timestamp stays on the 1/24 s grid and only the last packet lasts longer, so
  r_frame_rate stays 24/1 while avg_frame_rate falls to 23.94. That needs no B-frames, a finer
  encoder time base, pass-through timing and a setts filter on the packets. Moving the last
  presentation time instead makes ffprobe guess a rate of 120/1.
- aigc tag: the muxer drops a free-form key unless the movflags say use_metadata_tags.
- audio offset: video and audio come from separate finite sources of their own lengths. One filter
  graph for both, or -frames:v, ends the longer stream with the shorter one.
- damaged: the moov atom sits first (faststart), so a file cut in half still opens.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dvrkit.report import clipped
from dvrkit.testmedia_kinds import (
    DRIFT_TARGET_FPS,
    ClipError,
    ClipKind,
    ClipPlan,
    Codec,
    require_instance,
)
from dvrkit.validate import is_number, require_size, require_text, require_whole

LOG = logging.getLogger(__name__)

FOOTER = "davinci-resolve plugin test media"
TITLE_COLOUR = "0xF6F2E9"
CAPTION_COLOUR = "0xDCE4EA"
# Average glyph advance of DejaVu Sans in ems with a margin: a line made of ordinary words fits.
ADVANCE_REGULAR = 0.60
ADVANCE_BOLD = 0.66
SAFE_FRACTION = 0.8
# Type sizes are fractions of the layout unit; the rest are fractions of the card's height.
TITLE_EM = 0.075
CAPTION_EM = 0.040
FOOTER_EM = 0.026
TITLE_LEADING = 1.2
CAPTION_LEADING = 1.45
BLOCK_GAP_EM = 0.03
BLOCK_CENTRE = 0.44
TOP_MARGIN = 0.10
BAR_TOP = 0.905
BAR_THICKNESS = 0.006
FOOTER_GAP = 0.012
# A handheld card is laid out in a smaller box so that its text stays in the central 80 percent
# after the zoom and the wobble.
HANDHELD_FILL = 0.88
HANDHELD_ZOOM = 1.06
SHRINK_STEP = 0.9
SHRINK_LIMIT = 12
MIN_FONT_PX = 2
GRADIENT_SPEED = 0.008
GRADIENT_SEED = 7
FILL_LUMA = 235
TRACK_LUMA = 70
# The pad is calibrated to about -26 LUFS; mono needs 3 dB more because it is 3 dB quieter.
PAD_GAIN_DB = {1: -15.3, 2: -18.3}
FADE_S = 0.4
# Packet durations of the drift kind are counted in these ticks.
DRIFT_TICKS = 12288
DAMAGED_KEEP = 0.5
TIMEOUT_BASE_S = 60.0
TIMEOUT_PER_SECOND_S = 4.0
OUTPUT_MOVFLAGS = "+faststart"
_OPTION_SPECIAL = "\\':"
_GRAPH_SPECIAL = "\\',;[]"
_H264_OPTIONS = {"-c:v": "libx264", "-preset": "veryfast", "-crf": "23", "-pix_fmt": "yuv420p"}
_HEVC_OPTIONS = {
    "-c:v": "libx265",
    "-preset": "veryfast",
    "-crf": "26",
    "-pix_fmt": "yuv420p10le",
    "-profile:v": "main10",
    "-x265-params": "log-level=error",
    "-tag:v": "hvc1",
    "-color_primaries": "bt709",
    "-color_trc": "bt709",
    "-colorspace": "bt709",
    "-color_range": "tv",
}


@dataclass(frozen=True)
class _Partial:
    """One sine of the pad; the right channel hears it `detune` Hz higher."""

    hertz: float
    level: float
    tremolo_hz: float
    phase: float
    detune: float


_PARTIALS = (
    _Partial(130.81, 0.50, 0.21, 0.0, 0.350),
    _Partial(196.00, 0.35, 0.33, 1.0, 0.525),
    _Partial(293.66, 0.20, 0.13, 2.0, 0.788),
)


def _require_plan(plan: object) -> ClipPlan:
    return require_instance(plan, ClipPlan, "plan")


class MissingFontError(ClipError):
    """The font file the cards are drawn with is not there."""

    def __init__(self, path: Path) -> None:
        super().__init__(
            f"font file not found: {path}; the cards need DejaVu Sans "
            "(Debian and Ubuntu: apt install fonts-dejavu-core)"
        )
        self.path = path


@dataclass(frozen=True)
class FontPaths:
    bold: Path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    regular: Path = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")

    def __post_init__(self) -> None:
        require_instance(self.bold, Path, "bold")
        require_instance(self.regular, Path, "regular")

    def require(self) -> None:
        """Refuses a missing font before ffmpeg starts, since ffmpeg's own message is cryptic."""
        for path in (self.bold, self.regular):
            if not path.is_file():
                LOG.warning("font file %s is missing", path)
                raise MissingFontError(path)


DEFAULT_FONTS = FontPaths()


@dataclass(frozen=True)
class CardText:
    title: str
    caption: str
    footer: str = FOOTER


@dataclass(frozen=True)
class TextLine:
    text: str
    bold: bool
    size: int
    y: int
    colour: str
    alpha: float


@dataclass(frozen=True)
class Bar:
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class CardLayout:
    lines: tuple[TextLine, ...]
    bar: Bar


def _backslash(text: str, special: str) -> str:
    return "".join("\\" + char if char in special else char for char in text)


def escape_option(text: str) -> str:
    """Escapes a value for a filter option in the two layers ffmpeg undoes: the option list, then
    the graph. Quoting instead of escaping breaks on an apostrophe, a colon or a backslash."""
    require_text(text, "text")
    for char in text:
        if not char.isprintable():
            raise ValueError(
                f"text must be one printable line, got {char!r} in {clipped(repr(text))}"
            )
    return _backslash(_backslash(text, _OPTION_SPECIAL), _GRAPH_SPECIAL)


def _greedy_wrap(words: list[str], max_chars: int) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in words:
        # A word longer than a line is cut, since drawtext does not wrap on its own.
        while len(word) > max_chars:
            if current:
                lines.append(current)
                current = ""
            lines.append(word[:max_chars])
            word = word[max_chars:]
        trial = f"{current} {word}" if current else word
        if len(trial) <= max_chars:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def wrap_text(text: str, max_chars: int) -> tuple[str, ...]:
    """Word wrap, narrowed as far as the line count allows so the last line is not one orphan."""
    require_text(text, "text")
    require_whole(max_chars, "max_chars", 1)
    words = text.split()
    lines = _greedy_wrap(words, max_chars)
    # Narrowing starts at the widest line, since a wider limit changes nothing, and stops at the
    # longest word, since a narrower one would cut it in two.
    widest = max(len(line) for line in lines)
    longest = max(len(word) for word in words)
    for narrower in range(widest - 1, longest - 1, -1):
        candidate = _greedy_wrap(words, narrower)
        if len(candidate) != len(lines):
            break
        lines = candidate
    return tuple(lines)


@dataclass(frozen=True)
class _Box:
    """The part of the frame a card is laid out in; `edge` is the gap above it."""

    width: float
    height: float
    edge: float


def _chars_per_line(box_width: float, size: int, advance: float) -> int:
    return max(1, int(SAFE_FRACTION * box_width // (size * advance)))


def _arrange(unit: float, box: _Box, frame_width: int, text: CardText) -> CardLayout | None:
    """Places the lines for one unit of text size; None when the block does not fit its box."""
    title_px = max(MIN_FONT_PX, round(TITLE_EM * unit))
    caption_px = max(MIN_FONT_PX, round(CAPTION_EM * unit))
    footer_px = max(MIN_FONT_PX, round(FOOTER_EM * unit))
    title = wrap_text(text.title, _chars_per_line(box.width, title_px, ADVANCE_BOLD))
    caption = wrap_text(text.caption, _chars_per_line(box.width, caption_px, ADVANCE_REGULAR))
    title_step = round(title_px * TITLE_LEADING)
    caption_step = round(caption_px * CAPTION_LEADING)
    gap = round(BLOCK_GAP_EM * unit)
    block = len(title) * title_step + gap + len(caption) * caption_step
    bar_y = round(box.edge + BAR_TOP * box.height)
    footer_y = bar_y - footer_px - round(FOOTER_GAP * box.height)
    top = round(box.edge + BLOCK_CENTRE * box.height - block / 2)
    if top < box.edge + TOP_MARGIN * box.height or top + block > footer_y - gap:
        return None
    lines: list[TextLine] = []
    y = top
    for line in title:
        lines.append(TextLine(line, True, title_px, y, TITLE_COLOUR, 1.0))
        y += title_step
    y += gap
    for line in caption:
        lines.append(TextLine(line, False, caption_px, y, CAPTION_COLOUR, 0.95))
        y += caption_step
    lines.append(TextLine(text.footer, False, footer_px, footer_y, CAPTION_COLOUR, 0.6))
    bar_w = round(SAFE_FRACTION * box.width)
    bar = Bar(
        round((frame_width - bar_w) / 2), bar_y, bar_w, max(2, round(BAR_THICKNESS * box.height))
    )
    return CardLayout(tuple(lines), bar)


def layout_card(size: tuple[int, int], text: CardText, fill: float = 1.0) -> CardLayout:
    """Lines and bar for a card; `fill` is the part of the frame the card is laid out in."""
    width, height = require_size(size, "size")
    require_instance(text, CardText, "text")
    for name, value in (("title", text.title), ("caption", text.caption), ("footer", text.footer)):
        require_text(value, name)
    if not is_number(fill) or not 0 < fill <= 1:
        raise ValueError(f"fill must be above 0 and at most 1, got {fill!r}")
    box = _Box(width * fill, height * fill, height * (1 - fill) / 2)
    unit = min(box.width, 1.3 * box.height)
    for _ in range(SHRINK_LIMIT):
        layout = _arrange(unit, box, width, text)
        if layout is not None:
            return layout
        unit *= SHRINK_STEP
    LOG.warning(
        "the text of a %dx%d card does not fit after %d shrinks", width, height, SHRINK_LIMIT
    )
    raise ClipError(
        f"the card text does not fit a {width}x{height} picture: {clipped(text.caption)}"
    )


def plan_layout(plan: ClipPlan) -> CardLayout:
    _require_plan(plan)
    fill = HANDHELD_FILL if plan.kind.handheld else 1.0
    return layout_card(plan.size, CardText(plan.kind.title, plan.caption), fill)


def _source_seconds(plan: ClipPlan) -> float:
    # Half a frame short of the last frame's end, so rounding cannot add or drop a frame.
    return (plan.frames - 0.5) / plan.kind.fps


def background_source(plan: ClipPlan) -> str:
    _require_plan(plan)
    width, height = plan.size
    palette = plan.kind.palette
    return (
        f"gradients=s={width}x{height}:r={plan.kind.fps}:c0={palette.start}:c1={palette.end}"
        f":x0=0:y0=0:x1={width}:y1={height}:speed={GRADIENT_SPEED}:seed={GRADIENT_SEED}"
        f":nb_colors=2:d={_source_seconds(plan):.6f}"
    )


def bar_source(plan: ClipPlan, layout: CardLayout) -> str:
    """A strip that fills from the left, one frame at a time, and is full on the last frame."""
    _require_plan(plan)
    bar = require_instance(layout, CardLayout, "layout").bar
    return (
        f"nullsrc=s={bar.width}x{bar.height}:r={plan.kind.fps}:d={_source_seconds(plan):.6f}"
        f",format=gray,geq=lum='if(lt(X,W*N/{plan.frames - 1}),{FILL_LUMA},{TRACK_LUMA})'"
    )


def drawtext_filter(line: TextLine, fonts: FontPaths = DEFAULT_FONTS) -> str:
    """One drawtext filter that sets the line across the middle of the frame."""
    require_instance(line, TextLine, "line")
    require_instance(fonts, FontPaths, "fonts")
    font = fonts.bold if line.bold else fonts.regular
    return (
        f"drawtext=fontfile={escape_option(str(font))}:text={escape_option(line.text)}"
        f":expansion=none:fontsize={line.size}:fontcolor={line.colour}@{line.alpha:g}"
        f":x=(w-text_w)/2:y={line.y}:shadowx=1:shadowy=1:shadowcolor=black@0.35"
    )


def _handheld(plan: ClipPlan) -> str:
    """Zooms a little and sways the crop by two unrelated sines per axis: it reads as a hand."""
    width, height = plan.size
    sway_x = "0.010*ow*sin(2*PI*0.55*t)+0.005*ow*sin(2*PI*1.7*t+1.3)"
    sway_y = "0.008*oh*sin(2*PI*0.43*t+0.7)+0.004*oh*sin(2*PI*1.3*t+2.1)"
    # scale rounds to whole pixels and bends the pixel aspect to compensate; cameras write 1:1.
    return (
        f"scale=iw*{HANDHELD_ZOOM}:ih*{HANDHELD_ZOOM},"
        f"crop={width}:{height}:x=(iw-ow)/2+{sway_x}:y=(ih-oh)/2+{sway_y},setsar=1"
    )


def video_graph(plan: ClipPlan, layout: CardLayout, fonts: FontPaths = DEFAULT_FONTS) -> str:
    """The filter graph: input 0 is the background and input 1 the progress strip."""
    kind = _require_plan(plan).kind
    require_instance(layout, CardLayout, "layout")
    require_instance(fonts, FontPaths, "fonts")
    card = ",".join(
        ["vignette=angle=PI/6:eval=init", *(drawtext_filter(line, fonts) for line in layout.lines)]
    )
    if kind.codec is Codec.HEVC:
        convert = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p10le"
    else:
        convert = "format=yuv420p"
    bar = layout.bar
    overlay = f"[card][1:v]overlay=x={bar.x}:y={bar.y},{convert}"
    parts = [f"[0:v]{card}[card]"]
    if kind.handheld:
        parts += [f"{overlay}[still]", f"[still]{_handheld(plan)}[v]"]
    else:
        parts.append(f"{overlay}[v]")
    return ";".join(parts)


def _expression(partials: tuple[_Partial, ...], right: bool) -> str:
    terms = []
    for partial in partials:
        hertz = partial.hertz + (partial.detune if right else 0.0)
        tremolo = f"(0.7+0.3*sin(2*PI*{partial.tremolo_hz}*t+{partial.phase:g}))"
        terms.append(f"{partial.level:.2f}*sin(2*PI*{hertz:.3f}*t)*{tremolo}")
    return "+".join(terms)


def audio_source(plan: ClipPlan) -> str:
    """Three sines a fifth apart under slow tremolo; the right channel is slightly detuned."""
    audio = _require_plan(plan).kind.audio
    if audio is None:
        raise ValueError(f"the kind {plan.kind.name} has no audio")
    sides = [False] if audio.channels == 1 else [False, True]
    expressions = "|".join(_expression(_PARTIALS, right) for right in sides)
    layout = "mono" if audio.channels == 1 else "stereo"
    return f"aevalsrc=exprs='{expressions}':s={audio.rate}:d={plan.audio_seconds:.6f}:c={layout}"


def audio_filter(plan: ClipPlan) -> str:
    audio = _require_plan(plan).kind.audio
    if audio is None:
        raise ValueError(f"the kind {plan.kind.name} has no audio")
    fade_out_at = plan.audio_seconds - FADE_S
    return (
        f"lowpass=f=1200,afade=t=in:st=0:d={FADE_S},afade=t=out:st={fade_out_at:.6f}:d={FADE_S}"
        f",volume={PAD_GAIN_DB[audio.channels]}dB"
    )


def _drift_ticks(plan: ClipPlan) -> int:
    """How much longer the last packet lasts so that the average rate falls to the target."""
    extra_s = plan.frames * (1 / DRIFT_TARGET_FPS - 1 / plan.kind.fps)
    return round(extra_s * DRIFT_TICKS)


def _flatten(options: Mapping[str, str]) -> list[str]:
    return [word for pair in options.items() for word in pair]


def _video_arguments(plan: ClipPlan) -> list[str]:
    options = dict(_HEVC_OPTIONS if plan.kind.codec is Codec.HEVC else _H264_OPTIONS)
    if plan.kind.drift:
        last, extra = plan.frames - 1, _drift_ticks(plan)
        options["-bf"] = "0"
        options["-fps_mode"] = "passthrough"
        options["-enc_time_base"] = f"1/{DRIFT_TICKS}"
        options["-bsf:v"] = f"setts=duration='if(eq(N,{last}),DURATION+{extra},DURATION)'"
    return _flatten(options)


def _container_arguments(kind: ClipKind) -> list[str]:
    if kind.container_tag is None:
        return ["-movflags", OUTPUT_MOVFLAGS]
    key, value = kind.container_tag
    return ["-metadata", f"{key}={value}", "-movflags", f"{OUTPUT_MOVFLAGS}+use_metadata_tags"]


def ffmpeg_timeout(plan: ClipPlan) -> float:
    """Seconds ffmpeg may take; a 4 s clip needs about one, so this is only a last resort."""
    _require_plan(plan)
    return TIMEOUT_BASE_S + TIMEOUT_PER_SECOND_S * plan.seconds


def build_command(plan: ClipPlan, output: Path, fonts: FontPaths = DEFAULT_FONTS) -> list[str]:
    """The ffmpeg command that writes the clip of `plan` to `output` as an MP4."""
    _require_plan(plan)
    require_instance(output, Path, "output")
    require_instance(fonts, FontPaths, "fonts")
    layout = plan_layout(plan)
    audio = plan.kind.audio
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-n"]
    command += ["-f", "lavfi", "-i", background_source(plan)]
    command += ["-f", "lavfi", "-i", bar_source(plan, layout)]
    if audio is not None:
        command += ["-f", "lavfi", "-i", audio_source(plan)]
    command += ["-filter_complex", video_graph(plan, layout, fonts)]
    if audio is not None:
        command += ["-af", audio_filter(plan)]
    command += ["-map", "[v]"]
    command += ["-map", "2:a"] if audio is not None else ["-an"]
    command += _video_arguments(plan)
    if audio is not None:
        sound = {"-c:a": "aac", "-b:a": "128k", "-ar": str(audio.rate), "-ac": str(audio.channels)}
        command += _flatten(sound)
    command += _container_arguments(plan.kind)
    # An absolute path cannot be mistaken for an option.
    command += ["-f", "mp4", str(output.absolute())]
    return command


def truncate_clip(path: Path) -> int:
    """Cuts a finished file to half its size; the container still opens, the picture stops early."""
    size = require_instance(path, Path, "path").stat().st_size
    if size < 2:
        raise ClipError(f"{path} is too small to damage: {size} bytes")
    kept = int(size * DAMAGED_KEEP)
    os.truncate(path, kept)
    LOG.info("damaged %s: kept %d of %d bytes", path.name, kept, size)
    return kept
