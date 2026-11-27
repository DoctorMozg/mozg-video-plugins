"""Where an export lands: a file that is new, and only while the ledger is whole."""

from __future__ import annotations

import logging
from pathlib import Path

from falkit.ledger_cli_write import Refusal
from falkit.ledger_export import Export
from falkit.ledger_report_guard import damage_summary
from falkit.ledger_state import LedgerState
from falkit.report_json import to_json

LOG = logging.getLogger(__name__)


def write_new(path: Path, text: str) -> None:
    """Creates the file with the text; a taken path is never touched, a failed write leaves none."""
    try:
        handle = path.open("x", encoding="utf-8")
    except FileExistsError as error:
        raise Refusal(f"{path} already exists and is never replaced") from error
    except FileNotFoundError as error:
        raise ValueError(f"the folder {path.parent} does not exist") from error
    try:
        with handle:
            handle.write(text)
    except OSError:
        LOG.warning("writing %s failed, so the unfinished file is removed", path)
        path.unlink(missing_ok=True)
        raise


def store_export(path: Path, export: Export, state: LedgerState) -> None:
    """Writes the document to a new file; a damaged ledger may hide calls, so no file is made."""
    if state.damaged:
        raise Refusal(
            f"{damage_summary(state)}, so no file was written: the document may lack calls. "
            "falkit never repairs the ledger: run `falkit doctor`"
        )
    write_new(path, to_json(export.document))
    LOG.info("exported %d call(s) to %s", export.entries, path)
