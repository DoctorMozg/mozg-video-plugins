"""In-memory stand-ins for the part of Resolve's scripting API the dvrkit tools call.

A fake copies only what was measured on the real application, so a tool that relies on more fails.
"""

from __future__ import annotations

from resolve_fakes.archive import DRP, make_drp
from resolve_fakes.fusion import FakeComp, FakeTool
from resolve_fakes.items import FakeGraph, FakeItem, StaleHandle
from resolve_fakes.pool import FakeFolder, FakePool
from resolve_fakes.project import (
    MEASURED_PAGES,
    MOUNTED_VOLUME,
    FakeManager,
    FakeProject,
    FakeResolve,
    as_api,
    make_resolve,
    project_at,
)
from resolve_fakes.render import FakeMediaStorage, FakeUi
from resolve_fakes.timeline import FakeClip, FakeTimeline, FakeTimelineClip

__all__ = [
    "DRP",
    "MEASURED_PAGES",
    "MOUNTED_VOLUME",
    "FakeClip",
    "FakeComp",
    "FakeFolder",
    "FakeGraph",
    "FakeItem",
    "FakeManager",
    "FakeMediaStorage",
    "FakePool",
    "FakeProject",
    "FakeResolve",
    "FakeTimeline",
    "FakeTimelineClip",
    "FakeTool",
    "FakeUi",
    "StaleHandle",
    "as_api",
    "make_drp",
    "make_resolve",
    "project_at",
]
