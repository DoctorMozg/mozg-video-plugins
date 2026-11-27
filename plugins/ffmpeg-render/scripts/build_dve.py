#!/usr/bin/env python3
"""Write the xfade expressions of the DVE transitions (card-flip, spin-away, ripple, venetian-blind)
into data/effects.json, or check that the file holds them: python3 scripts/build_dve.py [--write].

xfade's custom expression has no variables that are safe across its slice threads, so every
intermediate value is written out in full; this script keeps that text derivable."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parents[1] / "data" / "effects.json"

# Progress from 0 to 1 (xfade's P runs from 1 down to 0), and its smoothstep.
T = "(1-P)"
EASE = f"({T}*{T}*(3-2*{T}))"
BLACK = "if(eq(PLANE,0),16,128)"


def sample(side: str, x: str, y: str) -> str:
    """One pixel of picture `side` (a or b) at (x, y), in the plane being written."""
    return f"if(eq(PLANE,0),{side}0({x},{y}),if(eq(PLANE,1),{side}1({x},{y}),{side}2({x},{y})))"


def card(side: str, angle: str) -> str:
    """A picture turned by `angle` about its vertical centre line, pushed back by {depth} widths
    at the middle of the turn and seen through a lens of {lens} widths; black around it."""
    focal = "({lens}*W)"
    distance = f"({focal}+{{depth}}*W*sin(PI*{EASE}))"
    sx, sy = "(X-W/2)", "(Y-H/2)"
    den = f"({focal}*cos({angle})-{sx}*sin({angle}))"
    u = f"({sx}*{distance}/{den})"
    v = f"({sy}*({distance}+{u}*sin({angle}))/{focal})"
    inside = f"gt({den},0)*lte(abs({u}),W/2)*lte(abs({v}),H/2)"
    return f"if({inside},{sample(side, f'(W/2+{u})', f'(H/2+{v})')},{BLACK})"


def card_flip() -> str:
    turn = f"(PI*{EASE})"
    return f"if(lt({EASE},0.5),{card('a', turn)},{card('b', f'({turn}-PI)')})"


def spin_away() -> str:
    """The last picture shrinks to nothing while it turns {turns} times in its plane, tilts back
    by {tilt} radians and drifts {drift} of the frame up and right; the next one shows behind."""
    e = f"({T}*{T})"
    scale = f"max(1-{e},0.001)"
    tilt, spin = f"({{tilt}}*{e})", f"(2*PI*{{turns}}*{e})"
    focal = "({lens}*W)"
    sx = f"(X-W/2-{{drift}}*W*{e})"
    sy = f"(Y-H/2+{{drift}}*H*{e})"
    den = f"({focal}*cos({tilt})-{sy}*sin({tilt}))"
    v1 = f"({sy}*{focal}/{den})"
    u1 = f"({sx}*({focal}+{v1}*sin({tilt}))/{focal})"
    u = f"({u1}*cos({spin})+{v1}*sin({spin}))"
    v = f"({v1}*cos({spin})-{u1}*sin({spin}))"
    inside = f"gt({den},0)*lte(abs({u}),{scale}*W/2)*lte(abs({v}),{scale}*H/2)"
    picture = sample("a", f"(W/2+{u}/{scale})", f"(H/2+{v}/{scale})")
    return f"if({inside},{picture},B)"


def ripple() -> str:
    """Rings run out from the centre, {amp} of the width high at the middle of the mix and
    {wavelength} of the width apart, while the last picture melts into the next."""
    dx, dy = "(X-W/2)", "(Y-H/2)"
    r = f"hypot({dx},{dy})"
    push = f"({{amp}}*W*sin(PI*{T})*sin(2*PI*({r}/({{wavelength}}*W)-2*{T})))"
    ox, oy = f"({dx}/max({r},1)*{push})", f"({dy}/max({r},1)*{push})"
    last = sample("a", f"(X+{ox})", f"(Y+{oy})")
    nxt = sample("b", f"(X-{ox})", f"(Y-{oy})")
    return f"{last}*(1-{EASE})+{nxt}*{EASE}"


def venetian_blind() -> str:
    """The frame is cut into {strips} vertical strips; each turns like a slat until it is edge-on
    and black on the cut, then opens on the next picture."""
    slat = "(W/{strips})"
    left = f"(floor(X/{slat})*{slat})"
    centre = f"({left}+{slat}/2)"
    width = f"max(abs(cos(PI*{EASE})),0.001)"
    inside = f"lte(abs(X-{centre}),{width}*{slat}/2)"
    x = f"({centre}+(X-{centre})/{width})"
    return f"if({inside},if(lt({EASE},0.5),{sample('a', x, 'Y')},{sample('b', x, 'Y')}),{BLACK})"


BUILT = {
    "card-flip": card_flip,
    "spin-away": spin_away,
    "ripple": ripple,
    "venetian-blind": venetian_blind,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write the expressions in place")
    args = parser.parse_args()
    data = json.loads(CATALOGUE.read_text(encoding="utf-8"))
    stale = []
    for entry in data["effects"]:
        build = BUILT.get(entry["id"])
        if build is not None and entry.get("expr") != build():
            stale.append(entry["id"])
            entry["expr"] = build()
    missing = set(BUILT) - {entry["id"] for entry in data["effects"]}
    if missing:
        print(f"no catalogue entry for {', '.join(sorted(missing))}", file=sys.stderr)
        return 1
    if args.write:
        CATALOGUE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    elif stale:
        print(f"stale expressions: {', '.join(stale)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
