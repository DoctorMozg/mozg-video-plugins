"""dvr-manifest fill: a planned fill shot added to a skeleton or a bound manifest, so that the cut
keeps its places before the take of the fill is made."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO, cast

from dvrkit.cli import refuse
from dvrkit.conform_inputs import load_json
from dvrkit.errors import ResolveError
from dvrkit.manifest import ManifestChecker
from dvrkit.manifest_bind_document import render
from dvrkit.manifest_bind_io import (
    ID_RULE,
    BindInputError,
    derive_manifest_id,
    is_valid_id,
    write_new_file,
)
from dvrkit.manifest_bind_shot import SHOT_KEYS, in_schema_order
from dvrkit.probe_cli import _positive
from dvrkit.report import clipped, quoted
from dvrkit.stamps import utc_stamp

LOG = logging.getLogger("dvrkit.manifest_fill")

TOOL = "dvr-manifest fill"
SECONDS_DECIMALS = 3
_VERBOSE_HELP = "log every step to stderr"

Json = dict[str, object]


class FillRefused(ResolveError):
    """The manifest cannot take the fill that was asked for."""


@dataclass(frozen=True)
class Filled:
    """The manifest with the fill in it, and the id the fill got."""

    document: Json
    fill_id: str


class FillAdder:
    """Adds a planned fill shot after the shot it covers, and the fills already after it."""

    def __init__(self, checker: ManifestChecker, clock: Callable[[], datetime]) -> None:
        self._checker = checker
        self._clock = clock

    def add(
        self,
        document: Mapping[str, object],
        after: str,
        seconds: float,
        fill_id: str | None = None,
        base: Path | None = None,
    ) -> Filled:
        """A copy of `document` with a planned shot of `seconds` that fills after shot `after`."""
        if not is_valid_id(after):
            raise ValueError(f"after must be {ID_RULE}, got {quoted(after)}")
        if not seconds > 0:
            raise ValueError(f"seconds must be positive, got {quoted(seconds)}")
        if fill_id is not None and not is_valid_id(fill_id):
            raise ValueError(f"fill_id must be {ID_RULE}, got {quoted(fill_id)}")
        shots = [dict(entry) for entry in cast("list[Json]", document["shots"])]
        parent = next((entry for entry in shots if entry.get("shot_id") == after), None)
        if parent is None:
            raise FillRefused(f"--after {quoted(after)} names no shot of the manifest")
        name = self._free_id(shots, after, fill_id)
        place = self._place(shots, after)
        order = cast("int", shots[place]["order"]) + 1
        for entry in shots:
            if cast("int", entry["order"]) >= order:
                entry["order"] = cast("int", entry["order"]) + 1
        shots.insert(place + 1, self._shot(parent, name, after, order, seconds))
        result = self._stamped(document, shots)
        self._require_sound(result, base)
        LOG.info("fill %s of %g s added after %s at order %d", name, seconds, after, order)
        return Filled(result, name)

    @staticmethod
    def _free_id(shots: list[Json], after: str, wanted: str | None) -> str:
        taken = {entry.get("shot_id") for entry in shots}
        if wanted is not None:
            if wanted in taken:
                raise FillRefused(f"--id {quoted(wanted)} is already a shot of the manifest")
            return wanted
        number = 1
        while (name := f"{after}-fill" if number == 1 else f"{after}-fill-{number}") in taken:
            number += 1
        return name

    @staticmethod
    def _place(shots: list[Json], after: str) -> int:
        """The index of the last shot the new fill follows: the parent, or its latest fill."""
        place = next(index for index, entry in enumerate(shots) if entry["shot_id"] == after)
        for index, entry in enumerate(shots):
            if entry.get("fills") == after and cast("int", entry["order"]) > cast(
                "int", shots[place]["order"]
            ):
                place = index
        return place

    @staticmethod
    def _shot(parent: Json, name: str, after: str, order: int, seconds: float) -> Json:
        length = round(seconds, SECONDS_DECIMALS)
        return in_schema_order(
            {
                "shot_id": name,
                "scene_id": parent["scene_id"],
                "order": order,
                "origin": "generated",
                "status": "planned",
                "planned_s": length,
                "fills": after,
                "fallback": "black",
                "note": f"A fill of {length:g} s after {after}; black of that length stands in "
                "until its take is bound.",
            },
            SHOT_KEYS,
        )

    def _stamped(self, document: Mapping[str, object], shots: list[Json]) -> Json:
        when = self._clock()
        result = dict(document)
        result["shots"] = shots
        result["created_at"] = utc_stamp(when)
        hashed = [
            (str(entry["shot_id"]), cast("str | None", entry.get("sha256"))) for entry in shots
        ]
        result["manifest_id"] = derive_manifest_id(hashed, when)
        return result

    def _require_sound(self, document: Json, base: Path | None) -> None:
        report = self._checker.check_document(document, base)
        fails = [finding for finding in report.findings if finding.level == "fail"]
        if fails:
            first = fails[0]
            raise FillRefused(
                f"the manifest would fail its checks with the fill, so nothing was written: "
                f"{first.code} at {first.path or '/'}: {first.message}"
            )


def _id(value: str) -> str:
    if not is_valid_id(value):
        raise argparse.ArgumentTypeError(f"expected {ID_RULE}, got {clipped(repr(value), 60)}")
    return value


def add_fill_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Adds `fill` to the commands of dvr-manifest."""
    summary = "add a planned fill shot to a skeleton or a bound manifest"
    fill = commands.add_parser(
        "fill",
        help=summary,
        description=summary.capitalize() + ". A fill added to the fal plan after the package was "
        "exported (`falkit plan fill`) has no shot in the skeleton or the manifest, and a kept "
        "window shorter than planned then pulls every later shot earlier. The shot written here "
        "is planned, generated, has `fills` naming SHOT, plays right after it (and after its "
        "earlier fills) and runs the seconds the window falls short; the shots after it move "
        "one place later. `dvr-conform plan` lays black of that length for it, so the later shots "
        "keep their places, and binds its take over the black once the take exists (give "
        "--id the id of the fal request when it is not SHOT-fill). The manifest is checked with "
        "the fill in it, a new file is written and nothing is overwritten. Exit status: 0 "
        "written, 2 nothing was written.",
    )
    fill.add_argument("manifest", type=Path, help="the skeleton or manifest JSON file")
    fill.add_argument("--after", required=True, type=_id, metavar="SHOT", help="shot to fill after")
    fill.add_argument(
        "--seconds", required=True, type=_positive, metavar="S", help="seconds the fill runs"
    )
    fill.add_argument("--id", type=_id, metavar="ID", help="shot id, else SHOT-fill, SHOT-fill-2")
    fill.add_argument(
        "--out", type=Path, required=True, metavar="NEW", help="new manifest to write"
    )
    fill.add_argument("--json", action="store_true", help="print the result as JSON")
    fill.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )


def _utc_now() -> datetime:
    return datetime.now(UTC)


def execute_fill(
    args: argparse.Namespace,
    out: TextIO,
    err: TextIO,
    prog: str,
    clock: Callable[[], datetime] = _utc_now,
) -> int:
    """Writes the manifest with the fill; `out` gets the summary, `err` the reason for a refusal."""
    LOG.info("filling after %s: %s to %s", args.after, args.manifest, args.out)
    try:
        if args.out.exists() or args.out.is_symlink():
            raise BindInputError(f"{args.out} already exists; fill never overwrites a file")
        loaded = load_json(args.manifest, "the manifest")
        document = loaded.document
        if not isinstance(document, dict) or not isinstance(document.get("shots"), list):
            raise FillRefused(f"the manifest {args.manifest} has no list of shots")
        adder = FillAdder(ManifestChecker.bundled(), clock)
        filled = adder.add(document, args.after, args.seconds, args.id, args.out.parent.resolve())
        write_new_file(args.out, render(filled.document))
    except (ResolveError, ValueError, OSError) as error:
        return refuse(prog, err, error)
    seconds = round(args.seconds, SECONDS_DECIMALS)
    if args.json:
        payload = {
            "tool": TOOL,
            "out": str(args.out),
            "manifest_id": filled.document["manifest_id"],
            "fill_id": filled.fill_id,
            "after": args.after,
            "seconds": seconds,
        }
        out.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    else:
        out.write(f"wrote {args.out}: {filled.fill_id} fills {seconds:g} s after {args.after}\n")
    return 0
