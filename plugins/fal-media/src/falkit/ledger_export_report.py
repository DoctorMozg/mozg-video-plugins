"""What `ledger export --out` tells the person about the file it wrote."""

from __future__ import annotations

from pathlib import Path

from falkit.estimate_render import JsonObject
from falkit.ledger_export import Export
from falkit.ledger_report_guard import damage_document
from falkit.ledger_state import LedgerState


def summary_text(path: Path, export: Export) -> str:
    left = f", {export.calls_left_out} tied to no request left out" if export.calls_left_out else ""
    return (
        f"exported {export.entries} call(s) to {path}: {export.matched} tied to a request of "
        f"{', '.join(export.plan_ids)}, {export.ad_hoc} ad hoc{left}\n"
    )


_CALLS_LEFT_OUT = (
    "falkit: {count} call(s) of the ledger tie to no request of the plans and were left out; "
    "name one with --call TOOL_USE_ID to export it"
)


def summary_document(path: Path, export: Export, state: LedgerState) -> JsonObject:
    return {
        "out": str(path),
        "plan_id": export.document["plan_id"],
        "plan_ids": list(export.plan_ids),
        "ledger_id": export.document["ledger_id"],
        "entries": export.entries,
        "matched": export.matched,
        "ad_hoc": export.ad_hoc,
        "calls_left_out": export.calls_left_out,
        "files_left_out": export.files_left_out,
        "ledger": damage_document(state),
    }


def left_out_notice(export: Export, *, calls: bool = True) -> str:
    """What was left out: calls of other projects, files and judge records; nothing if none.

    A written file's summary already counts the calls, so its caller passes calls=False.
    """
    lines = []
    if calls and export.calls_left_out:
        lines.append(_CALLS_LEFT_OUT.format(count=export.calls_left_out))
    if export.files_left_out:
        lines.append(
            f"falkit: warning: {export.files_left_out} file record(s) lack a usable path, size or "
            "hash, so the contract cannot hold them and they are left out"
        )
    lines += [f"falkit: warning: a judge record is not in the qc: {n}" for n in export.qc_left_out]
    return "".join(f"{line}\n" for line in lines)
