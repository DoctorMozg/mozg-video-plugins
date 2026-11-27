"""`dramakit series release` and `close`: an episode's package recorded by path and sha256, then its
series delta taken into canon on the owner's words, from the bytes that were released."""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import shlex
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from dramakit.cli import EXIT_OK, Command
from dramakit.package import (
    Asset,
    Fact,
    LoopOpened,
    Package,
    SeriesDelta,
    StateChanges,
    StateStarted,
    StorySpan,
    StoryTime,
)
from dramakit.package_loader import load_package
from dramakit.package_terms import FactKind
from dramakit.series_cli import SeriesContext, add_series, add_words, bible_in
from dramakit.series_delta_facts import lacking_subjects
from dramakit.series_library import NewPlate, file_entry
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.series_model import Bible, Episode, FileRecord
from dramakit.series_terms import Continuity, EpisodeStatus
from dramakit.series_write import Approval, write_bible

LOG = logging.getLogger(__name__)

Json = dict[str, object]
_SUBJECT_LISTS = ("cast", "places", "props")


@dataclass(frozen=True)
class Closed:
    """What the close took into canon, one line per delta entry."""

    number: int
    changes: tuple[str, ...]


def release_episode(bible_path: Path, number: int, package_path: Path, approval: Approval) -> str:
    """Records the package of an open or released episode by its path and sha256; gives the sha."""
    document = read_bible(bible_path)
    bible = bible_of(document, str(bible_path))
    episode = _episode(bible, number)
    if episode.status not in (EpisodeStatus.OPEN, EpisodeStatus.RELEASED):
        raise SeriesBibleError(
            f"e{number:02d} of {bible.series_id} is {episode.status.value}; only an open or a "
            "released episode is released"
        )
    link = load_package(package_path).brief.series
    if link is None or (link.series_id, link.episode) != (bible.series_id, number):
        named = "no series" if link is None else f"e{link.episode:02d} of {link.series_id}"
        raise SeriesBibleError(
            f"{package_path} is the package of {named}, not of e{number:02d} of {bible.series_id}"
        )
    sha = hashlib.sha256(package_path.read_bytes()).hexdigest()
    file = Path(os.path.relpath(package_path.resolve(), bible_path.parent.resolve())).as_posix()
    released = {"status": EpisodeStatus.RELEASED.value, "package": {"file": file, "sha256": sha}}
    write_bible(bible_path, _with_episode(document, number, released), approval)
    LOG.info("released e%02d of %s: %s %s", number, bible.series_id, file, sha)
    return sha


def close_episode(bible_path: Path, number: int, approval: Approval) -> Closed:
    """Takes the series delta of a released episode into canon at the story time it ends; a package
    whose bytes changed since release is refused."""
    document = read_bible(bible_path)
    bible = bible_of(document, str(bible_path))
    episode = _episode(bible, number)
    released = episode.package is not None and episode.story_time is not None
    if episode.status is not EpisodeStatus.RELEASED or not released:
        raise SeriesBibleError(
            f"e{number:02d} of {bible.series_id} is {episode.status.value}; an episode is closed "
            f"once it is released (dramakit series release {number} --package PACKAGE)"
        )
    record, span = cast(FileRecord, episode.package), cast(StorySpan, episode.story_time)
    path = bible_path.parent / record.file
    found = hashlib.sha256(path.read_bytes()).hexdigest()
    if found != record.sha256:
        raise SeriesBibleError(
            f"the package {path} changed since e{number:02d} was released: its bytes hash to "
            f"{found}, the bible records {record.sha256}; release it again first"
        )
    end = span.end
    package = load_package(path)
    delta = package.series_delta or SeriesDelta()
    taking = _Taking(document, number, _time(end), bible.format.continuity)
    taking.take(package, delta)
    taking.keep_state_plates(package, delta, path, bible_path)
    new = _with_episode(taking.document, number, {"status": EpisodeStatus.CLOSED.value})
    written = write_bible(bible_path, new, approval)
    LOG.info("closed e%02d of %s: %d changes", number, written.series_id, len(taking.changes))
    return Closed(number, tuple(taking.changes))


class _Taking:
    """The bible document as the delta changes it, each change one line."""

    def __init__(
        self, document: Mapping[str, object], number: int, at: Json, continuity: Continuity
    ) -> None:
        self.document: Json = deepcopy(dict(document))
        self.number = number
        self.at = at
        self.continuity = continuity
        self.changes: list[str] = []
        # Every package numbers its facts from f1, so a fact enters canon as e<NN>-<id>.
        self.canon_ids = {each["id"] for each in self._list("facts")}
        self.entered: dict[str, str] = {}

    def take(self, package: Package, delta: SeriesDelta) -> None:
        facts = {fact.id: fact for fact in package.script.facts}
        self._require_fact_subjects(facts, delta)
        for established in delta.facts_established:
            fact = facts[established.fact]
            if fact.kind is FactKind.COUNTER:
                raise SeriesBibleError(
                    f"the fact {fact.id} is a counter, and a package fact carries no count; "
                    "record it through a retcon with its count"
                )
            canon_id = self._canon_id(fact.id)
            entry: Json = {"id": canon_id, "subject": fact.subject}
            if fact.subject_id is not None:
                entry["subject_id"] = fact.subject_id
            entry |= {"kind": fact.kind.value, "value": fact.value, "story_time": self.at}
            self._list("facts").append({**entry, "source": "episode", "episode": self.number})
            self.changes.append(f"fact {canon_id}: {fact.value}")
        for place, superseded in enumerate(delta.facts_superseded):
            # `fact` names an earlier canon fact; only an id canon lacks is a fact of this package.
            old = superseded.fact
            if old not in self.canon_ids:
                old = self.entered.get(old, old)
            by = self._entered(f"series_delta.facts_superseded[{place}].by", superseded.by)
            self._member("facts", old)["superseded_by"] = by
            self.changes.append(f"fact {old} superseded by {by}")
        for opened in delta.loops_opened:
            self._open_loop(opened)
        for closed in delta.loops_closed:
            self._member("loops", closed.loop)["closed_in"] = self.number
            self.changes.append(f"loop {closed.loop} closed")
        for revealed in delta.secrets_revealed:
            secret = self._member("secrets", revealed.secret)
            secret.setdefault("revealed_in", self.number)
            knowers = cast(list[Json], secret["known_by"])
            known = {each["who"] for each in knowers}
            knowers += [{"who": who, "since": self.at} for who in revealed.to if who not in known]
            self.changes.append(
                f"secret {revealed.secret} revealed to the audience" + _to(revealed.to)
            )
        for place, started in enumerate(delta.states_started):
            state: Json = {"id": started.state, "from_story_time": self.at, "episode": self.number}
            if started.parent is not None:
                state["parent"] = started.parent
            if started.until is not None:
                state["until"] = _time(started.until)
            elif self.continuity is Continuity.STANDALONE:
                # The state lives in its episode; the next one starts in the initial state.
                state["until"] = _just_after(self.at)
            if started.changes is not None:
                state["changes"] = _changes(started.changes)
            if started.reason is not None:
                state["reason"] = started.reason
            subject = self._subject(started.subject, f"series_delta.states_started[{place}]")
            cast(list[Json], subject.setdefault("states", [])).append(state)
            self.changes.append(f"{started.subject} is {started.state}")
        self._settle_plates(delta)
        for place, exit_ in enumerate(delta.exits):
            self._status(exit_.subject, exit_.status.value, exit_.fact, f"exits[{place}]")
        for place, back in enumerate(delta.returns):
            self._status(back.subject, "active", back.fact, f"returns[{place}]")

    def keep_state_plates(
        self, package: Package, delta: SeriesDelta, package_path: Path, bible_path: Path
    ) -> None:
        """Records the plate each started state names as a library plate, edited from the plate of
        the parent state; a plate the library holds already, made ahead with `plates add`, stays."""
        library = cast(Json, self.document.setdefault("library", {}))
        plates = cast(list[Json], library.setdefault("plates", []))
        for started in delta.states_started:
            if started.plate is None or any(
                (each["subject"], each["state"]) == (started.subject, started.state)
                for each in plates
            ):
                continue
            asset = next(each for each in package.assets if each.id == started.plate)
            file = None if asset.file is None else package_path.parent / asset.file
            if file is None or not file.is_file():
                raise SeriesBibleError(
                    f"the plate {asset.id} of the state {started.state!r} of {started.subject} "
                    f"has no file on disk ({asset.file!r}); keep the plate before the close"
                )
            new = NewPlate(
                file=file, subject=started.subject, state=started.state, view=_view_of(asset)
            )
            parent = next(
                (
                    each["id"]
                    for each in plates
                    if started.parent is not None
                    and (each["subject"], each["state"]) == (started.subject, started.parent)
                ),
                None,
            )
            entry: Json = {
                "id": new.id,
                "subject": started.subject,
                "state": started.state,
                "view": new.view,
                **file_entry(file, bible_path),
                **({} if parent is None else {"parent_plate": parent}),
                "made_by": f"the plate {asset.id} of e{self.number:02d}",
            }
            plates.append(entry)
            kept = "reusable, never the current look" if self._is_reverted(started) else "current"
            self.changes.append(f"plate {new.id} kept in the library ({kept})")

    def _is_reverted(self, started: StateStarted) -> bool:
        return started.until is not None or self.continuity is Continuity.STANDALONE

    def _settle_plates(self, delta: SeriesDelta) -> None:
        """Takes the pending mark off the plates of the states this episode starts; a plate that
        waits for a state the delta does not start would stay a plate of no state."""
        started = {(each.subject, each.state) for each in delta.states_started}
        library = cast(Json, self.document.get("library", {}))
        for plate in cast(list[Json], library.get("plates", [])):
            if plate.get("pending_episode") != self.number:
                continue
            if (plate["subject"], plate["state"]) not in started:
                raise SeriesBibleError(
                    f"the plate {plate['id']} waits for e{self.number:02d} to start the state "
                    f"{plate['state']!r} of {plate['subject']}, and its series_delta does not"
                )
            del plate["pending_episode"]
            self.changes.append(f"plate {plate['id']} is of the state {plate['state']}")

    def _require_fact_subjects(self, facts: Mapping[str, Fact], delta: SeriesDelta) -> None:
        """Refuses before any write when an established fact names a subject the bible lacks."""
        held = {cast(str, each["id"]) for key in _SUBJECT_LISTS for each in self._list(key)}
        lacking = [
            f"series_delta.facts_established[{place}], fact {fact.id} with subject_id "
            f"{fact.subject_id!r}"
            for place, fact in lacking_subjects(facts, delta, held)
        ]
        if lacking:
            raise SeriesBibleError(
                f"the bible has no character, place or prop for {'; '.join(lacking)}. "
                + _ADD_SUBJECT.format(number=self.number)
            )

    def _canon_id(self, package_id: str) -> str:
        canon_id = f"e{self.number:02d}-{package_id}"
        if canon_id in self.canon_ids:
            raise SeriesBibleError(
                f"the fact {package_id} of e{self.number:02d} would enter canon as {canon_id}, "
                "which the bible holds already"
            )
        self.canon_ids.add(canon_id)
        self.entered[package_id] = canon_id
        return canon_id

    def _entered(self, field: str, package_id: str) -> str:
        """The canon id of the package fact `field` names; one the delta does not establish is no
        canon fact, and its id may be an earlier episode's."""
        if package_id not in self.entered:
            raise SeriesBibleError(
                f"{field} names the package fact {package_id!r}, which "
                "series_delta.facts_established does not enter into canon"
            )
        return self.entered[package_id]

    def _status(self, subject: str, status: str, fact: str | None, where: str) -> None:
        entry: Json = {"status": status, "from_story_time": self.at, "episode": self.number}
        if fact is not None:
            entry["fact"] = self._entered(f"series_delta.{where}.fact", fact)
        target = self._subject(subject, f"series_delta.{where}")
        cast(list[Json], target.setdefault("status", [])).append(entry)
        self.changes.append(f"{subject} is {status}")

    def _open_loop(self, opened: LoopOpened) -> None:
        window = {"first": opened.window.first, "last": opened.window.last}
        loop: Json = {"id": opened.loop, "text": opened.text, "weight": opened.weight.value}
        loop |= {"opened_in": self.number, "window": window}
        known = next((each for each in self._list("loops") if each["id"] == opened.loop), None)
        if known is None:
            self._list("loops").append(loop)
            self.changes.append(f"loop {opened.loop} opened")
            return
        # A window plan may declare the loop this episode opens; the delta's words then win.
        if known.get("opened_in") != self.number or "closed_in" in known:
            raise SeriesBibleError(
                f"series_delta.loops_opened names loop {opened.loop}, which the bible already "
                f"holds from episode {known.get('opened_in')}; give the new loop another id"
            )
        known.update(loop)
        self.changes.append(f"loop {opened.loop} opened as the bible planned it")

    def _list(self, key: str) -> list[Json]:
        return cast(list[Json], self.document.setdefault(key, []))

    def _member(self, key: str, member_id: str) -> Json:
        return _find(self._list(key), member_id, f"the bible has no {key[:-1]} {member_id!r}")

    def _subject(self, subject_id: str, where: str) -> Json:
        subjects = [each for key in _SUBJECT_LISTS for each in self._list(key)]
        return _find(subjects, subject_id, _no_subject(subject_id, where, self.number))


def release_action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Release episode N: record its package by the path from the bible's folder and the "
            "sha256 of its bytes, which close reads back. The package must load and name this "
            "series and episode in brief.series. An open or released episode is released; a "
            "planned or closed one is refused. Exit status 0 when it is recorded, 2 when not."
        )
        parser.add_argument("number", type=int, help="the episode's number in the release order")
        parser.add_argument("--package", required=True, help="the episode's production package")
        add_words(parser)
        add_series(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        typed = ["dramakit", "series", "release", str(args.number), "--package", args.package]
        approval = Approval(command=shlex.join(typed), words=args.words, at=context.now())
        sha = release_episode(bible_in(args), args.number, Path(args.package), approval)
        out.write(f"released e{args.number:02d}: {args.package} {sha}\n")
        return EXIT_OK

    return Command("release", "record the package of an episode by its path and sha256", configure)


def close_action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Close episode N: take the series_delta of its released package into canon on the "
            "owner's words. Facts, loops, secrets, states and exits or returns are recorded at "
            "the story time the episode ends; the plate a started state names joins the library, "
            "and in a standalone series the state ends with the episode. An episode not "
            "released, or a package whose bytes changed since its release, is refused. Exit "
            "status 0 when it is closed, 2 when not."
        )
        parser.add_argument("number", type=int, help="the episode's number in the release order")
        add_words(parser)
        add_series(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        command = shlex.join(["dramakit", "series", "close", str(args.number)])
        approval = Approval(command=command, words=args.words, at=context.now())
        closed = close_episode(bible_in(args), args.number, approval)
        lines = [f"closed e{closed.number:02d}"] + [f"  {each}" for each in closed.changes]
        out.write("\n".join(lines) + "\n")
        return EXIT_OK

    return Command("close", "take an episode's series delta into canon", configure)


def _episode(bible: Bible, number: int) -> Episode:
    episode = bible.episode(number)
    if episode is None:
        raise SeriesBibleError(f"{bible.series_id} has no episode {number}")
    return episode


_ADD_SUBJECT = (
    "Add it to cast, places or props of the bible with "
    '`dramakit series edit --from DRAFT --words "..." --series SERIES` (an episode-only '
    "character is cast as a series character; the draft entry holds id, name and spec, with no "
    "states, which a close writes), then close again; the package stays as released"
)


def _no_subject(subject_id: str, where: str, number: int) -> str:
    return (
        f"the bible has no character, place or prop {subject_id!r}, which {where} of "
        f"e{number:02d} names. " + _ADD_SUBJECT
    )


def _with_episode(
    document: Mapping[str, object], number: int, changes: Mapping[str, object]
) -> Json:
    episodes = cast(list[Json], document["episodes"])
    changed = [{**each, **changes} if each["number"] == number else each for each in episodes]
    return {**document, "episodes": changed}


def _find(members: list[Json], member_id: str, missing: str) -> Json:
    found = next((each for each in members if each["id"] == member_id), None)
    if found is None:
        raise SeriesBibleError(missing)
    return found


def _time(moment: StoryTime) -> Json:
    return {"day": moment.day} if moment.order == 0 else {"day": moment.day, "order": moment.order}


def _changes(changes: StateChanges) -> Json:
    parts = {
        "outfit": changes.outfit,
        "hair": changes.hair,
        "base_expression": changes.base_expression,
        "build": changes.build,
        "marks": changes.marks,
        "condition": changes.condition,
        "drops": list(changes.drops),
    }
    return {key: value for key, value in parts.items() if value}


def _view_of(asset: Asset) -> str:
    return "full" if asset.view is None else asset.view.value


def _just_after(moment: Json) -> Json:
    order = cast(int, moment.get("order", 0))
    return {"day": moment["day"], "order": order + 1}


def _to(who: tuple[str, ...]) -> str:
    return f" and to {', '.join(who)}" if who else ""
