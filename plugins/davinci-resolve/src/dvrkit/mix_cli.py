"""The dvr-mix command line: `plan` meters every sound item of a conform plan over the window it
plays and, given targets, proposes each item's gain from its body; asked, it suggests fades and
sums the mix offline. `apply` sets those gains and fades on the conformed timeline, reads them back
and writes mix.json."""

from __future__ import annotations

import argparse
import logging
import shlex
import sys
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import TextIO

from dvrkit.audio_items import Fades
from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.cli_io import escape_unencodable, json_text
from dvrkit.conform_apply import load_plan
from dvrkit.conform_model import ConformPlan
from dvrkit.dialogs import STUCK_EXIT_CODE
from dvrkit.errors import ResolveError
from dvrkit.mix_apply import MixApplier, MixFailed, MixRequest, MixResult, MixSources
from dvrkit.mix_fades import RULE, SuggestedFade, suggest_fades
from dvrkit.mix_gains import GROUPS, MAX_RAISE_DB, ProposedGain, Targets, propose_gains
from dvrkit.mix_levels import FfmpegLevels, ItemLevels, LevelError, LevelMeter, Window
from dvrkit.mix_record import MixEntry
from dvrkit.mix_sum import (
    EDGES_NOTE,
    Decoder,
    FfmpegDecoder,
    NotModelled,
    WindowLevel,
    plan_items,
    summed,
)
from dvrkit.report import quoted
from dvrkit.track_items import PlannedItem, planned_items

LOG = logging.getLogger(__name__)

PROG = "dvr-mix"
EXIT_INTERRUPTED = 130
_VERBOSE_HELP = "log every step to stderr"
FADE_CHOICES = ("none", "suggested")
# ebur128 logs a block every 100 ms and never the part-block at the end of a window.
_BLOCK_S = 0.1
# The API has no limiter or gain keyframe, so these are the only ways a burst is tamed.
TAMING = (
    "A bursty item's gain comes from its body. Resolve's API has no limiter, so a burst is "
    "tamed only by a fade, a trimmed window or a file baked outside Resolve."
)
CAPPED = (
    f"A capped item gets {MAX_RAISE_DB:+g} dB, the top of the measured AudioVolume range, which "
    "no limiter follows, so the master's peak is checked after the render; the rest needs a "
    "louder file baked outside Resolve or a trimmed window."
)


@dataclass(frozen=True)
class PlayedWindow:
    """A sound item of the plan and the stretch of its file it plays."""

    planned: PlannedItem
    window: Window

    def __post_init__(self) -> None:
        if not isinstance(self.planned, PlannedItem) or not isinstance(self.window, Window):
            raise ValueError("a played window needs a PlannedItem and a Window")


@dataclass(frozen=True)
class Metered:
    """The levels of one item, or why the meter gave none."""

    played: PlayedWindow
    levels: ItemLevels | None = None
    problem: str | None = None

    def __post_init__(self) -> None:
        if (self.levels is None) == (self.problem is None):
            raise ValueError("a metered item holds either its levels or its problem")

    @property
    def planned(self) -> PlannedItem:
        return self.played.planned


@dataclass(frozen=True)
class MixTools:
    """What dvr-mix reads sound with and reaches Resolve through, so tests can stand in for both."""

    meter: LevelMeter
    decoder: Decoder
    resolve: MixSources


@dataclass(frozen=True)
class _Sums:
    rate: int
    windows: tuple[WindowLevel, ...]
    not_modelled: tuple[NotModelled, ...]


@dataclass(frozen=True)
class _Report:
    """What `plan` found: the levels always, the gains when targets were given, the fades and the
    sums when they were asked for."""

    metered: tuple[Metered, ...]
    targets: Targets
    gains: tuple[ProposedGain, ...] = ()
    fades: tuple[SuggestedFade, ...] | None = None
    sums: _Sums | None = None


def played_windows(plan: ConformPlan) -> tuple[PlayedWindow, ...]:
    """Every item the plan puts on an audio track, in key order, timed at the timeline rate."""
    if not isinstance(plan, ConformPlan):
        raise ValueError(f"plan must be a ConformPlan, got {quoted(plan)}")
    fps = plan.project.timeline_fps
    paths = {item.key: Path(item.path) for item in plan.media}
    return tuple(
        PlayedWindow(item, Window(paths[item.media_key], item.source_in / fps, item.frames / fps))
        for item in planned_items(plan)
        if item.key.kind == "audio"
    )


def meter_plan(plan: ConformPlan, meter: LevelMeter) -> tuple[Metered, ...]:
    """Meters each window; an item the meter cannot read is named and the rest are still metered."""
    found: list[Metered] = []
    for played in played_windows(plan):
        try:
            found.append(Metered(played, levels=meter.measure(played.window)))
        except LevelError as error:
            LOG.warning("%s not metered: %s", played.planned.key.label, error)
            found.append(Metered(played, problem=str(error)))
    return tuple(found)


def _add_shared(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--plan", type=Path, required=True, help="the conform plan file")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument(
        "--target",
        action="append",
        default=[],
        metavar="GROUP=LUFS",
        help=f"a target loudness for one group ({', '.join(GROUPS)}), repeatable; a stem kind "
        "left out keeps its planned gain and the takes are left as they are",
    )
    parser.add_argument(
        "--fades",
        choices=FADE_CHOICES,
        default="none",
        help="suggested: a fade at each end of every sound item that plays, from taste values "
        "(UNTESTED); none, the default, suggests no fade",
    )
    # SUPPRESS keeps a -v given before the command, which the default here would overwrite.
    parser.add_argument(
        "-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=_VERBOSE_HELP
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Meters the sound items of a conform plan over the windows they play and, "
        "given targets, proposes their gains; asked, suggests fades and sums the mix (plan, "
        "which reads files only). apply sets those gains and fades on the conformed timeline "
        "with a read-back, saves, audits the sound tracks again and writes mix.json next to the "
        "plan; it needs a fresh backup (dvr-backup). Exit status: 0 done, 1 an item could not "
        "be metered, or apply changed Resolve and then a write failed or the audit found a "
        "problem, 2 the command could not run (apply: nothing was changed), "
        f"{STUCK_EXIT_CODE} a dialog stayed open in Resolve, {EXIT_INTERRUPTED} interrupted.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help=_VERBOSE_HELP)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    summary = "meter every sound item of a plan: integrated, body, true peak, bursts"
    plan = commands.add_parser("plan", help=summary, description=summary.capitalize() + ".")
    _add_shared(plan)
    plan.add_argument(
        "--sum",
        action="store_true",
        help="also sum the mix from the files, with the gains and fades above and the measured "
        "channel laws, and print its RMS over each item",
    )
    summary = "set the gains and fades plan proposes on the timeline and record them in mix.json"
    apply = commands.add_parser("apply", help=summary, description=summary.capitalize() + ".")
    _add_shared(apply)
    apply.add_argument(
        "--project", required=True, help="the project that must be open, as Resolve names it"
    )
    apply.add_argument(
        "--timeline", required=True, help="the conformed timeline, as Resolve names it"
    )
    return parser


def _db(value: float | None, unit: str) -> str:
    return "none" if value is None else f"{value:.1f} {unit}"


def _levels_text(levels: ItemLevels, window: Window) -> str:
    if levels.integrated is None:
        return f"no sound above the gate in {levels.measured_s:g} s"
    parts = [
        f"integrated {_db(levels.integrated, 'LUFS')}",
        f"body {_db(levels.body, 'LUFS')}",
        f"true peak {_db(levels.true_peak, 'dBTP')}",
    ]
    if levels.loudness_range is not None:
        parts.append(f"LRA {_db(levels.loudness_range, 'LU')}")
    if levels.measured_s + _BLOCK_S < window.duration_s:
        parts.append(f"sound for only {levels.measured_s:g} s of the window")
    text = ", ".join(parts)
    if levels.bursty:
        loudest = _db(levels.loudest_momentary, "LUFS")
        text += (
            f"; BURSTY: {levels.burst_lu:.1f} LU over the body, loudest {loudest} "
            f"ending {levels.loudest_at_s:g} s into the window"
        )
    return text


def _line(metered: Metered) -> str:
    planned, window = metered.played.planned, metered.played.window
    role = f"{planned.role} (muted)" if planned.muted else planned.role
    found = metered.problem if metered.levels is None else _levels_text(metered.levels, window)
    return f"  {planned.key.label}  {role}  {window.label}: {found}"


def _counts(found: Sequence[Metered]) -> dict[str, int]:
    bursty = sum(1 for item in found if item.levels is not None and item.levels.bursty)
    unmetered = sum(1 for item in found if item.levels is None)
    return {"items": len(found), "bursty": bursty, "not_metered": unmetered}


def _gain_lines(gains: Sequence[ProposedGain], targets: Targets) -> list[str]:
    capped = sum(1 for gain in gains if gain.decision == "capped")
    head = f"Gains toward {targets.text}: {len(gains)} item(s), {capped} capped"
    lines = [head, *(f"  {gain.label}  {gain.group}: {gain.text}" for gain in gains)]
    return [*lines, CAPPED] if capped else lines


def _fade_lines(fades: Sequence[SuggestedFade]) -> list[str]:
    head = f"Fades suggested, UNTESTED taste values ({RULE}): {len(fades)} item(s)"
    return [head, *(f"  {each.label}  {_frames(each.fades)}" for each in fades)]


def _frames(fades: Fades) -> str:
    return f"in {fades.fade_in}, out {fades.fade_out} frames"


def _sum_lines(sums: _Sums) -> list[str]:
    head = (
        f"Summed mix at {sums.rate} Hz: {len(sums.windows)} item(s), "
        f"{len(sums.not_modelled)} not modelled; {EDGES_NOTE}"
    )
    found = [
        f"  {each.label}  {each.start / sums.rate:.3f}-{each.end / sums.rate:.3f} s: "
        f"{each.rms_db:.1f} dBFS RMS"
        for each in sums.windows
    ]
    left_out = [f"  {each.label}  not modelled: {each.reason}" for each in sums.not_modelled]
    return [head, *found, *left_out]


def _page(report: _Report) -> str:
    counts = _counts(report.metered)
    head = (
        f"Levels over the played windows: {counts['items']} sound item(s), "
        f"{counts['bursty']} bursty, {counts['not_metered']} not metered"
    )
    lines = [head, *(_line(item) for item in report.metered)]
    if counts["bursty"]:
        lines.append(TAMING)
    if report.targets.lufs:
        lines.extend(_gain_lines(report.gains, report.targets))
    if report.fades is not None:
        lines.extend(_fade_lines(report.fades))
    if report.sums is not None:
        lines.extend(_sum_lines(report.sums))
    return "\n".join(lines) + "\n"


def _item_dict(metered: Metered) -> dict[str, object]:
    planned, window = metered.played.planned, metered.played.window
    entry: dict[str, object] = {
        "item": planned.key.label,
        "role": planned.role,
        "muted": planned.muted,
        "file": str(window.path),
        "start_s": round(window.start_s, 6),
        "duration_s": round(window.duration_s, 6),
    }
    levels = metered.levels
    if levels is None:
        return {**entry, "problem": metered.problem}
    derived = {"burst_lu": levels.burst_lu, "bursty": levels.bursty, "body": levels.body}
    return {**entry, **asdict(levels), **derived}


def _gain_dict(gain: ProposedGain) -> dict[str, object]:
    return {
        "item": gain.label,
        "group": gain.group,
        "decision": gain.decision,
        "gain_db": gain.gain_db,
        "body": gain.body,
        "wanted_db": gain.wanted_db,
    }


def _fade_dict(each: SuggestedFade) -> dict[str, object]:
    return {"item": each.label, "fade_in": each.fades.fade_in, "fade_out": each.fades.fade_out}


def _json_page(plan_path: Path, report: _Report) -> str:
    found = report.metered
    items = [_item_dict(item) for item in found]
    page: dict[str, object] = {"plan": str(plan_path), "counts": _counts(found), "items": items}
    if report.targets.lufs:
        gains = [_gain_dict(gain) for gain in report.gains]
        page |= {"targets": dict(report.targets.lufs), "gains": gains}
    if report.fades is not None:
        page["fades"] = {"rule": RULE, "items": [_fade_dict(each) for each in report.fades]}
    if report.sums is not None:
        page["sum"] = _sum_dict(report.sums)
    return json_text(page)


def _sum_dict(sums: _Sums) -> dict[str, object]:
    windows = [
        {
            "item": each.label,
            "start_s": round(each.start / sums.rate, 6),
            "end_s": round(each.end / sums.rate, 6),
            "rms_db": round(each.rms_db, 2),
        }
        for each in sums.windows
    ]
    left_out = [{"item": each.label, "reason": each.reason} for each in sums.not_modelled]
    return {"rate": sums.rate, "note": EDGES_NOTE, "windows": windows, "not_modelled": left_out}


def _summed(
    plan: ConformPlan,
    gains: Sequence[ProposedGain],
    fades: Sequence[SuggestedFade] | None,
    decoder: Decoder,
) -> _Sums:
    """The plan's mix with the proposed gains and suggested fades in place of the planned ones."""
    given = {gain.label: gain.gain_db for gain in gains if gain.gain_db is not None}
    faded = {each.label: each.fades for each in fades or ()}
    items, unknown = plan_items(plan, given, faded)
    rate = plan.project.audio_rate
    with summed(items, rate, decoder) as found:
        return _Sums(rate, found.levels(), unknown + found.not_modelled)


def _plan(args: argparse.Namespace, tools: MixTools, out: TextIO) -> int:
    # A mistyped target is refused before a single file is decoded.
    targets = Targets.parse(args.target)
    plan = load_plan(args.plan).plan
    found = meter_plan(plan, tools.meter)
    gains = propose_gains(plan, found, targets) if targets.lufs else ()
    fades = suggest_fades(plan) if args.fades == "suggested" else None
    sums = _summed(plan, gains, fades, tools.decoder) if args.sum else None
    report = _Report(found, targets, gains, fades, sums)
    out.write(_json_page(args.plan, report) if args.json else _page(report))
    return EXIT_FAILED if _counts(found)["not_metered"] else 0


def _set_text(entry: MixEntry) -> str:
    read = "nothing" if entry.gain_read_db is None else f"{entry.gain_read_db:+.1f} dB"
    gain = "left" if entry.gain_set_db is None else f"set {entry.gain_set_db:+.1f} dB"
    text = f"  {entry.label}  {entry.decision}: {gain}, reads {read}"
    if entry.fades_set is None:
        return text
    fades = entry.fades_read
    read_fades = "nothing" if fades is None else f"in {fades[0]:g}, out {fades[1]:g} frames"
    return f"{text}; fades set {_frames(entry.fades_set)}, read {read_fades}"


def _apply_page(args: argparse.Namespace, result: MixResult) -> str:
    record = result.record
    if args.json:
        shown = None if result.path is None else str(result.path)
        payload = {**record.as_dict(), "record_file": shown, "problems": list(result.problems)}
        return json_text(payload)
    entries = record.items
    gains = sum(1 for each in entries if each.gain_set_db is not None)
    fades = sum(1 for each in entries if each.fades_set is not None)
    lines = [
        f"Mix applied to timeline {record.timeline!r} of project {record.project!r} toward "
        f"{record.targets.text}: {gains} gain(s) and {fades} item(s) of fades set",
        *(_set_text(each) for each in entries),
    ]
    if any(each.decision == "capped" for each in entries):
        lines.append(CAPPED)
    lines += [f"UNTESTED: {note}" for note in record.untested]
    if result.problems:
        lines.append(f"Problems after the save: {len(result.problems)}")
        lines += [f"  {problem}" for problem in result.problems]
    return "\n".join(lines) + "\n"


def _stuck_notice(sources: MixSources, err: TextIO) -> MixSources:
    def notice() -> None:
        err.write(
            f"{PROG}: a dialog stays open in Resolve, so this script ends here. Sound items may "
            "already be changed and the project not saved: dismiss the dialog, look at the "
            "timeline, and go back to the newest backup if needed. No mix record was written.\n"
        )
        # The script ends without a clean exit, so the notice must leave the buffer first.
        err.flush()
        sources.on_stuck()

    return replace(sources, on_stuck=notice)


def _apply(args: argparse.Namespace, tools: MixTools, out: TextIO, err: TextIO) -> int:
    targets = Targets.parse(args.target)
    if not targets.lufs and args.fades == "none":
        raise ValueError("nothing to apply: give a --target or --fades suggested")
    loaded = load_plan(args.plan)
    found = meter_plan(loaded.plan, tools.meter)
    gains = propose_gains(loaded.plan, found, targets)
    fades = suggest_fades(loaded.plan) if args.fades == "suggested" else ()
    request = MixRequest(loaded, args.project, args.timeline, targets, gains, fades)
    try:
        result = MixApplier(_stuck_notice(tools.resolve, err)).apply(request)
    except MixFailed as error:
        err.write(f"{PROG}: {error}\n")
        return EXIT_FAILED
    except KeyboardInterrupt:
        err.write(
            f"{PROG}: interrupted: sound items may already be changed and the project not "
            "saved; no mix record was written\n"
        )
        return EXIT_INTERRUPTED
    out.write(_apply_page(args, result))
    if result.path is not None:
        err.write(f"{PROG}: mix record written to {shlex.quote(str(result.path))}\n")
    unmetered = any(each.decision == "unmetered" for each in gains)
    return 0 if result.succeeded and not unmetered else EXIT_FAILED


def execute(args: argparse.Namespace, tools: MixTools, out: TextIO, err: TextIO) -> int:
    """Runs one command; `out` gets the page, `err` why the command could not run or how a
    change in Resolve went wrong."""
    LOG.info("%s %s --plan %s", PROG, args.command, args.plan)
    try:
        if args.command == "plan":
            return _plan(args, tools, out)
        return _apply(args, tools, out, err)
    # MixRefused is a ResolveError: the apply stopped before Resolve was changed.
    except (ResolveError, ValueError, OSError) as error:
        return refuse(PROG, err, error)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    escape_unencodable(sys.stdout)
    escape_unencodable(sys.stderr)
    tools = MixTools(FfmpegLevels(), FfmpegDecoder(), MixSources.system())
    return execute(args, tools, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
