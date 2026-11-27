"""The consent stop: a file that a series bible lists as a real person's source, plate, voice or
footage goes up only once the bible records that person's consent. Files are known by their sha256
alone."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final

from falkit.config import PLUGIN_ROOT
from falkit.errors import FalError
from falkit.media_files import sha256_of
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import clipped, quoted
from falkit.validate import is_sha256

LOG = logging.getLogger(__name__)

# The series folder keeps its bible here; the bible's own paths count from the `series` folder.
BIBLE_PLACE: Final = Path("series") / "bible.json"
SCHEMA_PATH: Final = PLUGIN_ROOT / "data" / "contracts" / "series-bible.schema.json"
_VERSION: Final = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
# Earlier series whose cast, consent and library fields read as the bundled one's do.
_ALSO_READ: Final = ("0.7", "0.6", "0.5", "0.4", "0.3", "0.2", "0.1")


class ConsentError(FalError):
    """A bible above a file cannot be read, so nobody can tell whether the file is a person's."""


NO_CONSENT: Final = "records no consent of theirs"
NO_PERSON: Final = "records no person for them and so no consent of theirs"


@dataclass(frozen=True)
class Unconsented:
    """A file of a person whose consent the bible does not record."""

    person: str
    what: str
    bible: Path
    # What the bible lacks, said after "which"; most files lack the person's consent.
    lacks: str = NO_CONSENT


@cache
def readable_series() -> tuple[str, ...]:
    """The series of the contract this falkit reads, `0.2` for 0.2.x: before 1.0 the minor leads.

    The bundled schema's series comes first, then the earlier ones read the same way.
    """
    try:
        schema = read_json_file(SCHEMA_PATH, "the series-bible schema")
    except StrictJsonError as error:
        raise ConsentError(str(error)) from error
    const = _field(_field(_field(schema, "properties"), "contract_version"), "const")
    found = _VERSION.fullmatch(const) if isinstance(const, str) else None
    if found is None:
        raise ConsentError(f"{SCHEMA_PATH} names no contract version, got {quoted(const)}")
    major, minor, _ = found.groups()
    current = f"{major}.{minor}" if major == "0" else major
    return (current, *_ALSO_READ)


def _field(value: object, key: str) -> object:
    return value.get(key) if isinstance(value, Mapping) else None


class _BibleReader:
    """Reads only the parts of a bible the stop needs; any other part is left to dramakit."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def read(self) -> dict[str, Unconsented]:
        try:
            document = read_json_file(self._path, "the series bible")
        except StrictJsonError as error:
            raise ConsentError(f"{error}; no file under it goes up until it reads") from error
        if not isinstance(document, Mapping):
            raise self._broken("", "an object", document)
        self._require_version(document.get("contract_version"))
        found: dict[str, Unconsented] = {}
        unconsented: set[str] = set()
        persons: set[str] = set()
        for index, entry in enumerate(self._list(document, "cast", "")):
            where = f"cast[{index}]"
            if not isinstance(entry, Mapping):
                raise self._broken(where, "an object", entry)
            person = entry.get("person")
            if person is None:
                continue
            if not isinstance(person, Mapping):
                raise self._broken(f"{where}/person", "an object", person)
            subject = self._text(entry, "id", where)
            persons.add(subject)
            if self._consented(person, f"{where}/person"):
                continue
            unconsented.add(subject)
            for at, source in enumerate(self._list(person, "sources", f"{where}/person")):
                digest = self._sha256(source, f"{where}/person/sources[{at}]")
                found[digest] = Unconsented(subject, "a source", self._path)
        library = document.get("library")
        if library is not None and not isinstance(library, Mapping):
            raise self._broken("library", "an object", library)
        plates = () if library is None else self._list(library, "plates", "library")
        voices = () if library is None else self._list(library, "voices", "library")
        footage = () if library is None else self._list(library, "footage", "library")
        for index, plate in enumerate(plates):
            where = f"library/plates[{index}]"
            if not isinstance(plate, Mapping):
                raise self._broken(where, "an object", plate)
            subject = self._text(plate, "subject", where)
            if subject in unconsented:
                plate_id = self._text(plate, "id", where)
                found[self._sha256(plate, where)] = Unconsented(
                    subject, f"the plate {plate_id}", self._path
                )
        for index, voice in enumerate(voices):
            found.update(self._voice_files(voice, f"library/voices[{index}]", unconsented, persons))
        for index, shot in enumerate(footage):
            found.update(self._footage_file(shot, f"library/footage[{index}]", unconsented))
        LOG.debug("%s lists %d file(s) without consent", self._path, len(found))
        return found

    def _footage_file(
        self, shot: object, where: str, unconsented: set[str]
    ) -> dict[str, Unconsented]:
        """The file of a footage item that shows a person who has not consented."""
        if not isinstance(shot, Mapping):
            raise self._broken(where, "an object", shot)
        shown = self._list(shot, "shows", where)
        for at, each in enumerate(shown):
            if not isinstance(each, str):
                raise self._broken(f"{where}/shows[{at}]", "an id", each)
        people = [each for each in dict.fromkeys(shown) if each in unconsented]
        if not people:
            return {}
        shot_id = self._text(shot, "id", where)
        return {
            self._sha256(shot, where): Unconsented(
                ", ".join(people), f"the footage {shot_id}", self._path
            )
        }

    def _voice_files(
        self, voice: object, where: str, unconsented: set[str], persons: set[str]
    ) -> dict[str, Unconsented]:
        """The files of a voice of a person who has not consented, or cloned from a recording
        of a person the bible does not record."""
        if not isinstance(voice, Mapping):
            raise self._broken(where, "an object", voice)
        character = self._text(voice, "character", where)
        origin = voice.get("origin")
        if origin is not None and not isinstance(origin, str):
            raise self._broken(f"{where}/origin", "a text", origin)
        if character in unconsented:
            lacks = NO_CONSENT
        elif origin == "cloned" and character not in persons:
            lacks = NO_PERSON
        else:
            return {}
        voice_id = self._text(voice, "id", where)
        kind = "cloned voice" if origin == "cloned" else "voice"
        found: dict[str, Unconsented] = {}
        for key, name in (("embedding", "embedding"), ("reference_line", "reference line")):
            file = voice.get(key)
            if file is None:
                continue
            if not isinstance(file, Mapping):
                raise self._broken(f"{where}/{key}", "an object", file)
            digest = self._sha256(file, f"{where}/{key}")
            found[digest] = Unconsented(
                character, f"the {name} of the {kind} {voice_id}", self._path, lacks
            )
        return found

    def _require_version(self, version: object) -> None:
        series = readable_series()
        if not isinstance(version, str) or not version.startswith(
            tuple(f"{each}." for each in series)
        ):
            *earlier, latest = (f"{each}.x" for each in reversed(series))
            reads = f"{', '.join(earlier)} and {latest}"
            raise ConsentError(
                f"the series bible {self._path} is series-bible {quoted(version)}, and falkit "
                f"reads {reads}; no file under it goes up until falkit reads it"
            )

    def _consented(self, person: Mapping[str, object], where: str) -> bool:
        consent = person.get("consent")
        if consent is None:
            return False
        if not isinstance(consent, Mapping) or not isinstance(consent.get("words"), str):
            raise self._broken(f"{where}/consent", "an object with the person's words", consent)
        return bool(str(consent["words"]).strip())

    def _list(self, owner: Mapping[str, object], key: str, where: str) -> Sequence[object]:
        value = owner.get(key, [])
        if not isinstance(value, list):
            raise self._broken(f"{where}/{key}" if where else key, "an array", value)
        return value

    def _text(self, owner: Mapping[str, object], key: str, where: str) -> str:
        value = owner.get(key)
        if not isinstance(value, str) or not value.strip():
            raise self._broken(f"{where}/{key}", "a non-empty text", value)
        return value

    def _sha256(self, owner: object, where: str) -> str:
        value = _field(owner, "sha256")
        if not is_sha256(value):
            raise self._broken(f"{where}/sha256", "a sha256 of 64 hex digits", value)
        return value

    def _broken(self, where: str, wanted: str, got: object) -> ConsentError:
        place = where or "the document"
        LOG.warning("the series bible %s is unreadable at %s", self._path, place)
        return ConsentError(
            f"the series bible {self._path} must hold {wanted} at {place}, got {quoted(got)}; "
            "no file under it goes up until it reads"
        )


class ConsentStop:
    """Refuses a file that a bible above it, or above the working folder, lists without consent."""

    def __init__(self, working_folder: Path) -> None:
        if not isinstance(working_folder, Path):
            raise ValueError(f"working_folder must be a Path, got {quoted(working_folder)}")
        self._working = Path(os.path.abspath(working_folder))
        # A plan names one file in several requests, and the bibles above them are the same.
        self._books: dict[Path, dict[str, Unconsented]] = {}
        self._hashes: dict[Path, str] = {}

    @classmethod
    def here(cls) -> ConsentStop:
        return cls(Path.cwd())

    def bibles_for(self, path: Path) -> tuple[Path, ...]:
        """Each bible above the file or above the working folder, nearest first, once each."""
        if not isinstance(path, Path):
            raise ValueError(f"path must be a Path, got {quoted(path)}")
        start = Path(os.path.abspath(path)).parent
        found = [*_bibles_above(start), *_bibles_above(self._working)]
        return tuple(dict.fromkeys(found))

    def problem(self, path: Path) -> str | None:
        """Why the file may not go up; None when no bible above it lists it without consent."""
        bibles = self.bibles_for(path)
        # A file that is missing or no regular file is told by the checks of the upload itself.
        if not bibles or not path.is_file():
            return None
        digest = self._hash(path)
        for bible in bibles:
            found = self._book(bible).get(digest)
            if found is not None:
                LOG.warning("%s is %s of %s without consent", path, found.what, found.person)
                return (
                    f"{clipped(str(path))} is {found.what} of {found.person} in the series "
                    f"bible {found.bible}, which {found.lacks}; nothing of "
                    f"{found.person} goes up until it does"
                )
        return None

    def _hash(self, path: Path) -> str:
        if path not in self._hashes:
            self._hashes[path] = sha256_of(path)[0]
        return self._hashes[path]

    def _book(self, bible: Path) -> dict[str, Unconsented]:
        if bible not in self._books:
            self._books[bible] = _BibleReader(bible).read()
        return self._books[bible]


def _bibles_above(folder: Path) -> list[Path]:
    return [
        each / BIBLE_PLACE for each in (folder, *folder.parents) if (each / BIBLE_PLACE).is_file()
    ]
