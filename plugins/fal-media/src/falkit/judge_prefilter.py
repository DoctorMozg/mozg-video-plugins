"""The prefilter's verdict on a fetched file before the judge looks: its measures kept beside it,
and a fail only where the file holds nothing to judge or repeats a take of another shot.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from falkit.config import PLUGIN_ROOT, plugin_version
from falkit.data_reader import DataReader
from falkit.errors import FalError
from falkit.estimate_render import JsonObject
from falkit.fetch_process import ProcessRunner
from falkit.frame_hash import distance
from falkit.judge_files import JudgedFile
from falkit.media_files import sha256_of
from falkit.media_kinds import VIDEO
from falkit.metrics_file import Method, MetricsFileError, read_metrics, record_metrics
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus
from falkit.prefilter_measure import (
    PrefilterError,
    PrefilterValues,
    frame_rasters,
    grey_of,
    measure_prefilter,
)
from falkit.report_json import to_json
from falkit.schemas_pin import replace_file
from falkit.strict_json import StrictJsonError, read_json_file
from falkit.text import quoted
from falkit.validate import is_number, is_sha256, is_whole

LOG = logging.getLogger(__name__)

PREFILTER_PATH = PLUGIN_ROOT / "data" / "prefilter.json"
SCHEMA_VERSION = 1
# The codes of the fails, which are the codes of the `check` findings they record.
BLACK, FLAT, DUPLICATE = "prefilter_black", "prefilter_flat", "prefilter_duplicate"
CODES = (BLACK, FLAT, DUPLICATE)
MEASURE = "prefilter"
CHECK_SUFFIX = ".prefilter.json"
CHECK_SCHEMA_VERSION = 1
_FETCHED = ("fetched", "verified")
_VIDEO_REQUEST = "video"
# Name -> (lowest, highest, whole number): a value outside is a slip of the unit, not a setting.
_BOUNDS: Mapping[str, tuple[float, float, bool]] = {
    "black_brightest": (0.001, 0.5, False),
    "flat_spread": (0.001, 0.5, False),
    "candidate_bits": (0, 32, True),
    "duplicate_levels": (0.01, 32, False),
}


class PrefilterRulesError(FalError):
    """The prefilter data file breaks a rule of its own format."""


class CheckRecordError(FalError):
    """The prefilter's record beside a file cannot be used; the message says why."""


@dataclass(frozen=True)
class PrefilterRules:
    """The thresholds of data/prefilter.json (UNTESTED), each in the unit the file names."""

    version: str
    decided_on: date
    black_brightest: float
    flat_spread: float
    candidate_bits: int
    duplicate_levels: float

    @classmethod
    def parse(cls, document: object, origin: str = "prefilter data") -> PrefilterRules:
        return _Reader(origin).check(document)

    @classmethod
    def load(cls, path: Path = PREFILTER_PATH) -> PrefilterRules:
        try:
            document = read_json_file(path, "prefilter data")
        except (StrictJsonError, OSError) as error:
            raise PrefilterRulesError(str(error)) from error
        return cls.parse(document, str(path))


class _Reader(DataReader):
    def __init__(self, origin: str) -> None:
        super().__init__(origin, PrefilterRulesError)

    def check(self, document: object) -> PrefilterRules:
        top = self.as_object(document, "the file")
        keys = ("schema_version", "version", "decided_on", "source", "what", "thresholds")
        self.require_keys(top, "the file", keys)
        version = top["schema_version"]
        if not is_whole(version) or version != SCHEMA_VERSION:
            raise self.failure("schema_version", f"must be {SCHEMA_VERSION}, got {quoted(version)}")
        self.require_text(top, "source", "the file")
        self.require_text(top, "what", "the file")
        body = self.as_object(top["thresholds"], "thresholds")
        self.require_keys(body, "thresholds", tuple(_BOUNDS))
        values = {name: self._value(body[name], name) for name in _BOUNDS}
        return PrefilterRules(
            version=self.require_text(top, "version", "the file"),
            decided_on=self.require_day(top, "decided_on", "the file"),
            black_brightest=values["black_brightest"],
            flat_spread=values["flat_spread"],
            candidate_bits=int(values["candidate_bits"]),
            duplicate_levels=values["duplicate_levels"],
        )

    def _value(self, raw: object, name: str) -> float:
        where = f"thresholds/{name}"
        body = self.as_object(raw, where)
        self.require_keys(body, where, ("value", "unit", "means"))
        self.require_text(body, "unit", where)
        self.require_text(body, "means", where)
        value, (lowest, highest, whole) = body["value"], _BOUNDS[name]
        fits = is_whole(value) if whole else is_number(value)
        if not fits or not isinstance(value, int | float) or not lowest <= value <= highest:
            kind = "a whole number" if whole else "a number"
            raise self.failure(
                f"{where}/value", f"must be {kind} from {lowest} to {highest}, got {quoted(value)}"
            )
        return float(value)


@lru_cache(maxsize=1)
def shipped_prefilter() -> PrefilterRules:
    return PrefilterRules.load()


@dataclass(frozen=True)
class OtherTake:
    """A fetched take of another video request, by the path and the bytes the ledger recorded."""

    step_id: str
    sha256: str
    path: Path


@dataclass(frozen=True)
class PrefilterFail:
    """A fail the prefilter can tell alone: its code and what was measured."""

    code: str
    evidence: str


@dataclass(frozen=True)
class PrefilterVerdict:
    """The measures of a file, the take it repeats if any, its fails, and the takes not compared."""

    values: PrefilterValues
    duplicate_of: OtherTake | None
    fails: tuple[PrefilterFail, ...]
    not_compared: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return not self.fails

    def as_document(self) -> JsonObject:
        """The `prefilter` measure as the metrics file and the ledger keep it."""
        found = self.values.as_document()
        if self.duplicate_of is not None:
            found["duplicate_of"] = self.duplicate_of.sha256
        return found

    def lines(self) -> list[str]:
        """The values, then each fail and the takes left out of the comparison, a line each."""
        values = self.values
        shown = (
            f"prefilter: exposure {values.exposure:.3f}, blur {values.blur:.2f}, warm share "
            f"{values.warm_share:.3f} (display only), hash {values.hash}"
        )
        found = [f"{shown}: {'passes' if self.passed else 'fails'}"]
        found += [f"{fail.code}: {fail.evidence}" for fail in self.fails]
        if self.not_compared:
            found.append(f"prefilter could not compare: {'; '.join(self.not_compared)}")
        return found


def check_path(file: Path) -> Path:
    return file.with_name(file.name + CHECK_SUFFIX)


def write_check(file: Path, sha256: str, verdict: PrefilterVerdict, rules: PrefilterRules) -> Path:
    """Keeps the fails beside the file; a record of the same fails of these bytes stays as it was,
    so its time, which dates the findings, is the time they were first found."""
    if not is_sha256(sha256):
        raise ValueError(f"sha256 must be 64 hex digits, got {quoted(sha256)}")
    path = check_path(file)
    codes = [fail.code for fail in verdict.fails]
    try:
        kept = read_check(file, sha256)
    except CheckRecordError as error:
        LOG.info("the prefilter record %s is written again: %s", path.name, error)
        kept = None
    if kept is not None and [fail.code for fail in kept] == codes:
        return path
    document = {
        "schema_version": CHECK_SCHEMA_VERSION,
        "file": file.name,
        "sha256": sha256,
        "rules": rules.version,
        "fails": [{"code": fail.code, "evidence": fail.evidence} for fail in verdict.fails],
    }
    replace_file(path, to_json(document).encode("utf-8"))
    LOG.info("kept the prefilter's %s of %s in %s", codes or "pass", file.name, path.name)
    return path


def read_check(file: Path, sha256: str) -> tuple[PrefilterFail, ...] | None:
    """The fails the prefilter kept beside the file; None when it never looked at the file."""
    path = check_path(file)
    if not path.exists():
        return None
    try:
        document = read_json_file(path, "the prefilter record")
    except (StrictJsonError, OSError) as error:
        raise CheckRecordError(str(error)) from error
    if not isinstance(document, Mapping) or document.get("schema_version") != CHECK_SCHEMA_VERSION:
        raise CheckRecordError(f"it is not a prefilter record of version {CHECK_SCHEMA_VERSION}")
    if document.get("sha256") != sha256:
        raise CheckRecordError("it was made for other bytes than the file holds")
    fails = document.get("fails")
    if not isinstance(fails, list):
        raise CheckRecordError("it lists no fails")
    found = []
    for fail in fails:
        code = fail.get("code") if isinstance(fail, Mapping) else None
        evidence = fail.get("evidence") if isinstance(fail, Mapping) else None
        if code not in CODES or not isinstance(evidence, str) or not evidence.strip():
            raise CheckRecordError(f"a fail is a known code with its evidence, got {quoted(fail)}")
        found.append(PrefilterFail(str(code), evidence))
    return tuple(found)


def skip_lines(step_id: str, judged: JudgedFile, verdict: PrefilterVerdict) -> list[str]:
    """What `judge sheet` says in place of the sheet when the prefilter fails the take."""
    return [
        f"judge sheet: {step_id}: the prefilter fails {judged.path.name}, so no judge is asked",
        f"file: {judged.path}",
        *verdict.lines(),
        "held: each fail is an open blocker from the check, which holds every request that "
        "takes this file for the user's gate, as a flag does",
    ]


def skip_document(
    plan_id: str, step_id: str, judged: JudgedFile, verdict: PrefilterVerdict
) -> JsonObject:
    return {
        "plan_id": plan_id,
        "request": step_id,
        "kind": judged.kind,
        "file": str(judged.path),
        "sha256": judged.sha256,
        "attempt": judged.attempt,
        "judge": "skipped",
        "prefilter": verdict.as_document(),
        "fails": [{"code": fail.code, "evidence": fail.evidence} for fail in verdict.fails],
        "not_compared": list(verdict.not_compared),
    }


def other_takes(status: PlanStatus, step_id: str) -> list[OtherTake]:
    """Every file fetched for the takes of the plan's other video requests, in plan order."""
    found = []
    for item in status.steps:
        if item.step.id == step_id or item.step.kind != _VIDEO_REQUEST:
            continue
        for take in item.takes:
            if take.entry.state not in _FETCHED:
                continue
            for record in take.entry.files:
                path, digest = record.get("path"), record.get("sha256")
                if isinstance(path, str) and path.strip() and is_sha256(digest):
                    found.append(OtherTake(item.step.id, str(digest), Path(path)))
    return found


def frame_difference(first: Sequence[bytes], second: Sequence[bytes]) -> float | None:
    """The largest mean grey difference of two frames at one place in two takes; None when the
    takes were sampled to a different number of frames, which no repeat is."""
    if not first or len(first) != len(second):
        return None
    worst = 0.0
    for one, other in zip(first, second, strict=True):
        if len(one) != len(other) or not one:
            raise ValueError(
                f"two frames of one size are compared, got {len(one)} and {len(other)}"
            )
        worst = max(worst, sum(abs(a - b) for a, b in zip(one, other, strict=True)) / len(one))
    return worst


def prefilter_fails(
    values: PrefilterValues, duplicate: OtherTake | None, rules: PrefilterRules
) -> tuple[PrefilterFail, ...]:
    """The fails the values and the repeat found make under the rules; a black file is not
    called flat as well."""
    fails = []
    if values.brightest <= rules.black_brightest:
        fails.append(
            PrefilterFail(
                BLACK,
                f"the brightest of its {values.frames} sampled frames has a mean grey of "
                f"{values.brightest:.3f} of white, black being {rules.black_brightest} or less",
            )
        )
    elif values.widest_spread <= rules.flat_spread:
        fails.append(
            PrefilterFail(
                FLAT,
                f"none of its {values.frames} sampled frames spreads its grey wider than "
                f"{values.widest_spread:.3f} of the scale, one tone being {rules.flat_spread} "
                "or less",
            )
        )
    if duplicate is not None:
        fails.append(
            PrefilterFail(
                DUPLICATE,
                f"its sampled frames repeat {quoted(duplicate.path.name)}, a take of "
                f"{duplicate.step_id}, to within {rules.duplicate_levels} grey levels",
            )
        )
    return tuple(fails)


class Prefilter:
    """Measures a file, finds the take of another shot it may repeat, keeps the measures beside
    it, and fails it only on what data/prefilter.json decides."""

    def __init__(self, runner: ProcessRunner, rules: PrefilterRules) -> None:
        self._runner = runner
        self._rules = rules

    def verdict(self, status: PlanStatus, step: Step, judged: JudgedFile) -> PrefilterVerdict:
        values = measure_prefilter(judged.path, self._runner)
        duplicate: OtherTake | None = None
        not_compared: tuple[str, ...] = ()
        if judged.kind == VIDEO:
            duplicate, not_compared = self._repeat(other_takes(status, step.id), judged, values)
        verdict = PrefilterVerdict(
            values, duplicate, prefilter_fails(values, duplicate, self._rules), not_compared
        )
        record_metrics(judged.path, judged.sha256, {MEASURE: verdict.as_document()}, _method())
        LOG.info("prefilter of %s at %s: %s", judged.path.name, step.id, verdict.fails or "passes")
        return verdict

    def _repeat(
        self, others: list[OtherTake], judged: JudgedFile, values: PrefilterValues
    ) -> tuple[OtherTake | None, tuple[str, ...]]:
        near: list[tuple[int, OtherTake]] = []
        not_compared: list[str] = []
        own: list[bytes] | None = None
        for other in others:
            try:
                bits = distance(values.hash, self._hash_of(other))
            except _CANNOT_COMPARE as error:
                not_compared.append(_not_compared(other, error))
                continue
            if bits <= self._rules.candidate_bits:
                near.append((bits, other))
        for bits, other in sorted(near, key=lambda each: each[0]):
            own = own if own is not None else self._greys(judged.path)
            try:
                difference = frame_difference(own, self._greys(other.path))
            except _CANNOT_COMPARE as error:
                not_compared.append(_not_compared(other, error))
                continue
            LOG.debug("prefilter: %s, %d bits from %s: %s", judged.path, bits, other, difference)
            if difference is not None and difference <= self._rules.duplicate_levels:
                return other, tuple(not_compared)
        return None, tuple(not_compared)

    def _hash_of(self, other: OtherTake) -> str:
        """The hash kept beside the other take, measured and kept now where none is."""
        kept = read_metrics(other.path, other.sha256)
        measured = kept.get(MEASURE) if kept is not None else None
        if isinstance(measured, Mapping) and isinstance(measured.get("hash"), str):
            return str(measured["hash"])
        if not other.path.is_file():
            raise _Gone("it is not on disk")
        if sha256_of(other.path)[0] != other.sha256:
            raise _Gone("its bytes changed after the fetch")
        values = measure_prefilter(other.path, self._runner)
        record_metrics(other.path, other.sha256, {MEASURE: values.as_document()}, _method())
        return values.hash

    def _greys(self, path: Path) -> list[bytes]:
        return [grey_of(raster) for raster in frame_rasters(path, self._runner)]


class _Gone(FalError):
    """The take the ledger recorded is no longer the file on disk."""


# What leaves one take of another shot out of the comparison, named in the verdict instead.
_CANNOT_COMPARE = (_Gone, PrefilterError, MetricsFileError, OSError)


def _not_compared(other: OtherTake, error: Exception) -> str:
    LOG.warning("prefilter cannot compare %s of %s: %s", other.path, other.step_id, error)
    return f"{other.path.name} of {other.step_id} ({error})"


def _method() -> tuple[Method, ...]:
    return (Method(MEASURE, f"falkit {plugin_version()}"),)
