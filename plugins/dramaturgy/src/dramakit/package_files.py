"""The local files a package names, and the places in the package that name them."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.package import Package


@dataclass(frozen=True)
class NamedFile:
    """A file as the package writes it; a relative name counts from the folder of the package."""

    name: str
    # The place in the package that names it, such as `footage[0].file`.
    where: str


def named_files(package: Package) -> tuple[NamedFile, ...]:
    """Every file the package names besides its own script, in the order of the package."""
    brief = package.brief
    found: list[NamedFile] = []
    if brief.source_script is not None:
        found.append(NamedFile(brief.source_script.file, "brief.source_script.file"))
    if brief.song is not None:
        found.append(NamedFile(brief.song.file, "brief.song.file"))
    for index, asset in enumerate(package.assets):
        if asset.file is not None:
            found.append(NamedFile(asset.file, f"assets[{index}].file"))
    for index, clip in enumerate(package.footage):
        found.append(NamedFile(clip.file, f"footage[{index}].file"))
        if clip.transcript_ref is not None:
            found.append(NamedFile(clip.transcript_ref, f"footage[{index}].transcript_ref"))
    for index, cue in enumerate(package.audio_cues):
        if cue.file is not None:
            found.append(NamedFile(cue.file, f"audio_cues[{index}].file"))
    return tuple(found)
