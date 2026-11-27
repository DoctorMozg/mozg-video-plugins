"""SHT-014 and SHT-021: what a generated shot asks of the generator against its profile."""

from __future__ import annotations

from dramakit.findings import FixKind, Issue
from dramakit.list_words import and_list
from dramakit.package_terms import AudioContent
from dramakit.reference_media import request_task
from dramakit.shot_list import ListedShot, generated_shots
from dramakit.subject import Subject
from dramakit.text import shown


def audio_support(subject: Subject) -> list[Issue]:
    generator = subject.generator
    package = subject.package
    shots = generated_shots(package)
    if generator.speech_audio:
        return []
    issues = []
    for listed in shots:
        if listed.shot.audio_content is not AudioContent.SPEECH_LIPSYNC:
            continue
        # A generator without speech audio can still lip-sync a voice sent as target audio.
        task = request_task(package, listed.shot, generator)
        if generator.request.target_audio.of(task) is None:
            issues.append(_unsupported(subject, listed, task))
    return issues


def _unsupported(subject: Subject, listed: ListedShot, task: str) -> Issue:
    generator = subject.generator
    path = f"{listed.path}.audio_content"
    carries = generator.request.target_audio.tasks()
    message = f"Shot {shown(listed.shot.id)} plans lip-synced speech, and the generator profile "
    quote = (
        f"{path} is {AudioContent.SPEECH_LIPSYNC.value}, and {generator.ref} has speech_audio false"
    )
    named = f"name a generator profile that produces speech audio{_speaking(subject)}."
    if not carries:
        return Issue(
            path,
            f"{message}{generator.ref} produces no speech audio.",
            quote,
            FixKind.CREATIVE,
            "Give the speech to a voice-over and set audio_content to ambience or none, "
            f"or {named}",
        )
    return Issue(
        path,
        f"{message}{generator.ref} produces no speech audio and takes a voice only as target "
        f"audio, which the {task.replace('_', ' ')} request of the shot has no field for.",
        f"{quote}, and it names a target audio field for {_tasks(carries)} only",
        FixKind.CREATIVE,
        "Send the shot no plates and no continuation, or open it on a first frame, so that its "
        f"request takes the voice as target audio, or {named}",
    )


def _tasks(tasks: tuple[str, ...]) -> str:
    return and_list([task.replace("_", " ") for task in tasks])


def _speaking(subject: Subject) -> str:
    """The shipped generator profiles that produce speech audio, as a tail for a sentence."""
    refs = [each.ref for each in subject.catalog.profiles.generators if each.speech_audio]
    return f" ({', '.join(refs)})" if refs else ""


def characters_in_frame(subject: Subject) -> list[Issue]:
    generator = subject.generator
    limit = generator.characters_in_frame_max
    # An id listed twice is still one character.
    counted = [
        (listed, len(set(listed.shot.characters))) for listed in generated_shots(subject.package)
    ]
    return [
        Issue(
            f"{listed.path}.characters",
            f"Shot {shown(listed.shot.id)} places {count} characters, and the generator profile "
            f"{generator.ref} keeps at most {limit} in frame.",
            f"{listed.path}.characters lists {count} characters, "
            f"and {generator.ref} has characters_in_frame_max {limit}",
            FixKind.CREATIVE,
            f"Show at most {limit} characters in the shot, or split the group over two shots.",
        )
        for listed, count in counted
        if count > limit
    ]
