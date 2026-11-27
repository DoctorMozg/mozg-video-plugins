"""What `dvr-init detect` reports: the doctor's checks plus the facts init needs to choose."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from dvrkit.doctor import Visit, judge_visit
from dvrkit.guard_config import config_path, home_folder
from dvrkit.init_sources import InitSources
from dvrkit.mcp_scan import SERVER_PROGRAM, McpScan, McpScanner, Registration
from dvrkit.readings import value_of
from dvrkit.report import Report, clipped

logger = logging.getLogger(__name__)

TITLE = "detect"
# A name or a path from a settings file is data and may be long, so it is cut before it is shown.
MAX_SHOWN = 120
# Past this length the text points to `claude mcp list` instead: a command too long to copy whole
# removes nothing when copied in part. The JSON keeps the full command.
MAX_REMOVAL = 2 * MAX_SHOWN
_NOT_WATCHED = 'NOT watched by the guard: its name has neither "davinci" nor "resolve"'
_REGISTER_AGAIN = 'register it again under a name that contains "resolve" or "davinci"'


def volumes_of(visit: Visit) -> tuple[str, ...]:
    """Resolve's Media Storage volumes; none when it did not answer."""
    facts = value_of(visit.facts)
    return facts.volumes if facts is not None else ()


@dataclass(frozen=True)
class Detection:
    """One look at the machine: the checks, the volumes, the config file, the MCP registrations."""

    report: Report
    volumes: tuple[str, ...]
    config_file: Path
    scan: McpScan

    @property
    def exit_code(self) -> int:
        return self.report.exit_code

    def as_dict(self) -> dict[str, object]:
        registrations = [
            {
                "scope": item.scope,
                "name": item.name,
                "command": item.command,
                "source": str(item.source),
                "watched": item.watched,
                "removal": item.removal,
            }
            for item in self.scan.found
        ]
        return {
            **self.report.as_dict(),
            "volumes": list(self.volumes),
            "config_file": str(self.config_file),
            "mcp": {"registrations": registrations, "problems": list(self.scan.problems)},
        }

    def as_json(self) -> str:
        return json.dumps(self.as_dict(), indent=2)

    def render(self) -> str:
        volumes = ", ".join(clipped(volume, MAX_SHOWN) for volume in self.volumes)
        return "\n".join(
            [
                self.report.render(),
                f"Media Storage volumes: {volumes or 'none (Resolve did not answer)'}",
                f"config file: {clipped(str(self.config_file), MAX_SHOWN)}",
                *_registration_lines(self.scan),
            ]
        )


class Detector:
    """Looks at the machine, Resolve and Claude's settings; it changes nothing."""

    def __init__(self, sources: InitSources) -> None:
        self._sources = sources

    def detect(self) -> Detection:
        sources = self._sources
        visit = sources.doctor.visit()
        scanner = McpScanner(
            sources.read, home=home_folder(sources.env), project_dir=sources.project_dir
        )
        detection = Detection(
            report=Report(TITLE, judge_visit(visit)),
            volumes=volumes_of(visit),
            config_file=config_path(sources.env),
            scan=scanner.scan(),
        )
        logger.info(
            "detected %d volume(s) and %d registration(s) of %s",
            len(detection.volumes),
            len(detection.scan.found),
            SERVER_PROGRAM,
        )
        return detection


def _registration_lines(scan: McpScan) -> list[str]:
    heading = "MCP registrations of Resolve's server:"
    if not scan.found:
        lines = [f"{heading} none found"]
    else:
        lines = [f"{heading} {len(scan.found)} found; the plugin does not use them"]
        for item in scan.found:
            lines += _registration(item)
    lines += [f"not read: {clipped(problem)}" for problem in scan.problems]
    return lines


def _registration(item: Registration) -> list[str]:
    """The line for one registration, and a second one when its calls escape the guard."""
    name, command = clipped(item.name, MAX_SHOWN), clipped(item.command, MAX_SHOWN)
    source = clipped(str(item.source), MAX_SHOWN)
    if item.watched:
        return [f"  {item.scope}: {name} runs {command} (in {source}); the guard watches it"]
    return [
        f"  {item.scope}: {name} runs {command} (in {source}); {_NOT_WATCHED}",
        _unwatched_advice(item),
    ]


def _unwatched_advice(item: Registration) -> str:
    advice = f"    its tool calls pass the guard unseen; {_REGISTER_AGAIN}, or remove it"
    # A command made from such a name could not be shown faithfully, and a wrong one removes
    # nothing.
    if not item.name.isprintable() or len(item.removal) > MAX_REMOVAL:
        return f"{advice} (its name is too long or unprintable: find it with `claude mcp list`)"
    return f"{advice}: {item.removal}"
