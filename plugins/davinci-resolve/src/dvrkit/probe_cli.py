"""The dvr-probe command line: facts about media files and the shot gate for a manifest's plates."""

from __future__ import annotations

import argparse
import io
import json
import logging
import re
import stat
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

from dvrkit.cli import EXIT_FAILED, configure_logging, refuse
from dvrkit.cli_io import MAX_JSON_BYTES, FileTooLargeError, read_capped
from dvrkit.errors import ResolveError
from dvrkit.manifest_checks import media_path
from dvrkit.probe import (
    AudioFacts,
    FfprobeUnavailableError,
    MediaFacts,
    MediaProber,
    ProbeError,
    VideoFacts,
)
from dvrkit.probe_hold import FreezeReader
from dvrkit.probe_rules import (
    AUDIO_CONTENTS,
    DEFAULT_AUDIO_RATE,
    ORIGINS,
    Expectation,
    ProbeRules,
    QcFinding,
)
from dvrkit.report import clipped, quoted
from dvrkit.strict_json import loads_strict

logger = logging.getLogger("dvrkit.probe_cli")

PROG = "dvr-probe"
# The same ceiling as dvr-manifest: a manifest lists a few thousand entries at most.
MAX_MANIFEST_BYTES = MAX_JSON_BYTES
# A path or a shot id comes from the command line or a manifest, so what is shown of it is cut.
PATH_LIMIT = 200
ID_LIMIT = 80
# These statuses promise no file on disk, so a shot in one of them has nothing to probe.
NO_FILE_STATUSES = ("planned", "missing", "refused")
UNREADABLE = "unreadable"
# The expectation field each option sets; manifest mode refuses them because the shots decide.
EXPECTATION_OPTIONS = {
    "planned_s": "--planned-s",
    "fps": "--fps",
    "size": "--size",
    "audio_rate": "--audio-rate",
    "audio_content": "--audio",
    "origin": "--origin",
}
EXAMPLES = """\
examples:
  dvr-probe plates/s1.mp4 --planned-s 5 --fps 24 --size 1920x1080 --audio ambience
  dvr-probe --manifest assembly.json --strict --json
"""

# Digits are counted, so that no number given on the command line can be absurdly long.
_DECIMAL = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,9})?")
_WHOLE = re.compile(r"[0-9]{1,9}")
_SIZE = re.compile(r"([0-9]{1,6})[xX]([0-9]{1,6})")


def _positive(text: str) -> float:
    if _DECIMAL.fullmatch(text) is not None and float(text) > 0:
        return float(text)
    raise argparse.ArgumentTypeError(
        f"expected a positive number such as 5 or 23.976, got {text!r}"
    )


def _hertz(text: str) -> int:
    if _WHOLE.fullmatch(text) is not None and int(text) >= 1:
        return int(text)
    raise argparse.ArgumentTypeError(f"expected a whole number of hertz, got {text!r}")


def _size(text: str) -> tuple[int, int]:
    found = _SIZE.fullmatch(text)
    if found is not None and int(found[1]) >= 1 and int(found[2]) >= 1:
        return int(found[1]), int(found[2])
    raise argparse.ArgumentTypeError(f"expected WIDTHxHEIGHT such as 1920x1080, got {text!r}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Reads the facts of media files with ffprobe and checks them against what "
        "their shot expects. Exit status: 0 nothing failed, 1 a check failed (with --strict, "
        "a warning too), 2 the command could not run.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "files",
        nargs="*",
        type=Path,
        metavar="FILE",
        help="media files to probe, all against the same expectation",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        metavar="MANIFEST",
        help="probe the files of this assembly manifest, each against its own shot, instead of "
        "FILEs; relative paths start at media_root, else at the folder of the manifest",
    )
    parser.add_argument(
        "--shot",
        action="append",
        metavar="ID",
        help="with --manifest: only this shot; repeat it for several",
    )
    expected = parser.add_argument_group(
        "what the files are expected to be", "not with --manifest, which takes them from the shots"
    )
    expected.add_argument("--planned-s", type=_positive, metavar="S", help="planned length in s")
    expected.add_argument("--fps", type=_positive, metavar="N", help="timeline frame rate")
    expected.add_argument("--size", type=_size, metavar="WxH", help="project size, 1920x1080")
    expected.add_argument(
        "--audio-rate",
        type=_hertz,
        metavar="HZ",
        help=f"project sample rate (default {DEFAULT_AUDIO_RATE})",
    )
    expected.add_argument(
        "--audio",
        dest="audio_content",
        choices=AUDIO_CONTENTS,
        help="the sound the shot expects (default none)",
    )
    expected.add_argument(
        "--origin",
        choices=ORIGINS,
        help="where the file comes from (default generated); only still and title may be pictures",
    )
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument(
        "--strict", action="store_true", help="a warning fails the run, as a failure does"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log every step to stderr")
    return parser


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    """Parses the command line and refuses a call that mixes files with a manifest."""
    parser = build_parser()
    names = list(argv)
    cut = names.index("--") if "--" in names else len(names)
    # Intermixed, so that a file may follow an option: dvr-probe a.mp4 --fps 24 b.mp4. The names
    # after "--" are set aside because Python 3.11 loses them in an intermixed parse.
    args = parser.parse_intermixed_args(names[:cut])
    args.files = [*args.files, *(Path(name) for name in names[cut + 1 :])]
    if args.manifest is None:
        if not args.files:
            parser.error("give media files to probe, or --manifest MANIFEST")
        if args.shot:
            parser.error("--shot needs --manifest")
        return args
    if args.files:
        parser.error("media files and --manifest cannot be given together")
    given = [flag for name, flag in EXPECTATION_OPTIONS.items() if getattr(args, name) is not None]
    if given:
        parser.error(f"{', '.join(given)} cannot be given with --manifest; the shots decide")
    return args


@dataclass(frozen=True)
class _Job:
    path: Path
    expectation: Expectation
    shot_id: str | None = None


@dataclass(frozen=True)
class _Skipped:
    shot_id: str
    reason: str


@dataclass(frozen=True)
class _Plan:
    jobs: tuple[_Job, ...]
    skipped: tuple[_Skipped, ...] = ()


@dataclass(frozen=True)
class _Result:
    job: _Job
    facts: MediaFacts | None
    findings: tuple[QcFinding, ...]

    @property
    def failed(self) -> bool:
        return any(finding.level == "fail" for finding in self.findings)

    @property
    def warned(self) -> bool:
        return any(finding.level == "warn" for finding in self.findings)

    def passes(self, strict: bool) -> bool:
        return not (self.failed or (strict and self.warned))


def _read_manifest(path: Path) -> Mapping[str, object]:
    try:
        mode = path.stat().st_mode
    except FileNotFoundError as error:
        raise FileNotFoundError(f"manifest not found: {path}") from error
    if not stat.S_ISREG(mode):
        raise FileNotFoundError(f"manifest path is not a file: {path}")
    try:
        data = read_capped(path, MAX_MANIFEST_BYTES)
    except FileTooLargeError:
        raise ValueError(f"manifest is larger than {MAX_MANIFEST_BYTES} bytes: {path}") from None
    except OSError as error:
        raise OSError(f"cannot read {path}: {error.strerror or error}") from error
    try:
        document = loads_strict(data.decode("utf-8"))
    except UnicodeDecodeError as error:
        raise ValueError(f"manifest {path} is not UTF-8 text: {error.reason}") from error
    except ValueError as error:
        # A repeated key is named in the error, and that key can be as long as the manifest.
        raise ValueError(f"manifest {path} is not JSON: {clipped(str(error))}") from error
    if not isinstance(document, Mapping):
        raise ValueError(f"manifest {path} must hold a JSON object, got {quoted(document)}")
    return document


def _required(entry: Mapping[str, object], key: str, where: str) -> object:
    # A null would pass for "nothing expected" and silently switch a rule of the gate off.
    if key not in entry:
        raise ValueError(f"{where}/{key} is missing; dvr-manifest check names what is wrong")
    if entry[key] is None:
        raise ValueError(f"{where}/{key} is null; dvr-manifest check names what is wrong")
    return entry[key]


def _object(value: object, where: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{where} must be an object, got {quoted(value)}")
    return value


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be a non-empty text, got {quoted(value)}")
    return value


class _ManifestPlanner:
    """Turns a manifest into the files to probe, each with what its shot expects of it."""

    def __init__(self, document: Mapping[str, object], folder: Path) -> None:
        project = _object(_required(document, "project", ""), "/project")
        self._document = document
        self._folder = folder
        self._project: dict[str, Any] = {
            "fps": _required(project, "timeline_fps", "/project"),
            "size": (
                _required(project, "width", "/project"),
                _required(project, "height", "/project"),
            ),
            "audio_rate": (
                _required(project, "audio_rate", "/project")
                if "audio_rate" in project
                else DEFAULT_AUDIO_RATE
            ),
        }
        # Built once before any shot, so that a fault of the project is not blamed on the first.
        self._expectation("/project")

    def plan(self, only: Sequence[str] | None = None) -> _Plan:
        shots = self._shots()
        # A list, not a set: an id in an untrusted document may be a value that cannot be hashed.
        known = [shot.get("shot_id") for _, shot in shots]
        absent = [name for name in only or () if name not in known]
        if absent:
            raise ValueError(
                f"the manifest has no shot {', '.join(quoted(name) for name in absent)}"
            )
        jobs: list[_Job] = []
        skipped: list[_Skipped] = []
        for index, shot in shots:
            if only is not None and shot.get("shot_id") not in only:
                continue
            outcome = self._plan_shot(f"/shots/{index}", shot)
            if isinstance(outcome, _Skipped):
                logger.info("skipping shot %s: %s", quoted(outcome.shot_id), outcome.reason)
                skipped.append(outcome)
            else:
                jobs.append(outcome)
        logger.info("%d shot(s) to probe, %d skipped", len(jobs), len(skipped))
        return _Plan(tuple(jobs), tuple(skipped))

    def _shots(self) -> list[tuple[int, Mapping[str, object]]]:
        shots = _required(self._document, "shots", "")
        if not isinstance(shots, list):
            raise ValueError(f"/shots must be a list, got {quoted(shots)}")
        return [(index, _object(shot, f"/shots/{index}")) for index, shot in enumerate(shots)]

    def _plan_shot(self, where: str, shot: Mapping[str, object]) -> _Job | _Skipped:
        shot_id = _text(_required(shot, "shot_id", where), f"{where}/shot_id")
        status = _text(_required(shot, "status", where), f"{where}/status")
        if status in NO_FILE_STATUSES:
            return _Skipped(shot_id, f"status {status!r} has no file to probe")
        if "file" not in shot:
            return _Skipped(shot_id, "the shot lists no file")
        file = _text(shot["file"], f"{where}/file")
        origin = _required(shot, "origin", where)
        planned_s = _required(shot, "planned_s", where)
        # A window shows part of a longer take, so the file is not held to the planned length.
        windowed = origin == "generated" and "in_s" in shot and "out_s" in shot
        fields: dict[str, Any] = {"planned_s": None if windowed else planned_s, "origin": origin}
        if "audio_content" in shot:
            fields["audio_content"] = shot["audio_content"]
        path = media_path(self._document, self._folder, file)
        return _Job(path, self._expectation(where, fields), shot_id)

    def _expectation(self, where: str, shot_fields: Mapping[str, Any] | None = None) -> Expectation:
        try:
            return Expectation(**self._project, **(shot_fields or {}))
        except ValueError as error:
            # The message quotes a value of the manifest, which can be as long as the manifest.
            raise ValueError(f"{where}: {clipped(str(error))}") from error


def _plan_files(args: argparse.Namespace) -> _Plan:
    given = {name: getattr(args, name) for name in EXPECTATION_OPTIONS}
    expectation = Expectation(**{name: value for name, value in given.items() if value is not None})
    return _Plan(tuple(_Job(path, expectation) for path in args.files))


def _plan(args: argparse.Namespace) -> _Plan:
    if args.manifest is None:
        return _plan_files(args)
    planner = _ManifestPlanner(_read_manifest(args.manifest), args.manifest.parent)
    return planner.plan(args.shot)


def _probe_all(jobs: Sequence[_Job], prober: MediaProber, rules: ProbeRules) -> list[_Result]:
    results = []
    for job in jobs:
        try:
            facts = prober.probe(job.path)
        except FfprobeUnavailableError:
            # Without ffprobe no file can be judged, so the run ends and does not fail each file.
            raise
        except ProbeError as error:
            logger.warning("%s fails as unreadable: %s", quoted(str(job.path)), error)
            finding = QcFinding("fail", UNREADABLE, str(error))
            results.append(_Result(job, None, (finding,)))
        else:
            results.append(_Result(job, facts, rules.findings_for(facts, job.expectation)))
    return results


def _words(*parts: object) -> str:
    return " ".join(str(part) for part in parts if part is not None)


def _picture_text(facts: MediaFacts, video: VideoFacts) -> str:
    size = None if video.width is None or video.height is None else f"{video.width}x{video.height}"
    head = _words("video" if facts.kind == "video" else "picture", video.codec, size)
    if facts.kind != "video":
        return head
    details = []
    if video.r_frame_rate is not None:
        details.append(f"{video.r_frame_rate.value:g} fps")
    if video.frames is not None:
        basis = "" if video.frames_counted else " (the header's claim)"
        details.append(f"{video.frames} frames{basis}")
    if facts.duration_s is not None:
        details.append(f"{facts.duration_s:.3f} s")
    return ", ".join([head, *details])


def _sound_text(audio: AudioFacts) -> str:
    rate = None if audio.sample_rate is None else f"{audio.sample_rate} Hz"
    channels = None if audio.channels is None else f"{audio.channels} ch"
    return _words("sound", audio.codec, rate, channels)


def _describe(facts: MediaFacts) -> str:
    parts = []
    if facts.video is not None:
        parts.append(_picture_text(facts, facts.video))
    if facts.audio is not None:
        parts.append(_sound_text(facts.audio))
    return "; ".join(parts) or "no picture and no sound"


def _heading(result: _Result) -> str:
    shown = clipped(str(result.job.path), PATH_LIMIT)
    if result.job.shot_id is None:
        return shown
    return f"{shown} (shot {clipped(result.job.shot_id, ID_LIMIT)})"


def _summary(results: Sequence[_Result], skipped: Sequence[_Skipped]) -> str:
    failed = sum(result.failed for result in results)
    warned = sum(result.warned and not result.failed for result in results)
    noun = "file" if len(results) == 1 else "files"
    text = (
        f"{len(results)} {noun}: {failed} fail, {warned} warn, {len(results) - failed - warned} ok"
    )
    return f"{text}; {len(skipped)} skipped" if skipped else text


def _as_text(results: Sequence[_Result], skipped: Sequence[_Skipped]) -> str:
    lines = []
    for result in results:
        lines.append(_heading(result))
        if result.facts is not None:
            lines.append(f"  {_describe(result.facts)}")
        lines.extend(f"  {item.level} {item.code}: {item.message}" for item in result.findings)
        if not result.findings:
            lines.append("  ok")
    lines.extend(f"skipped {clipped(item.shot_id, ID_LIMIT)}: {item.reason}" for item in skipped)
    return "\n".join([*lines, _summary(results, skipped)]) + "\n"


def _file_entry(result: _Result, strict: bool) -> dict[str, object]:
    entry: dict[str, object] = {"path": str(result.job.path)}
    if result.job.shot_id is not None:
        entry["shot_id"] = result.job.shot_id
    entry["ok"] = result.passes(strict)
    entry["facts"] = None if result.facts is None else result.facts.as_dict()
    entry["findings"] = [finding.as_dict() for finding in result.findings]
    return entry


def _as_json(results: Sequence[_Result], skipped: Sequence[_Skipped], strict: bool) -> str:
    payload = {
        "tool": PROG,
        "files": [_file_entry(result, strict) for result in results],
        "skipped": [{"shot_id": item.shot_id, "reason": item.reason} for item in skipped],
    }
    return json.dumps(payload, indent=2) + "\n"


def execute(
    args: argparse.Namespace, out: TextIO, err: TextIO, prober: MediaProber | None = None
) -> int:
    """Probes the files the arguments name; `err` gets the reason when the run could not start."""
    try:
        plan = _plan(args)
        logger.info("probing %d file(s) (strict=%s)", len(plan.jobs), args.strict)
        results = _probe_all(plan.jobs, prober or MediaProber(holds=FreezeReader()), ProbeRules())
    except (ResolveError, ValueError, OSError) as error:
        logger.warning("the run cannot start: %s", error)
        return refuse(PROG, err, error)
    passed = all(result.passes(args.strict) for result in results)
    status = 0 if passed else EXIT_FAILED
    logger.info(
        "%d file(s) probed, %d skipped: exit status %d", len(results), len(plan.skipped), status
    )
    if args.json:
        out.write(_as_json(results, plan.skipped, args.strict))
    else:
        out.write(_as_text(results, plan.skipped))
    return status


def _escape_unencodable(stream: TextIO) -> None:
    # A path is quoted in the result, and a character the stream cannot encode must not end the run.
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="backslashreplace")


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    configure_logging(args.verbose)
    _escape_unencodable(sys.stdout)
    return execute(args, sys.stdout, sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
