"""Candidate takes of a plan's key requests: how many each gets, and `falkit plan candidates`."""

from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from falkit.config import SHA_SHOWN
from falkit.ledger import LedgerSession
from falkit.ledger_cli_write import Refusal, write_row
from falkit.ledger_entry import CANDIDATE_COUNTS, DEFAULT_CANDIDATES, Candidates
from falkit.ledger_state import CANDIDATES_TOPIC, LedgerState
from falkit.media_files import sha256_of
from falkit.plan_loader import read_plan
from falkit.plan_model import Plan, Step
from falkit.plan_sources import PlanSources
from falkit.text import quoted
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)


def key_steps(plan: Plan) -> tuple[Step, ...]:
    """The requests whose takes are made as candidates: those of a key shot."""
    return tuple(step for step in plan.steps if step.key is not None)


def _takes(n: int) -> str:
    return "1 take" if n == 1 else f"{n} takes"


@dataclass(frozen=True)
class CandidateCount:
    """How many candidate takes each key request of one plan file gets, and what says so."""

    n: int
    # The user's row that sets it; None while the default holds.
    row: Candidates | None = None
    # A row set for other bytes of the plan file, which the change of the file voided.
    void: Candidates | None = None


def candidate_count(state: LedgerState, plan_id: str, plan_sha256: str) -> CandidateCount:
    """The count the user set for these bytes of the plan file, else the default."""
    if not isinstance(state, LedgerState):
        raise ValueError(f"state must be a LedgerState, got {quoted(state)}")
    if not is_sha256(plan_sha256):
        raise ValueError(f"plan_sha256 must be 64 lowercase hex digits, got {quoted(plan_sha256)}")
    row = state.candidates_of(plan_id)
    if row is None:
        return CandidateCount(DEFAULT_CANDIDATES)
    if row.plan_sha256 != plan_sha256:
        LOG.info("plan %s changed since its candidates row, so the default holds", plan_id)
        return CandidateCount(DEFAULT_CANDIDATES, void=row)
    return CandidateCount(row.n, row)


def record_candidates(
    session: LedgerSession, plan: Plan, plan_sha256: str, n: int
) -> tuple[str, ...]:
    """Writes the user's count for this plan file; a plan with no key request is refused."""
    if n not in CANDIDATE_COUNTS:
        raise ValueError(f"n must be one of {CANDIDATE_COUNTS}, got {quoted(n)}")
    keys = key_steps(plan)
    if not keys:
        raise Refusal(
            f"plan {plan.plan_id} has no key request, so no take of it is made as a candidate; "
            "a key comes from the shot's key in the package"
        )
    earlier = candidate_count(session.state, plan.plan_id, plan_sha256)
    ids = [step.id for step in keys]
    session.append(
        "note", topic=CANDIDATES_TOPIC, plan_id=plan.plan_id, plan_sha256=plan_sha256, keys=ids, n=n
    )
    LOG.info("plan %s: %d candidate take(s) of %d key request(s)", plan.plan_id, n, len(keys))
    lines = [
        f"candidates set: {_takes(n)} of each key request of plan {plan.plan_id} "
        f"(sha256 {plan_sha256[:SHA_SHOWN]}): {', '.join(ids)}",
    ]
    if n == 1:
        lines.append("no candidate is made, so no pick is offered")
    if earlier.row is not None:
        lines.append(f"replaces: {_takes(earlier.row.n)} of each")
    lines.append(
        f"a change of the plan file voids it, and the default of {DEFAULT_CANDIDATES} holds"
    )
    return tuple(lines)


class CandidatesAction:
    name = "candidates"
    summary = f"set how many candidate takes each key request gets (default {DEFAULT_CANDIDATES})"
    description = (
        "Record in the ledger how many takes of each key request of this plan file are made as "
        f"candidates for a pick: 1, 2 or 3. Without a record each gets {DEFAULT_CANDIDATES}; 1 "
        "makes one take and no pick. The record holds for these bytes of the plan file only, so a "
        "changed plan gets the default again. Nothing is sent to fal and nothing is paid."
    )

    def __init__(self, sources: PlanSources) -> None:
        self._sources = sources

    @staticmethod
    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("plan", type=Path, metavar="PLAN", help="the plan.json to set it for")
        parser.add_argument(
            "--n",
            required=True,
            type=int,
            choices=CANDIDATE_COUNTS,
            help="takes of each key request: 1 opts out of candidates",
        )

    def run(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        plan = read_plan(args.plan)
        digest = sha256_of(args.plan)[0]
        return write_row(
            self._sources.ledger(),
            lambda session: record_candidates(session, plan, digest, args.n),
            out,
            err,
        )
