"""The dvr-make-look command line: writes a parametric colour look as a new .cube file."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from dvrkit.cli import refuse
from dvrkit.make_look import DEFAULT_SIZE, LOOK_RANGES, MAX_SIZE, MIN_SIZE, Look, LookCube

PROG = "dvr-make-look"

# What each Look field does; its range and default are added from the Look itself.
OPTION_HELP = {
    "contrast": "gain around mid grey",
    "shadow_extra": "extra gain under mid grey, which darkens the blacks",
    "saturation": "colour kept at the end, 0 is black and white",
    "warmth": "red gain up and blue gain down in linear light, negative cools",
    "shadow_desat": "share of the colour taken out of the darks",
    "shadow_cool": "blue added to the darks, in Intermediate codes",
    "shoulder_knee": "linear level where highlights start to roll off, under --shoulder-ceiling",
    "shoulder_ceiling": "linear level the roll-off levels out at",
    "shoulder_hold": "share of the highlight hue the roll-off keeps, 0 rolls each channel alone",
}


def _option_help(name: str, neutral: Look) -> str:
    low, high = LOOK_RANGES[name]
    default = getattr(neutral, name)
    shown = "off" if default is None else f"{default:g}"
    return f"{OPTION_HELP[name]} ({low:g} to {high:g}, default {shown})"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Writes a colour look as a 3D .cube LUT for DaVinci Wide Gamut / Intermediate, "
        "the working space of a colour-managed timeline, or with --display for the Rec.709 "
        "pictures of an unmanaged project. Every look option defaults to the value "
        "that changes nothing. Nothing is overwritten. "
        "Exit status: 0 the file was written, 2 nothing was written.",
    )
    parser.add_argument("out", type=Path, help=".cube file to write; must not exist")
    parser.add_argument(
        "--title", help="TITLE line of the file (default: the file name without its extension)"
    )
    parser.add_argument(
        "--size",
        type=int,
        default=DEFAULT_SIZE,
        help=f"points per side, {MIN_SIZE} to {MAX_SIZE} (default {DEFAULT_SIZE})",
    )
    parser.add_argument(
        "--display",
        action="store_true",
        help="write a cube for Rec.709 display codes (gamma 2.4), for a project without colour "
        "management; the default cube expects Intermediate",
    )
    neutral = Look()
    for name in LOOK_RANGES:
        parser.add_argument(
            f"--{name.replace('_', '-')}",
            type=float,
            default=getattr(neutral, name),
            help=_option_help(name, neutral),
        )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    try:
        look = Look(**{name: getattr(args, name) for name in LOOK_RANGES})
        title = args.out.stem if args.title is None else args.title
        LookCube(look, args.size, args.display).write(args.out, title)
    except (ValueError, OSError) as error:
        return refuse(PROG, sys.stderr, error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
