"""Reads the story facts of the script map: what each beat establishes, which later stages keep."""

from __future__ import annotations

from dramakit.fields import Fields
from dramakit.package import Fact
from dramakit.package_terms import FactKind


def read_fact(fields: Fields) -> Fact:
    """One fact of `script.facts`; whether its ids resolve is PKG-020's to say, not the reader's."""
    return Fact(
        id=fields.text("id"),
        beat_id=fields.text("beat_id"),
        subject=fields.text("subject"),
        subject_id=fields.maybe_text("subject_id"),
        kind=fields.choice("kind", FactKind),
        value=fields.text("value"),
        superseded_by=fields.maybe_text("superseded_by"),
    )
