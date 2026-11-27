"""`dramakit series resync`: brings the bible sha an open episode's package records up to the bible
as it stands, and says what the bible changed since."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from dramakit.atomic_write import write_text_atomically
from dramakit.cli import EXIT_OK, Command
from dramakit.series_cli import SeriesContext, add_series, bible_in
from dramakit.series_loader import SeriesBibleError, load_bible
from dramakit.series_packages import bible_sha, package_file, recorded_sha
from dramakit.series_terms import EpisodeStatus
from dramakit.series_write import HISTORY_DIR
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

# Parts whose growth is the log of writes, not canon an episode reads.
_IDENTIFIED = ("id", "number")


@dataclass(frozen=True)
class Resynced:
    package: Path
    old_sha: str
    new_sha: str
    # What the bible changed since the old sha; empty when the old bible is not in its history.
    changes: tuple[str, ...]
    in_history: bool


def resync_episode(bible_path: Path, number: int) -> Resynced:
    """Writes the current bible sha into the package of the open episode; the package is changed
    nowhere else."""
    bible = load_bible(bible_path)
    episode = bible.episode(number)
    if episode is None or episode.status is not EpisodeStatus.OPEN:
        state = "not in the bible" if episode is None else episode.status.value
        raise SeriesBibleError(
            f"e{number:02d} of {bible.series_id} is {state}; only an open episode is resynced"
        )
    package = package_file(bible_path, episode)
    if package is None:
        raise SeriesBibleError(f"e{number:02d} of {bible.series_id} has no package file to resync")
    old, new = recorded_sha(package), bible_sha(bible_path)
    if old is None:
        raise SeriesBibleError(f"{package} records no brief.series.bible_sha to bring up to date")
    if old == new:
        return Resynced(package, old, new, (), True)
    before = _kept(bible_path, old)
    changes = () if before is None else tuple(_changes(before, _decoded(bible_path)))
    document = read_json_file(package, "the package")
    series = cast(dict[str, dict[str, dict[str, object]]], document)["brief"]["series"]
    series["bible_sha"] = new
    write_text_atomically(package, json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    LOG.info("resynced e%02d of %s: %s to %s", number, bible.series_id, old[:12], new[:12])
    return Resynced(package, old, new, changes, before is not None)


def action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Bring the bible sha that the package of open episode N records (brief.series."
            "bible_sha) up to the bible as it stands, and list what the bible changed since, read "
            "from its history. Nothing but that sha changes in the package, and the bible is "
            "not written. A package already current is left alone. Exit status 0 when the "
            "package is current, 2 when the episode is not open or has no package to read."
        )
        parser.add_argument("number", type=int, help="the open episode's number")
        add_series(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        done = resync_episode(bible_in(args), args.number)
        if done.old_sha == done.new_sha:
            out.write(f"e{args.number:02d} already records the bible as it stands\n")
            return EXIT_OK
        out.write(f"e{args.number:02d}: bible_sha {done.old_sha[:12]} to {done.new_sha[:12]}\n")
        if not done.in_history:
            out.write("the bible the episode opened with is not in the history; no list\n")
        out.writelines(f"  {line}\n" for line in done.changes)
        return EXIT_OK

    return Command("resync", "bring an open episode's bible sha up to the bible", configure)


def _decoded(path: Path) -> Mapping[str, object]:
    return cast(Mapping[str, object], read_json_file(path, "the series bible"))


def _kept(bible_path: Path, sha: str) -> Mapping[str, object] | None:
    for kept in sorted((bible_path.parent / HISTORY_DIR).glob("*-bible.json")):
        if hashlib.sha256(kept.read_bytes()).hexdigest() == sha:
            return _decoded(kept)
    return None


def _changes(old: Mapping[str, object], new: Mapping[str, object]) -> Iterator[str]:
    for key in sorted(set(old) | set(new)):
        if old.get(key) == new.get(key) or key in ("contract_version",):
            continue
        before, after = old.get(key), new.get(key)
        if key == "log":
            yield f"log: {_length(after) - _length(before)} more writes"
        elif isinstance(before, dict) or isinstance(after, dict):
            yield from _changes_in(
                key,
                cast(Mapping[str, object], before or {}),
                cast(Mapping[str, object], after or {}),
            )
        else:
            yield _listed(key, before, after)


def _changes_in(place: str, old: Mapping[str, object], new: Mapping[str, object]) -> Iterator[str]:
    for key in sorted(set(old) | set(new)):
        if old.get(key) != new.get(key):
            yield _listed(f"{place}.{key}", old.get(key), new.get(key))


def _length(value: object) -> int:
    return len(value) if isinstance(value, list) else 0


def _listed(place: str, before: object, after: object) -> str:
    if not (isinstance(before or [], list) and isinstance(after or [], list)):
        return f"{place}: changed"
    old = _by_identity(cast(list[object], before or []))
    new = _by_identity(cast(list[object], after or []))
    if old is None or new is None:
        return f"{place}: changed"
    added = [name for name in new if name not in old]
    removed = [name for name in old if name not in new]
    altered = [name for name in new if name in old and new[name] != old[name]]
    parts = [
        f"{word} {', '.join(names)}"
        for word, names in (("added", added), ("removed", removed), ("changed", altered))
        if names
    ]
    return f"{place}: " + "; ".join(parts)


def _by_identity(entries: list[object]) -> dict[str, object] | None:
    found: dict[str, object] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            return None
        name = next((entry[key] for key in _IDENTIFIED if key in entry), None)
        if name is None:
            return None
        found[str(name)] = entry
    return found
