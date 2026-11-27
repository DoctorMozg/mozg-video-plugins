"""The profiles as entries: the limits of one model, then a row at a time."""

from __future__ import annotations

import logging
from collections.abc import Mapping

from dramakit.band import Band
from dramakit.data_entry import Entry, jsonable
from dramakit.data_text import value_text
from dramakit.profiles import AnyProfile, GeneratorProfile, Profiles, VoiceProfile
from dramakit.rates import Rate

LOG = logging.getLogger(__name__)

NOTE = "note"


def profile_entries(profiles: Profiles) -> tuple[Entry, ...]:
    """Each profile as a group, `seedance-2.5@1`, then its rows, `seedance-2.5/clip_window`."""
    every = profiles.every()
    entries = tuple(entry for profile in every for entry in _profile_entries(profile))
    LOG.info("%d entries for %d profiles", len(entries), len(every))
    return entries


def _profile_entries(profile: AnyProfile) -> list[Entry]:
    rows = [_row(profile, row_id, row_id in profile.ROWS) for row_id in profile.facts.facts]
    group = Entry(
        profile.ref,
        profile.what,
        _group_values(profile),
        summary=profile.KIND.value,
        aliases=(profile.name,),
        rows=tuple(row.id for row in rows),
    )
    return [group, *rows]


def _row(profile: AnyProfile, row_id: str, valued: bool) -> Entry:
    fact = profile.facts.get(row_id)
    # The field that holds the value of a row is named like the row.
    values = {"value": getattr(profile, row_id)} if valued else {}
    return Entry(
        f"{profile.name}/{row_id}",
        fact.what,
        values,
        summary=value_text(jsonable(values["value"])) if valued else NOTE,
        aliases=(f"{profile.ref}/{row_id}",),
        evidence=fact.evidence,
    )


def _group_values(profile: AnyProfile) -> Mapping[str, object]:
    values: dict[str, object] = {"kind": profile.KIND.value}
    values.update({row_id: getattr(profile, row_id) for row_id in profile.ROWS})
    values.update({name: _linked(rate) for name, rate in _rates(profile).items()})
    return values


def _rates(profile: AnyProfile) -> dict[str, Rate]:
    """The rates of the numbers file that the profile is tied to, by the name it gives them."""
    if isinstance(profile, GeneratorProfile):
        return {"lipsync_words": profile.lipsync_words}
    if isinstance(profile, VoiceProfile):
        linked = {"tempo": profile.tempo}
        return linked if profile.speed is None else {**linked, "speed": profile.speed}
    return {}


def _linked(rate: Rate) -> dict[str, object]:
    """The id and the figures of a rate; `rates show` has the rest."""
    data: dict[str, object] = {"rate": rate.id, "unit": rate.unit.value}
    if rate.value is not None:
        data["value"] = rate.value
    if rate.low is not None and rate.high is not None:
        data["band"] = Band(rate.low, rate.high)
    return data
