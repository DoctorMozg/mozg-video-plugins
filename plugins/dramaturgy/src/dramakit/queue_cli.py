"""The `queue` command: the checks that wait for a person, kept in a Markdown table."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_OK, Command
from dramakit.queue_file import read_queue_text, write_queue_text
from dramakit.queue_model import ReviewQueue
from dramakit.queue_table import parse_queue, render_queue
from dramakit.queue_view import item_lines, listing_text
from dramakit.text import is_blank

LOG = logging.getLogger(__name__)


def queue_command() -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        adding = actions.add_parser(
            "add",
            help="add an open item to the queue file",
            description="Add an open item at the end of the queue file, which is created when it "
            "is missing, and print it with its new id. A check that is already open is refused.",
        )
        adding.add_argument("file", help="the queue file, a Markdown table")
        adding.add_argument("--plugin", required=True, help="the plugin whose check it is")
        adding.add_argument("--check", required=True, help="what the person is to check")
        adding.add_argument(
            "--needs",
            nargs="+",
            action="extend",
            metavar="ID",
            help="ids of queue items that must be done first",
        )
        adding.add_argument(
            "--affects",
            nargs="+",
            action="extend",
            metavar="ID",
            help="ids of the rules, data rows or results that stay unreviewed while it is open",
        )
        adding.set_defaults(handler=_add)
        listing = actions.add_parser(
            "list",
            help="list the items of the queue file",
            description="List the items of the queue file in the order they were added. A table "
            "without an Affects column is read as holding nothing back.",
        )
        listing.add_argument("file", help="the queue file, a Markdown table")
        listing.add_argument("--open", action="store_true", help="keep the items still open")
        listing.add_argument(
            "--affects", metavar="ID", help="keep the items that hold back this id"
        )
        listing.add_argument("--json", action="store_true", help="print the items as JSON")
        listing.set_defaults(handler=_list)
        closing = actions.add_parser(
            "close",
            help="mark an open item done",
            description="Mark an open item done. Nothing else in the file changes.",
        )
        closing.add_argument("file", help="the queue file, a Markdown table")
        closing.add_argument("id", help="the item, such as Q3")
        closing.set_defaults(handler=_close)

    return Command("queue", "keep the list of checks that wait for a person", configure)


def _load(path: Path) -> tuple[ReviewQueue, str]:
    text = read_queue_text(path)
    if text is None:
        raise FileNotFoundError(f"queue file not found: {path}")
    return parse_queue(text, str(path)), text


def _add(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    path = Path(args.file)
    text = read_queue_text(path)
    queue = parse_queue(text, str(path)) if text and not is_blank(text) else ReviewQueue()
    updated, item = queue.add(args.plugin, args.check, args.needs or (), args.affects or ())
    write_queue_text(path, render_queue(updated), text)
    LOG.info("%s: %s added for %s", path, item.id, item.plugin)
    out.write("\n".join(item_lines(item)) + "\n")
    return EXIT_OK


def _list(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    path = Path(args.file)
    queue, _ = _load(path)
    items = queue.select(open_only=args.open, affecting=args.affects)
    LOG.info("%s: %d of %d items listed", path, len(items), len(queue.items))
    if args.json:
        data = {"file": path.name, "items": [item.as_dict() for item in items]}
        out.write(json.dumps(data, indent=2) + "\n")
    else:
        out.write(listing_text(items))
    return EXIT_OK


def _close(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    path = Path(args.file)
    queue, text = _load(path)
    updated, item = queue.close(args.id)
    write_queue_text(path, render_queue(updated), text)
    LOG.info("%s: %s closed", path, item.id)
    out.write("\n".join(item_lines(item)) + "\n")
    return EXIT_OK
