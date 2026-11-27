"""Rule data and finding texts shared by the Python and Lua scanners, so both report alike."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path

from dvrkit.api_classes import BANNED_NAMES, banned_reason
from dvrkit.guard_types import ClassOf, Finding

# Calls only the Resolve API has: a helper that is handed the project by its caller names no
# import, yet a call like these shows it works on Resolve objects and must be scanned.
ENTRY_CALLS = (
    "GetProjectManager",
    "GetMediaPool",
    "GetMediaStorage",
    "GetCurrentTimeline",
    "GetTimelineByIndex",
    "GetItemListInTrack",
    "CreateEmptyTimeline",
    "CreateTimelineFromClips",
    "AppendToTimeline",
    "ImportTimelineFromFile",
    "SetRenderSettings",
    "LoadRenderPreset",
    "AddRenderJob",
    "GetRenderJobList",
)
# Banned calls count as entry calls too, except the names other programs use as well.
BANNED_CALLS = (
    "ArchiveProject",
    "RenderWithQuickExport",
    "DisableBackgroundTasksForCurrentResolveSession",
    "DeleteAllRenderJobs",
    "DeleteBurnInPreset",
    "DeleteClipMattes",
    "DeleteClips",
    "DeleteColorGroup",
    "DeleteFolders",
    "DeleteFusionCompByName",
    "DeleteKeyboardPreset",
    "DeleteLayoutPreset",
    "DeleteMarkerAtFrame",
    "DeleteMarkerByCustomData",
    "DeleteMarkersByColor",
    "DeleteProjectSettingsPreset",
    "DeleteRenderJob",
    "DeleteRenderPreset",
    "DeleteStills",
    "DeleteTakeByIndex",
    "DeleteTimelines",
    "DeleteUserPreferencesPreset",
    "DeleteVersionByName",
)
RESOLVE_MARKERS = re.compile(
    "|".join(("DaVinciResolveScript", "scriptapp", "fusionscript", *ENTRY_CALLS, *BANNED_CALLS))
)
RISKY_IMPORT_CALLS = frozenset({"ImportProject", "ImportTimelineFromFile"})
RISKY_IMPORT_SUFFIXES = frozenset({".drp", ".drt", ".drfx", ".setting"})
# YouTube, Vimeo and TikTok presets are in Resolve 21.1.1.10; the other two are older web presets.
UPLOAD_PRESET = re.compile(r"youtube|vimeo|tiktok|dropbox|twitter", re.IGNORECASE)
UPLOAD_KEY = "EnableUpload"
TARGET_KEY = "TargetDir"
PRESET_CALL = "LoadRenderPreset"


def inside(path: str, roots: Sequence[Path]) -> bool:
    """True when an absolute path lies in one of the roots; a relative path never does."""
    if not os.path.isabs(path):
        return False
    target = Path(os.path.normpath(path))
    return any(target == root or root in target.parents for root in roots)


def _normal(path: Path) -> Path:
    return Path(os.path.normpath(path))


class RuleBook:
    """Classification plus the texts of the rules that look at names, strings and paths."""

    def __init__(
        self,
        classes: ClassOf,
        render_roots: Sequence[Path] = (),
        project_dir: Path | None = None,
    ) -> None:
        self._classes = classes
        self._roots = tuple(_normal(root) for root in render_roots)
        self._project_dir = _normal(project_dir) if project_dir else None

    def is_banned(self, name: str) -> bool:
        # BANNED_NAMES is enforced even when the injected classifier has never heard of a name.
        return name in BANNED_NAMES or self._classes(name) == "banned"

    def banned(self, name: str, line: int | None) -> Finding:
        """G1 for Delete* names, G2 for the rest."""
        reason = banned_reason(name)
        if name.startswith("Delete"):
            return Finding(
                "G1", "deny", f"{name} is banned: {reason}; ask the user to do it in Resolve", line
            )
        return Finding("G2", "deny", f"{name} is banned: {reason}", line)

    def banned_string(self, text: str, line: int | None) -> Finding | None:
        """G4. Only identifier-shaped text counts, so "DeleteClips is off" is not flagged."""
        if text.isidentifier() and self.is_banned(text):
            return Finding("G4", "deny", f"{text!r} is a banned call name, even as a string", line)
        return None

    @staticmethod
    def upload_key(line: int | None) -> Finding:
        message = (
            f"{UPLOAD_KEY} may only appear as a key set to a literal false: uploads publish outward"
        )
        return Finding("G5", "deny", message, line)

    @staticmethod
    def upload_preset(preset: str, line: int | None) -> Finding | None:
        if UPLOAD_PRESET.search(preset):
            message = f"render preset {preset!r} uploads outward; set the render settings by hand"
            return Finding("G5", "deny", message, line)
        return None

    def render_target(self, path: str, line: int | None) -> Finding | None:
        """G6 for a literal render folder outside the configured roots."""
        if inside(path, self._roots):
            return None
        roots = ", ".join(str(root) for root in self._roots) or "none configured"
        message = f"render {TARGET_KEY} {path!r} is outside the render roots ({roots})"
        return Finding("G6", "deny", message, line)

    def project_import(self, callee: str, path: str, line: int | None) -> Finding | None:
        """G8 for a project, template or settings file from outside the project folder."""
        if Path(path).suffix.lower() not in RISKY_IMPORT_SUFFIXES:
            return None
        if self._project_dir is not None and inside(path, [self._project_dir]):
            return None
        message = f"{callee} of {path!r} brings in a file from outside the project folder"
        return Finding("G8", "ask", message, line)

    def remember(self, name: str, writes: set[str], unknown: set[str]) -> None:
        """Sort a called name into the write set, or into unknown when it looks like an API call."""
        api_class = self._classes(name)
        if api_class == "write":
            writes.add(name)
        elif api_class is None and name[:1].isupper() and not name.isupper():
            unknown.add(name)


def is_resolve_script(source: str) -> bool:
    return bool(RESOLVE_MARKERS.search(source))
