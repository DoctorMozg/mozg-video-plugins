"""One request of a generation plan, as the exports build it before it becomes JSON."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from types import MappingProxyType

from dramakit.export_model import JsonObject
from dramakit.export_shows import with_look
from dramakit.keep_out import KeepOut
from dramakit.package_terms import Criticality, Palette, Premise, ShotKey, StyleFamily
from dramakit.validate import require_text


class RequestKind(StrEnum):
    VIDEO = "video"
    IMAGE = "image"
    SPEECH = "speech"
    MUSIC = "music"
    SOUND = "sound"


# `plan next` offers the lowest number first, so the shots a film cannot do without come first.
_PRIORITY = MappingProxyType(
    {Criticality.MUST: 1, Criticality.SHOULD: 2, Criticality.MAY: 3},
)
DEFAULT_PRIORITY = 2
# The kinds of request that make a picture, whose colour a check of fal-media can measure.
_PICTURED = frozenset({RequestKind.IMAGE, RequestKind.VIDEO})


def priority_of(criticality: Criticality) -> int:
    return _PRIORITY[criticality]


def _no_links() -> Mapping[str, str]:
    return MappingProxyType({})


@dataclass(frozen=True, kw_only=True)
class Request:
    """A request with the part of the package it comes from, so a problem can name that part."""

    id: str
    kind: RequestKind
    endpoint: str
    input: JsonObject
    origin: str
    depends_on: tuple[str, ...] = ()
    expect: JsonObject = field(default_factory=dict)
    links: Mapping[str, str] = field(default_factory=_no_links)
    # The folder for its files, counted from the film's folder; None while the package names none.
    out: str | None = None
    priority: int | None = None
    # What the shot asked of the generator, for the generation journal; empty for the rest.
    context: JsonObject = field(default_factory=dict)
    # What the picture is to show and a take to do, for the judges; empty for speech and music.
    shows: JsonObject = field(default_factory=dict)
    # The premise classes of the shot a take shows, which fal-media probes before the batch.
    premise: tuple[Premise, ...] = ()
    # The key of the shot a take shows, for which fal-media makes candidate takes to pick from.
    key: ShotKey | None = None
    # The joints of a take with its neighbours, written by the plan once every take has its id.
    joins: tuple[JsonObject, ...] = ()
    # Where the take of an insert plays: its anchor, when, and for how long; empty for any other.
    insert: JsonObject = field(default_factory=dict)
    # The gap a take fills after another take, written by the exporter from the shot's `fills`.
    fills: JsonObject | None = None
    # What must not appear in the picture or take, copied from the package's place, scene and shot.
    keep_out: tuple[KeepOut, ...] = ()

    def __post_init__(self) -> None:
        require_text(self.id, "the id of a request")
        require_text(self.endpoint, f"the endpoint of request {self.id}")
        require_text(self.origin, f"the origin of request {self.id}")
        if self.key is not None and self.kind is not RequestKind.VIDEO:
            raise ValueError(
                f"request {self.id} makes {self.kind.value}, and only a take has a key"
            )
        if self.insert and self.kind is not RequestKind.VIDEO:
            raise ValueError(
                f"request {self.id} makes {self.kind.value}, and only a take is an insert"
            )
        if self.fills is not None and self.kind is not RequestKind.VIDEO:
            raise ValueError(
                f"request {self.id} makes {self.kind.value}, and only a take fills a gap"
            )

    def in_look(self, palette: Palette, family: StyleFamily | None) -> Request:
        """The request with the palette and the medium of the film in its `shows`, if it makes a
        picture.
        """
        if self.kind not in _PICTURED:
            return self
        return replace(self, shows=with_look(self.shows, palette, family))

    def with_joins(self, joins: Sequence[JsonObject]) -> Request:
        """The request with the joints of its take; only a take joins another."""
        if joins and self.kind is not RequestKind.VIDEO:
            raise ValueError(f"request {self.id} makes {self.kind.value}, and only a take joins")
        return replace(self, joins=tuple(joins))

    def as_dict(self) -> JsonObject:
        """The request as the generation-plan contract states it; a part it lacks is left out."""
        document: JsonObject = {
            "id": self.id,
            "kind": self.kind.value,
            "endpoint": self.endpoint,
            "input": self.input,
        }
        if self.depends_on:
            document["depends_on"] = list(self.depends_on)
        if self.expect:
            document["expect"] = self.expect
        if self.links:
            document["links"] = dict(self.links)
        if self.context:
            document["context"] = self.context
        if self.shows:
            document["shows"] = self.shows
        if self.out is not None:
            document["out"] = self.out
        if self.priority is not None:
            document["priority"] = self.priority
        if self.premise:
            document["premise"] = [each.value for each in self.premise]
        if self.key is not None:
            document["key"] = self.key.value
        if self.joins:
            document["joins"] = list(self.joins)
        if self.insert:
            document["insert"] = self.insert
        if self.fills is not None:
            document["fills"] = self.fills
        if self.keep_out:
            document["keep_out"] = [
                {"what": each.what, "instead": each.instead} for each in self.keep_out
            ]
        return document
