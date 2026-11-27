"""The ledger checks: what the staging, the levels and the cast descriptions must keep."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.ledger_anchors import anchors_verbatim
from dramakit.ledger_flips import axis_flips
from dramakit.ledger_joins import continuous_states
from dramakit.ledger_levels import state_monotonic
from dramakit.ledger_look_sources import look_sources
from dramakit.ledger_plates import plate_style_line, specs_verbatim
from dramakit.ledger_shared_anchors import shared_anchors
from dramakit.ledger_style import style_subjects
from dramakit.ledger_style_words import style_words
from dramakit.subject import Evaluator

# Maps a check name such as `ledger.axis_flips` to the function that runs it.
EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {
        "ledger.anchors_verbatim": anchors_verbatim,
        "ledger.axis_flips": axis_flips,
        "ledger.continuous_states": continuous_states,
        "ledger.look_sources": look_sources,
        "ledger.plate_style_line": plate_style_line,
        "ledger.shared_anchors": shared_anchors,
        "ledger.specs_verbatim": specs_verbatim,
        "ledger.state_monotonic": state_monotonic,
        "ledger.style_subjects": style_subjects,
        "ledger.style_words": style_words,
    }
)
