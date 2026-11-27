"""`dramakit series edit`: a change to the static bible (identity, world rules, cast, places,
props) on the owner's words, shown and recorded as a diff. Running canon never changes this way."""

from __future__ import annotations

import argparse
import difflib
import json
import logging
import shlex
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TextIO, cast

from dramakit.cli import EXIT_OK, Command
from dramakit.series_cli import SeriesContext, add_series, add_words, bible_in
from dramakit.series_loader import SeriesBibleError, read_bible
from dramakit.series_write import Approval, write_bible
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

# The parts an edit may change, in the order the diff shows them.
STATIC: Final = (
    "title",
    "kind",
    "premise",
    "endgame",
    "format",
    "style",
    "rules",
    "cast",
    "places",
    "props",
)
# Within a subject these are running canon: closes and retcons change them.
_RUNNING_IN_SUBJECT: Final = ("states", "status")
_SUBJECT_LISTS: Final = ("cast", "places", "props")


@dataclass(frozen=True)
class Edited:
    edit_id: str
    write: int
    diff: tuple[str, ...]


def edit_bible(bible_path: Path, draft: object, approval: Approval) -> Edited:
    """Puts the draft's static parts into the bible and records the diff; a draft that changes any
    other part, or nothing, writes nothing."""
    if not isinstance(draft, dict):
        raise SeriesBibleError("the draft edit is not a JSON object")
    document = read_bible(bible_path)
    for key, value in draft.items():
        if key not in STATIC and document.get(key) != value:
            raise SeriesBibleError(
                f"the draft changes {key}, which an edit cannot; an edit changes "
                f"{', '.join(STATIC)}, and canon changes through close, retcon or ruling"
            )
    for key in _SUBJECT_LISTS:
        if key in draft:
            _keep_running(key, document.get(key, []), draft[key])
    new = {**document, **{key: draft[key] for key in STATIC if key in draft}}
    diff = tuple(_diff(document, new))
    if not diff:
        raise SeriesBibleError("the draft edit changes nothing in the bible")
    log = cast(list[object], document["log"])
    edits = cast(list[object], document.get("edits", []))
    edit_id = f"edit-{len(edits) + 1}"
    entry = {"id": edit_id, "log": len(log) + 1, "diff": list(diff)}
    written = write_bible(bible_path, {**new, "edits": [*edits, entry]}, approval)
    LOG.info("recorded %s in %s: %d diff lines", edit_id, written.series_id, len(diff))
    return Edited(edit_id, len(log) + 1, diff)


def action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            f"Edit the static bible: DRAFT is a JSON object holding any of {', '.join(STATIC)}, "
            "each replacing the bible's own; any other part it holds must equal the bible's, so a "
            "whole copy of the bible works too. The states and status marks of a character, place "
            "or prop are running canon and stay as they are. The diff is printed and recorded in "
            "edits with the owner's words. Exit status 0 when the edit is written, 2 when it "
            "cannot be."
        )
        parser.add_argument("--from", dest="draft", required=True, help="the draft, a JSON file")
        add_words(parser)
        add_series(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        command = shlex.join(["dramakit", "series", "edit", "--from", args.draft])
        approval = Approval(command=command, words=args.words, at=context.now())
        draft = read_json_file(Path(args.draft), "the draft edit")
        edited = edit_bible(bible_in(args), draft, approval)
        out.write("\n".join(edited.diff) + f"\nrecorded {edited.edit_id} as write {edited.write}\n")
        return EXIT_OK

    return Command("edit", "change the static bible of a series, shown as a diff", configure)


def _keep_running(key: str, old: object, new: object) -> None:
    """Refuses a subject list whose states or status marks differ from the bible's."""
    if not isinstance(new, list):
        return
    before = {each.get("id"): each for each in cast(list[dict[str, object]], old)}
    for index, subject in enumerate(new):
        if not isinstance(subject, dict):
            continue
        known = before.get(subject.get("id"), {})
        for part in _RUNNING_IN_SUBJECT:
            if subject.get(part) != known.get(part):
                raise SeriesBibleError(
                    f"the draft changes {key}[{index}].{part}, which is running canon; it changes "
                    "through close or retcon, not an edit"
                )


def _diff(old: Mapping[str, object], new: Mapping[str, object]) -> Iterator[str]:
    for key in STATIC:
        if old.get(key) == new.get(key):
            continue
        yield from difflib.unified_diff(
            _lines(old.get(key)),
            _lines(new.get(key)),
            fromfile=f"{key} before",
            tofile=f"{key} after",
            lineterm="",
            n=1,
        )


def _lines(value: object) -> list[str]:
    return [] if value is None else json.dumps(value, indent=2, ensure_ascii=False).splitlines()
