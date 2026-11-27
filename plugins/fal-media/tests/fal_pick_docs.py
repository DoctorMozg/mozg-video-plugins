"""A key shot with fetched takes for the pick tests: the plan, the takes, their verdicts."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace

import pytest
from fal_judge_docs import a_clip_request
from fal_judge_rig import JudgeRig, Laid, build_rig, digest_of
from fal_ledger_docs import event
from fal_motion_docs import scan_of
from fal_pair_docs import Drawing
from fal_plan_docs import Json, MakeFile, plan
from fal_recast_docs import Outcome
from falkit.command import EXIT_OK
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.upload_records import UploadRecords

CALM = scan_of(72)
KEYED = a_clip_request("shot", key="opening", links={"shot_id": "s1"})
MakeRig = Callable[..., JudgeRig]


@pytest.fixture
def make_rig(
    make_file: MakeFile,
    ledger: Ledger,
    upload_records: UploadRecords,
    put_rows: Callable[..., None],
    journal: Journal,
) -> MakeRig:
    """A plan of the requests whose `shot` has the given tries fetched, scanned and reviewed."""

    def build(*verdicts: str, requests: tuple[Json, ...] = (KEYED,)) -> JudgeRig:
        document = plan(*requests, contract_version="0.9.0")
        rig = build_rig(make_file, ledger, upload_records, put_rows, journal, document)
        rig.lay(*(Laid("shot", kind="video") for _ in verdicts))
        for number, verdict in enumerate(verdicts, start=1):
            rig.keep_scan("shot", CALM, number)
            reviewed(rig, number, verdict)
        drawing = Drawing(rig.probe)
        rig.sources = replace(rig.sources, runner=lambda: drawing)
        return rig

    return build


def reviewed(rig: JudgeRig, number: int, verdict: str) -> None:
    """The `reviewed` row `falkit review` writes for the file of try `number`."""
    digest = digest_of(rig.files[f"shot#{number}"].read_bytes())
    reason = {} if verdict == "pass" else {"reason": "the mist hangs still"}
    row = event(
        "reviewed",
        500.0 + number,
        tool_use_id=f"shot-c{number}",
        file_sha256=digest,
        verdict=verdict,
        **reason,
    )
    rig.put_rows(row)


def pick(rig: JudgeRig, *extra: str) -> Outcome:
    return rig.run("pick", str(rig.plan_path), "--shot", "s1", *extra)


def sheets_of(rig: JudgeRig, *extra: str) -> list[Json]:
    done = pick(rig, "--json", *extra)
    assert done.status == EXIT_OK, done.err
    found = json.loads(done.out)["sheets"]
    assert isinstance(found, list)
    return found
