"""The `check` command: runs the scripted checks on a production package and lists the findings."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import TextIO

from dramakit.check_names import counts_by_group
from dramakit.check_run import Checker, CheckInputs, CheckRun
from dramakit.cli import Command, Handler
from dramakit.errors import DramaError
from dramakit.findings_view import exit_status, findings_text, summary_json, waived_json
from dramakit.footage_files import gather_file_facts
from dramakit.fountain import Script
from dramakit.fountain_cli import MAX_SCRIPT_BYTES, read_script_bytes, script_of
from dramakit.package import Package
from dramakit.package_artifact import Artifact
from dramakit.package_folder import path_below
from dramakit.package_loader import read_document, read_package
from dramakit.package_source import PackageSource, SuppliedScript, UnreadScript
from dramakit.series_subject import read_canon
from dramakit.sources import Sources
from dramakit.stages import SCRIPT_PART, Needs, needs_through, stage_named, stage_names
from dramakit.subject import Evaluator
from dramakit.textfile import decode_utf8, read_capped

LOG = logging.getLogger(__name__)


def check_command(sources: Sources, evaluators: Mapping[str, Evaluator]) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        parser.description = (
            "List what the scripted checks find in a production package, in the order of the "
            "package. Checks that are not built, or do not apply to the brief, are counted at "
            "the end. Exit status 1 when a finding is an error, with --strict when it is a "
            "warning too; a finding with a waiver on record for its rule, place and quoted text "
            "does not count."
        )
        parser.add_argument("package", help="the production package, a JSON file")
        parser.add_argument(
            "--stage",
            choices=stage_names(),
            metavar="STAGE",
            help="check a package that is written up to this stage, one of "
            f"{', '.join(stage_names())}: the parts of those stages must be there, and the rules "
            "of the stages after it are counted, not run. Without it the package must be whole",
        )
        parser.add_argument(
            "--group",
            action="append",
            metavar="GROUP",
            help="run only the checks of a group, the part of a check name before the dot; "
            "repeat it for several groups",
        )
        parser.add_argument("--strict", action="store_true", help="exit 1 on a warning too")
        parser.add_argument(
            "--files",
            action="store_true",
            help="look at the clip files, the cue files and the song file of the package on "
            "disk (the song is measured with ffprobe when it is on the PATH), and hash the "
            "files its provenance lists, for the checks that need them",
        )
        parser.add_argument("--json", action="store_true", help="print the findings as JSON")
        parser.set_defaults(handler=_handler(sources, evaluators))

    return Command("check", "run the scripted checks on a production package", configure)


def package_script_path(package_file: Path, package: Package) -> Path:
    """Where the script the package points to lies: beside the package file or below it."""
    return path_below(package_file, package.script.file, f"the script of {package.package_id}")


def read_script_file(package_file: Path, package: Package) -> tuple[Script, bytes]:
    """The script the package points to, which lies beside the package file or below it, and the
    bytes it was read from; the hash of those bytes is what the package holds the script to.
    """
    path = package_script_path(package_file, package)
    try:
        data = read_script_bytes(path)
        return script_of(data, path), data
    except (DramaError, OSError) as error:
        raise DramaError(f"cannot read the script of {package.package_id}: {error}") from error


def read_supplied_script(
    package_file: Path, package: Package
) -> SuppliedScript | UnreadScript | None:
    """The script the brief records as the user's, or None when it records none. A file that
    cannot be read comes back with the reason: the check says so, as the brief names the file.
    """
    recorded = package.brief.source_script
    if recorded is None:
        return None
    owner = f"the supplied script of {package.package_id}"
    try:
        path = path_below(package_file, recorded.file, owner)
        data = read_capped(path, "supplied script file", MAX_SCRIPT_BYTES, DramaError)
        text = decode_utf8(data, "supplied script file", path, DramaError)
    except (DramaError, OSError) as error:
        LOG.warning("%s cannot be read: %s", owner, error)
        return UnreadScript(recorded.file, str(error))
    return SuppliedScript(recorded.file, hashlib.sha256(data).hexdigest(), text)


def read_package_script(package_file: Path, package: Package) -> Script:
    """The script the package points to; see `read_script_file`."""
    return read_script_file(package_file, package)[0]


def _handler(sources: Sources, evaluators: Mapping[str, Evaluator]) -> Handler:
    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        package_file = Path(args.package)
        stage = None if args.stage is None else stage_named(args.stage)
        needs = None if stage is None else needs_through(stage)
        document = read_document(package_file)
        package = read_package(document, str(package_file), needs=needs)
        groups = None if args.group is None else frozenset(args.group)
        files = gather_file_facts(package, package_file.parent) if args.files else None
        script, source, artifact = _script_and_source(document, package, package_file, needs)
        inputs = CheckInputs(
            script=script,
            groups=groups,
            files=files,
            source=source,
            artifact=artifact,
            stage=stage,
            canon=read_canon(package_file, package.brief),
        )
        checker = Checker(sources.registry(), sources.catalog(), evaluators)
        result = checker.run(package, inputs)
        if args.json:
            out.write(json.dumps(_report(result, package_file.name, package), indent=2) + "\n")
        else:
            out.write(_text(result) + "\n")
        return exit_status(result.findings, args.strict)

    return handle


def _script_and_source(
    document: object, package: Package, package_file: Path, needs: Needs | None
) -> tuple[Script | None, PackageSource | None, Artifact]:
    """The script, the hash of its file and the supplied script the brief records, read once, when
    the run reaches the stage that writes the script; an earlier run does not open the files, as
    the package may name none yet. What a reviewer reads of the package comes with them.
    """
    if needs is not None and SCRIPT_PART not in needs:
        LOG.info("%s: the script is not read before the stage that writes it", package.package_id)
        return None, None, Artifact.of(document, None)
    script, data = read_script_file(package_file, package)
    supplied = read_supplied_script(package_file, package)
    # `script_of` has decoded these bytes already, so this cannot fail.
    artifact = Artifact.of(document, data.decode("utf-8"))
    return script, PackageSource.of(document, data, supplied), artifact


def _text(result: CheckRun) -> str:
    lines = [findings_text(result.findings), _checks_line(result)]
    lines.extend(f"skipped {skip.rule} {skip.check}: {skip.reason}" for skip in result.skipped)
    lines.extend(f"note: {note}" for note in result.notes)
    return "\n".join(lines)


def _checks_line(result: CheckRun) -> str:
    parts = [f"{len(result.ran)} ran"]
    if result.skipped:
        parts.append(f"{len(result.skipped)} skipped")
    if result.not_built:
        groups = counts_by_group(ref.check for ref in result.not_built)
        parts.append(f"{len(result.not_built)} not built yet ({groups})")
    if result.later:
        parts.append(f"{len(result.later)} left for later stages")
    line = "checks: " + ", ".join(parts)
    listed = result.skipped or result.not_built or result.later
    return line + "; --json lists them" if listed else line


def _report(result: CheckRun, source: str, package: Package) -> dict[str, object]:
    report: dict[str, object] = {
        "source": source,
        "package_id": package.package_id,
        "findings": [finding.as_dict() for finding in result.findings],
        "summary": summary_json(result.findings),
        "waived": waived_json(result.findings),
        "ran": [ref.as_dict() for ref in result.ran],
        "not_built": [ref.as_dict() for ref in result.not_built],
        "skipped": [skip.as_dict() for skip in result.skipped],
        "notes": list(result.notes),
    }
    if result.stage is not None:
        report |= {"stage": result.stage, "later": list(result.later)}
    return report
