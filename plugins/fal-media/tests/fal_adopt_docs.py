"""What the adoption tests share: a plate and a shot in two wordings, their calls, and a run."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from fal_ledger_docs import PutRows, event, state_of
from fal_ledger_docs import rows_of as ledger_rows
from fal_media_plan_docs import PLATE_FORM
from fal_plan_cli_docs import Result, plan_command
from fal_plan_cli_docs import run as run_plan
from fal_plan_docs import (
    FROM_IMAGES,
    LINK,
    PLATE,
    Call,
    Json,
    MakeFile,
    clip_from,
    demo_marker,
    parsed,
    plan,
    plan_of,
    plate,
    request,
    shipped_models,
    shipped_schemas,
    without_absent,
    write_plan,
)
from falkit.journal_calls import JournalCall, join
from falkit.journal_rows import Row
from falkit.ledger import Ledger
from falkit.ledger_events import Event
from falkit.media_links import MediaResolver
from falkit.plan_adopt import AdoptionRun, Adoptions, Decision, OldPlan
from falkit.plan_model import Plan
from falkit.plan_status import PlanStatus, status_as_sent
from falkit.request_hash import input_sha256

OLD_FILE_SHA = "e" * 64
PLATE_FILE_SHA = "a" * 64
SHOT_FILE_SHA = "b" * 64
SHOT_URL = "https://v3.fal.media/files/shot.mp4"
OLD_PLATE = "a pier at dawn"
NEW_PLATE = "a pier in the first light of the morning"
OLD_SHOT = "waves lap at the posts"
NEW_SHOT = "slow waves lap at the posts of the pier"
REASON = "wording only"
RUN_AT = 1000.0
SIX_FINGERS = "the left hand has six fingers"
SHOT_FIELDS: Json = {"duration": "4", "image_urls": ["@ref:plate"]}


def film_document(
    plate_prompt: str = OLD_PLATE,
    shot_prompt: str = OLD_SHOT,
    shot_input: Json | None = None,
    **changes: object,
) -> Json:
    """A plate and a Seedance shot made from it; `shot_input` goes over the shot's fields."""
    fields: Json = {**SHOT_FIELDS, "prompt": shot_prompt, **(shot_input or {})}
    shot = clip_from("plate", input=without_absent(fields))
    return plan(plate(input={"prompt": plate_prompt}), shot, **changes)


def film(
    plate_prompt: str = OLD_PLATE,
    shot_prompt: str = OLD_SHOT,
    shot_input: Json | None = None,
    **changes: object,
) -> Plan:
    return parsed(film_document(plate_prompt, shot_prompt, shot_input, **changes))


def reworded() -> Plan:
    """The film as the next export words it: both prompts changed, nothing else."""
    return film(NEW_PLATE, NEW_SHOT)


def plate_call(
    tool_use_id: str = "p1",
    prompt: str = OLD_PLATE,
    *,
    state: str = "verified",
    url: str | None = LINK,
    started: float = 100.0,
) -> Call:
    """The call that made the plate, with a fetched file the verdicts can name."""
    return Call(
        tool_use_id,
        PLATE,
        {"prompt": prompt},
        state,
        started=started,
        url=url,
        file_sha256=PLATE_FILE_SHA,
    )


def shot_call(
    tool_use_id: str = "s1",
    prompt: str = OLD_SHOT,
    *,
    link: str = LINK,
    take: int = 1,
    state: str = "verified",
    started: float = 100.0,
) -> Call:
    """The call that made the shot from the plate at `link`, as the Seedance marker names it."""
    payload: Json = {
        "duration": "4",
        "image_urls": [link],
        "prompt": prompt,
        "end_user_id": demo_marker("shot", take),
    }
    return Call(
        tool_use_id,
        FROM_IMAGES,
        payload,
        state,
        started=started,
        url=SHOT_URL,
        file_sha256=SHOT_FILE_SHA,
    )


def verdict(
    tool_use_id: str, digest: str, kind: str = "pass", reason: str | None = None, t: float = 500.0
) -> Event:
    """The verdict on a file of a call; a redo carries the reason it needs."""
    fields: Json = {"file_sha256": digest, "verdict": kind}
    if reason is not None:
        fields["reason"] = reason
    return event("reviewed", t, tool_use_id=tool_use_id, **fields)


def adopted_row(
    tool_use_id: str, step_id: str, values: Json, t: float = 900.0, **changes: object
) -> Event:
    """The row `plan adopt` writes for a call taken for a request whose input is `values`."""
    fields: Json = {
        "plan_id": "demo",
        "step_id": step_id,
        "input_sha256": input_sha256(values),
        "from_plan_id": "demo",
        "from_file_sha256": OLD_FILE_SHA,
        "from_file": "plan.json",
        "reason": REASON,
    }
    return event("adopted", t, tool_use_id=tool_use_id, **{**fields, **changes})


NEW_PLATE_VALUES: Json = {"prompt": NEW_PLATE}
NEW_SHOT_VALUES: Json = {
    "duration": "4",
    "image_urls": [LINK],
    "prompt": NEW_SHOT,
}


def upload_shot(prompt: str) -> Plan:
    """A reference clip whose only image is a local file, the form a package leaves in a plan."""
    fields: Json = {"duration": "4", "image_urls": [PLATE_FORM], "prompt": prompt}
    return plan_of(request(id="shot", endpoint=FROM_IMAGES, input=fields))


def sent_upload_shot(prompt: str, link: str = LINK) -> Call:
    payload: Json = {
        "duration": "4",
        "image_urls": [link],
        "prompt": prompt,
        "end_user_id": demo_marker("shot", 1),
    }
    return Call("u1", FROM_IMAGES, payload, url=SHOT_URL, file_sha256=SHOT_FILE_SHA)


@dataclass(frozen=True)
class Walk:
    """What the decisions were, and the new plan against the ledger once they were taken."""

    decisions: tuple[Decision, ...]
    status: PlanStatus

    def decision(self, step_id: str) -> Decision:
        [found] = [each for each in self.decisions if each.step_id == step_id]
        return found

    def outcomes(self) -> dict[str, str]:
        return {each.step_id: each.outcome for each in self.decisions}

    def why(self, step_id: str) -> str:
        return self.decision(step_id).why


def walk(
    new: Plan,
    old: Plan,
    calls: Sequence[Call] = (),
    extra: Sequence[Event] = (),
    only: frozenset[str] | None = None,
    *,
    old_media: MediaResolver | None = None,
    new_media: MediaResolver | None = None,
    journal: Sequence[Row] = (),
) -> Walk:
    """Decides every request of `new` against what `old` made, on a ledger of exactly these rows."""
    rows = [row for call in calls for row in call.rows()] + list(extra)
    return walk_rows(
        new, old, rows, only, old_media=old_media, new_media=new_media, journal=journal
    )


def walk_rows(
    new: Plan,
    old: Plan,
    rows: Sequence[Event],
    only: frozenset[str] | None = None,
    *,
    old_media: MediaResolver | None = None,
    new_media: MediaResolver | None = None,
    journal: Sequence[Row] = (),
) -> Walk:
    """The same as `walk`, for a ledger whose rows are given as they are."""
    state = state_of(*rows)
    before = status_as_sent(old, state, shipped_schemas(), old_media)
    run = AdoptionRun(new.plan_id, REASON, RUN_AT, only)
    calls: dict[str, JournalCall] = {call.call: call for call in join(journal)}
    engine = Adoptions(OldPlan(before, "plan.json", OLD_FILE_SHA), run, calls)
    status = status_as_sent(new, state, shipped_schemas(), new_media, adopter=engine)
    return Walk(tuple(engine.decisions), status)


def held(new: Plan, calls: Sequence[Call] = (), extra: Sequence[Event] = ()) -> PlanStatus:
    """The new plan against a ledger of these calls and rows, with no run of `plan adopt` in it."""
    rows = [row for call in calls for row in call.rows()] + list(extra)
    return status_as_sent(new, state_of(*rows), shipped_schemas())


class AdoptRig:
    """Two plan files in a scratch folder, the ledger they are read against, and the command."""

    def __init__(self, make_file: MakeFile, ledger: Ledger, put_rows: PutRows) -> None:
        self._make_file = make_file
        self._ledger = ledger
        self._put_rows = put_rows
        self.command = plan_command(shipped_models, lambda: ledger)
        self.old_file = write_plan(make_file, film_document(), "r1/plan.json")
        self.new_file = write_plan(make_file, film_document(NEW_PLATE, NEW_SHOT), "r2/plan.json")

    def lay(self, old: Json | None = None, new: Json | None = None) -> None:
        """Replaces the plan files; a file left out of the call is not touched."""
        if old is not None:
            write_plan(self._make_file, old, "r1/plan.json")
        if new is not None:
            write_plan(self._make_file, new, "r2/plan.json")

    def put(self, *calls: Call, extra: Sequence[Event] = ()) -> None:
        rows = [row for call in calls for row in call.rows()] + list(extra)
        self._put_rows(*rows)

    def adopt(self, *argv: str, new: Path | None = None) -> Result:
        """`plan adopt NEW --from OLD --reason ...` with more arguments after."""
        base = (
            "adopt",
            str(self.new_file if new is None else new),
            "--from",
            str(self.old_file),
            "--reason",
            REASON,
        )
        return run_plan(self.command, *base, *argv)

    def rows(self) -> list[Event]:
        """Every row of the ledger file."""
        return ledger_rows(self._ledger.path)

    def adopted(self) -> list[Event]:
        return [row for row in self.rows() if row.kind == "adopted"]

    def status(self, *argv: str) -> Result:
        return run_plan(self.command, "status", str(self.new_file), *argv)

    def next(self, *argv: str) -> Result:
        return run_plan(self.command, "next", str(self.new_file), *argv)
