"""Puts the commands together into the `dramakit` program that `python3 -m dramakit` runs."""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, TextIO

from dramakit.cli import Command, CommandLine, chosen_command
from dramakit.freshness import Clock, Moment, utc_now
from dramakit.sources import Sources, shipped_sources

if TYPE_CHECKING:
    from dramakit.subject import Evaluator


@dataclass(frozen=True)
class _Context:
    """What the commands are built from: the data, the clocks and, when given, the checks."""

    data: Sources
    today: Clock
    now: Moment
    given: Mapping[str, Evaluator] | None

    def evaluators(self) -> Mapping[str, Evaluator]:
        if self.given is not None:
            return self.given
        from dramakit.check_registry import EVALUATORS

        return EVALUATORS


# Each command's code is imported only when it is built: loading all of it took most of a run.
def _rules(context: _Context) -> Command:
    from dramakit.rules_cli import rules_command

    return rules_command(context.data.registry, context.today)


def _rates(context: _Context) -> Command:
    from dramakit.rates_cli import rates_command

    return rates_command(context.data.rates, context.today)


def _fountain(context: _Context) -> Command:
    from dramakit.fountain_cli import fountain_command

    return fountain_command(context.data.registry)


def _check(context: _Context) -> Command:
    from dramakit.check_cli import check_command

    return check_command(context.data, context.evaluators())


def _review(context: _Context) -> Command:
    from dramakit.review_cli import review_command

    data = context.data
    return review_command(data.registry, data.review, context.today, context.now, data.catalog)


def _viewer(context: _Context) -> Command:
    from dramakit.viewer_cli import viewer_command

    return viewer_command()


def _health(context: _Context) -> Command:
    from dramakit.health_cli import health_command

    return health_command(context.data, context.today, frozenset(context.evaluators()))


def _ledger(context: _Context) -> Command:
    from dramakit.ledger_cli import ledger_command

    return ledger_command()


def _takes(context: _Context) -> Command:
    from dramakit.takes_cli import takes_command

    return takes_command()


def _footage(context: _Context) -> Command:
    from dramakit.footage_cli import footage_command

    return footage_command()


def _plan(context: _Context) -> Command:
    from dramakit.clip_plan_cli import plan_command

    return plan_command(context.data)


def _producibility(context: _Context) -> Command:
    from dramakit.producibility_cli import producibility_command

    return producibility_command(context.data)


def _gates(context: _Context) -> Command:
    from dramakit.gates_cli import gates_command

    return gates_command(context.data.gate_plan)


def _autonomy(context: _Context) -> Command:
    from dramakit.autonomy_cli import autonomy_command

    return autonomy_command(context.today)


def _script(context: _Context) -> Command:
    from dramakit.script_cli import script_command

    return script_command(context.data)


def _beats(context: _Context) -> Command:
    from dramakit.beats_cli import beats_command

    return beats_command()


def _brief(context: _Context) -> Command:
    from dramakit.brief_cli import brief_command

    return brief_command()


def _package(context: _Context) -> Command:
    from dramakit.export_cli import package_command

    return package_command(context.data, context.now)


def _faces(context: _Context) -> Command:
    from dramakit.faces_cli import faces_command

    return faces_command()


def _plates(context: _Context) -> Command:
    from dramakit.plates_cli import plates_command

    return plates_command()


def _blockout(context: _Context) -> Command:
    from dramakit.blockout_cli import blockout_command

    return blockout_command()


def _view(context: _Context) -> Command:
    from dramakit.view_cli import view_command

    return view_command(context.data)


def _queue(context: _Context) -> Command:
    from dramakit.queue_cli import queue_command

    return queue_command()


def _data(context: _Context) -> Command:
    from dramakit.data_cli import data_command

    return data_command(context.data, context.today)


def _series(context: _Context) -> Command:
    from dramakit.series_cli import series_command

    return series_command(context.now)


def _notes(context: _Context) -> Command:
    from dramakit.notes_cli import notes_command

    return notes_command(context.now)


def _shots(context: _Context) -> Command:
    from dramakit.shots_cli import shots_command

    return shots_command()


def _rework(context: _Context) -> Command:
    from dramakit.rework_cli import rework_command

    return rework_command(context.now)


# In the order the help lists them; each key is the name its command carries.
COMMANDS: Mapping[str, Callable[[_Context], Command]] = {
    "rules": _rules,
    "rates": _rates,
    "fountain": _fountain,
    "check": _check,
    "review": _review,
    "viewer": _viewer,
    "health": _health,
    "ledger": _ledger,
    "takes": _takes,
    "footage": _footage,
    "plan": _plan,
    "producibility": _producibility,
    "gates": _gates,
    "autonomy": _autonomy,
    "script": _script,
    "beats": _beats,
    "brief": _brief,
    "package": _package,
    "faces": _faces,
    "plates": _plates,
    "blockout": _blockout,
    "view": _view,
    "queue": _queue,
    "data": _data,
    "series": _series,
    "rework": _rework,
    "notes": _notes,
    "shots": _shots,
}


def build_command_line(
    sources: Sources | None = None,
    today: Clock = date.today,
    evaluators: Mapping[str, Evaluator] | None = None,
    now: Moment = utc_now,
    only: str | None = None,
) -> CommandLine:
    """The program; with `only`, that command alone, which parses its arguments the same way."""
    if only is not None and only not in COMMANDS:
        raise ValueError(f"dramakit has no command {only!r}; it has {', '.join(COMMANDS)}")
    context = _Context(sources or shipped_sources(), today, now, evaluators)
    names = list(COMMANDS) if only is None else [only]
    return CommandLine("dramakit", tuple(COMMANDS[name](context) for name in names))


def main(
    argv: Sequence[str] | None = None, out: TextIO | None = None, err: TextIO | None = None
) -> int:
    """Runs one command and returns the exit status; the streams default to the process's."""
    arguments = sys.argv[1:] if argv is None else argv
    command_line = build_command_line(only=chosen_command(arguments, COMMANDS))
    return command_line.run(arguments, out or sys.stdout, err or sys.stderr)
