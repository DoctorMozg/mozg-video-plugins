"""What the request of a generated shot would send as references, told from the package alone."""

from __future__ import annotations

from dramakit.package import Package, Shot
from dramakit.package_terms import AudioContent, Provision, Transition
from dramakit.profiles import GeneratorProfile
from dramakit.shot_subjects import subjects_of


def reference_sources(package: Package, shot: Shot, profile: GeneratorProfile) -> list[str]:
    """The references the exporter sends with a shot, worded for a message; none when it sends
    no reference. It mirrors `export_shot_refs`, which holds the files the references are.
    """
    if shot.first_frame is not None:
        # The first frame carries the subjects, and image-to-video takes no reference at all.
        return []
    sources = [f"the plate of {subject}" for subject in _plated_subjects(package, shot)]
    if shot.transition is Transition.CONTINUOUS:
        sources.append("the end of the clip before it")
    # A generator without speech audio takes the voice as target audio, which is no reference.
    if shot.audio_content is AudioContent.SPEECH_LIPSYNC and profile.speech_audio:
        sources.append("the voice of its lip-sync line")
    return sources


def request_task(package: Package, shot: Shot, profile: GeneratorProfile) -> str:
    """The task a generated shot's request goes to: image-to-video when the shot opens on a first
    frame, reference-to-video when it sends any reference, else text-to-video.
    """
    if shot.first_frame is not None:
        return "image_to_video"
    return "reference_to_video" if reference_sources(package, shot, profile) else "text_to_video"


def _plated_subjects(package: Package, shot: Shot) -> list[str]:
    """The ids whose plates go with the shot: a character in a look shows the look's plates, or
    its own when the look has none.
    """
    shown = subjects_of(package, shot)
    names = [] if shown.location is None else [shown.location.id]
    for character in shown.characters:
        look = shown.looks.get(character.id)
        names.append(look.id if look is not None and _plated(package, look.id) else character.id)
    names.extend(each.id for each in shown.props)
    return [name for name in names if _plated(package, name)]


def _plated(package: Package, subject_id: str) -> bool:
    """Whether an asset of the subject is a picture the exporter has: drawn, or a given file."""
    return any(
        asset.subject_id == subject_id
        and not asset.is_frame
        and not asset.is_source_photo
        and (asset.source is Provision.GENERATE or asset.file is not None)
        for asset in package.assets
    )
