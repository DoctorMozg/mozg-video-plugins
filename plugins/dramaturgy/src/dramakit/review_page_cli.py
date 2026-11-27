"""`dramakit review page`: writes the drama section of the film's review page and opens it."""

from __future__ import annotations

import argparse
import io
import json
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from dramakit.cli import EXIT_FAILED, EXIT_OK
from dramakit.contract_schema import bundled_contract
from dramakit.errors import DramaError
from dramakit.freshness import Moment, stamp_of, utc_now
from dramakit.package import Package
from dramakit.package_edit import read_package_file
from dramakit.package_loader import read_package
from dramakit.package_staged import with_stand_ins
from dramakit.page_changes import Approvals
from dramakit.page_drama import DramaInput, DramaSection, drama_section
from dramakit.page_findings import standing_findings
from dramakit.page_observed import observed_rows
from dramakit.page_shots import shot_cards
from dramakit.review_page_io import (
    Gate,
    ReviewFolder,
    ReviewPageError,
    open_page,
    require_gate_id,
)
from dramakit.review_tail import Entry, entry_of, live_findings, tail_findings
from dramakit.stages import Needs, require_parts
from dramakit.text import counted
from dramakit.toolchain import plugin_version

LOG = logging.getLogger(__name__)

# The page is asked for from the first gate on, when the package holds no more than its brief.
NEEDS: Needs = require_parts("brief")
# Before its stage a list is shown empty: the page draws what the package holds so far.
LISTS = (
    "characters",
    "locations",
    "props",
    "assets",
    "footage",
    "scenes",
    "shots",
    "narration",
    "audio_cues",
    "overlays",
    "owner_notes",
    "script.beats",
    "script.facts",
)


def configure_page(add: Callable[..., argparse.ArgumentParser], now: Moment) -> None:
    parser = add(
        "page",
        help="write the drama section of the film's review page and open it",
        description="Write review/data/drama.js in the film folder (brief.film_folder, counted "
        "from the package file, else --film, else the folder of the package) with the film, "
        "beats, song, shot cards in play order, sound, assets and the findings that stand, "
        "and put the page review/index.html beside it. --approved GATE first records the shots "
        "as approved at that gate; each page then marks the shots that are new or changed "
        "since the newest approval. --observed adds the takes that differ from the plan, each "
        "with its proposal, as `dramakit takes observe --json` wrote them. The page is opened "
        "unless --no-open is given. --refresh rebuilds the section from the files on disk "
        "without a gate: it keeps an open gate on the page, never opens a browser and never "
        "touches the approvals; --close-gate with it drops the gate once it is answered. "
        "Exit status 0, 1 when the section breaks the review-page "
        "contract, or 2 when an input cannot be read or the page cannot be written.",
    )
    parser.add_argument("package", help="the production package, a JSON file")
    parser.add_argument(
        "--check", metavar="CHECK_JSON", help="the output of `dramakit check --json` to show"
    )
    parser.add_argument(
        "--observed",
        metavar="OBSERVE_JSON",
        help="the output of `dramakit takes observe --json` to show",
    )
    parser.add_argument("--film", metavar="DIR", help="the film folder, when the brief names none")
    parser.add_argument("--gate", metavar="ID", help="the gate the page is written for, such as G3")
    parser.add_argument("--asks", metavar="TEXT", help="what the gate asks the person to approve")
    parser.add_argument(
        "--message",
        metavar="FILE",
        help="the whole gate message, shown on the page so the chat keeps a short summary",
    )
    parser.add_argument(
        "--approved", metavar="GATE", help="record the shots as approved at this gate first"
    )
    parser.add_argument("--no-open", action="store_true", help="write the page, do not open it")
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="rebuild the section from the files on disk: no gate, no browser, no approval",
    )
    parser.add_argument(
        "--close-gate", action="store_true", help="with --refresh, drop the gate that is open"
    )
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.set_defaults(handler=_PageAction(now).handle)


@dataclass(frozen=True)
class PageRequest:
    """What one write of the drama section is built from; `gate` None with `carry_gate` keeps the
    gate already on the page."""

    package: Path
    check: Path | None = None
    observed: Path | None = None
    film: str | None = None
    gate: Gate | None = None
    carry_gate: bool = False
    approved: str | None = None

    def as_args(self) -> dict[str, object]:
        return {
            "package": str(self.package),
            "check": None if self.check is None else str(self.check),
            "observed": None if self.observed is None else str(self.observed),
            "film": self.film,
        }

    @classmethod
    def from_args(cls, args: Mapping[str, object]) -> PageRequest:
        def path(key: str) -> Path | None:
            value = args.get(key)
            return None if value is None else Path(str(value))

        package = path("package")
        if package is None:
            raise ValueError("the refresh record names no package")
        film = args.get("film")
        return cls(
            package,
            path("check"),
            path("observed"),
            None if film is None else str(film),
            carry_gate=True,
        )


class PageWriter:
    """Builds and writes the drama section; the command and the refresh hook both use it."""

    def __init__(self, now: Moment) -> None:
        self._now = now

    def write(self, request: PageRequest, err: TextIO) -> tuple[DramaSection | None, Path | None]:
        """The section and the page written, or (None, None) after the contract breaks were told
        to `err`."""
        package_file = request.package.resolve()
        document = read_package_file(package_file).document
        package = with_stand_ins(read_package(document, str(package_file), needs=NEEDS), LISTS)
        folder = ReviewFolder.of_film(_film_of(package, package_file, request.film))
        if package.brief.film_folder is None and request.film is None:
            err.write(f"note: no brief.film_folder; the page goes beside {package_file}\n")
        findings = standing_findings(
            _entries(document, None if request.check is None else str(request.check)), package
        )
        # Read before the approval is recorded, so a refused file leaves the folder as it was.
        observed = None if request.observed is None else observed_rows(request.observed, package)
        moment = stamp_of(self._now())
        approvals = Approvals(folder)
        if request.approved is not None:
            cards = shot_cards(package, folder, {}).cards
            approvals.record(require_gate_id(request.approved), moment, cards)
        gate = folder.open_gate("drama") if request.carry_gate else request.gate
        section = drama_section(
            DramaInput(
                package=package,
                package_dir=package_file.parent,
                folder=folder,
                findings=findings,
                written_at=moment,
                writer=f"dramakit {plugin_version()}",
                gate=gate,
                approval=approvals.latest(),
                observed=observed,
            )
        )
        breaks = bundled_contract("review-page").validate(section.document)
        if breaks:
            for each in breaks:
                err.write(f"the drama section breaks its contract at {each.path}: {each.message}\n")
            return None, None
        try:
            page = folder.write("drama", section.document)
        except ReviewPageError as error:
            raise DramaError(str(error)) from error
        files = [package_file, *(each for each in (request.check, request.observed) if each)]
        folder.remember("drama", request.as_args() | {"package": str(package_file)}, files)
        LOG.info("review page of %s: drama written to %s", package.package_id, page)
        return section, page


def rebuild(folder: ReviewFolder, args: Mapping[str, object]) -> None:
    """Rebuild the drama section from a refresh record; a refusal is an error for the hook's log."""
    problems = io.StringIO()
    section, _ = PageWriter(utc_now).write(PageRequest.from_args(args), problems)
    if section is None:
        raise DramaError(problems.getvalue().strip())
    LOG.info("refreshed the drama section of %s", folder.root.parent)


class _PageAction:
    def __init__(self, now: Moment) -> None:
        self._now = now

    def handle(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        request = _request_of(args)
        section, page = PageWriter(self._now).write(request, err)
        if section is None or page is None:
            return EXIT_FAILED
        opened = False if args.no_open or args.refresh else open_page(page)
        out.write(_report(section, page, opened, args.json))
        return EXIT_OK


def _request_of(args: argparse.Namespace) -> PageRequest:
    package, check, observed = (
        Path(args.package),
        _path_or_none(args.check),
        _path_or_none(args.observed),
    )
    if args.close_gate and not args.refresh:
        raise ValueError("--close-gate goes with --refresh")
    if args.refresh:
        if any((args.gate, args.asks, args.message, args.approved)):
            raise ValueError(
                "--refresh writes no gate and records no approval: drop the other options"
            )
        return PageRequest(package, check, observed, args.film, carry_gate=not args.close_gate)
    gate = Gate.of(args.gate, args.asks, _path_or_none(args.message))
    return PageRequest(package, check, observed, args.film, gate=gate, approved=args.approved)


def _entries(document: Mapping[str, object], check: str | None) -> list[Entry]:
    """The findings the package records, then those of a check run given beside it."""
    entries = [entry for item in tail_findings(document) if (entry := entry_of(item)) is not None]
    return entries + (live_findings(Path(check)) if check is not None else [])


def _path_or_none(text: str | None) -> Path | None:
    return None if text is None else Path(text)


def _film_of(package: Package, package_file: Path, film: str | None) -> Path:
    """The film folder: the brief's, else --film, else the folder of the package file. A --film
    that names another folder than the brief does is refused, so a page never lands twice."""
    named = package.brief.film_folder
    given = None if film is None else Path(film).resolve()
    if named is not None:
        folder = (package_file.parent / named).resolve()
        if given is not None and given != folder:
            raise ValueError(f"--film {film} is not the film folder the brief names: {folder}")
        return folder
    if given is not None:
        return given
    return package_file.parent


def _report(section: DramaSection, page: Path, opened: bool, as_json: bool) -> str:
    changes = section.changes
    if as_json:
        report = {
            "page": str(page),
            "opened": opened,
            "shots": section.shots,
            "needs": section.needs,
            "changes": None if changes is None else changes.as_dict(),
        }
        return json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    line = f"page: {page} · {counted(section.shots, 'shot')} · {counted(section.needs, 'need')}"
    if changes is not None:
        line += (
            f" · against {changes.against.gate}: {len(changes.new)} new, "
            f"{len(changes.changed)} changed, {len(changes.removed)} removed"
        )
    return line + ("" if opened else " · not opened") + "\n"
