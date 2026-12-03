"""The `--graphics` side file: overlays of graphics laid over the finished picture. A graphic is a
clip with alpha made earlier (`file`) or a page rendered here (`page`, with `params`), placed at
a timeline time or at an offset into a shot."""

from __future__ import annotations

import hashlib
import json
import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from ffkit import graphics
from ffkit.errors import GraphicsError, ProbeError
from ffkit.graphics import GraphicsRenderer, PageJob
from ffkit.plan import RenderPlan
from ffkit.probe import FfprobeProber, MediaFacts, Prober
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
CACHE_VERSION = 3
_KEYS = {
    "dependencies",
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


@dataclass(frozen=True)
class PreparedGraphic:
    """A checked overlay. Page jobs still need a browser pass to produce their clip."""

    overlay: GraphicOverlay
    entry: Mapping[str, Any]
    job: PageJob | None = None
    dependencies: tuple[Path, ...] = ()
    cacheable: bool = True


def _number(where: str, value: object, low: float = 0.0) -> float:
    if not isinstance(value, bool) and isinstance(value, int | float):
        try:
            number = float(value)
        except OverflowError:
            pass
        else:
            if math.isfinite(number) and number >= low:
                return number
    raise GraphicsError(f"{where} must be a number of {low:g} or more and finite, got {value!r}")


def _integer(where: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise GraphicsError(f"{where} must be a whole number of pixels, got {value!r}")
    return value


def _text(where: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise GraphicsError(f"{where} must be non-empty text, got {value!r}")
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
    wanted = _text(f"{where}.shot", entry["shot"])
    pieces = [*plan.pieces, *(each.piece for each in plan.overlays)]
    for piece in pieces:
        if piece.shot_id == wanted:
            return float(piece.start / plan.rate) + offset
    known = ", ".join(piece.shot_id for piece in pieces)
    raise GraphicsError(f"{where}: the film has no shot {wanted!r} (it has {known})")


def _hash(parts: Mapping[str, Any], files: Sequence[Path]) -> str:
    digest = hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode())
    for path in files:
        try:
            with path.open("rb") as stream:
                content = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError as error:
            raise GraphicsError(f"cannot read graphics input {path}: {error}") from error
        digest.update(json.dumps((str(path), content)).encode())
    return digest.hexdigest()[:20]


def _mounted(params: Mapping[str, Any], mounts: Mapping[str, Path]) -> list[Path]:
    """The files a template page reads from its mounts: its font and its logo."""
    pairs = ((FONT_MOUNT, "font_url"), (LOGO_MOUNT, "logo_url"))
    return [
        mounts[prefix] / Path(str(params[key])).name
        for prefix, key in pairs
        if prefix in mounts and key in params
    ]


def _local_dependencies(where: str, page_folder: Path, declared: object) -> tuple[Path, ...]:
    if not isinstance(declared, list):
        raise GraphicsError(f"{where} must be a list of paths relative to the page folder")
    paths: set[Path] = set()
    for index, value in enumerate(declared):
        field = f"{where}[{index}]"
        name = _text(field, value)
        relative = Path(name)
        if (
            not relative.parts
            or relative.is_absolute()
            or ".." in relative.parts
            or ":" in relative.parts[0]
        ):
            raise GraphicsError(f"{field} must name a file inside the page folder, got {name!r}")
        path = page_folder / relative
        try:
            target = path.resolve()
        except (OSError, RuntimeError) as error:
            raise GraphicsError(f"{field}: cannot resolve {name!r}: {error}") from error
        if not target.is_relative_to(page_folder):
            raise GraphicsError(f"{field} must resolve inside the page folder, got {name!r}")
        if not target.is_file():
            raise GraphicsError(f"{field}: {name!r} is not a file in {page_folder}")
        paths.add(path)
    return tuple(sorted(paths))


def _quiet(line: str) -> None:
    del line


@dataclass(frozen=True)
class ComposerTools:
    """What the composer calls out to; tests swap in stand-ins that start no browser."""

    renderer: GraphicsRenderer = field(default_factory=GraphicsRenderer)
    prober: Prober = field(default_factory=FfprobeProber)
    progress: Callable[[str], object] = _quiet


class GraphicsComposer:
    """Renders overlays, reusing a cached clip when all of its identified inputs still match."""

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
        return self.render_overlays(self.prepare(entries))

    def prepare(self, entries: Sequence[Mapping[str, Any]]) -> tuple[PreparedGraphic, ...]:
        """Resolve every entry before starting Chrome or writing a cache file."""
        if self._refresh is not None:
            asked = {
                shot
                for each in entries
                if "page" in each and isinstance(shot := each.get("shot"), str)
            }
            unknown = sorted(self._refresh - asked)
            if unknown:
                raise GraphicsError(
                    f"--refresh-graphics names shots with no page entry: {', '.join(unknown)}"
                )
        return tuple(self._prepare_overlay(entry) for entry in entries)

    def render_overlays(self, prepared: Sequence[PreparedGraphic]) -> tuple[GraphicOverlay, ...]:
        return tuple(
            item.overlay if item.job is None else replace(item.overlay, path=self._render(item))
            for item in prepared
        )

    def _prepare_overlay(self, entry: Mapping[str, Any]) -> PreparedGraphic:
        where = entry["_where"]
        base = Path(entry["_base"])
        custom = "page" in entry and template_name(_text(f"{where}.page", entry["page"])) is None
        declared = "dependencies" in entry
        if declared and not custom:
            raise GraphicsError(f"{where}.dependencies is only for a custom page")
        start = start_of(self._plan, entry)
        if start < 0:
            raise GraphicsError(f"{where} starts before the film, at {start:.3f} s")
        if start >= self._plan.seconds:
            raise GraphicsError(f"{where} starts outside the film, at {start:.3f} s")
        shown = entry.get("duration")
        shown_s = None if shown is None else _number(f"{where}.duration", shown, 0.001)
        if shown_s is not None and start + shown_s > self._plan.seconds + 0.5 / self._plan.rate:
            raise GraphicsError(
                f"{where} ends past the film at {start + shown_s:.3f} s "
                f"(film: {self._plan.seconds:.3f} s)"
            )
        x = _integer(f"{where}.x", entry.get("x", 0))
        y = _integer(f"{where}.y", entry.get("y", 0))
        w, h, fit = _box(entry)
        if "file" in entry:
            path = base / Path(_text(f"{where}.file", entry["file"])).expanduser()
            facts = self._file_facts(where, path)
            if w is not None or h is not None:
                w, h = self._box_size(where, facts, w, h)
            overlay = GraphicOverlay(path, start, shown_s, x, y, w, h, fit or "stretch")
            return PreparedGraphic(overlay, entry, dependencies=(path,))

        job = self._page_job(entry, base, shown_s)
        local = (
            _local_dependencies(f"{where}.dependencies", job.page.parent, entry["dependencies"])
            if declared
            else ()
        )
        helpers = (graphics.DATA / "ffkit-page.js", graphics.DATA / "ffkit-motion.js")
        mounted = _mounted(job.params, job.mounts)
        files = tuple(dict.fromkeys((job.page, *helpers, *mounted, *local)))
        return PreparedGraphic(
            GraphicOverlay(job.page, start, shown_s, x, y),
            entry,
            job,
            dependencies=files,
            cacheable=not custom or declared,
        )

    def _file_facts(self, where: str, path: Path) -> MediaFacts:
        if not path.is_file():
            raise GraphicsError(f"{where}: the file is not there: {path}")
        try:
            facts = self._prober.probe(path)
        except ProbeError as error:
            raise GraphicsError(f"{where}: {error}") from error
        if not facts.has_video:
            raise GraphicsError(f"{where}: {path.name} has no picture stream")
        return facts

    @staticmethod
    def _box_size(where: str, facts: MediaFacts, w: int | None, h: int | None) -> tuple[int, int]:
        """Both sides of the box; a side left out follows the aspect of the clip."""
        if w is not None and h is not None:
            return w, h
        if not facts.width or not facts.height:
            raise GraphicsError(
                f"{where}: {facts.path.name} has no picture size to follow; give w and h"
            )
        if w is None and h is not None:
            return max(1, round(h * facts.width / facts.height)), h
        assert w is not None
        return w, max(1, round(w * facts.height / facts.width))

    def _size(self, entry: Mapping[str, Any]) -> tuple[int, int]:
        size = entry.get("size", [self._plan.width, self._plan.height])
        if not (
            isinstance(size, list)
            and len(size) == 2
            and all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in size)
        ):
            raise GraphicsError(f"{entry['_where']}.size must be [width, height], got {size!r}")
        return size[0], size[1]

    def _page_job(self, entry: Mapping[str, Any], base: Path, shown_s: float | None) -> PageJob:
        where = entry["_where"]
        page_text = _text(f"{where}.page", entry["page"])
        given = entry.get("params")
        if given is not None and not isinstance(given, Mapping):
            raise GraphicsError(f"{where}.params must be an object")
        name = template_name(page_text)
        if name is not None:
            try:
                made = resolve_template(name, given)
            except GraphicsError as error:
                raise GraphicsError(f"{where}: {error}") from error
            page, params, mounts = made.page, made.params, made.mounts
        else:
            page = (base / Path(page_text).expanduser()).resolve()
            params, mounts = dict(given or {}), {}
            if "font_file" in params:
                params["font_file"] = custom_font_path(entry["_where"], params["font_file"], base)
                mount_font(params, mounts)
        if not page.is_file():
            raise GraphicsError(f"{entry['_where']}: the page is not there: {page}")
        duration = shown_s if shown_s is not None else params.get("duration") if name else None
        if duration is not None:
            graphics.frame_count(duration, self._plan.rate)
        return PageJob(page, self._size(entry), self._plan.rate, shown_s, params, mounts)

    def _render(self, item: PreparedGraphic) -> Path:
        entry, job = item.entry, item.job
        assert job is not None
        name = template_name(entry["page"])
        key = (
            _hash(
                {
                    "version": CACHE_VERSION,
                    "template": name,
                    "params": job.params,
                    "size": job.size,
                    "fps": str(job.fps),
                    "duration": job.duration_s,
                },
                item.dependencies,
            )
            if item.cacheable
            else f"untracked-{uuid4().hex}"
        )
        # What makes it the same entry across edits of the page: where it sits, its size and rate.
        identity = {
            "page": entry["page"] if name else str(job.page),
            "at": [entry.get("shot"), entry.get("offset", 0.0)]
            if "shot" in entry
            else entry["start"],
            "size": list(job.size),
            "fps": str(job.fps),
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
                reason = "inputs changed" if item.cacheable else "dependencies undeclared"
                self._progress(
                    f"reusing graphic: {entry['page']} ({entry['_where']}) as {older.name} "
                    f"(--refresh-graphics; {reason})"
                )
                self.reused_despite_changes += 1
                return older
        number = self.rendered + 1
        note = "" if item.cacheable else "; dependencies undeclared, cache disabled"
        self._progress(f"rendering graphic {number}: {entry['page']} ({entry['_where']}{note})")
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
