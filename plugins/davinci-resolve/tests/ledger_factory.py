"""Builders for ledger entries and traps, shared by the tests that read the ledger."""

from __future__ import annotations

import json
from typing import Any

from dvrkit.traps import Trap, parse_traps

CHECKED = [{"version": "21.1.1.10", "verdict": "confirmed"}]


def make_entry(**changes: object) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": "render-demo",
        "domain": "render",
        "symbol": "SetRenderSettings",
        "reality": "It answers True or False and never says which key it refused.",
        "recommendation": "Apply the keys one at a time.",
        "severity": "silent",
        "status": "UNTESTED",
        "evidence": ["sweep 2026-10-17: render"],
        "builds": [],
        "hook": None,
    }
    entry.update(changes)
    return entry


def make_checked(**changes: object) -> dict[str, Any]:
    return make_entry(**{"status": "WORKAROUND", "builds": CHECKED, **changes})


def ledger_text(*entries: dict[str, Any]) -> str:
    return json.dumps(list(entries))


def parse_one(**changes: object) -> Trap:
    return parse_traps(ledger_text(make_entry(**changes)))[0]


def make_trap(identifier: str, *notes: tuple[str, str]) -> Trap:
    """A trap with this id, symbol `Sym<id>` and one build note per (version, verdict) pair."""
    if not notes:
        return parse_one(id=identifier, symbol=f"Sym{identifier}")
    builds = [{"version": version, "verdict": verdict} for version, verdict in notes]
    return parse_one(**make_checked(id=identifier, symbol=f"Sym{identifier}", builds=builds))
