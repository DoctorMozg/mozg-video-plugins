"""Small readers of the documents and files the chain tests look at."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .workshop import Json


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stem_of(manifest: Json, stem_id: str) -> Json:
    """The stem of a manifest by its id; a stem that is not there is an error of the test."""
    stems: list[Json] = [each for each in manifest["stems"] if each["stem_id"] == stem_id]
    if len(stems) != 1:
        raise LookupError(f"{len(stems)} stems have the id {stem_id!r}")
    return stems[0]


def finding_codes(plan: Json, level: str) -> list[str]:
    """The codes of the findings of a conform plan at one level, in the order the plan has them."""
    return [each["code"] for each in plan["findings"] if each["level"] == level]


def media_of(plan: Json, key: str) -> Json:
    """The file a conform plan uses under a media key such as `shot:s02` or `stem:cue_bed`."""
    found: list[Json] = [each for each in plan["media"] if each["key"] == key]
    if len(found) != 1:
        raise LookupError(f"{len(found)} media have the key {key!r}")
    return found[0]


def request_of(plan: Json, request_id: str) -> Json:
    """The request of a generation plan by its id; a request that is not there is an error."""
    found: list[Json] = [each for each in plan["requests"] if each["id"] == request_id]
    if len(found) != 1:
        raise LookupError(f"{len(found)} requests have the id {request_id!r}")
    return found[0]


def row_of(document: Json, shot_id: str) -> Json:
    """The row of a manifest or skeleton by its shot id."""
    rows: list[Json] = [each for each in document["shots"] if each["shot_id"] == shot_id]
    if len(rows) != 1:
        raise LookupError(f"{len(rows)} shots have the id {shot_id!r}")
    return rows[0]


def insert_of(plan: Json, shot_id: str) -> Json:
    """The insert of a conform plan by its shot id."""
    found: list[Json] = [each for each in plan["inserts"] if each["shot_id"] == shot_id]
    if len(found) != 1:
        raise LookupError(f"{len(found)} inserts have the id {shot_id!r}")
    return found[0]
