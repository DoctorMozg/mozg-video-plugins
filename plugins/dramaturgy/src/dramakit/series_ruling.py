"""`dramakit series ruling record`: the owner's word that a judged finding is wrong. Canon stays as
it is, the finding no longer blocks its episode, and the rulings counted per rule are the
calibration record of the judge."""

from __future__ import annotations

import argparse
import json
import logging
import shlex
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TextIO, cast

from dramakit.cli import EXIT_OK, Command
from dramakit.rules import RuleRegistry
from dramakit.rules_loader import load_registry
from dramakit.series_cli import SeriesContext, add_series, add_words, bible_in
from dramakit.series_loader import SeriesBibleError, bible_of, read_bible
from dramakit.series_packages import package_file
from dramakit.series_write import Approval, write_bible
from dramakit.strict_json import StrictJsonError, read_json_file

LOG = logging.getLogger(__name__)

RECORD: Final = "record"


@dataclass(frozen=True, kw_only=True)
class Finding:
    """The judged finding the owner rules wrong: its rule, episode, place and words."""

    rule: str
    episode: int
    path: str
    quote: str


def quote_of(text: str) -> str:
    """The quote a ruling file holds: the finding as the judge answered it, or the bare quote."""
    text = text.strip()
    if text.startswith("{"):
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError:
            return text
        quote = decoded.get("quote") if isinstance(decoded, dict) else None
        if not isinstance(quote, str) or not quote.strip():
            raise SeriesBibleError("the finding JSON holds no quote to match against the package")
        return quote
    return text


@dataclass(frozen=True, kw_only=True)
class Recorded:
    """The ruling written, and whether it renewed one whose finding a later round reworded."""

    id: str
    renewed: bool


def record_ruling(
    bible_path: Path, finding: Finding, approval: Approval, registry: RuleRegistry
) -> Recorded:
    """Records the ruling; a rule a script decides cannot be ruled on, and a quote that is no
    quote of a finding the episode's package kept at that place is refused."""
    rule = registry.get(finding.rule)
    if rule.runnable:
        raise SeriesBibleError(
            f"{rule.id} is decided by a script ({rule.check}); a ruling clears judged findings "
            "only, and a scripted finding is fixed or retconned"
        )
    if not finding.quote.strip():
        raise SeriesBibleError("the quote of the finding is empty")
    document = read_bible(bible_path)
    rulings = cast(list[Mapping[str, object]], document.get("rulings", []))
    kept = _kept_quotes(bible_path, document, finding)
    entry_quote = _matching(kept, finding)
    place = (finding.rule, finding.episode, finding.path)
    at = next(
        (
            index
            for index, each in enumerate(rulings)
            if (each["rule"], each["episode"], each["path"]) == place
        ),
        None,
    )
    # A later canon round may word the same finding anew; the owner's ruling then follows it.
    if at is not None and rulings[at]["quote"] in kept:
        raise SeriesBibleError(
            f"{rulings[at]['id']} already rules on {finding.rule} at {finding.path} in "
            f"e{finding.episode:02d}"
        )
    ruling_id = str(rulings[at]["id"]) if at is not None else f"ruling-{len(rulings) + 1}"
    entry = {
        "id": ruling_id,
        "log": len(cast(list[object], document["log"])) + 1,
        "rule": finding.rule,
        "episode": finding.episode,
        "path": finding.path,
        "quote": entry_quote,
    }
    new_rulings = [entry if index == at else each for index, each in enumerate(rulings)]
    if at is None:
        new_rulings.append(entry)
    written = write_bible(bible_path, {**document, "rulings": new_rulings}, approval)
    verb = "recorded" if at is None else "renewed"
    LOG.info("%s %s on %s in %s", verb, ruling_id, finding.rule, written.series_id)
    return Recorded(id=ruling_id, renewed=at is not None)


def _kept_quotes(bible_path: Path, document: Mapping[str, object], finding: Finding) -> list[str]:
    """The quotes of the findings the package kept at the ruling's place, which is what the export
    gate matches a ruling against."""
    where = f"e{finding.episode:02d}"
    episode = bible_of(document, str(bible_path)).episode(finding.episode)
    package = package_file(bible_path, episode) if episode is not None else None
    if package is None:
        raise SeriesBibleError(f"{where} has no package to read the finding from")
    try:
        kept = read_json_file(package, "the package")
    except StrictJsonError as error:
        raise SeriesBibleError(str(error)) from error
    tail = kept.get("tail") if isinstance(kept, dict) else None
    found = tail.get("findings") if isinstance(tail, dict) else None
    findings = found if isinstance(found, list) else []
    quotes: list[str] = [
        each["quote"]
        for each in findings
        if isinstance(each, dict)
        and (each.get("rule"), each.get("path")) == (finding.rule, finding.path)
        and isinstance(each.get("quote"), str)
    ]
    if not quotes:
        raise SeriesBibleError(
            f"the package of {where} keeps no {finding.rule} finding at {finding.path}"
        )
    return quotes


def _matching(quotes: list[str], finding: Finding) -> str:
    given = finding.quote.strip()
    for quote in quotes:
        if quote.strip() == given:
            return quote
    wanted = " or ".join(f'"{quote}"' for quote in quotes)
    raise SeriesBibleError(
        f"the quote matches no {finding.rule} finding at {finding.path} in "
        f'e{finding.episode:02d}: given "{given}", wanted {wanted}'
    )


def action(context: SeriesContext) -> Command:
    def configure(parser: argparse.ArgumentParser) -> None:
        actions = parser.add_subparsers(dest="ruling_action", required=True, metavar="action")
        record = actions.add_parser(
            RECORD,
            help="record that a judged finding is wrong",
            description=(
                "Record the owner's word that a judged finding is wrong: canon is unchanged and "
                "the finding no longer blocks its episode. Only a rule a reviewer judges takes a "
                "ruling; a scripted finding is fixed or retconned. `dramakit series show` counts "
                "the rulings per rule. Exit status 0 when the ruling is written, 2 when it cannot "
                "be."
            ),
        )
        record.add_argument("--rule", required=True, help="the judged rule, such as CAN-012")
        record.add_argument("--episode", required=True, type=int, help="the episode's number")
        record.add_argument("--path", required=True, help="where in the package the finding points")
        record.add_argument(
            "--quote-file",
            required=True,
            help="a text file holding the judge's finding as JSON, or its bare quote",
        )
        add_words(record)
        add_series(record)
        record.set_defaults(handler=handle)

    def handle(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
        typed = ["dramakit", "series", "ruling", RECORD, "--rule", args.rule]
        typed += ["--episode", str(args.episode), "--path", args.path]
        typed += ["--quote-file", args.quote_file]
        approval = Approval(command=shlex.join(typed), words=args.words, at=context.now())
        finding = Finding(
            rule=args.rule,
            episode=args.episode,
            path=args.path,
            quote=quote_of(Path(args.quote_file).read_text(encoding="utf-8")),
        )
        ruling = record_ruling(bible_in(args), finding, approval, load_registry())
        verb = "renewed" if ruling.renewed else "recorded"
        out.write(
            f"{verb} {ruling.id}: {args.rule} at {args.path} in e{args.episode:02d} is wrong\n"
        )
        return EXIT_OK

    return Command("ruling", "record the owner's word that a judged finding is wrong", configure)
