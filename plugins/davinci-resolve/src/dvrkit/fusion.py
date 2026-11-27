"""Fusion calls a composition needs, each one read back: inputs appear lazily, writes can vanish."""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol, Self, TypeGuard

from dvrkit.errors import ResolveError, require

logger = logging.getLogger("dvrkit.fusion")

VALUE_TOLERANCE = 1e-4
PUT_ATTEMPTS = 10
PUT_PAUSE_S = 0.02
# Image tools clamp at 1.0 unless they work in 32-bit float; merges follow their background.
FLOAT32 = 4
FLOAT_TOOLS = frozenset({"Background", "TextPlus"})
SPLINE = "BezierSpline"

Keys = Sequence[tuple[int, float]]
Range = tuple[float, float]


class FusionTool(Protocol):
    """The Fusion tool calls used here; SetInput answers None whether or not it worked."""

    def SetInput(self, name: str, value: object, time: float | None = None) -> object: ...
    def GetInput(self, name: str, time: float | None = None) -> object: ...
    def ConnectInput(self, name: str, source: Self) -> bool: ...
    def AddModifier(self, name: str, modifier: str) -> object: ...
    def GetAttrs(self) -> dict[str, object]: ...
    def SetAttrs(self, attrs: dict[str, object]) -> object: ...


class FusionComp(Protocol):
    def AddTool(self, tool_id: str) -> FusionTool | None: ...
    def FindTool(self, name: str) -> FusionTool | None: ...


def tool_name(tool: FusionTool) -> str:
    return str(tool.GetAttrs().get("TOOLS_Name", "an unnamed tool"))


def _require_text(value: object, what: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{what} must be a non-empty text, got {value!r}")


def _is_number(value: object) -> TypeGuard[float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require_checkable(name: str, value: object) -> None:
    """Refuses, before anything is sent, a value that could never read back as written."""
    if isinstance(value, (list, tuple)):
        if not value or not all(_is_number(part) for part in value):
            raise ValueError(
                f"{name}: a point holds at least one number and only numbers, got {value!r}"
            )
        numbers: Sequence[object] = value
    else:
        numbers = (value,)
    for number in numbers:
        if _is_number(number) and not math.isfinite(number):
            raise ValueError(f"{name}: {number!r} would never read back as written")


def _close(found: object, wanted: float) -> bool:
    return _is_number(found) and abs(found - wanted) <= VALUE_TOLERANCE


def _inside(value: float, within: Range) -> bool:
    low, high = within
    return low - VALUE_TOLERANCE <= value <= high + VALUE_TOLERANCE


def _matches(found: object, wanted: object) -> bool:
    """A point reads back as {1: x, 2: y}; numbers match within a tolerance, the rest exactly."""
    if isinstance(wanted, (list, tuple)):
        return isinstance(found, dict) and all(
            _close(found.get(index), part) for index, part in enumerate(wanted, start=1)
        )
    if _is_number(wanted):
        return _close(found, wanted)
    return found == wanted


def put(
    tool: FusionTool,
    name: str,
    value: object,
    pause: Callable[[float], None] = time.sleep,
) -> None:
    """Writes an input until it reads back as written; early writes to a fresh element vanish."""
    _require_text(name, "an input name")
    _require_checkable(name, value)
    found: object = None
    for attempt in range(1, PUT_ATTEMPTS + 1):
        tool.SetInput(name, value)
        found = tool.GetInput(name)
        if _matches(found, value):
            if attempt > 1:
                logger.debug("%s: %s took %d tries", tool_name(tool), name, attempt)
            return
        if attempt < PUT_ATTEMPTS:
            pause(PUT_PAUSE_S)
    raise ResolveError(
        f"{tool_name(tool)}: {name} did not take {value!r} in {PUT_ATTEMPTS} tries, "
        f"it reads {found!r}"
    )


def put_all(tool: FusionTool, values: Mapping[str, object]) -> None:
    """Writes every input in order; a value that can never read back is refused before any write."""
    for name, value in values.items():
        _require_text(name, "an input name")
        _require_checkable(name, value)
    for name, value in values.items():
        put(tool, name, value)


def animate(tool: FusionTool, name: str, keys: Keys, within: Range | None = None) -> None:
    """Keys an input over time and reads each key back; `within` also bounds every frame between."""
    # The input name is checked by the first put, before anything is written.
    _require_keys(name, keys)
    if within is not None:
        _require_range(name, keys, within)
    # AddModifier plants a frame-0 key holding the current value, so the first value goes in first.
    put(tool, name, keys[0][1])
    # The answer of AddModifier is not trusted; the read-back below shows whether it took.
    tool.AddModifier(name, SPLINE)
    for frame, value in keys:
        tool.SetInput(name, value, frame)
    # A stray key shows up as a wrong value at frame 0 or at a key, so all of them are read.
    for frame, value in [(0, keys[0][1]), *keys]:
        found = tool.GetInput(name, frame)
        if not _close(found, value):
            raise ResolveError(
                f"{tool_name(tool)}: {name} reads {found!r} at frame {frame}, expected {value}"
            )
    if within is not None:
        # Smoothing between two keys can bulge past both of them.
        _check_range(tool, name, keys, within)


def _require_keys(name: str, keys: Keys) -> None:
    if not keys:
        raise ValueError(f"{name}: an animation needs at least one key")
    for key in keys:
        if not isinstance(key, (tuple, list)) or len(key) != 2:
            raise ValueError(f"{name}: a key must be a (frame, value) pair, got {key!r}")
        frame, value = key
        if not isinstance(frame, int) or isinstance(frame, bool):
            raise ValueError(f"{name}: key frames must be whole numbers, got {frame!r}")
        if not _is_number(value) or not math.isfinite(value):
            raise ValueError(f"{name}: key values must be finite numbers, got {value!r}")
    if [frame for frame, _ in keys] != sorted({frame for frame, _ in keys}):
        raise ValueError(f"{name}: key frames must be strictly increasing, got {keys}")


def _require_range(name: str, keys: Keys, within: Range) -> None:
    low, high = within
    if not low <= high:
        raise ValueError(f"{name}: the range {low}..{high} is empty")
    outside = [(frame, value) for frame, value in keys if not _inside(value, within)]
    if outside:
        raise ValueError(f"{name}: keys {outside} lie outside the range {low}..{high}")


def _check_range(tool: FusionTool, name: str, keys: Keys, within: Range) -> None:
    for frame in range(keys[0][0], keys[-1][0] + 1):
        found = tool.GetInput(name, frame)
        if not _is_number(found) or not _inside(found, within):
            raise ResolveError(
                f"{tool_name(tool)}: {name} reads {found!r} at frame {frame}, "
                f"outside {within[0]}..{within[1]}"
            )


def prepare_tool(tool: FusionTool, tool_id: str, name: str) -> FusionTool:
    """Names a tool and puts the ones that make pictures into float depth."""
    _require_text(tool_id, "a tool id")
    _require_text(name, "a tool name")
    # SetAttrs answers nothing in Fusion, so the name is read back.
    # A failed rename costs clarity only.
    tool.SetAttrs({"TOOLS_Name": name})
    if tool_name(tool) != name:
        logger.warning("could not name the %s %r", tool_id, name)
    if tool_id in FLOAT_TOOLS:
        put(tool, "Depth", FLOAT32)
    return tool


def add_tool(comp: FusionComp, tool_id: str, name: str) -> FusionTool:
    _require_text(tool_id, "a tool id")
    # Checked before the tool exists, so a bad name leaves nothing behind in the composition.
    _require_text(name, "a tool name")
    tool = comp.AddTool(tool_id)
    if tool is None:
        raise ResolveError(f"Resolve refused to add a {tool_id} to the composition")
    return prepare_tool(tool, tool_id, name)


def find_tool(comp: FusionComp, name: str) -> FusionTool:
    _require_text(name, "a tool name")
    tool = comp.FindTool(name)
    if tool is None:
        raise ResolveError(f"the composition has no tool named {name!r}")
    return tool


def connect(target: FusionTool, name: str, source: FusionTool) -> None:
    _require_text(name, "an input name")
    require(
        target.ConnectInput(name, source),
        f"connect {tool_name(source)} to {name} of {tool_name(target)}",
    )


def paint_background(tool: FusionTool, rgb: tuple[float, float, float], alpha: float) -> None:
    """Fills a Background tool; values above 1 survive only in the float depth add_tool sets."""
    if not isinstance(rgb, (tuple, list)) or len(rgb) != 3:
        raise ValueError(f"rgb must hold red, green and blue, got {rgb!r}")
    if not all(_is_number(channel) for channel in (*rgb, alpha)):
        raise ValueError(f"colour channels must be numbers, got {rgb!r} and alpha {alpha!r}")
    put_all(
        tool,
        {
            "TopLeftRed": rgb[0],
            "TopLeftGreen": rgb[1],
            "TopLeftBlue": rgb[2],
            "TopLeftAlpha": alpha,
        },
    )
