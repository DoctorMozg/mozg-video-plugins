"""The `ffkit cuts` command: check where spoken shots end against the sound, and snap them."""

from __future__ import annotations

import argparse
from dataclasses import asdict, fields
from pathlib import Path
from typing import TextIO

from ffkit.cutsettings import SCHEMA, CutError, TailSettings
from ffkit.plan import RenderPlan
from ffkit.probe import FfprobeProber
from ffkit.reel import ReelPlanner, load_reel
from ffkit.reframe import write_new
from ffkit.verify import Finding, Level

EXIT_OK = 0
EXIT_FLAGGED = 1

# Only the floor and the two lines were run against noise and a bed, on synthetic voice lines.
_NOISE_MEASURED = frozenset({"floor_percentile", "voice_db", "decayed_db"})
_MEASURED_NOTE = "heuristic, one clip; under noise or a bed it caught 6 to 10 of 11 cuts"
_UNTESTED_NOTE = "heuristic, one clip, UNTESTED elsewhere"
_HELP = {
    "highpass_hz": "highpass ahead of the level measure",
    "floor_percentile": "percentile of the 10 ms levels taken as the room floor",
    "voice_db": "voice line, dB over the floor",
    "decayed_db": "decayed line, dB over the floor",
    "keep_ms": "an out point is flagged when the voice was under the voice line for less than this",
    "lost_ms": "...and the source stays over the decayed line this long or longer after it",
    "onset_ms": "an in point is flagged when the voice is over the line in this many ms before it",
    "sentence_gap_s": "the next voiced shot of the source starts within this: a mid-sentence jump",
    "hold_phrase_ms": "snap: room tone left after the decay at a phrase end",
    "hold_jump_ms": "snap: room tone left after the decay at a mid-sentence jump",
    "guard_ms": (
        "snap: never closer than this to the next voice onset in the source; check: a cut this "
        "close to a word warns tight-out or tight-in"
    ),
    "onset_lead_ms": "snap: an in point moves to this long before the clipped word",
}


def add_parser(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    cuts = commands.add_parser(
        "cuts", help="check and snap the cut points of a reel edit's spoken shots"
    )
    cuts.add_argument("action", choices=["check", "snap"])
    cuts.add_argument("edit", type=Path, help="a reel edit (ffkit-reel/1), left untouched")
    cuts.add_argument(
        "--out",
        type=Path,
        help="check: write the rows as JSON (new file); snap: the snapped reel edit (new file)",
    )
    defaults = TailSettings()
    for field in fields(defaults):
        note = _MEASURED_NOTE if field.name in _NOISE_MEASURED else _UNTESTED_NOTE
        cuts.add_argument(
            f"--{field.name.replace('_', '-')}",
            type=float,
            default=getattr(defaults, field.name),
            help=f"{_HELP[field.name]}; {note} (default: %(default)s)",
        )


def settings_of(args: argparse.Namespace) -> TailSettings:
    return TailSettings(**{field.name: getattr(args, field.name) for field in fields(TailSettings)})


def run(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    # Numpy comes with these two; the command line stays light without them.
    from ffkit.cutsnap import snap_reel
    from ffkit.cuttails import TailAnalyser, table_text

    settings = settings_of(args)
    edit = load_reel(args.edit)
    plan = ReelPlanner(FfprobeProber(), with_captions=False).plan(edit)
    analyser = TailAnalyser(FfprobeProber(), settings)
    if args.action == "snap":
        if args.out is None:
            raise CutError("cuts snap needs --out: the snapped reel is a new file")
        out.write("\n".join(snap_reel(edit, plan, analyser, settings, args.out)) + "\n")
        return EXIT_OK
    rows = analyser.analyse(edit, plan)
    out.write(table_text(rows, settings) + "\n")
    if args.out is not None:
        write_new(
            args.out,
            {
                "schema": SCHEMA,
                "reel": edit.path.name,
                "settings": asdict(settings),
                "cuts": [row.as_dict() for row in rows],
            },
        )
        err.write(f"rows written to {args.out}\n")
    return EXIT_FLAGGED if any(row.flag_out or row.flag_in for row in rows) else EXIT_OK


def voice_cut_findings(path: Path, plan: RenderPlan) -> list[Finding]:
    """A warning for each phrase end of the reel that cuts the decay of the voice; never an error,
    as the thresholds are measured on one clip."""
    from ffkit.cuttails import TailAnalyser, phrase_end_flags

    rows = TailAnalyser(FfprobeProber()).analyse(load_reel(path), plan)
    return [
        Finding(
            Level.WARN,
            "voice_cut_short",
            f"shot {row.shot_id} ends at {row.source_out:.2f} s of its source with "
            f"{row.decay_lost_ms} ms of the voice's decay still to come and {row.tail_kept_ms} ms "
            "of tail kept; `ffkit cuts snap` moves it",
            {"shot": row.shot_id, "source_s": row.source_out, "decay_lost_ms": row.decay_lost_ms},
        )
        for row in phrase_end_flags(rows)
    ]
