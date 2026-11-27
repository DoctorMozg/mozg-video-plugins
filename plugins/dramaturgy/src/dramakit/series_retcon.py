"""`dramakit series retcon`: a change to canon that already happened. `propose` writes what the
owner's draft would add and supersede and which episodes it reaches; `record` takes it into the
bible on the owner's words and runs the canon checks of those episodes before and after."""

from __future__ import annotations

import argparse
import logging
import shlex
from collections.abc import Iterator, Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, TextIO, cast

from dramakit.atomic_write import write_text_atomically
from dramakit.check_canon import EVALUATORS
from dramakit.check_cli import read_script_file
from dramakit.cli import EXIT_OK, Command
from dramakit.errors import DramaError
from dramakit.list_words import and_list
from dramakit.package import Package, StoryTime
from dramakit.package_loader import load_package
from dramakit.rules import CANON_AREA
from dramakit.series_cli import SeriesContext, add_series, add_words, bible_in
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.series_model import Bible, CanonFact, Episode
from dramakit.series_packages import PACKAGE_FILE
from dramakit.series_subject import read_canon
from dramakit.series_terms import EpisodeStatus
from dramakit.series_write import Approval, bible_text, write_bible
from dramakit.sources import Sources, shipped_sources
from dramakit.strict_json import read_json_file
from dramakit.subject import Subject, Unavailable

LOG = logging.getLogger(__name__)

PROPOSAL_FILE: Final = "retcon.json"
PROPOSE: Final = "propose"
RECORD: Final = "record"
_DRAFT_KEYS: Final = ("id", "reason", "from_story_time", "facts", "supersedes")
_OPEN_OR_LATER: Final = (EpisodeStatus.OPEN, EpisodeStatus.RELEASED, EpisodeStatus.CLOSED)

Json = dict[str, object]
Finding = tuple[str, str, str]


@dataclass(frozen=True)
class Affected:
    """An episode a retcon reaches: from its story time on, one that names a superseded fact's
    subject or established the fact."""

    number: int
    package: Path
    why: str


@dataclass(frozen=True)
class Proposed:
    path: Path
    retcon_id: str
    adds: tuple[CanonFact, ...]
    supersedes: tuple[tuple[str, str], ...]
    affected: tuple[Affected, ...]


def proposal_path(bible_path: Path) -> Path:
    return bible_path.parent / PROPOSAL_FILE


def propose_retcon(bible_path: Path, draft: object, now: datetime) -> Proposed:
    """Writes the proposal for the draft, replacing an earlier one; canon is untouched. A draft
    that would not hold together in the bible is refused."""
    if not isinstance(draft, dict):
        raise SeriesBibleError("the draft retcon is not a JSON object")
    unknown = sorted(set(draft) - set(_DRAFT_KEYS))
    if unknown:
        raise SeriesBibleError(
            f"the draft retcon holds {', '.join(unknown)}; it holds {', '.join(_DRAFT_KEYS)}"
        )
    document = read_bible(bible_path)
    bible = bible_of(document, str(bible_path))
    retcon_id = _required_text(draft, "id")
    proposal = _proposal(draft, retcon_id, bible)
    # The placeholder entry stands for the write that will record it, so the contract can check it.
    placed = _applied(document, proposal, [], len(cast(list[object], document["log"])) + 1)
    stand_in = Approval(command="dramakit series retcon record", words="the retcon", at=now)
    placed["log"] = [*cast(list[object], document["log"]), stand_in.entry()]
    ahead = bible_of(placed, f"{bible_path} with the retcon {retcon_id}")
    affected = _affected(
        bible, bible_path, ahead.retcons[-1].from_story_time, _superseded(ahead, proposal)
    )
    path = proposal_path(bible_path)
    stored = {**proposal, "episodes": [each.number for each in affected], "recorded": False}
    write_text_atomically(path, bible_text(stored))
    LOG.info("proposed the retcon %s for %s in %s", retcon_id, bible.series_id, path)
    adds = tuple(ahead.facts_by_id[cast(str, each["id"])] for each in _facts(proposal))
    pairs = tuple((cast(str, each["fact"]), cast(str, each["by"])) for each in _pairs(proposal))
    return Proposed(path, retcon_id, adds, pairs, tuple(affected))


def record_retcon(bible_path: Path, approval: Approval, sources: Sources) -> tuple[str, list[str]]:
    """Takes the proposed retcon into the bible and gives its id and one line for each canon
    finding that changed in an episode it reaches, checked before and after the write."""
    path = proposal_path(bible_path)
    if not path.exists():
        raise SeriesBibleError(f"no retcon is proposed in {path.parent}; propose one first")
    stored = cast(Json, read_json_file(path, "the retcon proposal"))
    if stored["recorded"]:
        raise SeriesBibleError(f"the retcon {stored['id']} is recorded already")
    document = read_bible(bible_path)
    bible = bible_of(document, str(bible_path))
    proposal = {key: stored[key] for key in _DRAFT_KEYS}
    now_log = len(cast(list[object], document["log"])) + 1
    probe = _applied(document, proposal, [], now_log)
    probe["log"] = [*cast(list[object], document["log"]), approval.entry()]
    ahead = bible_of(probe, f"{bible_path} with the retcon {proposal['id']}")
    affected = _affected(
        bible, bible_path, ahead.retcons[-1].from_story_time, _superseded(ahead, proposal)
    )
    before = {each.number: _findings(each.package, sources) for each in affected}
    new = _applied(document, proposal, [each.number for each in affected], now_log)
    write_bible(bible_path, new, approval)
    write_text_atomically(path, bible_text({**stored, "recorded": True}))
    lines = [
        line
        for each in affected
        for line in _verdict(each.number, before[each.number], _findings(each.package, sources))
    ]
    LOG.info("recorded the retcon %s: %d episodes rechecked", proposal["id"], len(affected))
    return cast(str, proposal["id"]), lines


def action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="retcon_action", required=True, metavar="action")
        proposing = actions.add_parser(
            PROPOSE,
            help="write what a retcon would change",
            description=(
                f"Write series/{PROPOSAL_FILE} from DRAFT, a JSON object with id, reason, "
                "from_story_time, facts (the facts it adds) and supersedes (each a fact and the "
                "added fact that replaces it, as {fact, by}), and list the episodes it reaches: "
                "from that story time on, those that name a superseded fact's subject. Canon is "
                "untouched. Exit status 0 when the proposal is written, 2 when it cannot be."
            ),
        )
        proposing.add_argument("--from", dest="draft", required=True, help="the draft, a JSON file")
        add_series(proposing)
        proposing.set_defaults(handler=handle_propose)
        recording = actions.add_parser(
            RECORD,
            help="take the proposed retcon into canon",
            description=(
                "Take the proposed retcon into the bible on the owner's words: its facts join "
                "canon naming the retcon, the facts it supersedes stand down from its story "
                "time, and the canon checks of each episode it reaches run before and after, "
                "printing what now passes or fails. Exit status 0 when it is recorded, 2 when "
                "it cannot be."
            ),
        )
        add_words(recording)
        add_series(recording)
        recording.set_defaults(handler=handle_record)

    def handle_propose(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        draft = read_json_file(Path(args.draft), "the draft retcon")
        out.write("\n".join(_lines(propose_retcon(bible_in(args), draft, context.now()))) + "\n")
        return EXIT_OK

    def handle_record(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        command = shlex.join(["dramakit", "series", "retcon", RECORD])
        approval = Approval(command=command, words=args.words, at=context.now())
        retcon_id, lines = record_retcon(bible_in(args), approval, shipped_sources())
        out.write("\n".join([f"recorded the retcon {retcon_id}", *lines]) + "\n")
        return EXIT_OK

    return Command(
        "retcon", "propose a change to canon that already happened, then record it", configure
    )


def _proposal(draft: Mapping[str, object], retcon_id: str, bible: Bible) -> Json:
    facts = []
    for entry in cast(list[Json], draft.get("facts", [])):
        facts.append(
            {
                **entry,
                "story_time": draft.get("from_story_time"),
                "source": "retcon",
                "retcon": retcon_id,
            }
        )
    added = {cast(str, each.get("id")) for each in facts}
    clashing = sorted(added & set(bible.facts_by_id))
    if clashing:
        raise SeriesBibleError(
            f"the bible holds the fact {clashing[0]} already; a retcon adds new ids"
        )
    if any(each.id == retcon_id for each in bible.retcons):
        raise SeriesBibleError(f"the bible holds the retcon {retcon_id} already")
    for pair in cast(list[Json], draft.get("supersedes", [])):
        held = bible.facts_by_id.get(cast(str, pair.get("fact")))
        if held is None:
            raise SeriesBibleError(f"the bible has no fact {pair.get('fact')!r} to supersede")
        if held.superseded_by is not None:
            raise SeriesBibleError(
                f"the fact {held.id} is superseded already by {held.superseded_by}"
            )
        if pair.get("by") not in added:
            raise SeriesBibleError(
                f"the fact {held.id} is to be superseded by {pair.get('by')!r}, "
                "which the retcon does not add"
            )
    return {
        "id": retcon_id,
        "reason": _required_text(draft, "reason"),
        "from_story_time": draft.get("from_story_time"),
        "facts": facts,
        "supersedes": draft.get("supersedes", []),
    }


def _applied(
    document: Mapping[str, object], proposal: Mapping[str, object], episodes: list[int], log: int
) -> Json:
    facts = deepcopy(cast(list[Json], document.get("facts", [])))
    for pair in _pairs(proposal):
        next(each for each in facts if each["id"] == pair["fact"])["superseded_by"] = pair["by"]
    entry = {
        "id": proposal["id"],
        "log": log,
        "reason": proposal["reason"],
        "from_story_time": proposal["from_story_time"],
        "episodes": episodes,
    }
    retcons = [*cast(list[object], document.get("retcons", [])), entry]
    return {**document, "facts": [*facts, *deepcopy(_facts(proposal))], "retcons": retcons}


def _facts(proposal: Mapping[str, object]) -> list[Json]:
    return cast(list[Json], proposal["facts"])


def _pairs(proposal: Mapping[str, object]) -> list[Json]:
    return cast(list[Json], proposal["supersedes"])


def _superseded(ahead: Bible, proposal: Mapping[str, object]) -> list[CanonFact]:
    return [ahead.facts_by_id[cast(str, each["fact"])] for each in _pairs(proposal)]


def _required_text(draft: Mapping[str, object], key: str) -> str:
    value = draft.get(key)
    if not isinstance(value, str) or not value.strip():
        raise SeriesBibleError(f"the draft retcon needs a {key}, a line of text")
    return value


def _affected(
    bible: Bible, bible_path: Path, since: StoryTime, superseded: list[CanonFact]
) -> list[Affected]:
    subjects = {each.subject_id for each in superseded if each.subject_id}
    found = []
    for episode in bible.episodes:
        path = _package_of(episode, bible_path)
        if path is None or episode.story_time is None or episode.story_time.end < since:
            continue
        established = [each.id for each in superseded if each.episode == episode.number]
        if established:
            found.append(Affected(episode.number, path, f"established {and_list(established)}"))
            continue
        try:
            named = sorted(subjects & _named(load_package(path)))
        except DramaError as error:
            found.append(Affected(episode.number, path, f"its package is not read: {error}"))
            continue
        if named:
            found.append(Affected(episode.number, path, f"names {and_list(named)}"))
    return found


def _package_of(episode: Episode, bible_path: Path) -> Path | None:
    if episode.status not in _OPEN_OR_LATER:
        return None
    if episode.package is not None:
        return bible_path.parent / episode.package.file
    opened = bible_path.parent / cast(str, episode.folder) / PACKAGE_FILE
    return opened if opened.exists() else None


def _named(package: Package) -> set[str]:
    ids = {each.id for each in package.characters}
    ids |= {each.id for each in package.locations} | {each.id for each in package.props}
    return ids | {each.subject_id for each in package.script.facts if each.subject_id}


def _findings(package_file: Path, sources: Sources) -> list[Finding] | str:
    """The scripted canon findings of the episode as the bible stands, or why none can be read."""
    try:
        package = load_package(package_file)
        script, _ = read_script_file(package_file, package)
        canon = read_canon(package_file, package.brief)
    except DramaError as error:
        return f"not checked: {error}"
    subject = Subject(package, script, sources.catalog(), canon=canon)
    found: list[Finding] = []
    for rule in sources.registry().rules:
        if rule.area != CANON_AREA or not rule.runnable:
            continue
        try:
            issues = EVALUATORS[rule.check](subject)
        except Unavailable as reason:
            LOG.debug("%s does not apply: %s", rule.id, reason)
            continue
        found += [(rule.id, issue.path, issue.message) for issue in issues]
    return found


def _verdict(number: int, before: list[Finding] | str, after: list[Finding] | str) -> Iterator[str]:
    name = f"e{number:02d}"
    if isinstance(before, str) or isinstance(after, str):
        yield f"{name}: {before if isinstance(before, str) else after}"
        return
    kept = {(rule, path) for rule, path, _ in after}
    went = {(rule, path) for rule, path, _ in before}
    for rule, path, message in before:
        if (rule, path) not in kept:
            yield f"{name}: {rule} now passes (it failed at {path}: {message})"
    for rule, path, message in after:
        state = "still fails" if (rule, path) in went else "now fails"
        yield f"{name}: {rule} {state} at {path}: {message}"
    if not before and not after:
        yield f"{name}: passes the canon checks"


def _lines(proposed: Proposed) -> Iterator[str]:
    yield f"proposed the retcon {proposed.retcon_id}: {proposed.path}"
    for fact in proposed.adds:
        yield f"  adds fact {fact.id}: {fact.value}"
    for fact_id, by in proposed.supersedes:
        yield f"  supersedes fact {fact_id} by {by}"
    if not proposed.affected:
        yield "  reaches no episode"
    for each in proposed.affected:
        yield f"  reaches e{each.number:02d}: {each.why}"
