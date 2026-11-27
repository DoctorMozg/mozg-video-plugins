"""`ffkit graphics keepout`: finds the times at which two things that must not touch do touch on a
graphics page. A thing is an element tagged `data-keepout="name"` (its box padded by
`data-keepout-pad` pixels) or a zone listed in `params.keepout`. Boxes come from the page itself
through the browser, so the check sees what the render draws. Standard library only."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from ffkit.compose import load_spec
from ffkit.errors import GraphicsError
from ffkit.graphics import GraphicsRenderer, PageJob
from ffkit.manifest import load_manifest
from ffkit.pagepreview import STILL_RATE, entry_job, page_job, parse_moments, read_params

LOG = logging.getLogger(__name__)

# UNTESTED: neither the step nor the cutoffs were measured against a rendered film. An element
# whose own opacity times its ancestors' is at or below the cutoff counts as not on screen, and
# a step of 0.25 s can miss a collision shorter than that.
DEFAULT_STEP_S = 0.25
OPACITY_CUTOFF = 0.05
# Antialiasing and sub-pixel layout give overlaps of a hair between boxes that merely touch.
OVERLAP_FLOOR_PX = 0.5
LOGO_NAME = "logo"

BOXES_JS = f"""(() => {{
  const tagged = [...document.querySelectorAll('[data-keepout]')];
  const found = [];
  tagged.forEach((el) => {{
    let opacity = 1;
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {{
      const style = getComputedStyle(n);
      if (style.display === 'none') return;
      opacity *= parseFloat(style.opacity);
    }}
    if (getComputedStyle(el).visibility === 'hidden' || !(opacity > {OPACITY_CUTOFF})) return;
    const r = el.getBoundingClientRect();
    if (!(r.width > 0 && r.height > 0)) return;
    const up = el.parentElement && el.parentElement.closest('[data-keepout]');
    found.push({{
      index: tagged.indexOf(el),
      parent: up ? tagged.indexOf(up) : -1,
      name: el.getAttribute('data-keepout'),
      pad: parseFloat(el.getAttribute('data-keepout-pad') || '0') || 0,
      x: r.left, y: r.top, w: r.width, h: r.height,
    }});
  }});
  return found;
}})()"""


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    def padded(self, pad: float) -> Box:
        return Box(self.x - pad, self.y - pad, self.w + 2 * pad, self.h + 2 * pad)

    def overlap(self, other: Box) -> tuple[float, float]:
        """Width and height of the shared area; 0 for a side that does not overlap."""
        width = min(self.x + self.w, other.x + other.w) - max(self.x, other.x)
        height = min(self.y + self.h, other.y + other.h) - max(self.y, other.y)
        return max(width, 0.0), max(height, 0.0)


@dataclass(frozen=True)
class Item:
    """A box that must stay clear: `index` and `parent` place an element in the page's tagged tree
    (-1 for a zone or a top-level element)."""

    label: str
    box: Box
    index: int = -1
    parent: int = -1


@dataclass(frozen=True)
class Collision:
    first: str
    second: str
    width: float
    height: float


def zones_of(params: Mapping[str, Any]) -> list[Item]:
    """The items of `params.keepout`, a list of {name, x, y, w, h} in page pixels."""
    listed = params.get("keepout", [])
    if not isinstance(listed, list):
        raise GraphicsError(f"params.keepout must be a list of zones, got {listed!r}")
    zones = []
    for position, zone in enumerate(listed):
        where = f"params.keepout[{position}]"
        if not isinstance(zone, dict) or not isinstance(zone.get("name"), str):
            raise GraphicsError(f"{where} must be an object with a name, got {zone!r}")
        try:
            x, y, w, h = (float(zone[key]) for key in ("x", "y", "w", "h"))
        except (KeyError, TypeError, ValueError):
            raise GraphicsError(f"{where} needs numbers x, y, w and h, got {zone!r}") from None
        if w <= 0 or h <= 0:
            raise GraphicsError(f"{where} needs a positive w and h, got {zone!r}")
        zones.append(Item(f"zone {zone['name']}", Box(x, y, w, h)))
    return zones


def items_from_probe(
    found: Sequence[Mapping[str, Any]], clear_zone: float | None = None
) -> list[Item]:
    """Tagged elements as padded items. The element tagged "logo" is padded by `clear_zone` times
    its own drawn height when that is more than its `data-keepout-pad`."""
    items = []
    for each in found:
        pad = float(each["pad"])
        if clear_zone is not None and each["name"] == LOGO_NAME:
            pad = max(pad, clear_zone * float(each["h"]))
        box = Box(each["x"], each["y"], each["w"], each["h"]).padded(pad)
        items.append(Item(str(each["name"]), box, int(each["index"]), int(each["parent"])))
    return items


def _ancestors(item: Item, by_index: Mapping[int, Item]) -> set[int]:
    seen: set[int] = set()
    at = item.parent
    while at >= 0 and at not in seen and at in by_index:
        seen.add(at)
        at = by_index[at].parent
    return seen


def collisions(items: Sequence[Item], zones: Sequence[Item]) -> list[Collision]:
    """Tagged against tagged (never an element and the one inside it) and tagged against zones."""
    by_index = {each.index: each for each in items}
    found = []
    for position, one in enumerate(items):
        for other in items[position + 1 :]:
            if other.index in _ancestors(one, by_index) or one.index in _ancestors(other, by_index):
                continue
            found.append((one, other))
        found += [(one, zone) for zone in zones]
    hits = []
    for one, other in found:
        width, height = one.box.overlap(other.box)
        if width > OVERLAP_FLOOR_PX and height > OVERLAP_FLOOR_PX:
            hits.append(Collision(one.label, other.label, width, height))
    return hits


@dataclass(frozen=True)
class Stretch:
    """One pair of things in collision from `start_s` to `end_s` (sample times), at its deepest
    `width` by `height` pixels."""

    first: str
    second: str
    start_s: float
    end_s: float
    width: float
    height: float

    def text(self) -> str:
        return (
            f"{self.first} x {self.second}, {self.start_s:.2f} to {self.end_s:.2f} s, "
            f"deepest {self.width:.0f}x{self.height:.0f} px"
        )


def stretches(samples: Sequence[tuple[float, Sequence[Collision]]], step_s: float) -> list[Stretch]:
    """Joins the samples of a pair in collision into stretches; a sample more than 1.5 steps after
    the last of its pair starts a new one."""
    open_: dict[tuple[str, str], Stretch] = {}
    done: list[Stretch] = []
    for moment, hits in samples:
        seen = set()
        for hit in hits:
            key = (hit.first, hit.second)
            seen.add(key)
            now = open_.get(key)
            if now is not None and moment - now.end_s > 1.5 * step_s:
                done.append(now)
                now = None
            if now is None:
                open_[key] = Stretch(*key, moment, moment, hit.width, hit.height)
            else:
                deeper = hit.width * hit.height > now.width * now.height
                open_[key] = Stretch(
                    *key,
                    now.start_s,
                    moment,
                    hit.width if deeper else now.width,
                    hit.height if deeper else now.height,
                )
    done += open_.values()
    return sorted(done, key=lambda each: (each.start_s, each.first, each.second))


def sample_times(duration_s: float, step_s: float) -> list[float]:
    """0, step, 2 step... up to and including the duration."""
    if step_s <= 0:
        raise GraphicsError(f"--every must be above 0, got {step_s}")
    count = int(duration_s / step_s + 1e-9) + 1
    return [round(index * step_s, 6) for index in range(count)]


class KeepoutChecker:
    def __init__(self, renderer: GraphicsRenderer | None = None) -> None:
        self._renderer = renderer or GraphicsRenderer()

    def check(
        self,
        job: PageJob,
        moments: Sequence[float] | None,
        step_s: float,
        clear_zone: float | None = None,
    ) -> tuple[list[Stretch], int]:
        """The stretches of collision of one page and the number of samples taken."""
        zones = zones_of(job.params)
        if moments is None:
            if job.duration_s is not None:
                duration = job.duration_s
            else:
                (first,) = self._renderer.sample(
                    job, [0.0], probe="window.__duration", screenshot=False
                )
                duration = float(first.probe)
            moments = sample_times(duration, step_s)
        taken = self._renderer.sample(job, moments, probe=BOXES_JS, screenshot=False)
        timed = [
            (each.moment, collisions(items_from_probe(each.probe or [], clear_zone), zones))
            for each in taken
        ]
        LOG.info(
            "keepout: %d sample(s), %d with a collision", len(timed), sum(1 for _, h in timed if h)
        )
        return stretches(timed, step_s), len(timed)


def add_keepout_parser(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    size_type: Callable[[str], tuple[int, int]],
) -> None:
    keep = commands.add_parser("keepout", help="times at which tagged elements and zones collide")
    keep.add_argument("page", nargs="?", help="an .html file, or template:NAME")
    keep.add_argument("--graphics", type=Path, help="a graphics file; its page entries are checked")
    keep.add_argument("--shot", help="only the page entries placed on this shot")
    keep.add_argument("--size", type=size_type, required=True, help="WIDTHxHEIGHT")
    keep.add_argument("--params", type=Path, help="JSON file read by the page as window.__params")
    keep.add_argument(
        "--every",
        type=float,
        default=DEFAULT_STEP_S,
        help="seconds between samples (default: %(default)s, UNTESTED)",
    )
    keep.add_argument("--at", help="check these seconds only, e.g. 0,3,6.5")
    keep.add_argument(
        "--manifest",
        type=Path,
        help="a bound manifest; its project.brand.clear_zone pads the element tagged logo",
    )
    keep.add_argument("--json", action="store_true", help="print the stretches as JSON")


def _jobs(args: argparse.Namespace) -> list[tuple[PageJob, str, Mapping[str, Any] | None]]:
    """(job, label, entry) for each page to check."""
    if (args.page is None) == (args.graphics is None):
        raise GraphicsError("give a PAGE, or --graphics FILE")
    if args.graphics is None:
        if args.shot is not None:
            raise GraphicsError("--shot goes with --graphics")
        job, name = page_job(args.page, args.size, read_params(args.params))
        return [(job, name, None)]
    if args.params is not None:
        raise GraphicsError("--params does not go with --graphics: each entry has its own")
    entries = [each for each in load_spec(args.graphics) if "page" in each]
    if args.shot is not None:
        entries = [each for each in entries if each.get("shot") == args.shot]
    if not entries:
        raise GraphicsError(f"{args.graphics} has no page entry to check")
    found: list[tuple[PageJob, str, Mapping[str, Any] | None]] = []
    for each in entries:
        job, name = entry_job(each, args.size)
        shown = each.get("duration")
        if shown is not None:
            job = PageJob(job.page, job.size, STILL_RATE, float(shown), job.params, job.mounts)
        found.append((job, name, each))
    return found


def _where(entry: Mapping[str, Any] | None) -> str:
    if entry is None:
        return ""
    if "shot" in entry:
        return f"shot {entry['shot']}, "
    return f"film from {float(entry['start']):.2f} s, "


def run_keepout(
    args: argparse.Namespace, out: TextIO, checker: KeepoutChecker | None = None
) -> int:
    moments = parse_moments(args.at) if args.at else None
    checker = checker or KeepoutChecker()
    clear_zone = None
    if args.manifest is not None:
        brand = load_manifest(args.manifest).brand
        clear_zone = None if brand is None else brand.clear_zone
    report: list[dict[str, Any]] = []
    lines = []
    for job, name, entry in _jobs(args):
        found, taken = checker.check(job, moments, args.every, clear_zone)
        where = _where(entry)
        for each in found:
            report.append({"page": name, "where": where.rstrip(", "), **each.__dict__})
            lines.append(f"{name}: {where}{each.text()}")
        if not found:
            lines.append(f"{name}: no collision in {taken} sample(s)")
    out.write(json.dumps(report, indent=2) + "\n" if args.json else "\n".join(lines) + "\n")
    return 1 if report else 0
