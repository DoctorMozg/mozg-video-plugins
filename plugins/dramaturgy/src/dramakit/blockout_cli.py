"""The `blockout` command: grey-box pictures of a place drawn from its floor plan."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

from dramakit.blockout_scene import BLOCKOUT_FOLDER, Scene, build_scene
from dramakit.cli import EXIT_FAILED, EXIT_OK, Command, Handler
from dramakit.errors import DramaError
from dramakit.export_frame import frame_of
from dramakit.package_loader import load_package

Drawer = Callable[[Scene, Path], list[Path]]
# The WebGL renderer the browser reports; it raises BlockoutUnavailable when something is missing.
Prober = Callable[[], str | None]


def _draw(scene: Scene, folder: Path) -> list[Path]:
    from dramakit.blockout_render import render_scene

    return render_scene(scene, folder)


def _probe() -> str | None:
    from dramakit.blockout_render import BlockoutBrowser

    with BlockoutBrowser() as browser:
        return browser.webgl_renderer()


def blockout_command(draw: Drawer = _draw, probe: Prober = _probe) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        rendering = actions.add_parser(
            "render",
            help="draw the floor plan of a place as an isometric and eye-level PNGs",
            description="Draw the floor plan of one place of a package as grey boxes in headless "
            "Chromium (three.js, software WebGL, no network): one isometric view of the whole "
            "floor and one eye-level view from each camera of the plan, at the film's frame. A "
            "plan with fewer than two cameras gets views from the middle of its south and west "
            "edges. Needs playwright and its Chromium; `dramakit blockout doctor` says what is "
            "missing.",
        )
        rendering.add_argument("package", help="the production package")
        rendering.add_argument("--place", required=True, help="the id of the location")
        rendering.add_argument(
            "--out", help="the folder for the PNGs; default blockouts/PLACE beside the package"
        )
        rendering.add_argument("--json", action="store_true", help="print the files as JSON")
        rendering.set_defaults(handler=_render_handler(draw))
        doctor = actions.add_parser(
            "doctor",
            help="say whether this machine can draw blockouts",
            description="Start headless Chromium and ask it for WebGL. Exit status 0 when "
            "blockouts can be drawn, 1 with the install command when playwright, its Chromium or "
            "WebGL is missing.",
        )
        doctor.set_defaults(handler=_doctor_handler(probe))

    return Command("blockout", "draw grey-box views of a place from its floor plan", configure)


def _render_handler(draw: Drawer) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package_path = Path(args.package)
        package = load_package(package_path)
        location = package.location(args.place)
        if location is None:
            known = ", ".join(each.id for each in package.locations) or "none"
            raise DramaError(f"the package has no location {args.place!r}; it has {known}")
        if location.floor_plan is None:
            raise DramaError(
                f"location {args.place} has no floor_plan, so there is nothing to draw; "
                "drama-bible writes one"
            )
        frame = frame_of(package.brief.resolution, package.brief.aspect_ratio)
        folder = Path(args.out) if args.out else package_path.parent / BLOCKOUT_FOLDER / location.id
        written = draw(build_scene(location.floor_plan, frame), folder)
        if args.json:
            out.write(json.dumps({"place": location.id, "files": [str(p) for p in written]}) + "\n")
        else:
            out.write("".join(f"{path}\n" for path in written))
        return EXIT_OK

    return handle


def _doctor_handler(probe: Prober) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        from dramakit.blockout_render import BlockoutUnavailable

        try:
            renderer = probe()
        except BlockoutUnavailable as error:
            out.write(f"blockouts: unavailable: {error}\n")
            return EXIT_FAILED
        if renderer is None:
            out.write(
                "blockouts: unavailable: Chromium started without WebGL 2; it needs the "
                "SwiftShader flags dramakit passes, which a sandboxed or stripped build may lack\n"
            )
            return EXIT_FAILED
        out.write(f"blockouts: ready, WebGL by {renderer}\n")
        return EXIT_OK

    return handle
