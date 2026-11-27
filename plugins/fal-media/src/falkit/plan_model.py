"""A generation plan as the commands read it: typed steps and defaults, no file and no ledger."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import TYPE_CHECKING, Literal, get_args

from falkit.expect import Expect
from falkit.keep_out import KeepOut
from falkit.models import Kind
from falkit.plan_context import RequestContext
from falkit.plan_provenance import PromptSource
from falkit.plan_shows import RequestShows

if TYPE_CHECKING:
    # plan_joins reads steps and checks ids with this module, so the import runs one way only.
    from falkit.plan_joins import Join

MAX_ID_CHARS = 128
# The premise classes of a shot: what a take is to show that generators get wrong in known ways.
Premise = Literal["reflection", "one_becomes_many", "strike_break", "body_part_closeup"]
PREMISES: tuple[str, ...] = get_args(Premise)
# How a request mends a take in place: its lips synced again, new seconds inside it, or more after.
RepairKind = Literal["relip", "insert", "extend"]
REPAIR_KINDS: tuple[str, ...] = get_args(RepairKind)
FillKind = Literal["continue", "cutback"]
FILL_KINDS: tuple[str, ...] = get_args(FillKind)
# The key shots of a piece, whose takes are made as candidates for a pick.
Key = Literal["opening", "turn", "ending"]
KEYS: tuple[str, ...] = get_args(Key)
# What `media prepare` makes: in the film when the plan names one, else beside the plan.
PREPARED_IN_FILM = "media/prepared"
PREPARED_BESIDE_PLAN = "prepared"
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


def id_problem(text: str) -> str | None:
    """Why `text` is no request id of the contract, or None when it is one."""
    if len(text) > MAX_ID_CHARS:
        return f"must be at most {MAX_ID_CHARS} characters"
    if not _ID.fullmatch(text):
        return "must start with a letter or digit and hold only letters, digits, _ . and -"
    return None


def out_problem(text: str) -> str | None:
    """Why `text` cannot be the `out` of a request, or None when it stays inside the film folder."""
    # Both spellings are read, so a plan written on one system is judged the same on another.
    flavours = (PurePosixPath(text), PureWindowsPath(text))
    if any(path.anchor for path in flavours):
        return "must be relative to the film folder, not an absolute path"
    if any(".." in path.parts for path in flavours):
        return "must stay inside the film folder: no '..' part"
    return None


@dataclass(frozen=True)
class Defaults:
    """What a video request gets when its own input leaves the field out."""

    resolution: str | None = None
    aspect_ratio: str | None = None
    generate_audio: bool | None = None


@dataclass(frozen=True)
class Links:
    """The ids that tie a request to the shot, asset, narration line or cue it makes."""

    shot_id: str | None = None
    asset_id: str | None = None
    narration_id: str | None = None
    cue_id: str | None = None


@dataclass(frozen=True)
class Fills:
    """A take that fills a gap: the request whose kept picture runs short, how it opens, and the
    seconds of the gap it is to cover."""

    after: str
    kind: FillKind
    seconds: float


@dataclass(frozen=True)
class Repair:
    """The take a request mends in place, by the id of its video request, and how."""

    kind: RepairKind
    of: str


@dataclass(frozen=True)
class Insert:
    """Where a take plays as an insert: over the picture of the shot `over`, `at_s` after that
    shot starts, for `seconds`. It adds no time to the piece.
    """

    over: str
    at_s: float
    seconds: float


@dataclass(frozen=True)
class Step:
    """One request of the plan; `index` is its place in the file, which is also its order."""

    index: int
    id: str
    kind: Kind
    endpoint: str
    input: Mapping[str, object]
    depends_on: tuple[str, ...] = ()
    expect: Expect = field(default_factory=Expect)
    links: Links = field(default_factory=Links)
    priority: int | None = None
    est_usd: float | None = None
    # Where its files go, counted from the film folder of the plan.
    out: str | None = None
    # What the shot asked of the generator, for the journal; None while the request carries none.
    context: RequestContext | None = None
    # What its picture is to show, for the physical judge; None while the request carries none.
    shows: RequestShows | None = None
    # The id of the image request whose picture this one edits to repair it; None for any other.
    fixes: str | None = None
    # The id of the image or video request this one draws again; None for any other.
    redraws: str | None = None
    # The take this one mends in place, and how; None for any other.
    repairs: Repair | None = None
    # The premise classes of its shot, in the order written; empty when it has none.
    premise: tuple[Premise, ...] = ()
    # The key of its shot; None when the shot is no key shot.
    key: Key | None = None
    # Its sides of the joints with neighbouring takes; plan_joins pairs them across requests.
    joins: tuple[Join, ...] = ()
    # Where its take plays over another shot; None when the take is a shot of the main line.
    insert: Insert | None = None
    # Set on a take that fills a gap after another request's kept picture; None for any other.
    fills: Fills | None = None
    # What must not appear in its picture or take, each with what is there instead.
    keep_out: tuple[KeepOut, ...] = ()
    # Who wrote its prompt; None while the prompt is the exporter's or the judge's.
    prompt_source: PromptSource | None = None


@dataclass(frozen=True)
class PlanSeries:
    """The series a plan makes an episode of, so that its spend can be summed for the series."""

    series_id: str
    # The series bible file as the plan file's folder sees it.
    bible: str


@dataclass(frozen=True)
class Plan:
    plan_id: str
    project: str
    steps: tuple[Step, ...]
    # Nothing reads it since `film_folder` and the `out` of a request took its place.
    output_dir: str | None = None
    defaults: Defaults = field(default_factory=Defaults)
    # The film's folder as the plan file's folder sees it; the base of every `out`.
    film_folder: str | None = None
    # None for a plan that makes no episode of a series, as every plan before 0.10.
    series: PlanSeries | None = None
    # The folder of the plan file, which relative paths of the plan count from; None for a document.
    folder: Path | None = None

    def step(self, step_id: str) -> Step | None:
        """The first step with this id; a plan that repeats an id fails its check anyway."""
        return next((step for step in self.steps if step.id == step_id), None)

    def film(self) -> Path | None:
        """The folder of the film as the plan names it; None while it names none."""
        if self.folder is None or self.film_folder is None:
            return None
        return Path(os.path.normpath(self.folder / self.film_folder))

    def folder_of(self, step: Step) -> Path | None:
        """Where the plan says the files of a request go; None while it names no folder for it."""
        film = self.film()
        if film is None or step.out is None:
            return None
        return Path(os.path.normpath(film / step.out))

    def prepared_folder(self) -> Path:
        """Where `media prepare` puts the cuts and copies it makes for the plan."""
        if self.folder is None:
            raise ValueError("the plan was not read from a file, so it has no folder to prepare in")
        film = self.film()
        if film is None:
            return self.folder / PREPARED_BESIDE_PLAN
        return Path(os.path.normpath(film / PREPARED_IN_FILM))
