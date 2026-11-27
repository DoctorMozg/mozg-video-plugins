"""The check of a prompt a writer agent wrote: what it must keep of the draft and must not name."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass

from falkit.plan_model import Step
from falkit.write_profiles import WriterProfile
from falkit.write_prompt import (
    anchor_sentences,
    chars_in,
    reference_order,
    role_sentences,
    sentences_of,
)

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class DraftFacts:
    """What the code's draft says that a rewrite keeps as it is."""

    anchors: tuple[str, ...]
    roles: tuple[str, ...]
    order: tuple[str, ...]
    names: tuple[str, ...]


def draft_facts(step: Step, draft: str) -> DraftFacts:
    shows = step.shows
    people = () if shows is None or shows.people is None else tuple(p.name for p in shows.people)
    props = () if shows is None or shows.props is None else tuple(p.name for p in shows.props)
    return DraftFacts(
        anchor_sentences(draft, people),
        role_sentences(draft),
        reference_order(draft),
        (*people, *props),
    )


def _lost(kept: Sequence[str], prompt: str) -> list[str]:
    return [each for each in kept if each not in prompt]


def _shown(texts: Sequence[str]) -> str:
    return "; ".join(f'"{each}"' for each in texts)


def check_prompt(step: Step, draft: str, prompt: str, profile: WriterProfile) -> tuple[str, ...]:
    """Why the prompt cannot replace the draft; empty when it can."""
    if not prompt.strip():
        return ("the prompt is empty",)
    facts = draft_facts(step, draft)
    found: list[str] = []
    if prompt.startswith(draft.rstrip()):
        found.append("the prompt is the draft with words added or none changed; write a new prompt")
    if lost := _lost(facts.anchors, prompt):
        found.append(f"anchor lines are not word for word: {_shown(lost)}")
    if lost := _lost(facts.roles, prompt):
        found.append(f"reference sentences are changed or missing: {_shown(lost)}")
    if reference_order(prompt) != facts.order:
        found.append(
            f"references come in the order {', '.join(reference_order(prompt)) or 'none'}, "
            f"but the inputs go {', '.join(facts.order) or 'none'}"
        )
    lowered = prompt.lower()
    if missing := [name for name in facts.names if name.lower() not in lowered]:
        found.append(f"named things are missing: {', '.join(missing)}")
    literals = () if step.context is None else step.context.lost_from(prompt)
    if literals:
        found.append(f"sentences the prompt must keep are lost: {_shown(literals)}")
    title = None if step.shows is None or step.shows.cover is None else step.shows.cover.title
    if title is not None and title not in prompt:
        found.append(f'the cover title is not spelled as written: "{title}"')
    if named := [each.what for each in step.keep_out if each.names(prompt)]:
        found.append(f"it names what must stay out of the picture: {', '.join(named)}")
    cap = max(profile.max_chars, chars_in(draft))
    if chars_in(prompt) > cap:
        found.append(
            f"the prompt is {chars_in(prompt)} characters; the most for this model is {cap}"
        )
    if not sentences_of(prompt):
        found.append("the prompt holds no sentence")
    LOG.debug("%s: the written prompt has %d fault(s)", step.id, len(found))
    return tuple(found)
