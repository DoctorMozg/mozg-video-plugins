"""A prefilter fail kept beside a laid take, and a verdict on the take that may clear it."""

from __future__ import annotations

import os
from pathlib import Path

from fal_judge_rig import JudgeRig, digest_of
from fal_ledger_docs import NOON
from falkit.journal_rows import Head
from falkit.judge_prefilter import PrefilterFail, PrefilterVerdict, shipped_prefilter, write_check
from falkit.prefilter_measure import PrefilterValues

# Before the journal's clock, so a verdict written in the test comes after the fail was found.
FOUND_AT = NOON - 60
SEEN = "the brightest of its 6 sampled frames has a mean grey of 0.000 of white"


def found_at(path: Path, at: float = FOUND_AT) -> Path:
    """Dates the prefilter's record, whose time is when its fails were first found."""
    os.utime(path, (at, at))
    return path


def prefilter_fails(rig: JudgeRig, *codes: str, step: str = "shot") -> Path:
    """The record `judge sheet` keeps beside the take when the prefilter fails it."""
    take = rig.files[f"{step}#1"]
    fails = tuple(PrefilterFail(code, SEEN) for code in codes)
    verdict = PrefilterVerdict(PrefilterValues(6, 0, 0, 0, 0, 0, "0" * 16), None, fails)
    return found_at(write_check(take, digest_of(take.read_bytes()), verdict, shipped_prefilter()))


def says_pass(rig: JudgeRig, by: str = "user", step: str = "shot") -> None:
    """A pass of the take's file, as `falkit review` files it."""
    call = next(each for each in rig.calls if each.tool_use_id == f"{step}-c1")
    fields = {
        "by": by,
        "verdict": "pass",
        "file_sha256": call.file_sha256,
        "reason": "dark on purpose",
    }
    rig.journal.add("verdict", Head(call.tool_use_id, call.endpoint), fields)
