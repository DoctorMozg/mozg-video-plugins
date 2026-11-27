"""The licence policy for a background track and the record kept beside it: what a claim on a
video is cleared with later. By policy, a brand or monetised account takes CC0,
CC BY with credit, or a paid licence with its certificate; a personal one also takes NC."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ffkit.errors import MusicError
from ffkit.probe import Prober

LOG = logging.getLogger(__name__)

RECORD_SCHEMA = "ffkit-music-licence/1"
USES = ("commercial", "personal")
LICENCES = (
    "cc0",
    "pdm",
    "by",
    "by-sa",
    "by-nc",
    "by-nc-sa",
    "by-nd",
    "by-nc-nd",
    "paid",
    "site-licence",
)
COMMERCIAL_OK = ("cc0", "pdm", "by", "paid", "site-licence")
PERSONAL_OK = (*COMMERCIAL_OK, "by-sa", "by-nc", "by-nc-sa")
NEEDS_CREDIT = ("by", "by-sa", "by-nc", "by-nc-sa")
WHY_NOT = {
    "by-sa": "share-alike can bind the whole video",
    "by-nc": "non-commercial",
    "by-nc-sa": "non-commercial and share-alike",
}


@dataclass(frozen=True)
class TrackSource:
    provider: str
    page_url: str
    track_id: str
    title: str
    artist: str
    licence: str
    licence_version: str
    licence_url: str
    credit: str
    certificate: Path | None = None
    content_id: bool | None = None
    source_url: str = ""
    provider_id: str = ""
    listed_duration_s: float | None = None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


class MusicShelf:
    """The music folder of an edit: tracks and one `NAME.licence.json` record for each."""

    def __init__(self, folder: Path, prober: Prober) -> None:
        self._folder = folder
        self._prober = prober

    def check(self, source: TrackSource, use: str) -> None:
        """Raises with the reason when the licence does not fit the use or lacks its proof."""
        licence = source.licence
        if licence not in LICENCES:
            raise MusicError(f"unknown licence {licence!r}; one of {', '.join(LICENCES)}")
        if licence.endswith("-nd"):
            raise MusicError(
                f"licence {licence} forbids derivative works and music laid under a video is "
                f"one: it does not fit {use} use"
            )
        if licence not in (COMMERCIAL_OK if use == "commercial" else PERSONAL_OK):
            raise MusicError(
                f"licence {licence} ({WHY_NOT.get(licence, 'not cleared')}) does not fit "
                "commercial use: a monetised or brand account takes CC0, CC BY with credit, or a "
                "paid licence with its certificate"
            )
        if licence in NEEDS_CREDIT and not source.credit.strip():
            raise MusicError(f"licence {licence} needs the exact credit line: pass --credit")
        if licence == "paid" and source.certificate is None:
            raise MusicError("a paid licence needs its certificate file: pass --certificate")
        if licence == "site-licence" and not source.licence_url.strip():
            raise MusicError("a site's own licence needs its terms page: pass --licence-url")
        if source.certificate is not None and not source.certificate.is_file():
            raise MusicError(f"certificate file not found: {source.certificate}")

    def admit(self, song: Path, source: TrackSource, use: str) -> Path:
        """Copies the song into the folder (never over a file) and writes its record."""
        self.check(source, use)
        if not song.is_file():
            raise MusicError(f"song not found: {song}")
        target = self._folder / song.name
        if song.resolve() != target.resolve():
            self._vacant(target)
            self._folder.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(song, target)
        return self._write_record(target, source, use)

    def admit_bytes(self, name: str, data: bytes, source: TrackSource, use: str) -> Path:
        target = self._folder / name
        self._vacant(target)
        self._folder.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(data)
        return self._write_record(target, source, use)

    def note_use(self, record: Path, video: str, platform: str) -> None:
        """Appends one use to a record; the one field of a record that is edited in place."""
        document = self._read(record)
        document["used_in"].append(
            {"video": video, "platform": platform, "noted_utc": _now()},
        )
        scratch = record.with_name(record.name + ".part")
        scratch.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
        os.replace(scratch, record)

    @classmethod
    def listed_duration(cls, song: Path) -> float | None:
        """The length the provider listed for the track, from the record beside it, if any."""
        record = cls._record_path(song)
        if not record.is_file():
            return None
        listed = cls._read(record).get("listed_duration_s")
        return float(listed) if isinstance(listed, int | float) else None

    def _vacant(self, target: Path) -> None:
        for path in (target, self._record_path(target)):
            if path.exists():
                raise MusicError(f"{path} exists; ffkit never overwrites, rename the song")

    @staticmethod
    def _record_path(song: Path) -> Path:
        return song.with_name(f"{song.stem}.licence.json")

    @staticmethod
    def _read(record: Path) -> dict[str, Any]:
        try:
            document = json.loads(record.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise MusicError(f"licence record {record} cannot be read: {error}") from error
        if not isinstance(document, dict) or document.get("schema") != RECORD_SCHEMA:
            raise MusicError(f"{record} is not an {RECORD_SCHEMA} record")
        return document

    def _write_record(self, song: Path, source: TrackSource, use: str) -> Path:
        facts = self._prober.probe(song)
        if not facts.has_audio:
            raise MusicError(f"{song} holds no audio stream")
        certificate = source.certificate
        document: dict[str, object] = {
            "schema": RECORD_SCHEMA,
            "provider": source.provider,
            "provider_id": source.provider_id,
            "page_url": source.page_url,
            "source_url": source.source_url,
            "track_id": source.track_id,
            "listed_duration_s": source.listed_duration_s,
            "title": source.title,
            "artist": source.artist,
            "licence": {
                "id": source.licence,
                "version": source.licence_version,
                "url": source.licence_url,
            },
            "use": use,
            "credit_line": source.credit,
            "certificate": (
                {"file": certificate.name, "sha256": _sha256(certificate)} if certificate else None
            ),
            "content_id": source.content_id,
            "downloaded_utc": _now(),
            "file": {
                "name": song.name,
                "sha256": _sha256(song),
                "format": facts.container,
                "bit_rate": facts.bit_rate,
                "duration_s": facts.duration_s,
            },
            "used_in": [],
        }
        record = self._record_path(song)
        with record.open("x", encoding="utf-8") as handle:
            json.dump(document, handle, indent=2)
            handle.write("\n")
        LOG.info("%s: licence record %s (%s, %s use)", song.name, record.name, source.licence, use)
        return record


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
