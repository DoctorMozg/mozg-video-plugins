"""The whole input of a prompt writer: the draft, what it keeps, the model's rules, the history."""

from __future__ import annotations

from falkit.write_check import draft_facts
from falkit.write_context import WriteContext
from falkit.write_history import history_of
from falkit.write_prompt import chars_in, relational_sentences, sha256_of

# A rewrite tends to grow, so a draft this close to the cap is told to cut.
_NEAR_SHARE = 0.8
_TARGET_SHARE = 0.9
# The prompts of the plugin's own exports run about 5.8 characters a word, spaces included.
_WORD_CHARS = 6
_CUT_FIRST = (
    "Light and style adjectives.",
    "Description of what a reference picture already shows: its layout, materials, colours.",
    "Repeated or decorative detail, then a second clause that restates the first.",
)
_NEVER_CUT = (
    "Who is where relative to whom or what, such as in front of, behind, on, inside, beside.",
    "What is attached, held or in contact: a harness, a hand on a rail, a load on a back.",
    "Counts: how many of each person or thing.",
    "Named people, props and parts.",
)
_INPUT_FIELDS = ("image_url", "image_urls", "video_urls", "audio_urls", "end_image_url")


def _sizes(context: WriteContext) -> list[str]:
    shows = context.step.shows
    if shows is None:
        return []
    found = [f"{p.name} is {p.height_cm:g} cm tall" for p in shows.people or () if p.height_cm]
    found += [
        f"{p.name} is {p.size_cm:g} cm along its {p.size_axis}"
        for p in shows.props or ()
        if p.size_cm and p.size_axis
    ]
    return found


def _length(context: WriteContext, cap: int) -> dict[str, object]:
    limit, drafted = context.profile.max_chars, chars_in(context.draft)
    target = int(limit * _TARGET_SHARE)
    state = "over" if drafted > limit else "near" if drafted >= limit * _NEAR_SHARE else "within"
    words = cap // _WORD_CHARS
    rule = (
        f"The prompt is refused above {cap} characters, spaces included (about {words} words). "
        f"Aim for {target} characters or fewer. The draft has {drafted} characters."
    )
    if state != "within":
        rule += " Cut before adding: take from cut_first in order and never from never_cut."
    return {
        "max_chars": cap,
        "draft_chars": drafted,
        "aim_chars": target,
        "state": state,
        "rule": rule,
        "cut_first": list(_CUT_FIRST),
        "never_cut": list(_NEVER_CUT),
    }


def brief_document(context: WriteContext, owner_notes: str | None) -> dict[str, object]:
    step, draft = context.step, context.draft
    facts = draft_facts(step, draft)
    profile = context.profile
    cap = max(profile.max_chars, chars_in(draft))
    sent = {key: step.input[key] for key in _INPUT_FIELDS if key in step.input}
    return {
        "plan_id": context.plan.plan_id,
        "step": step.id,
        "kind": step.kind,
        "endpoint": step.endpoint,
        "writer": profile.writer,
        "model": profile.model,
        "draft": {"prompt": draft, "sha256": sha256_of(draft), "chars": chars_in(draft)},
        "keep": {
            "anchor_lines": list(facts.anchors),
            "reference_sentences": list(facts.roles),
            "reference_order": list(facts.order),
            "named_things": list(facts.names),
            "relational_sentences": list(relational_sentences(draft, facts.names)),
            "literals": list(() if step.context is None else step.context.prompt_literals or ()),
            "sizes": _sizes(context),
        },
        "inputs": sent,
        "shows": None if step.shows is None else step.shows.as_dict(),
        "length": _length(context, cap),
        "profile": {
            "max_chars": cap,
            "rules": list(profile.rules),
            "notes_file": profile.notes_file,
        },
        "history": [each.as_document() for each in history_of(context.status, step)],
        "keep_out": [{"what": each.what, "instead": each.instead} for each in step.keep_out],
        "owner_notes": owner_notes,
    }
