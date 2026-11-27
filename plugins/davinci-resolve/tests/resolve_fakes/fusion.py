"""A Fusion composition that stores what is written to it, with switches for real misbehaviour."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any


class FakeTool:
    def __init__(self, tool_id: str, name: str | None = None) -> None:
        self.tool_id = tool_id
        self.attrs: dict[str, Any] = {"TOOLS_Name": name or tool_id}
        self.inputs: dict[str, Any] = {}
        self.defaults: dict[str, Any] = {}
        self.keys: dict[str, dict[int, float]] = {}
        self.links: dict[str, FakeTool] = {}
        # Writes an input answers True to without storing, per input name (a freshly enabled
        # element does this).
        self.swallow: dict[str, int] = {}
        self.refuse: set[str] = set()
        self.refuse_rename = False
        # AddModifier normally keys the current value at frame 0; this one keys the default.
        self.keys_default_at_zero = False
        # Smoothing between keys can push a curve past them; this adds that much off the keys.
        self.bulge = 0.0

    @property
    def name(self) -> str:
        return str(self.attrs["TOOLS_Name"])

    def SetInput(self, name: str, value: Any, time: float | None = None) -> bool:  # noqa: ANN401
        if name in self.refuse:
            return False
        if self.swallow.get(name, 0) > 0:
            self.swallow[name] -= 1
            return True
        if time is not None and name in self.keys:
            self.keys[name][int(time)] = float(value)
        elif name in self.keys:
            self.keys[name][0] = float(value)
        else:
            self.inputs[name] = value
        return True

    def GetInput(self, name: str, time: float | None = None) -> Any:  # noqa: ANN401
        if name in self.keys:
            return self._spline(name, 0 if time is None else int(time))
        value = self.inputs.get(name, self.defaults.get(name))
        if isinstance(value, (list, tuple)):
            return {index + 1: part for index, part in enumerate(value)}
        return value

    def _spline(self, name: str, frame: int) -> float:
        """Linear between keys and flat outside them, which is all the tests need to see."""
        keys = self.keys[name]
        if frame in keys:
            return keys[frame]
        earlier = [f for f in keys if f < frame]
        later = [f for f in keys if f > frame]
        if not earlier:
            return keys[min(later)]
        if not later:
            return keys[max(earlier)]
        a, b = max(earlier), min(later)
        return keys[a] + (keys[b] - keys[a]) * (frame - a) / (b - a) + self.bulge

    def AddModifier(self, name: str, modifier: str) -> bool:
        if modifier != "BezierSpline":
            return False
        if self.keys_default_at_zero:
            start = float(self.defaults.get(name, 0.0))
        else:
            start = float(self.inputs.get(name, self.defaults.get(name, 0.0)))
        self.keys[name] = {0: start}
        return True

    def ConnectInput(self, name: str, source: FakeTool) -> bool:
        if name in self.refuse:
            return False
        self.links[name] = source
        return True

    def GetAttrs(self) -> dict[str, Any]:
        return dict(self.attrs)

    def SetAttrs(self, attrs: dict[str, Any]) -> None:
        """Answers nothing, as Fusion does; a refused rename shows only in the name that stays."""
        if not self.refuse_rename:
            self.attrs.update(attrs)


class FakeComp:
    """What a title's composition starts with: the Text+ called Template and the MediaOut1."""

    def __init__(self) -> None:
        self.tools: list[FakeTool] = [
            FakeTool("TextPlus", "Template"),
            FakeTool("MediaOut", "MediaOut1"),
        ]
        self.refuse_ids: set[str] = set()
        self.refuse_rename = False
        # Runs on every tool the composition adds, to set up a misbehaving one before use.
        self.on_new_tool: Callable[[FakeTool], None] | None = None

    @classmethod
    def from_text(cls, text: str) -> FakeComp | None:
        """What ImportFusionComp makes of a comp file: a whole `Composition { ... }` is taken
        (sandbox 2026-11-06); a bare `.setting` is refused. Each macro becomes a tool whose
        published inputs (`Input1 = InstanceInput`) are there to be set."""
        if not text.lstrip().startswith("Composition {"):
            return None
        comp = cls()
        comp.tools = []
        for name in re.findall(r"^\t\t(\w+) = GroupOperator \{", text, re.MULTILINE):
            tool = FakeTool("GroupOperator", name)
            for slot in re.findall(r"^\t{4}(\w+) = InstanceInput \{", text, re.MULTILINE):
                tool.defaults[slot] = ""
            comp.tools.append(tool)
        return comp

    def AddTool(self, tool_id: str) -> FakeTool | None:
        if tool_id in self.refuse_ids:
            return None
        tool = FakeTool(tool_id)
        if tool_id == "Transform":
            # A fresh Transform leaves the picture where it is; Center moves it, Pivot only anchors.
            tool.defaults.update(Center=[0.5, 0.5], Pivot=[0.5, 0.5], Size=1.0)
        tool.refuse_rename = self.refuse_rename
        if self.on_new_tool is not None:
            self.on_new_tool(tool)
        self.tools.append(tool)
        return tool

    def FindTool(self, name: str) -> FakeTool | None:
        return next((tool for tool in self.tools if tool.name == name), None)

    def named(self, name: str) -> FakeTool:
        tool = self.FindTool(name)
        if tool is None:
            raise KeyError(f"no tool named {name!r}; there are {[t.name for t in self.tools]}")
        return tool

    def of_kind(self, tool_id: str) -> list[FakeTool]:
        return [tool for tool in self.tools if tool.tool_id == tool_id]
