"""Every write of a series bible: the owner's words go into its log, the bible it replaces is kept
in series/history, and the handbook is rendered again."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

from dramakit.atomic_write import write_text_atomically
from dramakit.contract_schema import pinned_version
from dramakit.freshness import stamp_of
from dramakit.series_handbook import write_handbook
from dramakit.series_loader import SeriesBibleError, bible_of, load_bible
from dramakit.series_model import Bible
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)

HISTORY_DIR: Final = "history"


@dataclass(frozen=True, kw_only=True)
class Approval:
    """What allowed a write: the command with its arguments, the owner's words, and when."""

    command: str
    words: str
    at: datetime

    def __post_init__(self) -> None:
        require_text(self.command, "the command of a write")
        if not isinstance(self.words, str) or not self.words.strip():
            raise SeriesBibleError(
                "the owner's words are empty; the bible records the words that allowed each write"
            )
        if not isinstance(self.at, datetime):
            raise ValueError(f"the moment of a write must be a datetime, got {self.at!r}")

    def entry(self) -> dict[str, object]:
        return {"at": stamp_of(self.at), "command": self.command, "words": self.words}


def bible_text(document: object) -> str:
    """The text a bible is written in."""
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def history_path(bible_path: Path, write: int) -> Path:
    """Where the bible as it stood after its `write`-th write is kept."""
    return bible_path.parent / HISTORY_DIR / f"{write}-bible.json"


def start_bible(bible_path: Path, draft: Mapping[str, object], approval: Approval) -> Bible:
    """Writes the first bible of a series from a draft, the whole bible but its log; an existing
    bible is never replaced."""
    if bible_path.exists():
        raise SeriesBibleError(f"{bible_path} already exists; a series is started once")
    if "log" in draft:
        raise SeriesBibleError("the draft has a log; the first entry is written from the words")
    document = {**draft, "log": [approval.entry()]}
    bible = bible_of(document, str(bible_path))
    bible_path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(bible_path, bible_text(document))
    write_handbook(bible, bible_path)
    LOG.info("started the series %s in %s", bible.series_id, bible_path)
    return bible


def write_bible(bible_path: Path, document: Mapping[str, object], approval: Approval) -> Bible:
    """Replaces the bible with `document`, whose log is the current one: the approval is added to
    it, the current bible is kept in history, and the handbook is rendered again."""
    old_text = _current_text(bible_path)
    old_log = json.loads(old_text)["log"]
    if document.get("log") != old_log:
        raise SeriesBibleError(
            f"the new bible for {bible_path} changes its log; a write only adds its own entry"
        )
    # A write lifts an older bible to the version this dramakit writes, and history keeps the old.
    new_document = {
        **document,
        "contract_version": pinned_version("series-bible"),
        "log": [*old_log, approval.entry()],
    }
    bible = bible_of(new_document, str(bible_path))
    _keep(history_path(bible_path, len(old_log)), old_text)
    write_text_atomically(bible_path, bible_text(new_document))
    write_handbook(bible, bible_path)
    LOG.info("wrote %s as write %d: %s", bible_path, len(old_log) + 1, approval.command)
    return bible


def _current_text(bible_path: Path) -> str:
    """The bible's text, byte for byte, once it holds together; a broken bible is mended first."""
    load_bible(bible_path)
    return bible_path.read_bytes().decode("utf-8")


def _keep(path: Path, text: str) -> None:
    # A write that stopped after keeping the old bible left this very file; any other is history.
    if path.exists():
        if path.read_bytes() == text.encode("utf-8"):
            return
        raise SeriesBibleError(f"{path} already holds another bible; history is never replaced")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomically(path, text)
