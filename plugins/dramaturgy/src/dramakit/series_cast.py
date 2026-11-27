"""`dramakit series cast`: copies the cast, places and props of a series into the package of one
of its episodes, with the library plates of the states they are in over the episode's story time."""

from __future__ import annotations

import argparse
import json
import logging
import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TextIO, cast

from dramakit.atomic_write import write_text_atomically
from dramakit.cli import EXIT_OK, Command
from dramakit.contract_schema import BUNDLED_DIR, SCHEMA_SUFFIX
from dramakit.errors import PackageError
from dramakit.fields import Fields
from dramakit.package import SeriesLink, StorySpan, StoryTime
from dramakit.package_loader import read_series_link
from dramakit.package_terms import CueKind, View
from dramakit.series_canon import CanonIndex
from dramakit.series_cli import SeriesContext
from dramakit.series_handbook import span_text
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.series_model import Bible, Plate, SeriesCharacter, SeriesPlace, SeriesProp
from dramakit.series_subject import moment_text
from dramakit.series_terms import CastStatus, SubjectKind
from dramakit.series_uses import LibraryUses, UnknownLibraryItem
from dramakit.strict_json import read_json_file
from dramakit.text import counted

LOG = logging.getLogger(__name__)

# Members of a bible subject that hold canon over time; the package shape has none of them.
CANON_ONLY: Final = frozenset({"states", "status", "person", "shared"})
# A character plate keeps its view in the package when it is a face view; a wide has none.
FACE_VIEWS: Final = frozenset(view.value for view in View)
_LISTS: Final = (("cast", "characters"), ("places", "locations"), ("props", "props"))
_KINDS: Final = {
    SubjectKind.CHARACTER: "character reference",
    SubjectKind.PLACE: "location reference",
    SubjectKind.PROP: "prop reference",
}


@dataclass(frozen=True)
class Casting:
    """What a cast run copied: subjects by list, and the library plates as assets."""

    subjects: Mapping[str, int]
    plates: int
    span: StorySpan
    # One line for each character the bible holds who is not copied, and why.
    left_out: tuple[str, ...] = ()
    # The audio cues and footage clips filled from the library.
    items: int = 0


def cast_episode(package_path: Path) -> Casting:
    """Copies every cast member, place and prop of the series word for word into the package, each
    one replacing its earlier copy, and the plates of the states current over the episode's story
    time as library assets. Characters, places, props and assets of the episode's own stay. A
    character who is dead or has exited as of the episode's start is left out, unless the episode's
    delta brings him back; an episode set before the exit still has him."""
    document = read_json_file(package_path, "the package")
    if not isinstance(document, dict):
        raise PackageError(f"the package {package_path} is not a JSON object")
    link = link_of(document, package_path)
    bible_path = package_path.parent / link.bible
    bible_document = read_bible(bible_path)
    bible = bible_of(bible_document, str(bible_path))
    if bible.series_id != link.series_id:
        raise SeriesBibleError(
            f"the package {package_path} is an episode of {link.series_id}, and {bible_path} is "
            f"the bible of {bible.series_id}"
        )
    gone = _gone(bible, link.story_time.start, _returning(document))
    copied = dict(document)
    counts: dict[str, int] = {}
    for bible_list, package_list in _LISTS:
        entries = cast(list[dict[str, object]], bible_document.get(bible_list, []))
        mine = [_copy(entry) for entry in entries if entry["id"] not in gone]
        counts[package_list] = len(mine)
        # An earlier copy of a character now left out goes with it; it would only break canon.
        taken = {each["id"] for each in mine} | set(gone)
        copied[package_list] = [*mine, *_own(document, package_list, taken)]
    plates = [
        each for each in _plates(bible, link.story_time, link.episode) if each.subject not in gone
    ]
    library = {plate.id for plate in bible.library.plates}
    kept = [each for each in _entries(document, "assets") if not _from_library(each, library)]
    clash = {str(each.get("id")) for each in kept} & {plate.id for plate in plates}
    if clash:
        raise PackageError(
            f"the package {package_path} has its own assets with the ids of library plates: "
            + ", ".join(sorted(clash))
        )
    bible_folder = os.path.relpath(bible_path.parent, package_path.parent)
    copied["assets"] = [*(library_asset(plate, bible, bible_folder) for plate in plates), *kept]
    used = _library_uses(copied, LibraryUses(bible.library), bible_folder, package_path)
    write_text_atomically(
        package_path,
        json.dumps(_in_contract_order(copied), indent=2, ensure_ascii=False) + "\n",
    )
    LOG.info("copied %s into %s with %d plates, %d items", counts, package_path, len(plates), used)
    return Casting(counts, len(plates), link.story_time, left_out=tuple(gone.values()), items=used)


def action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Copy the series' cast, places and props into the package of an episode, word for "
            "word, and add each library plate of the state a subject is in over the episode's "
            "story time as an asset with source library, its file and its plate_id. A copy made "
            "before is replaced; the episode's own characters, places, props and assets stay. "
            "A character who is dead or has exited as of the episode's start is not copied, and a "
            "line says so for each; an exit the episode's own series_delta reverses with a "
            "return, and an episode set before the exit, keep the character. "
            "The bible is the one brief.series names. Exit status 0 when the package is written, "
            "2 when it names no series or cannot be read."
        )
        parser.add_argument("package", help="the production package of the episode, a JSON file")
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        casting = cast_episode(Path(args.package))
        subjects = ", ".join(
            counted(number, noun)
            for noun, number in (
                ("character", casting.subjects["characters"]),
                ("location", casting.subjects["locations"]),
                ("prop", casting.subjects["props"]),
            )
        )
        out.write(
            f"copied {subjects} and {counted(casting.plates, 'plate')} as of "
            f"{span_text(casting.span)} into {args.package}\n"
        )
        if casting.items:
            out.write(
                f"filled {counted(casting.items, 'cue, clip or voice')} from the library: "
                "the file of each is its library file\n"
            )
        out.writelines(f"{line}\n" for line in casting.left_out)
        return EXIT_OK

    return Command("cast", "copy the series cast and its current plates into an episode", configure)


def link_of(document: Mapping[str, object], package_path: Path) -> SeriesLink:
    try:
        return Fields(document, "").item(
            "brief", lambda brief: brief.item("series", read_series_link)
        )
    except PackageError as error:
        raise PackageError(
            f"the package {package_path} is no episode of a series: {error}"
        ) from error


def _gone(bible: Bible, start: StoryTime, returning: set[str]) -> dict[str, str]:
    """The characters who are dead or have exited as of `start`, by id, each with why they are left
    out; the canon index reads the same story time, so an episode before the exit keeps them."""
    index = CanonIndex(bible)
    gone = {}
    for character in bible.cast:
        status = index.status_of(character.id, start)
        if status in (CastStatus.DEAD, CastStatus.EXITED) and not (
            status is CastStatus.EXITED and character.id in returning
        ):
            gone[character.id] = (
                f"left out {character.id}: {status.value} as of {moment_text(start)}"
            )
    return gone


def _returning(document: Mapping[str, object]) -> set[str]:
    """The characters the episode's own delta brings back."""
    delta = document.get("series_delta")
    returns = delta.get("returns", []) if isinstance(delta, dict) else []
    return {
        each["subject"]
        for each in returns
        if isinstance(each, dict) and isinstance(each.get("subject"), str)
    }


def _library_uses(
    copied: dict[str, object], uses: LibraryUses, bible_folder: str, package_path: Path
) -> int:
    """Fills the audio cues and footage clips that name a library item with the file of the item
    and what the package records of it, and refuses a logo or title template overlay whose id the
    library does not hold. Returns how many cues, clips and voices were filled."""

    def library_file(file: str) -> str:
        return Path(os.path.normpath(Path(bible_folder) / file)).as_posix()

    filled = 0
    try:
        for cue in _entries(copied, "audio_cues"):
            if "library_id" not in cue:
                continue
            sound = uses.sound(CueKind(str(cue.get("kind"))), str(cue["library_id"]))
            cast(dict[str, object], cue).update(source="library", file=library_file(sound.file))
            filled += 1
        for clip in _entries(copied, "footage"):
            if "library_id" not in clip:
                continue
            footage = uses.footage(str(clip["library_id"]))
            cast(dict[str, object], clip).update(
                file=library_file(footage.file),
                duration_s=footage.length_s,
                fps=footage.fps,
                has_audio=footage.has_audio,
            )
            if footage.graded:
                cast(dict[str, object], clip)["graded"] = True
            filled += 1
        for overlay in _entries(copied, "overlays"):
            _check_overlay(overlay, uses)
    except UnknownLibraryItem as error:
        raise PackageError(f"the package {package_path} {error}") from error
    return filled + _voices(copied, uses, library_file, package_path)


def _voices(
    copied: dict[str, object],
    uses: LibraryUses,
    library_file: Callable[[str], str],
    package_path: Path,
) -> int:
    """Gives each character the files of the library voice made for the voice model of the brief.
    A character the library holds no voice of for that model keeps the voice the bible gave."""
    brief = copied.get("brief")
    wanted = brief.get("voice_profile") if isinstance(brief, dict) else None
    if not isinstance(wanted, str):
        return 0
    model = wanted.partition("@")[0]
    filled = 0
    for character in _entries(copied, "characters"):
        held = uses.voices_of(str(character.get("id")), model)
        if len(held) > 1:
            raise PackageError(
                f"the package {package_path}: {character.get('id')} has several {model} voices in "
                f"the series library: {', '.join(each.id for each in held)}"
            )
        if not held:
            continue
        kept_voice = character.get("voice")
        voice: dict[str, object] = dict(kept_voice) if isinstance(kept_voice, dict) else {}
        voice.setdefault("profile", wanted)
        voice.setdefault("voice_id", held[0].id)
        for key in ("embedding", "reference_line"):
            kept = getattr(held[0], key)
            if kept is not None:
                voice[key] = {"file": library_file(kept.file), "sha256": kept.sha256}
        cast(dict[str, object], character)["voice"] = voice
        filled += 1
    return filled


def _check_overlay(overlay: Mapping[str, object], uses: LibraryUses) -> None:
    logo, template = overlay.get("logo"), overlay.get("template")
    # A brand logo comes from brief.brand and names no library item.
    if isinstance(logo, dict) and isinstance(logo.get("library_id"), str):
        uses.logo(str(logo["library_id"]))
    if isinstance(template, dict):
        fields = template.get("fields")
        uses.template(str(template.get("library_id")), fields if isinstance(fields, dict) else ())


def _copy(entry: Mapping[str, object]) -> dict[str, object]:
    return {key: value for key, value in entry.items() if key not in CANON_ONLY}


def _entries(document: Mapping[str, object], key: str) -> list[Mapping[str, object]]:
    found = document.get(key, [])
    if not isinstance(found, list) or not all(isinstance(each, dict) for each in found):
        raise PackageError(f"{key} of the package is not a list of objects")
    return found


def _own(
    document: Mapping[str, object], key: str, copied: set[object]
) -> list[Mapping[str, object]]:
    return [each for each in _entries(document, key) if each.get("id") not in copied]


def _from_library(asset: Mapping[str, object], library: set[str]) -> bool:
    return asset.get("source") == "library" and asset.get("plate_id") in library


def _plates(bible: Bible, span: StorySpan, episode: int) -> Iterator[Plate]:
    """The plates of each state a subject is in at the start of the span or enters within it, and
    those of states the episode itself is to start."""
    index = CanonIndex(bible)
    everyone: Sequence[SeriesCharacter | SeriesPlace | SeriesProp] = (
        *bible.cast,
        *bible.places,
        *bible.props,
    )
    for subject in everyone:
        yield from index.plates_over(subject.id, span)
    yield from (
        each for each in bible.library.plates if each.pending_episode == episode and each.in_use
    )


def library_asset(plate: Plate, bible: Bible, bible_folder: str) -> dict[str, object]:
    subject = bible.subjects[plate.subject]
    asset: dict[str, object] = {
        "id": plate.id,
        "kind": _KINDS[subject.kind],
        "subject_id": plate.subject,
        "source": "library",
        "file": Path(os.path.normpath(Path(bible_folder) / plate.file)).as_posix(),
    }
    # A plate of a real person is read as the photo it was drawn from, so its likeness is weighed.
    if not (isinstance(subject, SeriesCharacter) and subject.person is not None):
        asset["generated"] = True
    if isinstance(subject, SeriesCharacter) and plate.view in FACE_VIEWS:
        asset["view"] = plate.view
    if plate.place_view is not None:
        asset["place_view"] = plate.place_view.as_json()
    asset["plate_id"] = plate.id
    return asset


def _in_contract_order(document: Mapping[str, object]) -> dict[str, object]:
    schema = read_json_file(BUNDLED_DIR / f"production-package{SCHEMA_SUFFIX}", "the contract")
    order = list(cast(dict[str, dict[str, object]], schema)["properties"])
    rank = {key: index for index, key in enumerate(order)}
    return dict(sorted(document.items(), key=lambda item: rank.get(item[0], len(order))))
