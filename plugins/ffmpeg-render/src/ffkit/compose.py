"""The `--graphics` side file: overlays of graphics laid over the finished picture. A graphic is a
clip with alpha made earlier (`file`) or a page rendered here (`page`, with `params`), placed at
a timeline time or at an offset into a shot."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ffkit import graphics
from ffkit.errors import GraphicsError
from ffkit.graphics import GraphicsRenderer, PageJob
from ffkit.plan import RenderPlan
from ffkit.probe import FfprobeProber, Prober
from ffkit.templates import (
    FONT_MOUNT,
    LOGO_MOUNT,
    custom_font_path,
    mount_font,
    resolve_template,
    template_name,
)

LOG = logging.getLogger(__name__)

# The default cache, inside the output folder; `--graphics-cache` shares one across renders.
CACHE_FOLDER = "graphics-cache"
# Bumped when the way a page is rendered changes, so old cached clips are not reused.
CACHE_VERSION = 2
_KEYS = {
    "file",
    "page",
    "params",
    "start",
    "shot",
    "offset",
    "duration",
    "x",
    "y",
    "size",
    "w",
    "h",
    "fit",
}
FITS = ("stretch", "contain", "cover")


@dataclass(frozen=True)
class GraphicOverlay:
    """A clip with alpha laid over the film from `start_s` for `duration_s` (to its end when None)
    with its top left corner at x, y."""

    path: Path
    start_s: float
    duration_s: float | None
    x: int = 0
    y: int = 0
    # The box the clip is scaled into (both set, or neither); `fit` says how it fills the box.
    w: int | None = None
    h: int | None = None
    fit: str = "stretch"


def _number(where: str, value: object, low: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value < low:
        raise GraphicsError(f"{where} must be a number of {low:g} or more, got {value!r}")
    return float(value)


def _integer(where: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise GraphicsError(f"{where} must be a whole number of pixels, got {value!r}")
    return value


def _box(entry: Mapping[str, Any]) -> tuple[int | None, int | None, str | None]:
    """The w, h and fit of an entry, checked; None for what the entry leaves out."""
    where = entry["_where"]
    given = [key for key in ("w", "h", "fit") if key in entry]
    if given and "file" not in entry:
        raise GraphicsError(
            f"{where} is a page, so it takes size and not {', '.join(given)}; "
            "w, h and fit scale a file"
        )
    sides: dict[str, int | None] = {}
    for key in ("w", "h"):
        value = entry.get(key)
        if key in entry and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
            raise GraphicsError(
                f"{where}.{key} must be a whole number of pixels, 1 or more, got {value!r}"
            )
        sides[key] = value
    fit = entry.get("fit")
    if "fit" in entry:
        if fit not in FITS:
            raise GraphicsError(f"{where}.fit must be one of {', '.join(FITS)}, got {fit!r}")
        if sides["w"] is None or sides["h"] is None:
            raise GraphicsError(f"{where}.fit {fit!r} needs both w and h")
    return sides["w"], sides["h"], fit


def load_spec(path: Path) -> list[dict[str, Any]]:
    """The overlay entries of a graphics.json, with the paths in them made absolute."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise GraphicsError(f"{path} cannot be read as JSON: {error}") from error
    entries = document.get("overlays") if isinstance(document, dict) else None
    if not isinstance(entries, list) or not entries:
        raise GraphicsError(f'{path} must be an object with a non-empty "overlays" list')
    found: list[dict[str, Any]] = []
    for index, entry in enumerate(entries):
        where = f"{path.name} overlays[{index}]"
        if not isinstance(entry, dict):
            raise GraphicsError(f"{where} must be an object")
        extra = sorted(set(entry) - _KEYS)
        if extra:
            raise GraphicsError(
                f"{where} has no field {', '.join(extra)}; it takes {sorted(_KEYS)}"
            )
        if ("file" in entry) == ("page" in entry):
            raise GraphicsError(f"{where} needs exactly one of file and page")
        if ("start" in entry) == ("shot" in entry):
            raise GraphicsError(f"{where} needs exactly one of start (seconds) and shot")
        _box({**entry, "_where": where})
        found.append({**entry, "_where": where, "_base": str(path.parent)})
    return found


def start_of(plan: RenderPlan, entry: Mapping[str, Any]) -> float:
    """Where on the timeline an entry starts, in seconds."""
    where = entry["_where"]
    if "start" in entry:
        return _number(f"{where}.start", entry["start"])
    offset = _number(f"{where}.offset", entry.get("offset", 0.0), -3600.0)
    wanted = entry["shot"]
    pieces = [*plan.pieces, *(each.piece for each in plan.overlays)]
    for piece in pieces:
        if piece.shot_id == wanted:
            return float(piece.start / plan.rate) + offset
    known = ", ".join(piece.shot_id for piece in pieces)
    raise GraphicsError(f"{where}: the film has no shot {wanted!r} (it has {known})")


def _hash(parts: Mapping[str, Any], files: list[Path]) -> str:
    digest = hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode())
    for each in files:
        digest.update(each.read_bytes())
    return digest.hexdigest()[:20]


def _mounted(params: Mapping[str, Any], mounts: Mapping[str, Path]) -> list[Path]:
    """The files a template page reads from its mounts: its font and its logo."""
    pairs = ((FONT_MOUNT, "font_url"), (LOGO_MOUNT, "logo_url"))
    return [
        mounts[prefix] / Path(str(params[key])).name
        for prefix, key in pairs
        if prefix in mounts and key in params
    ]


def _siblings(page: Path) -> list[str]:
    """Name and content hash of the files beside a page: its css, scripts and fonts count. A file
    that was only touched keeps its hash, so a shared stylesheet that comes out the same costs no
    render."""
    return [
        f"{each.name}:{hashlib.sha256(each.read_bytes()).hexdigest()[:16]}"
        for each in sorted(page.parent.iterdir())
        if each.is_file()
    ]


def _quiet(line: str) -> None:
    del line


@dataclass(frozen=True)
class ComposerTools:
    """What the composer calls out to; tests swap in stand-ins that start no browser."""

    renderer: GraphicsRenderer = field(default_factory=GraphicsRenderer)
    prober: Prober = field(default_factory=FfprobeProber)
    progress: Callable[[str], object] = _quiet


class GraphicsComposer:
    """Turns the entries of a graphics file into overlays, rendering each page once: a clip is
    named by the hash of everything it was made from, and an existing one is used as it is."""

    def __init__(
        self,
        plan: RenderPlan,
        cache: Path,
        tools: ComposerTools | None = None,
        refresh: frozenset[str] | None = None,
    ) -> None:
        """With `refresh` (shot ids), only the pages of those shots are rendered when their hash is
        new; every other page reuses the newest clip made for the same entry, whatever has
        changed since."""
        tools = tools or ComposerTools()
        self._refresh = refresh
        self._plan = plan
        self._cache = cache
        self._renderer = tools.renderer
        self._prober = tools.prober
        self._progress = tools.progress
        self.rendered = 0
        self.reused = 0
        # Clips taken in refresh mode though the page or its params changed since they were made.
        self.reused_despite_changes = 0

    def overlays(self, entries: list[dict[str, Any]]) -> tuple[GraphicOverlay, ...]:
        if self._refresh is not None:
            asked = {each.get("shot") for each in entries if "page" in each}
            unknown = sorted(self._refresh - asked)
            if unknown:
                raise GraphicsError(
                    f"--refresh-graphics names shots with no page entry: {', '.join(unknown)}"
                )
        return tuple(self._overlay(entry) for entry in entries)

    def _overlay(self, entry: dict[str, Any]) -> GraphicOverlay:
        where = entry["_where"]
        base = Path(entry["_base"])
        start = start_of(self._plan, entry)
        if start < 0:
            raise GraphicsError(f"{where} starts before the film, at {start:.3f} s")
        shown = entry.get("duration")
        shown_s = None if shown is None else _number(f"{where}.duration", shown, 0.001)
        if "file" in entry:
            path = (base / entry["file"]).expanduser()
            if not path.is_file():
                raise GraphicsError(f"{where}: the file is not there: {path}")
        else:
            path = self._render(entry, base, shown_s)
        x = _integer(f"{where}.x", entry.get("x", 0))
        y = _integer(f"{where}.y", entry.get("y", 0))
        w, h, fit = _box(entry)
        if w is None and h is None:
            return GraphicOverlay(path, start, shown_s, x, y)
        w, h = self._box_size(where, path, w, h)
        return GraphicOverlay(path, start, shown_s, x, y, w, h, fit or "stretch")

    def _box_size(self, where: str, path: Path, w: int | None, h: int | None) -> tuple[int, int]:
        """Both sides of the box; a side left out follows the aspect of the clip."""
        if w is not None and h is not None:
            return w, h
        facts = self._prober.probe(path)
        if not facts.width or not facts.height:
            raise GraphicsError(f"{where}: {path.name} has no picture size to follow; give w and h")
        if w is None and h is not None:
            return max(1, round(h * facts.width / facts.height)), h
        assert w is not None
        return w, max(1, round(w * facts.height / facts.width))

    def _size(self, entry: Mapping[str, Any]) -> tuple[int, int]:
        size = entry.get("size", [self._plan.width, self._plan.height])
        if not (
            isinstance(size, list)
            and len(size) == 2
            and all(isinstance(n, int) and n > 0 for n in size)
        ):
            raise GraphicsError(f"{entry['_where']}.size must be [width, height], got {size!r}")
        return size[0], size[1]

    def _render(self, entry: dict[str, Any], base: Path, shown_s: float | None) -> Path:
        name = template_name(entry["page"])
        if name is not None:
            made = resolve_template(name, entry.get("params"))
            page, params, mounts = made.page, made.params, made.mounts
        else:
            page = (base / entry["page"]).expanduser().resolve()
            params, mounts = dict(entry.get("params") or {}), {}
            if "font_file" in params:
                params["font_file"] = custom_font_path(entry["_where"], params["font_file"], base)
                mount_font(params, mounts)
        if not page.is_file():
            raise GraphicsError(f"{entry['_where']}: the page is not there: {page}")
        size = self._size(entry)
        job = PageJob(page, size, self._plan.rate, shown_s, params, mounts)
        helpers = [graphics.DATA / "ffkit-page.js", graphics.DATA / "ffkit-motion.js"]
        files = [page, *helpers, *_mounted(params, mounts)]
        key = _hash(
            {
                "version": CACHE_VERSION,
                "template": name,
                "params": params,
                "size": size,
                "fps": str(self._plan.rate),
                "duration": shown_s,
                "siblings": [] if name else _siblings(page),
            },
            files,
        )
        # What makes it the same entry across edits of the page: where it sits, its size and rate.
        identity = {
            "page": entry["page"] if name else str(page),
            "at": [entry.get("shot"), entry.get("offset", 0.0)]
            if "shot" in entry
            else entry["start"],
            "size": list(size),
            "fps": str(self._plan.rate),
        }
        target = self._cache / f"{key}.mov"
        if target.exists():
            LOG.info("graphic %s is cached", target.name)
            self.reused += 1
            return target
        if self._refresh is not None and entry.get("shot") not in self._refresh:
            older = self._newest(identity)
            if older is not None:
                LOG.info("graphic %s reused for %s without a hash match", older.name, identity)
                self.reused_despite_changes += 1
                return older
        number = self.rendered + 1
        self._progress(f"rendering graphic {number}: {entry['page']} ({entry['_where']})")
        self._renderer.render(job, target)
        target.with_suffix(".json").write_text(
            json.dumps({"entry": identity, "key": key}), encoding="utf-8"
        )
        self.rendered += 1
        return target

    def _newest(self, identity: Mapping[str, Any]) -> Path | None:
        """The newest clip in the cache that was made for the same entry, by its sidecar."""
        if not self._cache.is_dir():
            return None
        found: list[tuple[int, Path]] = []
        for sidecar in self._cache.glob("*.json"):
            clip = sidecar.with_suffix(".mov")
            try:
                recorded = json.loads(sidecar.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                LOG.warning("cache sidecar %s is unreadable and skipped: %s", sidecar.name, error)
                continue
            if clip.is_file() and recorded.get("entry") == identity:
                found.append((sidecar.stat().st_mtime_ns, clip))
        return max(found)[1] if found else None
