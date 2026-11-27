"""dvr-manifest bind, the document: the project, the shots and what a skeleton carries, as one."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from dvrkit.manifest import SCHEMA_PATH
from dvrkit.manifest_bind_inputs import Skeleton
from dvrkit.manifest_bind_io import ID_RULE, PathBook, is_valid_id, pinned_version, safe_resolve
from dvrkit.manifest_bind_project import Settled
from dvrkit.manifest_bind_shot import BuiltShot, in_schema_order
from dvrkit.manifest_bind_stems import BuiltStem
from dvrkit.report import quoted
from dvrkit.stamps import utc_stamp

LOG = logging.getLogger(__name__)

DOCUMENT_KEYS = (
    "contract_version",
    "manifest_id",
    "created_at",
    "sources",
    "film_folder",
    "version",
    "project",
    "shots",
    "stems",
    "cues",
)
SOURCE_KEYS = ("package_id", "plan_id", "ledger_ids")


@dataclass(frozen=True)
class DocumentParts:
    """What the manifest is made of, besides the clock and the contract."""

    settled: Settled
    shots: Sequence[BuiltShot]
    skeleton: Skeleton | None
    ledger_ids: tuple[str, ...]
    manifest_id: str
    stems: Sequence[BuiltStem] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.settled, Settled):
            raise ValueError(f"settled must be a Settled, got {quoted(self.settled)}")
        if not self.shots or not all(isinstance(built, BuiltShot) for built in self.shots):
            raise ValueError("shots must hold at least one BuiltShot")
        if self.skeleton is not None and not isinstance(self.skeleton, Skeleton):
            raise ValueError(f"skeleton must be a Skeleton or None, got {quoted(self.skeleton)}")
        if not isinstance(self.ledger_ids, tuple) or not all(
            isinstance(ledger_id, str) for ledger_id in self.ledger_ids
        ):
            raise ValueError(f"ledger_ids must be a tuple of text, got {quoted(self.ledger_ids)}")
        if not is_valid_id(self.manifest_id):
            raise ValueError(f"manifest_id must be {ID_RULE}, got {quoted(self.manifest_id)}")
        if not all(isinstance(built, BuiltStem) for built in self.stems):
            raise ValueError(f"stems must hold BuiltStem values only, got {quoted(self.stems)}")


def contract_version() -> str:
    """The version of the manifest contract that this plugin ships and bind writes."""
    return pinned_version(SCHEMA_PATH)


def render(document: Mapping[str, object]) -> str:
    """The text of a manifest: readable names stay readable, and the file ends with a newline."""
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def _moved(text: str, was: Path, book: PathBook) -> str:
    """A relative path as the new manifest must write it to keep pointing at the same file."""
    if Path(text).is_absolute():
        return text
    old = safe_resolve(was / text)
    # Left as written when it still lands on the same file, so a skeleton's own text survives.
    return text if old == safe_resolve(book.base / text) else book.file_text(old)


def _stem(stem: Mapping[str, object], was: Path, book: PathBook) -> dict[str, object]:
    moved = dict(stem)
    file = moved.get("file")
    if isinstance(file, str):
        moved["file"] = _moved(file, was, book)
    voice = moved.get("voice")
    alignment = voice.get("alignment_file") if isinstance(voice, Mapping) else None
    if isinstance(voice, Mapping) and isinstance(alignment, str):
        moved["voice"] = {**voice, "alignment_file": _moved(alignment, was, book)}
    return moved


def _found(stem: dict[str, object], built: BuiltStem | None) -> dict[str, object]:
    """The stem with what bind found for it laid over, or as the skeleton has it."""
    return stem if built is None else built.over(stem)


def _sources(skeleton: Skeleton | None, ledger_ids: tuple[str, ...]) -> dict[str, object]:
    sources = {} if skeleton is None else dict(skeleton.sources)
    kept = []
    # Two exports of one ledger share its id, and the schema lists an id once.
    for ledger_id in dict.fromkeys(ledger_ids):
        if is_valid_id(ledger_id):
            kept.append(ledger_id)
        else:
            LOG.warning(
                "the ledger id %s is no manifest id, so sources leaves it out", quoted(ledger_id)
            )
    if kept:
        sources["ledger_ids"] = kept
    return in_schema_order(sources, SOURCE_KEYS)


def _film_folder(skeleton: Skeleton, folder: Path) -> str | None:
    """The film folder of a skeleton as a manifest written to `folder` names it, else None."""
    named = skeleton.film_folder
    if named is None or Path(named).is_absolute():
        return named
    film = safe_resolve(safe_resolve(skeleton.path).parent / named)
    restated = Path(os.path.relpath(film, folder)).as_posix()
    LOG.info("the film folder %s of the skeleton reads %s from %s", named, restated, folder)
    return restated


def assemble(parts: DocumentParts, when: datetime) -> dict[str, object]:
    """The manifest as a dict, in the order the schema lists its sections."""
    if not isinstance(parts, DocumentParts):
        raise ValueError(f"parts must be DocumentParts, got {quoted(parts)}")
    skeleton = parts.skeleton
    document: dict[str, object] = {
        "contract_version": contract_version(),
        "manifest_id": parts.manifest_id,
        "created_at": utc_stamp(when),
    }
    sources = _sources(skeleton, parts.ledger_ids)
    if sources:
        document["sources"] = sources
    film_folder = None if skeleton is None else _film_folder(skeleton, parts.settled.book.folder)
    if film_folder is not None:
        document["film_folder"] = film_folder
    version = None if skeleton is None else skeleton.document.get("version")
    if isinstance(version, Mapping):
        document["version"] = dict(version)
    document["project"] = dict(parts.settled.project)
    document["shots"] = [dict(built.document) for built in parts.shots]
    if skeleton is not None:
        if skeleton.stems:
            was = skeleton.base
            built = {item.stem_id: item for item in parts.stems}
            document["stems"] = [
                _found(_stem(stem, was, parts.settled.book), built.get(str(stem.get("stem_id"))))
                for stem in skeleton.stems
            ]
        if skeleton.cues:
            document["cues"] = [dict(cue) for cue in skeleton.cues]
    return in_schema_order(document, DOCUMENT_KEYS)
