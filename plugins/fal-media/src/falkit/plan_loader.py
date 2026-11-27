"""Reads a generation-plan against its contract; every fault is collected with its place."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from falkit.expect import Expect, ExpectError
from falkit.keep_out import KeepOut
from falkit.models import KINDS, Kind
from falkit.plan_context import ContextError, RequestContext
from falkit.plan_joins import Join, join_problems, read_joins
from falkit.plan_model import (
    FILL_KINDS,
    KEYS,
    PREMISES,
    REPAIR_KINDS,
    Defaults,
    FillKind,
    Fills,
    Insert,
    Key,
    Links,
    Plan,
    PlanSeries,
    Premise,
    Repair,
    RepairKind,
    Step,
    id_problem,
    out_problem,
)
from falkit.plan_provenance import PromptSource, read_prompt_source
from falkit.plan_shows import RequestShows
from falkit.shows_reading import ShowsError
from falkit.strict_json import read_json_file
from falkit.text import quoted
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

# Before 1.0 the minor plays the role of the major, so any patch of a series is read. 0.2 to 0.19
# only added fields, so an earlier plan means the same, and it may carry them: they are read
# whatever the version.
_SERIES = tuple(f"0.{minor}" for minor in range(1, 20))
_VERSION = re.compile(rf"(?:{'|'.join(map(re.escape, _SERIES))})\.[0-9]+")
_TOP_FIELDS = (
    "contract_version",
    "plan_id",
    "project",
    "output_dir",
    "film_folder",
    "series",
    "defaults",
    "requests",
)
_SERIES_FIELDS = ("series_id", "bible")
_DEFAULT_FIELDS = ("resolution", "aspect_ratio", "generate_audio")
_REQUEST_FIELDS = (
    "id",
    "kind",
    "endpoint",
    "input",
    "depends_on",
    "expect",
    "links",
    "context",
    "shows",
    "premise",
    "key",
    "joins",
    "fills",
    "fixes",
    "redraws",
    "repairs",
    "insert",
    "keep_out",
    "prompt_source",
    "out",
    "priority",
    "est_usd",
)
_REPAIR_FIELDS = ("kind", "of")
_INSERT_FIELDS = ("over", "at_s", "seconds")
_KEEP_OUT_FIELDS = ("what", "instead")
_FILL_FIELDS = ("after", "kind", "seconds")
_LINK_FIELDS = ("shot_id", "asset_id", "narration_id", "cue_id")


class PlanReadError(ValueError):
    """The plan breaks its contract; the message names the file and the first fault."""

    def __init__(self, path: Path, problems: Sequence[str]) -> None:
        more = len(problems) - 1
        tail = f" (and {more} more; `falkit plan check` lists them)" if more else ""
        super().__init__(f"plan {path}: {problems[0]}{tail}")
        self.problems = tuple(problems)


@dataclass(frozen=True)
class ParsedPlan:
    """The plan when it fits the contract, else no plan and every fault found in it."""

    plan: Plan | None
    problems: tuple[str, ...]


def _join(at: str, key: str) -> str:
    return f"{at}/{key}" if at else key


class _Reader:
    """One pass over a parsed document; a fault is noted and the pass goes on to the next field."""

    def __init__(self) -> None:
        self.problems: list[str] = []

    def plan(self, document: object) -> Plan | None:
        if not isinstance(document, dict):
            self.problems.append(f"the plan must be an object, got {quoted(document)}")
            return None
        self._version(document)
        plan_id = self._text(document, "plan_id", "")
        project = self._text(document, "project", "")
        output_dir = self._optional_text(document, "output_dir", "")
        film_folder = self._optional_text(document, "film_folder", "")
        series = self._series(document)
        defaults = self._defaults(document)
        steps = self._steps(document.get("requests"))
        self._outs_have_a_film(document, steps)
        self._unknown(document, _TOP_FIELDS, "the plan")
        # Pairing needs every join read, or a broken entry would leave its partner looking alone.
        if not self.problems:
            self.problems.extend(join_problems(steps))
        if self.problems or plan_id is None or project is None:
            return None
        return Plan(plan_id, project, tuple(steps), output_dir, defaults, film_folder, series)

    def _version(self, document: Mapping[str, object]) -> None:
        found = document.get("contract_version")
        if not isinstance(found, str) or not _VERSION.fullmatch(found):
            *earlier, newest = _SERIES
            self.problems.append(
                f"contract_version must be a {', '.join(earlier)} or {newest} version such as "
                f"{newest}.0, got {quoted(found)}"
            )

    def _unknown(self, body: Mapping[str, object], known: Sequence[str], where: str) -> None:
        unknown = sorted(str(key) for key in body if key not in known)
        if unknown:
            self.problems.append(
                f"{where} has fields the contract does not know: {', '.join(unknown)}"
            )

    def _text(self, body: Mapping[str, object], key: str, at: str) -> str | None:
        value = body.get(key)
        if isinstance(value, str) and value.strip():
            return value
        self.problems.append(f"{_join(at, key)} must be a non-empty text, got {quoted(value)}")
        return None

    def _optional_text(self, body: Mapping[str, object], key: str, at: str) -> str | None:
        return self._text(body, key, at) if key in body else None

    def _series(self, document: Mapping[str, object]) -> PlanSeries | None:
        if "series" not in document:
            return None
        raw = document["series"]
        if not isinstance(raw, dict):
            self.problems.append(f"series must be an object, got {quoted(raw)}")
            return None
        self._unknown(raw, _SERIES_FIELDS, "series")
        series_id = self._text(raw, "series_id", "series")
        bible = self._text(raw, "bible", "series")
        if series_id is not None and (problem := id_problem(series_id)) is not None:
            self.problems.append(f"series/series_id {problem}, got {quoted(series_id)}")
            return None
        if series_id is None or bible is None:
            return None
        return PlanSeries(series_id, bible)

    def _defaults(self, document: Mapping[str, object]) -> Defaults:
        if "defaults" not in document:
            return Defaults()
        raw = document["defaults"]
        if not isinstance(raw, dict):
            self.problems.append(f"defaults must be an object, got {quoted(raw)}")
            return Defaults()
        self._unknown(raw, _DEFAULT_FIELDS, "defaults")
        audio = raw.get("generate_audio")
        if "generate_audio" in raw and not isinstance(audio, bool):
            self.problems.append(
                f"defaults/generate_audio must be true or false, got {quoted(audio)}"
            )
            audio = None
        return Defaults(
            resolution=self._optional_text(raw, "resolution", "defaults"),
            aspect_ratio=self._optional_text(raw, "aspect_ratio", "defaults"),
            generate_audio=audio,
        )

    def _steps(self, raw: object) -> list[Step]:
        if not isinstance(raw, list) or not raw:
            self.problems.append("requests must be a list of at least one request")
            return []
        found = (self._step(index, entry) for index, entry in enumerate(raw))
        return [step for step in found if step is not None]

    def _step(self, index: int, entry: object) -> Step | None:
        at = f"requests[{index}]"
        if not isinstance(entry, dict):
            self.problems.append(f"{at} must be an object, got {quoted(entry)}")
            return None
        step_id = self._id(entry, at)
        kind = self._kind(entry, at)
        endpoint = self._text(entry, "endpoint", at)
        request_input = self._input(entry, at)
        depends_on = self._depends_on(entry, at)
        expect = self._expect(entry, at)
        links = self._links(entry, at)
        context = self._context(entry, at)
        shows = self._shows(entry, at)
        premise = self._premise(entry, at)
        key = self._key(entry, kind, at)
        joins = self._joins(entry, at)
        fills = self._fills(entry, kind, at)
        fixes = self._request_id(entry, "fixes", at)
        redraws = self._request_id(entry, "redraws", at)
        self._not_both(fixes, redraws, at)
        repairs = self._repairs(entry, kind, at)
        insert = self._insert(entry, kind, at)
        keep_out = self._keep_out(entry, at)
        out = self._out(entry, at)
        priority = self._priority(entry, at)
        est_usd = self._est_usd(entry, at)
        prompt_source = self._prompt_source(entry, at)
        self._unknown(entry, _REQUEST_FIELDS, at)
        if step_id is None or kind is None or endpoint is None or request_input is None:
            return None
        return Step(
            index,
            step_id,
            kind,
            endpoint,
            request_input,
            depends_on=depends_on,
            expect=expect,
            links=links,
            priority=priority,
            est_usd=est_usd,
            out=out,
            context=context,
            shows=shows,
            fixes=fixes,
            redraws=redraws,
            repairs=repairs,
            premise=premise,
            key=key,
            joins=joins,
            insert=insert,
            fills=fills,
            keep_out=keep_out,
            prompt_source=prompt_source,
        )

    def _prompt_source(self, body: Mapping[str, object], at: str) -> PromptSource | None:
        if "prompt_source" not in body:
            return None
        return read_prompt_source(body["prompt_source"], f"{at}/prompt_source", self.problems)

    def _id(self, body: Mapping[str, object], at: str) -> str | None:
        found = self._text(body, "id", at)
        problem = None if found is None else id_problem(found)
        if problem is None:
            return found
        self.problems.append(f"{at}/id {problem}, got {quoted(found)}")
        return None

    def _kind(self, body: Mapping[str, object], at: str) -> Kind | None:
        found = self._text(body, "kind", at)
        if found is None or found in KINDS:
            return cast("Kind | None", found)
        self.problems.append(f"{at}/kind must be one of {', '.join(KINDS)}, got {quoted(found)}")
        return None

    def _input(self, body: Mapping[str, object], at: str) -> Mapping[str, object] | None:
        found = body.get("input")
        if isinstance(found, dict):
            return found
        self.problems.append(f"{at}/input must be an object, got {quoted(found)}")
        return None

    def _depends_on(self, body: Mapping[str, object], at: str) -> tuple[str, ...]:
        if "depends_on" not in body:
            return ()
        raw = body["depends_on"]
        if not isinstance(raw, list):
            self.problems.append(
                f"{at}/depends_on must be a list of request ids, got {quoted(raw)}"
            )
            return ()
        found: list[str] = []
        for position, item in enumerate(raw):
            where = f"{at}/depends_on[{position}]"
            if not isinstance(item, str):
                self.problems.append(f"{where} must be a request id, got {quoted(item)}")
            elif (problem := id_problem(item)) is not None:
                self.problems.append(f"{where} {problem}, got {quoted(item)}")
            elif item in found:
                self.problems.append(f"{at}/depends_on lists {quoted(item)} twice")
            else:
                found.append(item)
        return tuple(found)

    def _expect(self, body: Mapping[str, object], at: str) -> Expect:
        if "expect" not in body:
            return Expect()
        try:
            return Expect.read(body["expect"], f"{at}/expect")
        except ExpectError as error:
            self.problems.append(str(error))
            return Expect()

    def _links(self, body: Mapping[str, object], at: str) -> Links:
        if "links" not in body:
            return Links()
        raw = body["links"]
        if not isinstance(raw, dict):
            self.problems.append(f"{at}/links must be an object, got {quoted(raw)}")
            return Links()
        where = f"{at}/links"
        self._unknown(raw, _LINK_FIELDS, where)
        return Links(**{name: self._optional_text(raw, name, where) for name in _LINK_FIELDS})

    def _context(self, body: Mapping[str, object], at: str) -> RequestContext | None:
        if "context" not in body:
            return None
        try:
            return RequestContext.read(body["context"], f"{at}/context")
        except ContextError as error:
            self.problems.append(str(error))
            return None

    def _shows(self, body: Mapping[str, object], at: str) -> RequestShows | None:
        if "shows" not in body:
            return None
        try:
            return RequestShows.read(body["shows"], f"{at}/shows")
        except ShowsError as error:
            self.problems.append(str(error))
            return None

    def _premise(self, body: Mapping[str, object], at: str) -> tuple[Premise, ...]:
        """The premise classes of a request: words of the contract's closed list, each once."""
        if "premise" not in body:
            return ()
        raw = body["premise"]
        if not isinstance(raw, list) or not raw:
            self.problems.append(
                f"{at}/premise must be a list of at least one premise class, got {quoted(raw)}"
            )
            return ()
        found: list[Premise] = []
        for position, item in enumerate(raw):
            if not isinstance(item, str) or item not in PREMISES:
                self.problems.append(
                    f"{at}/premise[{position}] must be one of {', '.join(PREMISES)}, "
                    f"got {quoted(item)}"
                )
            elif item in found:
                self.problems.append(f"{at}/premise lists {quoted(item)} twice")
            else:
                found.append(cast("Premise", item))
        return tuple(found)

    def _key(self, body: Mapping[str, object], kind: Kind | None, at: str) -> Key | None:
        """The key of the request's shot; only a take has candidates, so only a video request."""
        if "key" not in body:
            return None
        found = body["key"]
        if kind is not None and kind != "video":
            self.problems.append(
                f"{at}/key is on a request of kind {kind}; "
                "only a video request is a key shot's take"
            )
        if isinstance(found, str) and found in KEYS:
            return cast("Key", found)
        self.problems.append(f"{at}/key must be one of {', '.join(KEYS)}, got {quoted(found)}")
        return None

    def _joins(self, body: Mapping[str, object], at: str) -> tuple[Join, ...]:
        if "joins" not in body:
            return ()
        try:
            return read_joins(body["joins"], f"{at}/joins")
        except ShowsError as error:
            self.problems.append(str(error))
            return ()

    def _keep_out(self, body: Mapping[str, object], at: str) -> tuple[KeepOut, ...]:
        if "keep_out" not in body:
            return ()
        raw = body["keep_out"]
        where = f"{at}/keep_out"
        if not isinstance(raw, list):
            self.problems.append(f"{where} must be a list, got {quoted(raw)}")
            return ()
        found: list[KeepOut] = []
        for index, entry in enumerate(raw):
            here = f"{where}[{index}]"
            if not isinstance(entry, dict):
                self.problems.append(f"{here} must be an object, got {quoted(entry)}")
                continue
            self._unknown(entry, _KEEP_OUT_FIELDS, here)
            what = self._text(entry, "what", here)
            instead = self._text(entry, "instead", here)
            if what is None or instead is None:
                continue
            try:
                found.append(KeepOut(what=what, instead=instead))
            except ValueError:
                self.problems.append(f"{here}/instead names {quoted(what)}, which would draw it")
        return tuple(found)

    def _fills(self, body: Mapping[str, object], kind: Kind | None, at: str) -> Fills | None:
        """The gap a take fills; only a take has a kept picture, so only a video request."""
        if "fills" not in body:
            return None
        raw = body["fills"]
        where = f"{at}/fills"
        if not isinstance(raw, dict):
            self.problems.append(f"{where} must be an object, got {quoted(raw)}")
            return None
        self._unknown(raw, _FILL_FIELDS, where)
        if kind is not None and kind != "video":
            self.problems.append(
                f"{where} is on a request of kind {kind}; only a video request fills a gap"
            )
        how = raw.get("kind")
        if how not in FILL_KINDS:
            self.problems.append(
                f"{where}/kind must be one of {', '.join(FILL_KINDS)}, got {quoted(how)}"
            )
        after = self._request_id(raw, "after", where)
        if "after" not in raw:
            self.problems.append(f"{where}/after must name the video request the take fills after")
        seconds = raw.get("seconds")
        if not is_number(seconds) or seconds <= 0:
            self.problems.append(f"{where}/seconds must be a number above 0, got {quoted(seconds)}")
        if how not in FILL_KINDS or after is None or not is_number(seconds) or seconds <= 0:
            return None
        return Fills(after, cast("FillKind", how), float(seconds))

    def _request_id(self, body: Mapping[str, object], key: str, at: str) -> str | None:
        """An optional field that names another request, as `fixes` and `redraws` do."""
        found = self._optional_text(body, key, at)
        problem = None if found is None else id_problem(found)
        if problem is None:
            return found
        self.problems.append(f"{at}/{key} {problem}, got {quoted(found)}")
        return None

    def _not_both(self, fixes: str | None, redraws: str | None, at: str) -> None:
        if fixes is not None and redraws is not None:
            self.problems.append(
                f"{at} has both fixes and redraws; a redraw is never edited, so a request "
                "has the one or the other"
            )

    def _repairs(self, body: Mapping[str, object], kind: Kind | None, at: str) -> Repair | None:
        """The take a request mends in place; only a take is mended, so only a video request."""
        if "repairs" not in body:
            return None
        raw = body["repairs"]
        where = f"{at}/repairs"
        if not isinstance(raw, dict):
            self.problems.append(f"{where} must be an object, got {quoted(raw)}")
            return None
        self._unknown(raw, _REPAIR_FIELDS, where)
        if kind is not None and kind != "video":
            self.problems.append(
                f"{where} is on a request of kind {kind}; only a video request mends a take"
            )
        how = raw.get("kind")
        if how not in REPAIR_KINDS:
            self.problems.append(
                f"{where}/kind must be one of {', '.join(REPAIR_KINDS)}, got {quoted(how)}"
            )
        of = self._request_id(raw, "of", where)
        if "of" not in raw:
            self.problems.append(f"{where}/of must name the video request whose take is mended")
        if how not in REPAIR_KINDS or of is None:
            return None
        return Repair(cast("RepairKind", how), of)

    def _insert(self, body: Mapping[str, object], kind: Kind | None, at: str) -> Insert | None:
        """Where a take plays over another shot; only a take is laid over one."""
        if "insert" not in body:
            return None
        raw = body["insert"]
        where = f"{at}/insert"
        if not isinstance(raw, dict):
            self.problems.append(f"{where} must be an object, got {quoted(raw)}")
            return None
        self._unknown(raw, _INSERT_FIELDS, where)
        if kind is not None and kind != "video":
            self.problems.append(
                f"{where} is on a request of kind {kind}; only a video request is laid over a shot"
            )
        over = raw.get("over")
        at_s, seconds = raw.get("at_s"), raw.get("seconds")
        before = len(self.problems)
        if not isinstance(over, str) or not over.strip():
            self.problems.append(f"{where}/over must name the shot the insert covers")
        if not is_number(at_s) or at_s < 0:
            self.problems.append(f"{where}/at_s must be a number, 0 or more, got {quoted(at_s)}")
        if not is_number(seconds) or seconds <= 0:
            self.problems.append(f"{where}/seconds must be a number above 0, got {quoted(seconds)}")
        if len(self.problems) > before or not isinstance(over, str):
            return None
        return Insert(over, float(cast("float", at_s)), float(cast("float", seconds)))

    def _out(self, body: Mapping[str, object], at: str) -> str | None:
        found = self._optional_text(body, "out", at)
        problem = None if found is None else out_problem(found)
        if problem is None:
            return found
        self.problems.append(f"{at}/out {problem}, got {quoted(found)}")
        return None

    def _outs_have_a_film(self, document: Mapping[str, object], steps: Sequence[Step]) -> None:
        """An `out` counts from the film folder, which JSON Schema cannot require of it."""
        if "film_folder" in document:
            return
        self.problems.extend(
            f"requests[{step.index}]/out needs film_folder: it counts from the folder of the film"
            for step in steps
            if step.out is not None
        )

    def _priority(self, body: Mapping[str, object], at: str) -> int | None:
        if "priority" not in body:
            return None
        value = body["priority"]
        # JSON Schema counts 5.0 as an integer, so the reader does as well.
        if is_number(value) and float(value).is_integer() and value >= 0:
            return int(value)
        self.problems.append(
            f"{at}/priority must be a whole number, 0 or more, got {quoted(value)}"
        )
        return None

    def _est_usd(self, body: Mapping[str, object], at: str) -> float | None:
        if "est_usd" not in body:
            return None
        value = body["est_usd"]
        if is_number(value) and value >= 0:
            return float(value)
        self.problems.append(f"{at}/est_usd must be a number, 0 or more, got {quoted(value)}")
        return None


def parse_plan(document: object) -> ParsedPlan:
    """Reads a parsed JSON document; the plan is None exactly when a fault was found."""
    reader = _Reader()
    plan = reader.plan(document)
    return ParsedPlan(plan, tuple(reader.problems))


def load_plan(path: Path) -> ParsedPlan:
    """Reads a plan file; a file that is absent or holds no strict JSON raises, as for any file."""
    parsed = parse_plan(read_json_file(path, "plan"))
    if parsed.plan is None:
        return parsed
    # Not resolved through links: the folder is where the person keeps the plan, not its target.
    folder = Path(os.path.abspath(path)).parent
    return ParsedPlan(replace(parsed.plan, folder=folder), parsed.problems)


def read_plan(path: Path) -> Plan:
    """The plan of a file that fits the contract; the first fault is raised as PlanReadError."""
    parsed = load_plan(path)
    if parsed.plan is None:
        LOG.warning("plan %s has %d fault(s) against the contract", path, len(parsed.problems))
        raise PlanReadError(path, parsed.problems)
    LOG.debug("plan %s: %d requests read", path, len(parsed.plan.steps))
    return parsed.plan
