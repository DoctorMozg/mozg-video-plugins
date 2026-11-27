"""The shots of a package: one video request for each generated shot, in the order they play."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import replace

from dramakit.export_base_sync import base_sync_target
from dramakit.export_budget import PROMPT_CEILING_CHARS, char_count, part_chars, trim_note
from dramakit.export_context import PlanContext
from dramakit.export_fills import fills_of, refuse_unmade_fills
from dramakit.export_first_frame import opens_on_a_picture, opens_on_a_take
from dramakit.export_h3_words import is_h3
from dramakit.export_i2va import compose_record
from dramakit.export_judge_marks import mark_blockouts, mark_eyes
from dramakit.export_model import JsonObject, needed
from dramakit.export_plates import Plates
from dramakit.export_refs import RefKind
from dramakit.export_requests import Request, RequestKind, priority_of
from dramakit.export_shot_refs import ShotReferences, VideoKit, collect_references
from dramakit.export_shows import (
    Voices,
    first_lines,
    identity_needs,
    motion_of,
    shows_of_picture,
    speakers_in,
)
from dramakit.export_song import song_target
from dramakit.export_speech import Speech
from dramakit.export_take_context import take_context
from dramakit.export_target_audio import TargetAudio
from dramakit.export_text import seconds_of, tidy_number
from dramakit.export_video_prompt import (
    ComposedPrompt,
    ShotView,
    compose_video_prompt,
    compose_within,
)
from dramakit.export_voice_target import voice_target
from dramakit.package import Shot
from dramakit.package_takes import Take
from dramakit.package_terms import AudioContent
from dramakit.profile_values import VideoPart
from dramakit.profiles import GeneratorProfile
from dramakit.shot_list import ListedShot
from dramakit.shot_positions import walk_positions
from dramakit.text import counted
from dramakit.tolerance import EPSILON

LOG = logging.getLogger(__name__)


def build_video(ctx: PlanContext, plates: Plates, speech: Speech) -> tuple[Request, ...]:
    """The video requests in the order the shots play; a shot that cannot be made has problems."""
    refuse_unmade_fills(ctx)
    listed = [each for each in ctx.index.shots if each.shot.makes_request]
    if not listed:
        return ()
    profile = needed(
        ctx.tally,
        "brief.generator_profile",
        lambda: ctx.subject.generator,
        f"the plan cannot generate {counted(len(listed), 'shot')}",
    )
    tier = None if profile is None else _tier(ctx, profile)
    if profile is None or tier is None:
        return ()
    kit = VideoKit(
        profile,
        tier,
        plates,
        speech,
        first_lines(ctx.index, speech.voiced),
        walk_positions(ctx.package).on_arrival,
    )
    made = [_request(ctx, kit, each) for each in listed]
    requests = tuple(request for request in made if request is not None)
    LOG.info("%d of %d generated shots have a video request", len(requests), len(listed))
    return requests


def _tier(ctx: PlanContext, profile: GeneratorProfile) -> str | None:
    """The resolution tier to ask for, when the generator makes it in the ratio of the brief."""
    brief, tally = ctx.brief, ctx.tally
    frame = ctx.frame()
    if frame is None:
        return None
    tier = frame.tier
    fits = True
    if tier not in profile.resolutions:
        tally.problem(
            "brief.resolution",
            f"{profile.name} makes {', '.join(profile.resolutions)}, and the brief asks for {tier}",
        )
        fits = False
    if brief.aspect_ratio not in profile.aspect_ratios:
        tally.problem(
            "brief.aspect_ratio",
            f"{profile.name} makes {', '.join(profile.aspect_ratios)}, and the brief asks for "
            f"{brief.aspect_ratio}",
        )
        fits = False
    return tier if fits else None


def _request(ctx: PlanContext, kit: VideoKit, listed: ListedShot) -> Request | None:
    shot, profile, tally = listed.shot, kit.profile, ctx.tally
    before = tally.problem_count
    ctx.ids.claim(shot.id, listed.path)
    _check_length(ctx, profile, listed)
    found = collect_references(ctx, kit, listed)
    task = _task(found)
    _check_first_frame(ctx, profile, listed)
    _check_last_frame(ctx, profile, listed)
    target = _target_audio(ctx, kit, listed, found, task)
    fills = fills_of(ctx, listed, kit.clips)
    if tally.problem_count > before:
        kit.failed.add(shot.id)
        return None
    kit.clips[shot.id] = shot.id
    on_frame = found.first_frame is not None
    parts = profile.parts_of_prompt(on_frame=on_frame)
    view = replace(found.view, asked_s=_asked_s(ctx, shot))
    prompt = _prompt_of(ctx, listed, view, parts, task)
    heard = Voices(kit.first_lines, speakers_in(ctx.index, shot))
    shows = _shows(found, heard, kit.plates.identity)
    mark_eyes(shows, found.view.gazes)
    place = found.picture.place
    mark_blockouts(ctx, shows, None if place is None else place.id, shot.place_view)
    return Request(
        id=shot.id,
        kind=RequestKind.VIDEO,
        endpoint=profile.endpoints.of(task),
        input=_input(ctx, kit, found, task, target, prompt),
        origin=listed.path,
        depends_on=_needs(found, target, heard, shows),
        expect=_expectation(profile, shot, _take_of(ctx, shot)),
        links={"shot_id": shot.id},
        priority=priority_of(shot.criticality),
        context=take_context(ctx.package, shot, prompt, on_frame=on_frame),
        shows=shows,
        premise=shot.premise,
        key=shot.key,
        insert=_insert_of(shot),
        fills=fills,
    )


def _prompt_of(
    ctx: PlanContext, listed: ListedShot, view: ShotView, parts: Sequence[VideoPart], task: str
) -> ComposedPrompt:
    """The prompt of a take; an H3 take on a first frame is a record, and one that sends references
    is trimmed only past the ceiling.
    """
    if task == "image_to_video" and is_h3(ctx.subject.generator.endpoints.of(task)):
        return compose_record(view, parts)
    if task != "reference_to_video":
        return compose_video_prompt(view, parts)
    prompt = compose_within(view, parts, PROMPT_CEILING_CHARS)
    ctx.tally.measured(listed.shot.id, part_chars(prompt.said))
    if prompt.chars_before:
        ctx.tally.note(
            listed.path,
            trim_note(
                f"the prompt of {listed.shot.id}",
                prompt.chars_before,
                char_count(prompt.text),
                PROMPT_CEILING_CHARS,
                prompt.trimmed,
            ),
        )
    return prompt


def _insert_of(shot: Shot) -> JsonObject:
    """Where an insert plays, from the same fields that write its manifest row."""
    if shot.insert_over is None:
        return {}
    return {
        "over": shot.insert_over,
        "at_s": seconds_of(shot.at_s or 0.0),
        "seconds": seconds_of(shot.planned_s),
    }


def _shows(found: ShotReferences, heard: Voices, identities: Mapping[str, str]) -> JsonObject:
    """What the take shows, and what it is to do; only a take says the second."""
    shows = shows_of_picture(
        found.picture,
        found.person_pictures,
        heard,
        found.view.place_view,
        found.view.placed,
        identities,
    )
    if motion := motion_of(
        found.view.shot, still=found.view.still_camera, hold_required=found.view.hold_required
    ):
        shows["motion"] = motion
    return shows


def _task(found: ShotReferences) -> str:
    """A shot on a first frame goes to image-to-video, one with any reference to the reference
    endpoint, and every other shot to text-to-video.
    """
    if found.first_frame is not None:
        return "image_to_video"
    return "reference_to_video" if len(found.refs) else "text_to_video"


def _check_first_frame(ctx: PlanContext, profile: GeneratorProfile, listed: ListedShot) -> None:
    shot = listed.shot
    if opens_on_a_picture(shot) and profile.request.first_frame is None:
        field = "first_frame_source" if opens_on_a_take(shot) else "first_frame"
        ctx.tally.problem(
            f"{listed.path}.{field}",
            f"{profile.name} takes no first frame in a request",
        )


def _check_last_frame(ctx: PlanContext, profile: GeneratorProfile, listed: ListedShot) -> None:
    """A last frame goes with image-to-video, so the shot opens on a first frame and the generator
    has a field for the end picture.
    """
    shot = listed.shot
    if shot.last_frame is None:
        return
    where = f"{listed.path}.last_frame"
    if not opens_on_a_picture(shot):
        ctx.tally.problem(
            where,
            "a shot that ends on a last frame also opens on a first frame or on the end of a take",
        )
    elif profile.request.last_frame is None:
        ctx.tally.problem(where, f"{profile.name} takes no last frame in a request")


def _target_audio(
    ctx: PlanContext, kit: VideoKit, listed: ListedShot, found: ShotReferences, task: str
) -> TargetAudio | None:
    """The sound the take is made against: the song, the sound under its anchor, or the voice of
    its lip-sync line.
    """
    profile, shot = kit.profile, listed.shot
    sounds = [
        name
        for name, present in (
            ("the song", shot.song_sync),
            ("the sound of its anchor", shot.base_sync),
            ("a voice", bool(found.target_voices)),
        )
        if present
    ]
    if len(sounds) > 1:
        ctx.tally.problem(
            f"{listed.path}.{'song_sync' if shot.song_sync else 'base_sync'}",
            f"the shot is made against {' and '.join(sounds)}, and a request takes one file as "
            "target audio",
        )
        return None
    if shot.song_sync:
        return song_target(ctx, listed, profile, task)
    if shot.base_sync:
        return base_sync_target(ctx, kit, listed, task)
    if found.target_voices:
        return voice_target(ctx, listed, profile, task, found.target_voices)
    return None


def _needs(
    found: ShotReferences, target: TargetAudio | None, heard: Voices, shows: JsonObject
) -> tuple[str, ...]:
    """The requests whose output the request waits for, each once, references first, then the
    masters of the faces the judge compares, and the voices its people are heard against last.
    """
    frames = (found.first_frame, found.last_frame)
    waited = [
        *found.refs.needs(),
        *(frame.needs for frame in frames if frame is not None and frame.needs is not None),
        *(() if target is None else target.needs),
        *identity_needs(shows),
        *heard.heard(found.picture),
    ]
    return tuple(dict.fromkeys(waited))


def _check_length(ctx: PlanContext, profile: GeneratorProfile, listed: ListedShot) -> None:
    """A generator is asked for the take, whole seconds inside its clip window."""
    shot = listed.shot
    where = f"{listed.path}.{'planned_s' if shot.take_s is None else 'take_s'}"
    if not profile.clip_window.contains(shot.asked_s):
        ctx.tally.problem(
            where,
            f"{shot.asked_s} s is outside the {profile.clip_window} s that {profile.name} "
            "makes in one clip",
        )
    if not float(shot.asked_s).is_integer():
        ctx.tally.problem(
            where,
            f"{shot.asked_s} s is not whole seconds, and a generator is asked for whole seconds",
        )


def _has_audio(shot: Shot) -> bool:
    return shot.audio_content is not AudioContent.NONE


def _input(
    ctx: PlanContext,
    kit: VideoKit,
    found: ShotReferences,
    task: str,
    target: TargetAudio | None,
    prompt: ComposedPrompt,
) -> JsonObject:
    """The input of a video request, written as the request row of the profile says."""
    profile, shot = kit.profile, found.view.shot
    shape = profile.request
    values: JsonObject = {"prompt": prompt.text, **shape.fixed}
    if found.first_frame is not None and shape.first_frame is not None:
        values[shape.first_frame] = found.first_frame.marker
    # A synced shot also gets target audio below; no run sent it with an end image, UNTESTED.
    if found.last_frame is not None and shape.last_frame is not None:
        values[shape.last_frame] = found.last_frame.marker
    for kind in RefKind:
        if found.refs.count(kind):
            values[shape.references.of(kind.profile_word)] = found.refs.markers(kind)
    values["resolution"] = shape.spelled_tier(kit.tier)
    values["duration"] = shape.spelled_duration(int(_asked_s(ctx, shot)))
    if (aspect_field := shape.aspects.of(task)) is not None:
        values[aspect_field] = ctx.brief.aspect_ratio
    if shape.audio_flag is not None:
        values[shape.audio_flag] = _has_audio(shot)
    if target is not None:
        values[target.field] = target.marker
    return values


def _take_of(ctx: PlanContext, shot: Shot) -> Take | None:
    """The take the request asks for, with its handles; None for a shot whose take has a fault
    that the manifest tells.
    """
    return None if ctx.takes.fault_of(shot) is not None else ctx.takes.of(shot)


def _asked_s(ctx: PlanContext, shot: Shot) -> float:
    take = _take_of(ctx, shot)
    return shot.asked_s if take is None else take.length_s


def _expectation(profile: GeneratorProfile, shot: Shot, take: Take | None) -> JsonObject:
    """What a fetched clip has to be, and the part of it the shot plans to use when that is not
    the whole clip; sound is promised only by an endpoint with an audio switch.
    """
    length = shot.asked_s if take is None else take.length_s
    expect: JsonObject = {"duration_s": length, "fps": tidy_number(profile.output_fps)}
    if take is not None and (take.in_s > 0 or take.out_s < take.length_s - EPSILON):
        expect["window"] = {"in_s": seconds_of(take.in_s), "out_s": seconds_of(take.out_s)}
    if profile.request.audio_flag is not None:
        expect["has_audio"] = _has_audio(shot)
    return expect
