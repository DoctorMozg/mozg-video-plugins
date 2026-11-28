"""The money kept back for relips: a speaking take may have its lips synced again to its voice."""

from __future__ import annotations

import logging

from falkit.estimate import Estimator
from falkit.estimate_core import KnownLengths
from falkit.estimate_reserve import RelipLine, RelipReserve
from falkit.judge_chain import chain_members
from falkit.media_forms import FILE_PREFIX
from falkit.media_kinds import SOUND, kind_of_field
from falkit.models import Models, UnpricedError
from falkit.plan_model import Plan, Step
from falkit.plan_shows import ShownPerson

LOG = logging.getLogger(__name__)

RELIP_ENDPOINT = "fal-ai/sync-lipsync/v2/pro"
# Neither the take nor its voice exists while a plan is priced. Every take the data prices runs
# 15 s at most, so a relip counts as one started minute, the least lip-sync bills.
_ONE_MINUTE = 60.0
_TAKE = "@ref:take"
_VOICE = "@ref:voice"


def relip_price(models: Models) -> float:
    """The worst case of one relip: the lips of a take synced to a voice, both within a minute."""
    lengths = KnownLengths({_TAKE: _ONE_MINUTE, _VOICE: _ONE_MINUTE})
    payload = {"video_url": _TAKE, "audio_url": _VOICE}
    return Estimator(models, lengths=lengths).estimate(RELIP_ENDPOINT, payload).worst_case_usd


def speakers(step: Step) -> tuple[ShownPerson, ...]:
    """The people a request shows speaking, in the order written."""
    people = () if step.shows is None or step.shows.people is None else step.shows.people
    return tuple(person for person in people if person.speaks)


def voice_input(step: Step) -> str | None:
    """The voice a speaking take holds in a sound field: a speaker's own voice, or a file, which
    is a cut of one (a trimmed line has a path of its own); None when the speech is the take's
    own sound."""
    voices = {person.voice for person in speakers(step) if person.voice}
    if not voices:
        return None
    for field, value in step.input.items():
        if not isinstance(value, str) or kind_of_field(field) != SOUND:
            continue
        # A file carries no link to the line it was cut from, so any file in a sound field is taken.
        if value in voices or value.startswith(FILE_PREFIX):
            return value
    return None


def _is_root_take(step: Step) -> bool:
    return (
        step.kind == "video"
        and step.fixes is None
        and step.redraws is None
        and step.repairs is None
    )


def _relipped(plan: Plan, step: Step) -> bool:
    chain = {each.id for each in chain_members(plan, step)}
    return any(
        each.repairs is not None and each.repairs.kind == "relip" and each.repairs.of in chain
        for each in plan.steps
    )


def relip_reserve(plan: Plan, models: Models) -> RelipReserve:
    """Each speaking take that holds its voice may be relipped once, whichever take of its chain
    is kept; a relip already in the plan is priced as a request, so its chain keeps none."""
    takes: list[str] = []
    notes: list[str] = []
    for step in plan.steps:
        if not _is_root_take(step) or not speakers(step) or _relipped(plan, step):
            continue
        if voice_input(step) is None:
            LOG.info("no relip is kept for %s: its speech is the take's own sound", step.id)
            notes.append(f"{step.id}: its speech is the take's own sound, so it cannot be relipped")
            continue
        takes.append(step.id)
    if not takes:
        return RelipReserve((), tuple(notes))
    try:
        price = relip_price(models)
    except UnpricedError as error:
        LOG.warning("the relips of %d takes cannot be priced: %s", len(takes), error)
        unpriced = [f"{take}: its relip cannot be priced ({error})" for take in takes]
        return RelipReserve((), (*notes, *unpriced))
    return RelipReserve(tuple(RelipLine(take, price) for take in takes), tuple(notes))
