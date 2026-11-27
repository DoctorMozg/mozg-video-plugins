"""The `rework` command: one creative change across every layer, kept so it can be undone whole."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_OK, Command, Handler
from dramakit.freshness import Moment, stamp_of
from dramakit.package_edit import read_package_file
from dramakit.rework_diff import layer_changes, script_lines
from dramakit.rework_store import (
    Rework,
    approve,
    begin,
    open_rework,
    reject,
)
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)


def rework_command(now: Moment) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        for name, summary, description in (
            (
                "begin",
                "keep every layer file and open a rework",
                "Copy the package file, the script file and every other file beside the package "
                "file into rework/<id>/before, and record the change in words. One rework is "
                "open at a time. Exit status 0 opened, 2 when it could not run.",
            ),
            (
                "diff",
                "list what the open rework changed in each layer",
                "Set the package file and the script file as they are against the kept copies: "
                "one block for each stage (brief, story, bible, script, shots, audio, package), "
                "then the exports made since. The text is the body of the one gate message. "
                "Exit status 0.",
            ),
            (
                "approve",
                "close the open rework as approved",
                "Mark the open rework approved; nothing is copied or removed. Exit status 0.",
            ),
            (
                "reject",
                "put every layer back as it was and close the rework",
                "Restore each kept file, verified by its hash, and move aside what the rework "
                "added (new files beside the package and new export folders) into "
                "rework/<id>/rejected. Nothing is deleted. Exit status 0 restored, 2 when it "
                "could not run.",
            ),
        ):
            leaf = actions.add_parser(name, help=summary, description=description)
            leaf.add_argument("package", help="the production package, a JSON file")
            if name == "begin":
                leaf.add_argument("--change", required=True, help="the creative change in words")
            if name == "diff":
                leaf.add_argument("--json", action="store_true", help="print the layers as JSON")
            leaf.set_defaults(handler=_handler(name, now))

    return Command(
        "rework", "one creative change through every layer, approved or undone whole", configure
    )


def _handler(action: str, now: Moment) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package = Path(args.package).resolve()
        stamp = stamp_of(now())
        if action == "begin":
            started = begin(package, args.change, stamp)
            out.write(f"rework {started.id} open: layers kept in {started.folder / 'before'}\n")
        elif action == "diff":
            current = open_rework(package)
            layers = _layers(current)
            out.write(json.dumps(layers, indent=2) + "\n" if args.json else _text(current, layers))
        elif action == "approve":
            current = open_rework(package)
            approve(current, stamp)
            out.write(f"rework {current.id} approved\n")
        else:
            current = open_rework(package)
            moved = reject(current, stamp)
            out.write(f"rework {current.id} rejected: every layer is as it was\n")
            for each in moved:
                out.write(f"moved aside: {each}\n")
        return EXIT_OK

    return handle


def _layers(rework: Rework) -> dict[str, list[str]]:
    before = read_json_file(rework.kept(rework.package_file.name), "the kept package")
    after = read_package_file(rework.package_file).document
    assert isinstance(before, dict)
    layers = layer_changes(before, after)
    script = rework.meta["script"]
    named = _script_name_now(after)
    if script is not None or named is not None:
        layers["script"].extend(script_lines(_kept_text(rework, script), _now_text(rework, named)))
    layers["package"].extend(f"new export folder: export/{name}" for name in rework.new_exports())
    layers["owner_notes"] = _notes_added(before, after)
    return layers


def _notes_added(before: dict[str, object], after: dict[str, object]) -> list[str]:
    """The owner's notes written since the rework began, in the owner's words."""
    kept = {each["id"] for each in _notes_of(before)}
    return [
        f"owner note {each['id']} ({_about(each)}): {each['text']}"
        for each in _notes_of(after)
        if each["id"] not in kept
    ]


def _notes_of(document: dict[str, object]) -> list[dict[str, str]]:
    held = document.get("owner_notes")
    return [each for each in held if isinstance(each, dict)] if isinstance(held, list) else []


def _about(note: dict[str, str]) -> str:
    return next(
        (
            f"{kind} {note[f'{kind}_id']}"
            for kind in ("place", "scene", "shot")
            if f"{kind}_id" in note
        ),
        "the film",
    )


def _script_name_now(document: dict[str, object]) -> str | None:
    script = document.get("script")
    name = script.get("file") if isinstance(script, dict) else None
    return name if isinstance(name, str) else None


def _kept_text(rework: Rework, name: object) -> str | None:
    if not isinstance(name, str):
        return None
    kept = rework.kept(name)
    return kept.read_text(encoding="utf-8") if kept.is_file() else None


def _now_text(rework: Rework, name: str | None) -> str | None:
    if name is None:
        return None
    path = rework.package_file.parent / name
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _text(rework: Rework, layers: dict[str, list[str]]) -> str:
    lines = [f"Rework {rework.id}: {rework.meta['change']}", ""]
    for name, changes in layers.items():
        lines.append(f"{name}: " + ("unchanged" if not changes else f"{len(changes)} change(s)"))
        lines.extend(f"  {each}" for each in changes)
    return "\n".join(lines) + "\n"
