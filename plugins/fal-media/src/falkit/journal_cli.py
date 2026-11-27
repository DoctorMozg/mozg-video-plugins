"""The `falkit journal` command: the generation journal read per call, and counted."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Sequence
from dataclasses import replace
from typing import TextIO

from falkit.command import EXIT_FAILED, EXIT_OK
from falkit.failure_registry import shipped_registry
from falkit.journal_calls import VERDICT_FILTERS, CallFilter, JournalCall, join, step_problem
from falkit.journal_fields import SOURCES
from falkit.journal_prevention import (
    due_preventions,
    prevention_document,
    prevention_lines,
    profiles,
)
from falkit.journal_render import listing_document, listing_text, stats_document, stats_text
from falkit.journal_stats import stats_of
from falkit.journal_store import Journal, JournalFactory, JournalRead
from falkit.journal_tags import shipped_tags, tag_name
from falkit.models import Models, ModelsFactory
from falkit.report_json import to_json

LOG = logging.getLogger(__name__)


def _filter_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--film", metavar="FILM", help="only calls of this film: its folder, or the name of it"
    )
    parser.add_argument(
        "--series",
        metavar="DIR",
        help=(
            "only calls of films inside this series folder; a call fetched without --plan names "
            "no film, so it is counted outside and the count is said"
        ),
    )
    parser.add_argument("--endpoint", metavar="ENDPOINT", help="only calls to this endpoint")
    parser.add_argument(
        "--step",
        type=_step_id,
        metavar="ID",
        help="only calls made for this request of a plan, by its id; with --film, of that film",
    )
    parser.add_argument(
        "--verdict",
        choices=VERDICT_FILTERS,
        help="only calls whose standing verdict is this; unjudged means nobody judged them",
    )
    parser.add_argument(
        "--tag",
        action="append",
        type=tag_name,
        metavar="TAG",
        help=f"only calls named with this tag, repeated for more; one of {_tag_list()}",
    )
    parser.add_argument(
        "--by",
        choices=SOURCES,
        help="only calls this judge looked at; with --verdict and --tag, only what they said",
    )
    parser.add_argument("--json", action="store_true", help="print JSON")


def _step_id(text: str) -> str:
    problem = step_problem(text)
    if problem is not None:
        raise argparse.ArgumentTypeError(f"no request id: it {problem}")
    return text


def _tag_list() -> str:
    return ", ".join(shipped_tags().names)


def _wanted(args: argparse.Namespace) -> CallFilter:
    return CallFilter(
        film=args.film,
        endpoint=args.endpoint,
        verdict=args.verdict,
        tags=tuple(args.tag or ()),
        by=args.by,
        step=args.step,
        series=args.series,
    )


def _unplaced_notice(wanted: CallFilter, every: Sequence[JournalCall]) -> str | None:
    """How many calls --series left out only because no film is known for them."""
    if wanted.series is None:
        return None
    unplaced = [call for call in replace(wanted, series=None).apply(every) if call.film is None]
    if not unplaced:
        return None
    LOG.info("%d call(s) name no film, so the series leaves them out", len(unplaced))
    return (
        f"{len(unplaced)} call(s) name no film, as they were fetched without --plan, so they are "
        "counted outside the series"
    )


def _damage_notice(read: JournalRead) -> str | None:
    found: list[str] = []
    if read.damaged:
        found.append(f"{len(read.damaged)} damaged line(s) ({'; '.join(read.damaged[:3])})")
    if read.torn_tail is not None:
        found.append(f"a cut-off last row ({read.torn_tail})")
    if not found:
        return None
    return (
        f"the journal has {' and '.join(found)}, so what is shown may be incomplete. "
        "falkit never repairs the journal: run `falkit doctor`"
    )


class JournalCommand:
    name = "journal"
    summary = "read the generation journal: the calls with their input, outcome and verdicts"

    def __init__(
        self,
        journal: JournalFactory = Journal.at_default_home,
        models: ModelsFactory = Models.load,
    ) -> None:
        # Opened when a run needs it, so a wrong option fails before the file is read.
        self._journal = journal
        self._models = models

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="journal_command", required=True, metavar="action")
        listing = actions.add_parser(
            "list",
            help="each call with what was sent, how it ended and who judged it",
            description=(
                "Print each call of the journal once: the input as it was sent, the outcome "
                "(verified, unplayable, failed or filtered) and every verdict with its tags. "
                "The journal holds prompts in plain text, so this shows them too. A damaged "
                "line is reported, never repaired."
            ),
        )
        _filter_arguments(listing)
        stats = actions.add_parser(
            "stats",
            help="count the calls by endpoint, tag, first frame, shot size and prompt length",
            description=(
                "Count the calls and what became of them: passed, to redo, not judged yet, and "
                "failed. The counts by first frame and shot size read the context a plan "
                "carried; a call made without one counts as unknown. The prompt bands are "
                "counted in words. Then what the judges did: the calls that passed and whose "
                "shot was made again, with the delay, and the calls where the user overturned "
                "the agent. Last, the prevention sentence of each tag that came back often "
                "enough on one model, as advice: nothing is written."
            ),
        )
        _filter_arguments(stats)

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        wanted = _wanted(args)
        read = self._journal().read()
        every = join(read.rows)
        shown = wanted.apply(every)
        LOG.info("%s: %d of %d call(s) kept", args.journal_command, len(shown), len(every))
        if args.journal_command == "list":
            out.write(
                to_json(listing_document(shown, len(every), read))
                if args.json
                else listing_text(shown, len(every))
            )
        else:
            stats = stats_of(shown, args.by)
            owners = profiles(self._models())
            due = due_preventions(shown, shipped_registry(), owners, args.by)
            if args.json:
                document = stats_document(stats, read)
                document["prevention"] = prevention_document(due)
                out.write(to_json(document))
            else:
                text = stats_text(stats)
                if stats.total.calls:
                    text += "\n" + "\n".join(prevention_lines(due) or ["prevention due: none"])
                    text += "\n"
                out.write(text)
        for notice in (_unplaced_notice(wanted, every), _damage_notice(read)):
            if notice is not None:
                err.write(f"falkit: {notice}\n")
        return EXIT_FAILED if read.damaged else EXIT_OK
