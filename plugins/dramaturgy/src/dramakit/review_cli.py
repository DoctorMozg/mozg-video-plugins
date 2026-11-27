"""The `review` command: plans a review, holds a judge's answer to the package, records it."""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TextIO

from dramakit.atomic_write import write_text_atomically
from dramakit.catalog import Catalog
from dramakit.cli import EXIT_FAILED, EXIT_OK, Command
from dramakit.cut_manifest import read_cut
from dramakit.errors import DramaError
from dramakit.fountain_cli import MAX_SCRIPT_BYTES
from dramakit.freshness import Clock, Moment, stamp_of
from dramakit.package_edit import PackageFile, read_package_file, write_package_file
from dramakit.package_folder import path_below
from dramakit.package_loader import read_package
from dramakit.review_answer import read_answer
from dramakit.review_cut_view import write_cut_view
from dramakit.review_decide import DecideContext, Role, decide_all
from dramakit.review_files import write_json_file
from dramakit.review_gate import GateBasis, run_gate
from dramakit.review_loader import ReviewSource
from dramakit.review_package import artifact_of, script_name
from dramakit.review_page_cli import configure_page
from dramakit.review_plan import brief_scope, empty_parts, plan_review
from dramakit.review_record import accepted_entries, canon_stamp, record_findings, with_canon
from dramakit.review_rules import named_rules, statements_text
from dramakit.review_tail import (
    decisions_on_record,
    live_findings,
    tail_findings,
    with_findings,
)
from dramakit.review_view import write_view
from dramakit.rules import REVIEWER
from dramakit.rules_loader import RegistrySource
from dramakit.series_subject import CanonFacts, read_canon
from dramakit.sources import shipped_sources
from dramakit.stages import require_parts
from dramakit.strict_json import read_json_file
from dramakit.subject import Subject
from dramakit.textfile import read_capped

LOG = logging.getLogger(__name__)

# `add_parser` of the subparsers of the command.
_AddParser = Callable[..., argparse.ArgumentParser]
CatalogSource = Callable[[], Catalog]


def review_command(
    load_registry: RegistrySource,
    load_review: ReviewSource,
    today: Clock,
    now: Moment,
    load_catalog: CatalogSource | None = None,
) -> Command:
    """The command; the catalog, read only for a bound cut, is the shipped one unless given."""
    catalog = shipped_sources().catalog if load_catalog is None else load_catalog
    commands = _ReviewActions(load_registry, load_review, today, now, catalog)
    return Command(
        "review",
        "plan a review, gate a judge's answer, record findings and decisions",
        commands.configure,
    )


class _ReviewActions:
    """The actions of `review`; each one reads its inputs, calls its engine, prints."""

    def __init__(
        self,
        load_registry: RegistrySource,
        load_review: ReviewSource,
        today: Clock,
        now: Moment,
        load_catalog: CatalogSource,
    ) -> None:
        self._load_registry = load_registry
        self._load_review = load_review
        self._today = today
        self._now = now
        self._load_catalog = load_catalog

    def configure(self, parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        for configure in (
            self._configure_plan,
            self._configure_rules,
            self._configure_view,
            self._configure_gate,
            self._configure_record,
            self._configure_decide,
        ):
            configure(actions.add_parser)
        configure_page(actions.add_parser, self._now)

    def _configure_plan(self, add: _AddParser) -> None:
        parser = add(
            "plan",
            help="list the passes and judge runs of a package",
            description="Say which passes of the review run for the package, with the rules "
            "each one judges, and how many judge runs that makes. The runtime class is the "
            "first of 30, 60, 120 and 300 seconds that holds brief.runtime_s, and the rules of "
            "a pass that does not run at that class go to the general pass. A rule whose parts "
            "the package holds empty, such as narration [], idles: it gets an idle line and no "
            "judge, and stays on the all rules line. With --cut, the round is the bound cut: "
            "the cut pass alone, at any runtime. Exit status 0, or 2 when the package or the "
            "bound manifest cannot be read.",
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument("--skill", help="keep the rules of this skill, such as drama-shots")
        parser.add_argument("--cut", help="the manifest that dvr-manifest bind wrote for it")
        parser.add_argument("--json", action="store_true", help="print the plan as JSON")
        parser.set_defaults(handler=self._plan)

    def _plan(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package = read_package_file(Path(args.package))
        scope = brief_scope(package.document)
        empty = empty_parts(package.document)
        if args.cut is not None:
            # Read now, so a cut that cannot be judged stops the round before any judge starts.
            read_cut(Path(args.cut))
        plan = plan_review(
            self._load_registry(),
            self._load_review(),
            scope,
            args.skill,
            empty,
            cut=args.cut is not None,
        )
        out.write(json.dumps(plan.as_dict(), indent=2) + "\n" if args.json else plan.text())
        return EXIT_OK

    def _configure_rules(self, add: _AddParser) -> None:
        parser = add(
            "rules",
            help="write the statements of the rules of one pass for the judge",
            description="Write the statement of each rule named, with the severity a finding "
            "of it may have at most, to a text file the judge reads. Only rules a reviewer "
            "judges can be named. Exit status 0, or 2 when a rule cannot be named.",
        )
        parser.add_argument("rule_ids", help="comma-separated rule ids, such as SCR-009,SCR-029")
        parser.add_argument("out", help="the text file to write")
        parser.set_defaults(handler=self._rules)

    def _rules(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        rules = named_rules(self._load_registry(), args.rule_ids)
        write_text_atomically(Path(args.out), statements_text(rules))
        out.write(f"rules: {len(rules)} written to {args.out}\n")
        return EXIT_OK

    def _configure_view(self, add: _AddParser) -> None:
        parser = add(
            "view",
            help="write what a judge reads of the package into a folder",
            description="Write view.json (the package without its tail, so earlier findings "
            "are no evidence), script.txt (the script with numbered lines, as the paths of a "
            "finding count them), audio.txt (the facts the judges of the sound plan read) and "
            "shots.txt (each shot in play order with where it plays, its act and its beat, then "
            "its fields as written) into the folder, which is made when it is not there; with "
            "lyrics.txt, the lyric file of the song placed against the shots, when the brief "
            "records one. With --cut, also cut.txt (each shot of the bound cut in play order "
            "with its bound and planned length, key, scene, beat, song section and speech "
            "records, under the hook deadline), the contact sheets with their map sheets.txt, "
            "cut_checks.txt (the scripted cut checks) and motion.txt (the motion of each "
            "window); ffmpeg takes the frames. Exit status 0, or 2 when a file cannot be read or "
            "written, the lyric file has changed since the brief recorded it, the act has no "
            "shot, or a take of the cut cannot be found.",
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument("folder", help="the folder to write the files into")
        parser.add_argument(
            "--act",
            type=_act_number,
            help="keep in shots.txt the shots of this act and one on either side of them",
        )
        parser.add_argument("--cut", help="the manifest that dvr-manifest bind wrote for it")
        parser.set_defaults(handler=self._view)

    def _view(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package = read_package_file(Path(args.package))
        cut = None if args.cut is None else read_cut(Path(args.cut))
        folder = Path(args.folder)
        canon = _canon(package.document, package.path)
        written = write_view(
            artifact_of(package), folder, args.act, package_file=package.path, canon=canon
        )
        out.write(written.text())
        if cut is not None:
            planned = read_package(package.document, str(package.path))
            subject = Subject(planned, None, self._load_catalog())
            out.write(write_cut_view(subject, cut, folder).text())
        return EXIT_OK

    def _configure_gate(self, add: _AddParser) -> None:
        parser = add(
            "gate",
            help="keep the findings of a judge's answer that the package backs",
            description="Hold the answer of one judge to the package. A finding is kept when "
            "its rule is one of the pass, its severity is within the ceiling of the tier of "
            "the rule, and its quote and path are confirmed in the package or the script. The "
            "kept findings, in the shape the package stores, go to the accepted file; a waiver "
            "or dismissal on record for the same rule, place and quoted text is carried over, "
            "and one given for other text is reported as open again. The report lists what was "
            "kept and withdrawn, the rules left unjudged, the rubric total and band, the count "
            "of the labels by kind and value with each label left out, and the verdict; labels "
            "are advisory and never change the exit status. Exit status 0 when everything "
            "holds, 1 when a finding was withdrawn, a rule is unjudged or the answer is wrong, "
            "2 when the command could not run.",
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument("rule_ids", help="the rules of the pass, such as SCR-009,SCR-029")
        parser.add_argument("answer", help="the answer of the judge, a JSON file")
        parser.add_argument("accepted", help="the JSON file to write the kept findings to")
        parser.set_defaults(handler=self._gate)

    def _gate(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        rules = named_rules(self._load_registry(), args.rule_ids)
        package = read_package_file(Path(args.package))
        answer = read_answer(Path(args.answer))
        artifact = artifact_of(package)
        basis = GateBasis(
            rules=rules,
            artifact=artifact,
            decisions=decisions_on_record(tail_findings(package.document), artifact.canonical),
            review=self._load_review(),
        )
        result = run_gate(basis, answer)
        write_json_file(Path(args.accepted), list(result.accepted))
        LOG.info("%d accepted findings written to %s", len(result.accepted), args.accepted)
        out.write(result.text())
        return EXIT_OK if result.passed else EXIT_FAILED

    def _configure_record(self, add: _AddParser) -> None:
        parser = add(
            "record",
            help="put the kept findings of a pass into the tail of the package",
            description="Replace the judged entries of the rules in tail.findings with the "
            "findings of the accepted files; the entries of other rules, such as the findings "
            "of the checks, stay. A waiver or dismissal stays with the finding it was given for "
            "and is reported where the quoted text changed or is gone. A path is written with "
            "the ids of the items it names, such as shots[s03], where its quoted text is "
            "current, for the entries that stay too, so that items added later do not move it. "
            "Each finding written records a digest of the package it was judged on. A round of the "
            "canon pass also writes tail.canon: the sha256 of the bible and of "
            "the script it judged, and when. The package file keeps its layout. Exit status 0, "
            "or 2 when nothing could be written.",
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument("rule_ids", help="the rules of the pass, such as SCR-009,SCR-029")
        parser.add_argument("accepted", nargs="+", help="accepted files that `review gate` wrote")
        parser.set_defaults(handler=self._record)

    def _record(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        registry = self._load_registry()
        rules = named_rules(registry, args.rule_ids)
        ids = {rule.id for rule in rules}
        package = read_package_file(Path(args.package))
        pass_of_canon = self._load_review().canon
        canon_rules = sorted(rule.id for rule in rules if rule.evaluator == pass_of_canon)
        canon = _canon(package.document, package.path) if canon_rules else None
        if canon_rules and canon is None:
            raise ValueError(
                f"{','.join(canon_rules)} judge an episode against its series, and the brief of "
                f"{package.path} names no series"
            )
        stamp = None
        if canon is not None:
            stamp = canon_stamp(canon, _script_bytes(package), stamp_of(self._now()))
        items = [item for name in args.accepted for item in _list_in(Path(name), "findings")]
        artifact = artifact_of(package)
        recorded = record_findings(
            tail_findings(package.document),
            accepted_entries(items, ids),
            ids,
            artifact,
            judged_sha256=artifact.digest,
            reviewer_rules={rule.id for rule in registry.rules if rule.check == REVIEWER},
        )
        document = with_findings(package.document, recorded.findings)
        if stamp is not None:
            document = with_canon(document, stamp)
        write_package_file(package, document)
        LOG.info("tail.findings of %s now hold %d entries", package.path, len(recorded.findings))
        out.write(recorded.text())
        if stamp is not None:
            out.write(
                f"canon: tail.canon names the bible {stamp['bible_sha'][:12]} and the script "
                f"{stamp['script_sha256'][:12]} that the round judged\n"
            )
        return EXIT_OK

    def _configure_decide(self, add: _AddParser) -> None:
        parser = add(
            "decide",
            help="write the user's decisions on findings into the package",
            description="Apply a list of decisions, each {rule, path, decision} with decision "
            "one of waive, dismiss, keep and resolve. A waiver needs the reason in the user's "
            "words and is stamped with today. It names who decided, by user or by agent, agent "
            "when left out, and only the user waives an error. The finding of a script is copied "
            "from the output of `dramakit check --json` given with --live. A dismissal marks a "
            "judged finding as shown false, and takes out an entry whose quoted text is gone "
            "from the package. A keep writes a judged finding the user keeps as written, given "
            "as message, quote and severity beside the decision, with a waiver. A resolve marks "
            "a judged finding as fixed elsewhere, when its quote still holds but what it names "
            "was repaired: it needs a note that says what changed and where, and is refused "
            "while the package still has the digest the finding was recorded with (a finding "
            "recorded before the digest existed is resolved on the note alone, with a warning). "
            "A resolved finding does not stand, and a round that finds it again opens it. A "
            "decision stands while the finding at the place quotes the same text. The path of a "
            "decision may name an item by position or by id, shots[2] or shots[s03], and the "
            "entries are written with ids. All decisions are written, or none: "
            "exit status 0, 1 when one is refused, 2 when the command could not run.",
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument("decisions", help="a JSON file holding a non-empty list of decisions")
        parser.add_argument(
            "--live", metavar="CHECK_JSON", help="the output of `dramakit check --json`"
        )
        parser.add_argument(
            "--role",
            choices=[role.value for role in Role],
            help="who is deciding, so that a refusal names a command that role can run: the "
            "writer of a part, or the review round that judged it",
        )
        parser.set_defaults(handler=self._decide)

    def _decide(self, args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        decisions = _list_in(Path(args.decisions), "decisions")
        if not decisions:
            raise ValueError(f"{args.decisions} must hold a non-empty list of decisions")
        package = read_package_file(Path(args.package))
        live = live_findings(Path(args.live)) if args.live else []
        role = None if args.role is None else Role(args.role)
        context = DecideContext(
            self._load_registry(), artifact_of(package), live, self._today(), role
        )
        decided = decide_all(decisions, tail_findings(package.document), context)
        if decided.refused:
            LOG.warning("%s is left as it was: %d decisions refused", package.path, decided.refused)
        else:
            write_package_file(package, with_findings(package.document, decided.findings))
            LOG.info("%d decisions written to %s", decided.written, package.path)
        out.write(decided.text())
        return EXIT_FAILED if decided.refused else EXIT_OK


def _act_number(text: str) -> int:
    """An act as the beats number it: a whole number from 1."""
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"an act is a whole number from 1, got {text!r}")
    return int(text)


def _list_in(path: Path, what: str) -> list[object]:
    """The list a JSON file holds; a file of another kind is refused, naming `what` it should be."""
    content = read_json_file(path, f"the {what} file")
    if not isinstance(content, list):
        raise ValueError(f"{path} must hold a JSON list of {what}")
    return content


def _script_bytes(package: PackageFile) -> bytes:
    """The bytes of the script file a canon round judged; an episode without one is refused."""
    name = script_name(package.document)
    if name is None:
        raise ValueError(f"{package.path} names no script file, so no canon round judged one")
    path = path_below(package.path, name, "the script of the package")
    return read_capped(path, "script file", MAX_SCRIPT_BYTES, DramaError)


def _canon(document: Mapping[str, object], path: Path) -> CanonFacts | None:
    """The canon of the series the brief names; a package of no series is not read again."""
    if not brief_scope(document).series:
        return None
    return read_canon(path, read_package(document, str(path), needs=require_parts("brief")).brief)
