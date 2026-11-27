"""The `package` command: turns a production package into the documents the other plugins read."""

from __future__ import annotations

import argparse
import json
import logging
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import TextIO

from dramakit.check_cli import read_script_file
from dramakit.cli import EXIT_FAILED, EXIT_OK, Command, Handler
from dramakit.errors import DramaError
from dramakit.export_carry import carried_over
from dramakit.export_manifest import version_manifest
from dramakit.export_model import Export, ExportKind, JsonObject
from dramakit.export_pair import build_exports
from dramakit.export_plan import build_plan
from dramakit.export_refs import Folders
from dramakit.export_report import ExportReport, blocking
from dramakit.export_sketches import build_sketch_plan
from dramakit.export_version import VersionExport
from dramakit.freshness import Moment, stamp_of, utc_now
from dramakit.package_loader import load_package
from dramakit.package_seal import Outcome, seal_package
from dramakit.queue_file import write_queue_text
from dramakit.series_anchors import package_in_state
from dramakit.series_gate import canon_gate
from dramakit.series_subject import read_canon
from dramakit.sources import Sources
from dramakit.subject import Subject
from dramakit.toolchain import ToolchainSource, shipped_toolchain
from dramakit.voice_measure import measure_voices

LOG = logging.getLogger(__name__)

EXIT_EXISTS = 3


def package_command(
    sources: Sources, now: Moment = utc_now, toolchain: ToolchainSource = shipped_toolchain
) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True, metavar="action")
        exporting = actions.add_parser(
            "export",
            help="write a generation plan or an assembly manifest of a package",
            description="Write one document made from a production package: the generation plan "
            "for fal-media, or the assembly manifest skeleton for DaVinci Resolve. Both are held "
            "to the contract of the plugin that reads them before anything is written, and the "
            "package is not changed. An episode of a series is held back while it breaks the "
            "canon of its series: a scripted canon check finds a fault, tail.canon is missing or "
            "names another bible or script than those on disk, or the canon round kept a judged "
            "finding that no ruling of the owner clears; a waiver clears none of them. Exit "
            "status 0 when the file was written, 1 when the package "
            "cannot be exported (every problem is listed with its path in the package and nothing "
            "is written), 2 when the command could not run, 3 when the file exists, which is "
            "never replaced.",
        )
        exporting.add_argument("package", help="the production package, a JSON file")
        target = exporting.add_mutually_exclusive_group(required=True)
        target.add_argument(
            "--generation-plan", metavar="OUT", help="write the generation plan to this new file"
        )
        target.add_argument(
            "--assembly-manifest",
            metavar="OUT",
            help="write the assembly manifest skeleton to this new file",
        )
        target.add_argument(
            "--sketch-plan",
            metavar="OUT",
            help="write the plan of review sketches of the shots new or changed since the last "
            "approval to this new file",
        )
        exporting.add_argument(
            "--version",
            metavar="ID",
            help="with --assembly-manifest: the manifest of this cut-down of the package's "
            "versions, reusing the master's takes",
        )
        exporting.add_argument(
            "--aspect",
            metavar="RATIO",
            help="with --assembly-manifest: the manifest at this aspect of brief.aspects, its "
            "takes reframed from the master's",
        )
        exporting.add_argument("--json", action="store_true", help="print the summary as JSON")
        exporting.set_defaults(handler=_handler(sources, now, exporting.prog))
        sealing = actions.add_parser(
            "seal",
            help="write tail.provenance of a package from the files on disk",
            description="Write tail.provenance, the last thing a package gets: doctrine_hash (the "
            "sha256 of the data the checks read), profile_revs (the profiles the brief names), "
            "tool_versions (dramakit) and input_hashes (the script under script, and every local "
            "file the package names under its name as written). The object is made again as a "
            "whole, and nothing else in the package file changes; a seal that is already right "
            "is not written again. The stages up to audio must be written. Exit status 0 when "
            "the package is sealed, 1 when a file it names cannot be hashed (each is listed with "
            "its path in the package and nothing is written), 2 when the command could not run.",
        )
        sealing.add_argument("package", help="the production package, a JSON file")
        sealing.add_argument("--json", action="store_true", help="print the seal as JSON")
        sealing.set_defaults(handler=_seal_handler(toolchain))
        measuring = actions.add_parser(
            "measure-voice",
            help="write the measured length of each narration line from its voiced file",
            description="Write narration[].measured_duration_s: for each line, the length that "
            "ffprobe reads from the file FOLDER/<line id>.<wav, mp3, flac, m4a, ogg, opus or aac>. "
            "The timing checks use that length in place of the estimate. A line with no file keeps "
            "what it has and is listed. Exit status 0 when every line is measured, 1 when a line "
            "has no file, 2 when a file cannot be measured (nothing is written) or the command "
            "could not run.",
        )
        measuring.add_argument("package", help="the production package, a JSON file")
        measuring.add_argument("folder", help="the folder that holds the voiced files")
        measuring.add_argument("--json", action="store_true", help="print the result as JSON")
        measuring.set_defaults(handler=_measure_handler)

    return Command("package", "export a package, seal it, or measure its voice", configure)


@dataclass(frozen=True)
class Target:
    """The document asked for, and the file it is to be written to."""

    kind: ExportKind
    path: Path
    # A sketch plan is a generation plan of its own, for the review page alone.
    sketches: bool = False
    # A version or an aspect makes the manifest of that cut; the takes are the master's.
    version: str | None = None
    aspect: str | None = None

    @classmethod
    def of(cls, args: argparse.Namespace) -> Target:
        if args.assembly_manifest is None and (args.version or args.aspect) is not None:
            raise DramaError(
                "--version and --aspect make a manifest of a cut and take --assembly-manifest; a "
                "version generates nothing anew"
            )
        if args.generation_plan is not None:
            return cls(ExportKind.GENERATION_PLAN, Path(args.generation_plan))
        if args.sketch_plan is not None:
            return cls(ExportKind.GENERATION_PLAN, Path(args.sketch_plan), sketches=True)
        return cls(
            ExportKind.ASSEMBLY_MANIFEST,
            Path(args.assembly_manifest),
            False,
            args.version,
            args.aspect,
        )

    @property
    def is_version(self) -> bool:
        return self.version is not None or self.aspect is not None

    @property
    def is_taken(self) -> bool:
        return self.path.exists() or self.path.is_symlink()

    def require_folder(self) -> None:
        if not self.path.parent.is_dir():
            raise DramaError(
                f"the folder for the {self.kind.label} does not exist: {self.path.parent}"
            )


def _handler(sources: Sources, now: Moment, prog: str) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        target = Target.of(args)
        target.require_folder()
        if target.is_taken:
            LOG.warning("%s exists, so the %s is not written", target.path, target.kind.value)
            err.write(f"{prog}: {target.path} exists, and an export never replaces a file\n")
            return EXIT_EXISTS
        package_id, made = _make(Path(args.package), target, sources, now())
        blocked = blocking(made)
        if not blocked:
            write_queue_text(target.path, _document_text(made.document), None)
        LOG.info("%s: %s, %d problems", package_id, target.kind.value, len(blocked))
        carried = None
        if not blocked and target.kind is ExportKind.GENERATION_PLAN and not target.sketches:
            carried = carried_over(target.path, made.document)
        report = ExportReport(package_id, str(target.path), made, carried)
        out.write((json.dumps(report.as_dict(), indent=2) if args.json else report.text()) + "\n")
        return EXIT_FAILED if blocked else EXIT_OK

    return handle


def _make(
    package_file: Path, target: Target, sources: Sources, moment: datetime
) -> tuple[str, Export]:
    """The id of the package and the export the target asks for, made in memory. An episode of a
    series that the canon gate holds back gets its problems first."""
    package = load_package(package_file)
    script, data = read_script_file(package_file, package)
    canon = read_canon(package_file, package.brief)
    subject = Subject(package, script, sources.catalog(), canon=canon)
    held = canon_gate(subject, data, sources.registry())
    folders = Folders(package_file.resolve().parent, target.path.resolve().parent)
    # The checks held the package word for word to the bible; the export tells the state in force.
    exported = package_in_state(package, canon)
    if target.sketches:
        made = build_sketch_plan(exported, folders)
    elif target.is_version:
        cut = VersionExport(exported, target.version, target.aspect)
        master = replace(subject, package=exported)
        has_plan = not build_plan(master, folders).is_empty
        made = version_manifest(master, stamp_of(moment), has_plan, cut, folders)
    else:
        made = build_exports(replace(subject, package=exported), stamp_of(moment), folders).of(
            target.kind
        )
    if held:
        made = replace(made, problems=(*held, *made.problems))
    return package.package_id, made


def _document_text(document: JsonObject) -> str:
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def _seal_handler(toolchain: ToolchainSource) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        report = seal_package(Path(args.package), toolchain())
        out.write((json.dumps(report.as_dict(), indent=2) if args.json else report.text()) + "\n")
        return EXIT_FAILED if report.outcome is Outcome.REFUSED else EXIT_OK

    return handle


def _measure_handler(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    report = measure_voices(Path(args.package), Path(args.folder))
    out.write((json.dumps(report.as_dict(), indent=2) if args.json else report.text()) + "\n")
    return EXIT_FAILED if report.missing else EXIT_OK
