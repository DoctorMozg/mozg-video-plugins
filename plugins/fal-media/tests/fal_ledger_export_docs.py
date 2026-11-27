"""What the export tests share: files as a fetch records them, calls that have them, one export."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from itertools import count
from pathlib import Path

from fal_contract_docs import CONTRACTS_DIR, schema_errors
from fal_ledger_cli_docs import objects_at
from fal_ledger_docs import NOON, PutRows, event, reserved, state_of
from fal_plan_cli_docs import document_of
from fal_plan_cli_docs import run as run_plan
from fal_plan_docs import Call, plan_of, plate, shipped_schemas
from falkit.ledger_events import Event
from falkit.ledger_export import Export, export_document
from falkit.plan_cli import PlanCommand
from falkit.plan_input import MARKER_FIELD
from falkit.plan_model import Plan
from falkit.plan_status import status_as_sent

HARBOUR_PLAN = CONTRACTS_DIR / "generation-plan" / "examples" / "harbour-morning.json"
WORK_BEGAN = NOON - 2 * 3600
SIGNED_QUERY = "X-Amz-Signature=SECRETSIG0123456789&Expires=99"
HASH = "c" * 64
PLAN = plan_of(plate())
# The call `c1` of the fold tests reserved its money ten minutes before the clock.
START = NOON - 600
PROBE: dict[str, object] = {
    "duration_s": 4.0,
    "frames": 96,
    "width": 720,
    "height": 1280,
    "fps": 24.0,
    "has_audio": True,
    "video_codec": "h264",
    "audio_codec": "aac",
}


def file_record(**changes: object) -> dict[str, object]:
    """A file as `fetch` writes it into the ledger, with the given fields over a good one."""
    good: dict[str, object] = {
        "path": "/srv/out/clip.mp4",
        "name": "clip.mp4",
        "bytes": 1234567,
        "sha256": HASH,
        "url": "https://v3.fal.media/files/zebra/clip.mp4",
        "probe": dict(PROBE),
    }
    return {**good, **changes}


def with_files(rows: Sequence[Event], files: Sequence[Mapping[str, object]]) -> list[Event]:
    """The rows of a call whose `fetched` row carries these file records."""
    return [
        event("fetched", row.t, tool_use_id=row.text("tool_use_id"), files=list(files))
        if row.kind == "fetched"
        else row
        for row in rows
    ]


def export_of(plan: Plan, *rows: Event, created: float = NOON) -> Export:
    """The export of a plan against a ledger that holds exactly these rows, every call named."""
    state = state_of(*rows)
    status = status_as_sent(plan, state, shipped_schemas())
    return export_document([status], state, created, named=frozenset(state.entries))


def entries_in(export: Export) -> list[dict[str, object]]:
    return objects_at(export.document, "entries")


def entry_in(export: Export, tool_use_id: str) -> dict[str, object]:
    found = [item for item in entries_in(export) if item["tool_use_id"] == tool_use_id]
    assert len(found) == 1, f"the export holds {len(found)} entries for {tool_use_id}"
    return found[0]


def contract_errors(export: Export) -> list[str]:
    """What the generation-ledger schema says against the document; empty means it fits."""
    return schema_errors("generation-ledger", export.document)


def after_reserving(*rows: Event, reserve: float = 2.0, tool: str = "submit_job") -> list[Event]:
    """The call `c1` reserved ten minutes before the clock, then these rows, one second apart."""
    return [reserved("c1", START, usd_reserved=reserve, tool=tool), *rows]


def entry_after(*rows: Event, reserve: float = 2.0, tool: str = "submit_job") -> dict[str, object]:
    return entry_in(export_of(PLAN, *after_reserving(*rows, reserve=reserve, tool=tool)), "c1")


def row(kind: str, after: int, **fields: object) -> Event:
    return event(kind, START + after, tool_use_id="c1", **fields)


def failure(kind: str, after: int, phase: str, error_kind: str, **error: object) -> Event:
    return row(kind, after, phase=phase, error={"kind": error_kind, **error})


def fetched(*files: Mapping[str, object], after: int = 1) -> Event:
    """The fetch of these files, `after` seconds past the reservation of the call `c1`."""
    return row("fetched", after, files=list(files))


def reviewed(digest: str, verdict: str = "pass", after: int = 3, **fields: object) -> Event:
    """The verdict on the file with this hash, `after` seconds past the reservation of `c1`."""
    return row("reviewed", after, file_sha256=digest, verdict=verdict, **fields)


class Shoot:
    """Plays a plan as a person does: asks `plan next` what to send, and files the call it made."""

    def __init__(self, command: PlanCommand, plan_file: Path, put_rows: PutRows) -> None:
        self._command = command
        self._plan_file = plan_file
        self._put_rows = put_rows
        self._minutes = count()

    def offer(self, step: str) -> tuple[str, dict[str, object]]:
        """The endpoint and the input `plan next` offers for another take of the request."""
        result = run_plan(self._command, "next", str(self._plan_file), "--step", step, "--json")
        offered = document_of(result)["request"]
        assert isinstance(offered, dict), f"plan next offered nothing for {step}: {result.err}"
        endpoint, sent = offered["endpoint"], offered["input"]
        assert isinstance(endpoint, str)
        assert isinstance(sent, dict)
        return endpoint, sent

    def status(self) -> dict[str, object]:
        """What `plan status` says of the plan with the calls filed so far."""
        return document_of(run_plan(self._command, "status", str(self._plan_file), "--json"))

    def call(self, step: str, tool_use_id: str, state: str = "verified", **changes: object) -> Call:
        """Files a call that sent the offer, with `changes` over it, and returns it."""
        endpoint, sent = self.offer(step)
        return self._file(tool_use_id, endpoint, {**sent, **changes}, state)

    def resend(self, earlier: Call, tool_use_id: str, take: int, state: str = "verified") -> Call:
        """Files the input of an earlier call sent again as take `take`, as a person does outside
        `plan next`, which never offers an input that was refused."""
        owner = str(earlier.payload[MARKER_FIELD]).rpartition("-a")[0]
        sent = {**earlier.payload, MARKER_FIELD: f"{owner}-a{take}"}
        return self._file(tool_use_id, earlier.endpoint, sent, state)

    def _file(
        self, tool_use_id: str, endpoint: str, sent: Mapping[str, object], state: str
    ) -> Call:
        link = f"https://v3.fal.media/files/{tool_use_id}.png"
        started = WORK_BEGAN + 60 * next(self._minutes)
        made = Call(tool_use_id, endpoint, sent, state, started=started, url=link)
        saved = file_record(path=f"/srv/out/{tool_use_id}.png", name=f"{tool_use_id}.png", url=link)
        self._put_rows(*with_files(made.rows(), [saved]))
        return made


def entries_by_id(document: Mapping[str, object]) -> dict[str, dict[str, object]]:
    """The entries of a printed document by call, in the order they were printed."""
    return {str(item["tool_use_id"]): item for item in objects_at(document, "entries")}
