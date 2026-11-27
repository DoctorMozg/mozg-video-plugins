"""The voice of a package: one speech request for each narration line."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from dramakit.export_context import PlanContext
from dramakit.export_index import Indexed
from dramakit.export_model import needed
from dramakit.export_requests import DEFAULT_PRIORITY, Request, RequestKind, priority_of
from dramakit.pacing import speaking_seconds, spoken_words
from dramakit.package import NarrationLine
from dramakit.profiles import VoiceProfile
from dramakit.text import counted, is_blank

LOG = logging.getLogger(__name__)

_LANGUAGE_CODE_LENGTH = 2


@dataclass(frozen=True)
class Speech:
    requests: tuple[Request, ...]
    # The ids of the narration lines that have a request, which is also the id of that request.
    voiced: frozenset[str]


def build_speech(ctx: PlanContext) -> Speech:
    """The speech requests in the order of the package, and which lines have one."""
    lines = ctx.index.lines
    if not lines:
        return Speech((), frozenset())
    profile = needed(
        ctx.tally,
        "brief.voice_profile",
        lambda: ctx.subject.voice,
        f"the plan cannot voice {counted(len(lines), 'narration line')}",
    )
    code = _language_code(ctx)
    language = None if profile is None or code is None else _language(ctx, profile, code)
    if profile is None or language is None:
        return Speech((), frozenset())
    made = [_request(ctx, line, profile, language) for line in lines]
    requests = tuple(request for request in made if request is not None)
    LOG.info("%d of %d narration lines have a speech request", len(requests), len(lines))
    return Speech(requests, frozenset(request.id for request in requests))


def _language_code(ctx: PlanContext) -> str | None:
    """The two letters of the language of the brief, which is how the voice model names it."""
    code = ctx.brief.language.partition("-")[0].lower()
    if len(code) != _LANGUAGE_CODE_LENGTH or not code.isalpha():
        ctx.tally.problem(
            "brief.language",
            f"{ctx.brief.language!r} does not start with a two-letter language code",
        )
        return None
    return code


def _language(ctx: PlanContext, profile: VoiceProfile, code: str) -> str | None:
    """What the endpoint of the profile calls the language of the brief."""
    named = profile.speech_request.language(code)
    if named is None:
        ctx.tally.problem(
            "brief.language", f"{profile.name} has no name for the language code {code!r}"
        )
    return named


def _request(
    ctx: PlanContext, line: Indexed[NarrationLine], profile: VoiceProfile, language: str
) -> Request | None:
    part = line.part
    if not ctx.ids.claim(part.id, line.path):
        return None
    voice = _voice(ctx, line, profile)
    if voice is None:
        return None
    shot = ctx.package.shot(part.shot_id)
    shape = profile.speech_request
    request_input: dict[str, object] = {
        "text": part.text if is_blank(part.tts_text) else part.tts_text,
        **voice,
        shape.language_field: language,
    }
    if shape.tokens is not None:
        request_input["max_new_tokens"] = shape.tokens.needed(_seconds(part, profile))
    return Request(
        id=part.id,
        kind=RequestKind.SPEECH,
        endpoint=profile.endpoint,
        input=request_input,
        origin=line.path,
        expect={"has_audio": True},
        links={"narration_id": part.id},
        priority=DEFAULT_PRIORITY if shot is None else priority_of(shot.criticality),
    )


def _seconds(part: NarrationLine, profile: VoiceProfile) -> float:
    """The sound a line is estimated to make: its own estimate, else its words at the tempo."""
    if part.est_duration_s is not None:
        return part.est_duration_s
    words = spoken_words(part.tts_text or part.text)
    return speaking_seconds(max(words, 1), profile.tempo.number)


def _voice(
    ctx: PlanContext, line: Indexed[NarrationLine], profile: VoiceProfile
) -> dict[str, object] | None:
    """The input fields that name the voice of the speaker of a line: its voice_id, or the file of
    its embedding where the profile takes one; the default of the profile where it has no speaker.
    """
    shape = profile.speech_request
    speaker = line.part.speaker_ref
    if speaker is None:
        return {shape.voice_field: profile.default_voice}
    place = next((i for i, each in enumerate(ctx.package.characters) if each.id == speaker), None)
    if place is None:
        ctx.tally.problem(f"{line.path}.speaker_ref", f"names {speaker}, which is no character")
        return None
    character = ctx.package.characters[place]
    where = f"characters[{place}].voice"
    voice = character.voice
    if voice is None or is_blank(voice.voice_id):
        ctx.tally.problem(
            f"{where}.voice_id", f"{character.name} speaks a narration line and has no voice_id"
        )
        return None
    if voice.profile is not None and voice.profile != ctx.brief.voice_profile:
        ctx.tally.problem(
            f"{where}.profile",
            f"{voice.voice_id} is a voice of {voice.profile}, and the brief names "
            f"{ctx.brief.voice_profile}",
        )
        return None
    if voice.embedding is None:
        return {shape.voice_field: voice.voice_id}
    if shape.embedding_field is None:
        ctx.tally.problem(
            f"{where}.embedding", f"{profile.name} takes a voice by name and no embedding file"
        )
        return None
    return {shape.embedding_field: ctx.folders.file_marker(voice.embedding.file)}
