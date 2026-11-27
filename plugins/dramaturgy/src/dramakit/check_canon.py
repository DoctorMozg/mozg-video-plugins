"""The canon checks: an episode held to the bible of its series, as of its story time."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.canon_cast import cast_fields, gone_cast, series_format
from dramakit.canon_continuity import rules_continuity
from dramakit.canon_next import next_card
from dramakit.canon_people import footage_counter, person_consent, shared_identity
from dramakit.canon_story import flashback_facts, loop_windows, secret_known
from dramakit.canon_things import plate_states, prop_standing
from dramakit.subject import Evaluator

# Maps a check name such as `canon.gone_cast` to the function that runs it.
EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {
        "canon.gone_cast": gone_cast,
        "canon.cast_fields": cast_fields,
        "canon.series_format": series_format,
        "canon.rules_continuity": rules_continuity,
        "canon.next_card": next_card,
        "canon.secret_known": secret_known,
        "canon.loop_windows": loop_windows,
        "canon.flashback_facts": flashback_facts,
        "canon.prop_standing": prop_standing,
        "canon.plate_states": plate_states,
        "canon.person_consent": person_consent,
        "canon.shared_identity": shared_identity,
        "canon.footage_counter": footage_counter,
    }
)
