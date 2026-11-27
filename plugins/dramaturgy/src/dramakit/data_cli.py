"""The `data` command: lists the family, template, profile, name and review data, shows sources."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable, Mapping
from typing import TextIO

from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.data_entry import Entry, find_entry
from dramakit.data_families import family_entries, template_entries
from dramakit.data_names import names_entries
from dramakit.data_profiles import profile_entries
from dramakit.data_review import review_entries
from dramakit.data_view import entry_json, entry_text, listing_json, listing_text
from dramakit.freshness import Clock
from dramakit.sources import Sources

LOG = logging.getLogger(__name__)

Builder = Callable[[Sources], tuple[Entry, ...]]

# The review data is no part of the catalog the checks read, so a builder gets the sources.
KINDS: Mapping[str, Builder] = {
    "family": lambda sources: family_entries(sources.catalog().families),
    "template": lambda sources: template_entries(sources.catalog().families),
    "profile": lambda sources: profile_entries(sources.catalog().profiles),
    "names": lambda sources: names_entries(sources.catalog().names),
    "review": lambda sources: review_entries(sources.review()),
}


def data_command(sources: Sources, today: Clock) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        listing = actions.add_parser(
            "list",
            help="list the entries of one kind of data without their sources",
            description=(
                "List the entries of one kind of data with what each says. The kinds: family, "
                "the rows of the family file; template, the structure templates; profile, a "
                "generator or voice profile and its rows; names, the lists of names that models "
                "pick too often; review, the passes each runtime class runs and the cut-offs of "
                "the rubric."
            ),
        )
        listing.add_argument("kind", choices=list(KINDS), help="the kind of data to list")
        listing.add_argument("--json", action="store_true", help="print the entries as JSON")
        listing.set_defaults(handler=_list_handler(sources))
        showing = actions.add_parser(
            "show",
            help="show one entry with its values and every source behind it",
            description=(
                "Show one entry with its values, every source behind it and how old each check "
                "is. The id is as `data list` prints it, such as runtime_s, one-act@1, "
                "seedance-2.5@1/clip_window, llm_defaults.en or class.120."
            ),
        )
        showing.add_argument("kind", choices=list(KINDS), help="the kind of data the id belongs to")
        showing.add_argument("entry_id", metavar="id", help="such as runtime_s or one-act@1")
        showing.add_argument("--json", action="store_true", help="print the entry as JSON")
        showing.set_defaults(handler=_show_handler(sources, today))

    return Command(
        "data",
        "list the family, template, profile and name rows and the review classes, "
        "or show the sources behind one",
        configure,
    )


def _entries(sources: Sources, kind: str) -> tuple[Entry, ...]:
    return KINDS[kind](sources)


def _list_handler(sources: Sources) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        entries = _entries(sources, args.kind)
        LOG.info("%d %s entries to list", len(entries), args.kind)
        if args.json:
            out.write(json.dumps(listing_json(args.kind, entries), indent=2) + "\n")
        else:
            out.write(listing_text(entries))
        return EXIT_OK

    return handle


def _show_handler(sources: Sources, today: Clock) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        entry = find_entry(args.kind, _entries(sources, args.kind), args.entry_id)
        day = today()
        if args.json:
            out.write(json.dumps(entry_json(args.kind, entry, day), indent=2) + "\n")
        else:
            out.write(entry_text(entry, day))
        return EXIT_OK

    return handle
