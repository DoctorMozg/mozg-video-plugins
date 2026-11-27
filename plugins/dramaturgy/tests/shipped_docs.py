"""The real dramakit program on the shipped data, read once per test process instead of per run."""

from __future__ import annotations

import functools
from collections.abc import Sequence
from typing import TextIO

from dramakit.app import build_command_line
from dramakit.families_loader import load_families
from dramakit.gates_loader import load_gates
from dramakit.names_loader import load_names
from dramakit.profiles_loader import load_profiles
from dramakit.rates_loader import load_rates
from dramakit.review_loader import load_review
from dramakit.rules_loader import load_registry
from dramakit.sources import Sources


@functools.cache
def shipped_once() -> Sources:
    """The shipped data, read on first use; the values are frozen, so every test can share them."""
    rates, review = load_rates(), load_review()
    registry, names = load_registry(), load_names()
    families, profiles, gates = load_families(rates), load_profiles(rates), load_gates(review)
    # The commands pass back the rates and the review handed out here, which these were read with.
    return Sources(
        registry=lambda: registry,
        rates=lambda: rates,
        families=lambda pack: families,
        profiles=lambda pack: profiles,
        names=lambda: names,
        review=lambda: review,
        gates=lambda read: gates,
    )


def run_shipped(argv: Sequence[str], out: TextIO, err: TextIO) -> int:
    """Runs one command as `dramakit.app.main` does, on the shared copy of the shipped data."""
    return build_command_line(shipped_once()).run(argv, out, err)
