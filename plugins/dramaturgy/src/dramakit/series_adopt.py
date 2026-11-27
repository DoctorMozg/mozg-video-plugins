"""`dramakit series adopt`: a finished package proposed as an episode of a series. Its cast, places,
props, plates and facts wait in a proposal beside the bible, and each group enters canon only when
the owner confirms it."""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import shlex
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, TextIO, cast

from dramakit.atomic_write import write_text_atomically
from dramakit.cli import EXIT_OK, Command
from dramakit.contract_schema import bundled_contract
from dramakit.cut_manifest import read_cut
from dramakit.footage_files import Unhashable, digest_of
from dramakit.package import Asset, Package, StoryTime
from dramakit.package_loader import read_document, read_package
from dramakit.package_terms import FactKind, Provision
from dramakit.series_canon import CanonIndex
from dramakit.series_cli import SeriesContext, add_series, bible_in
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.series_model import Bible, Episode
from dramakit.series_terms import EpisodeStatus
from dramakit.series_write import Approval, bible_text, write_bible
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

PROPOSAL_FILE: Final = "adoption.json"
CONFIRM: Final = "confirm"
BASE_STATE: Final = "base"
# The order a proposal lists its groups in; plates and facts name the subjects of the three before.
GROUPS: Final = ("episode", "cast", "places", "props", "plates", "facts")
_SUBJECT_LISTS: Final = (("cast", "characters"), ("places", "locations"), ("props", "props"))
_LEDGER: Final = "generation-ledger"

Entry = dict[str, object]


@dataclass(frozen=True, kw_only=True)
class Adoption:
    """What to adopt: the package, the story day and episode it takes, and the files beside it."""

    package: Path
    day: int
    episode: int | None = None
    ledger: Path | None = None
    cut: Path | None = None


@dataclass(frozen=True, kw_only=True)
class Proposal:
    path: Path
    package_id: str
    episode: int
    groups: Mapping[str, Sequence[Entry]]
    left_out: tuple[str, ...]


@dataclass
class _Gathered:
    groups: dict[str, list[Entry]] = field(default_factory=dict)
    left_out: list[str] = field(default_factory=list)


def proposal_path(bible_path: Path) -> Path:
    return bible_path.parent / PROPOSAL_FILE


def propose(bible_path: Path, adoption: Adoption) -> Proposal:
    """Writes the proposal for adopting the package, replacing an earlier one; canon is untouched.
    A proposal whose groups would not hold together in the bible is refused."""
    document = read_bible(bible_path)
    bible = bible_of(document, str(bible_path))
    raw = read_document(adoption.package)
    package = read_package(raw, str(adoption.package))
    number = adoption.episode
    if number is None:
        number = max((each.number for each in bible.episodes), default=0) + 1
    known = bible.episode(number)
    if known is not None and known.status is not EpisodeStatus.PLANNED:
        raise SeriesBibleError(
            f"episode {number} of {bible.series_id} is {known.status.value} already; "
            "adopt the package as another episode"
        )
    gathered = _Gathered()
    folder = bible_path.parent
    gathered.groups["episode"] = [_episode(adoption, package, number, known, folder)]
    for group, key in _SUBJECT_LISTS:
        # The package reader has checked the shape of each list the bible's subjects share.
        listed = cast(Mapping[str, list[Entry]], raw).get(key, [])
        gathered.groups[group] = list(_subjects(listed, bible, adoption, number, gathered))
    new_subjects = {
        cast(str, each["id"]) for group, _ in _SUBJECT_LISTS for each in gathered.groups[group]
    }
    gathered.groups["plates"] = list(
        _plates(package, adoption, bible, new_subjects, folder, gathered)
    )
    gathered.groups["facts"] = _facts(package, adoption, bible, new_subjects, number, gathered)
    groups = {name: entries for name, entries in gathered.groups.items() if entries}
    everything = _with_groups(document, groups)
    bible_of(everything, f"{bible_path} with the whole adoption of {package.package_id}")
    path = proposal_path(bible_path)
    proposal = {
        "package_id": package.package_id,
        "package": _relative(adoption.package, folder),
        "episode": number,
        "day": adoption.day,
        "groups": groups,
        "left_out": gathered.left_out,
        "confirmed": [],
    }
    write_text_atomically(path, bible_text(proposal))
    LOG.info("proposed %s as e%02d of %s in %s", package.package_id, number, bible.series_id, path)
    return Proposal(
        path=path,
        package_id=package.package_id,
        episode=number,
        groups=groups,
        left_out=tuple(gathered.left_out),
    )


def confirm(bible_path: Path, group: str, approval: Approval) -> Bible:
    """Moves one group of the proposal into canon on the owner's words and marks it confirmed."""
    path = proposal_path(bible_path)
    if not path.is_file():
        raise SeriesBibleError(
            f"there is no adoption proposal at {path}; write one with dramakit series adopt PACKAGE"
        )
    proposal = read_json_file(path, "the adoption proposal")
    if not isinstance(proposal, dict) or not isinstance(proposal.get("groups"), dict):
        raise SeriesBibleError(f"the adoption proposal {path} has no groups")
    groups = cast(dict[str, list[Entry]], proposal["groups"])
    confirmed = cast(list[str], proposal.get("confirmed", []))
    if group in confirmed:
        raise SeriesBibleError(f"the {group} of the adoption are in canon already")
    if group not in groups:
        raise SeriesBibleError(f"the adoption proposes no {group}; it proposes {', '.join(groups)}")
    document = read_bible(bible_path)
    bible = bible_of(document, str(bible_path))
    waiting = sorted(set(_named_subjects(group, groups[group])) - set(bible.subjects))
    if waiting:
        raise SeriesBibleError(
            f"the {group} name {', '.join(waiting)}, not in canon yet; confirm the group that "
            "holds them first"
        )
    written = write_bible(bible_path, _with_groups(document, {group: groups[group]}), approval)
    write_text_atomically(path, bible_text({**proposal, "confirmed": [*confirmed, group]}))
    LOG.info("confirmed the %s of the adoption into %s", group, written.series_id)
    return written


def action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "Adopt a finished package as an episode: `adopt PACKAGE --day D` writes "
            f"series/{PROPOSAL_FILE} with the episode and the package's cast, places, props, "
            "plates (its own files, and with --ledger the files of its generated assets) and "
            "story facts (with --cut only those of beats that play in the cut), and changes no "
            "canon. `adopt confirm --group G --words W` then moves one group into canon. A "
            "subject, plate or fact whose id canon already holds is left out and listed. Exit "
            "status 0 when the proposal or the group is written, 2 when it cannot be."
        )
        parser.add_argument(
            "package", metavar="PACKAGE", help=f"the package file to adopt, or {CONFIRM}"
        )
        parser.add_argument("--day", type=int, help="the story day the episode takes")
        parser.add_argument(
            "--episode",
            type=int,
            help="its number in the release order (default: after the last in the bible)",
        )
        parser.add_argument("--ledger", help="the ledger export of the package's plan")
        parser.add_argument("--cut", help="the bound manifest of the package's cut")
        parser.add_argument("--group", choices=GROUPS, help="with confirm: the group to move")
        parser.add_argument("--words", help="with confirm: the owner's words, quoted as said")
        add_series(parser)
        parser.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        if args.package == CONFIRM:
            return _handle_confirm(args, out, context)
        if args.group is not None or args.words is not None:
            raise SeriesBibleError("--group and --words go with adopt confirm")
        if args.day is None:
            raise SeriesBibleError("adopt PACKAGE needs --day, the story day the episode takes")
        adoption = Adoption(
            package=Path(args.package),
            day=args.day,
            episode=args.episode,
            ledger=None if args.ledger is None else Path(args.ledger),
            cut=None if args.cut is None else Path(args.cut),
        )
        out.write("\n".join(_lines(propose(bible_in(args), adoption))) + "\n")
        return EXIT_OK

    return Command(
        "adopt",
        "propose a finished package as an episode, then confirm it group by group",
        configure,
    )


def _handle_confirm(args: argparse.Namespace, out: TextIO, context: SeriesContext) -> int:
    given = [name for name in ("day", "episode", "ledger", "cut") if getattr(args, name)]
    if given:
        raise SeriesBibleError(f"adopt confirm takes --group and --words, not --{given[0]}")
    if args.group is None or args.words is None:
        raise SeriesBibleError("adopt confirm needs --group and the owner's --words")
    command = shlex.join(["dramakit", "series", "adopt", CONFIRM, "--group", args.group])
    approval = Approval(command=command, words=args.words, at=context.now())
    written = confirm(bible_in(args), args.group, approval)
    out.write(f"confirmed the {args.group} into the canon of {written.series_id}\n")
    return EXIT_OK


def _episode(
    adoption: Adoption, package: Package, number: int, known: Episode | None, folder: Path
) -> Entry:
    film = adoption.package.parent / (package.brief.film_folder or ".")
    moment = {"day": adoption.day}
    title = None if known is None else known.title
    return {
        "number": number,
        **({} if title is None else {"title": title}),
        "status": EpisodeStatus.CLOSED.value,
        "story_time": {"start": moment, "end": moment},
        "folder": _relative(film, folder),
        "package": {
            "file": _relative(adoption.package, folder),
            "sha256": hashlib.sha256(adoption.package.read_bytes()).hexdigest(),
        },
    }


def _subjects(
    listed: Sequence[Entry], bible: Bible, adoption: Adoption, number: int, gathered: _Gathered
) -> Iterator[Entry]:
    for entry in listed:
        subject_id = cast(str, entry["id"])
        if subject_id in bible.subjects:
            gathered.left_out.append(f"{subject_id}: canon has it already, as it stands")
            continue
        yield {
            **entry,
            "states": [
                {
                    "id": BASE_STATE,
                    "from_story_time": {"day": adoption.day},
                    "episode": number,
                    "reason": "As adopted with its package.",
                }
            ],
        }


def _plates(
    package: Package,
    adoption: Adoption,
    bible: Bible,
    new_subjects: set[str],
    folder: Path,
    gathered: _Gathered,
) -> Iterator[Entry]:
    files = {**_ledger_files(adoption.ledger, package), **_own_files(package, adoption.package)}
    index = CanonIndex(bible)
    taken = {plate.id for plate in bible.library.plates}
    for asset in package.assets:
        if asset.id not in files:
            continue
        path, recorded = files[asset.id]
        state = _state_of(asset, new_subjects, bible, index, adoption.day)
        try:
            sha256 = digest_of(path)
        except Unhashable as unhashable:
            gathered.left_out.append(f"plate {asset.id}: the file {unhashable}")
            continue
        problem = _plate_problem(asset, state, taken, sha256, recorded)
        if problem is not None:
            gathered.left_out.append(f"plate {asset.id}: {problem}")
            continue
        yield {
            "id": asset.id,
            "subject": asset.subject_id,
            "state": state,
            "view": asset.view.value if asset.view is not None else asset.kind,
            "file": _relative(path, folder),
            "sha256": sha256,
            **({} if asset.place_view is None else {"place_view": asset.place_view.as_json()}),
            "made_by": f"package {package.package_id}, asset {asset.id}",
        }


def _state_of(
    asset: Asset, new_subjects: set[str], bible: Bible, index: CanonIndex, day: int
) -> str | None:
    subject = asset.subject_id
    if subject is None:
        return None
    if subject in new_subjects:
        return BASE_STATE
    if subject not in bible.subjects:
        return None
    state = index.state_of(subject, StoryTime(day=day))
    return None if state is None else state.id


def _plate_problem(
    asset: Asset, state: str | None, taken: set[str], sha256: str, recorded: str | None
) -> str | None:
    if asset.subject_id is None:
        return "it shows no character, place or prop"
    if state is None:
        return f"{asset.subject_id} has no state in canon on that day to show"
    if asset.id in taken:
        return "the library has a plate with this id already"
    if recorded is not None and sha256 != recorded:
        return "its file has changed since the ledger recorded it"
    return None


def _own_files(package: Package, package_file: Path) -> dict[str, tuple[Path, str | None]]:
    supplied = (Provision.USER, Provision.LIBRARY)
    return {
        asset.id: (package_file.parent / asset.file, None)
        for asset in package.assets
        if asset.source in supplied and asset.file is not None
    }


def _ledger_files(ledger: Path | None, package: Package) -> dict[str, tuple[Path, str | None]]:
    """The file of each generated asset that the export holds, the last one not judged a redo."""
    if ledger is None:
        return {}
    document = read_json_file(ledger, "the ledger export")
    breaks = bundled_contract(_LEDGER).validate(document)
    if breaks:
        raise SeriesBibleError(
            f"the ledger export {ledger} breaks the {_LEDGER} contract: "
            f"{breaks[0].path or '$'} {breaks[0].message}"
        )
    wanted = {asset.id for asset in package.assets}
    found: dict[str, tuple[Path, str | None]] = {}
    # The contract holds the shape of every member read below.
    for entry in cast(list[Entry], cast(Entry, document)["entries"]):
        links = cast(Entry, entry.get("links", {}))
        asset_id = links.get("asset_id")
        if entry["state"] != "verified" or asset_id not in wanted:
            continue
        for file in cast(list[Entry], entry.get("files", [])):
            review = cast(Entry, file.get("review", {}))
            # A crop or another file made from the plate is not the plate the series keeps.
            if review.get("verdict") != "redo" and "derived_from" not in file:
                path = Path(cast(str, file["path"]))
                where = path if path.is_absolute() else ledger.parent / path
                found[asset_id] = (where, cast(str, file["sha256"]))
    return found


def _facts(
    package: Package,
    adoption: Adoption,
    bible: Bible,
    new_subjects: set[str],
    number: int,
    gathered: _Gathered,
) -> list[Entry]:
    playing = None if adoption.cut is None else _beats_in_cut(package, adoption.cut)
    known = set(bible.subjects) | new_subjects
    adopted = []
    for fact in package.script.facts:
        if playing is not None and fact.beat_id not in playing:
            problem = f"its beat {fact.beat_id} plays no shot in the cut"
        elif fact.kind is FactKind.COUNTER:
            problem = "a counter needs its count, which a package does not hold"
        elif fact.id in bible.facts_by_id:
            problem = "canon has a fact with this id already"
        elif fact.subject_id is not None and fact.subject_id not in known:
            problem = f"{fact.subject_id} is no character, place or prop of the series"
        else:
            adopted.append(fact)
            continue
        gathered.left_out.append(f"fact {fact.id}: {problem}")
    ids = {fact.id for fact in adopted}
    return [
        {
            "id": fact.id,
            "subject": fact.subject,
            **({} if fact.subject_id is None else {"subject_id": fact.subject_id}),
            "kind": fact.kind.value,
            "value": fact.value,
            "story_time": {"day": adoption.day},
            "source": "episode",
            "episode": number,
            # A successor left out never played, so the fact it would replace holds on.
            **({"superseded_by": fact.superseded_by} if fact.superseded_by in ids else {}),
        }
        for fact in adopted
    ]


def _beats_in_cut(package: Package, cut_path: Path) -> set[str]:
    """The beats with a shot that has a take on the cut's timeline."""
    cut = read_cut(cut_path)
    playing = {shot.shot_id for shot in cut.shots if shot.placed}
    beats: set[str] = set()
    for shot in package.shots:
        if shot.id not in playing:
            continue
        if shot.beat_id is not None:
            beats.add(shot.beat_id)
        else:
            scene = next((each for each in package.scenes if each.id == shot.scene_id), None)
            beats.update(() if scene is None else scene.beat_ids)
    return beats


def _named_subjects(group: str, entries: Sequence[Entry]) -> Iterator[str]:
    key = {"plates": "subject", "facts": "subject_id"}.get(group)
    if key is not None:
        yield from (cast(str, each[key]) for each in entries if key in each)


def _with_groups(
    document: Mapping[str, object], groups: Mapping[str, Sequence[Entry]]
) -> dict[str, object]:
    """The bible document with the groups' entries added where each group belongs."""
    new = dict(document)
    for group, entries in groups.items():
        if group == "episode":
            numbers = {each["number"] for each in entries}
            kept = [
                each
                for each in cast(list[Entry], new.get("episodes", []))
                if each["number"] not in numbers
            ]
            new["episodes"] = sorted([*kept, *entries], key=lambda each: cast(int, each["number"]))
        elif group == "plates":
            library = cast(Entry, new.get("library", {}))
            plates = cast(list[Entry], library.get("plates", []))
            new["library"] = {**library, "plates": [*plates, *entries]}
        else:
            new[group] = [*cast(list[Entry], new.get(group, [])), *entries]
    return new


def _relative(path: Path, folder: Path) -> str:
    return Path(os.path.relpath(path, folder)).as_posix()


def _lines(proposal: Proposal) -> Iterator[str]:
    yield f"proposed {proposal.package_id} as e{proposal.episode:02d}: {proposal.path}"
    for group in GROUPS[1:]:
        ids = ", ".join(cast(str, each["id"]) for each in proposal.groups.get(group, ()))
        yield f"  {group}: {ids or 'none'}"
    yield from (f"left out: {each}" for each in proposal.left_out)
    yield (
        "nothing is in canon yet; each group enters with dramakit series adopt confirm --group G "
        "--words W, in the order episode, cast, places, props, plates, facts"
    )
