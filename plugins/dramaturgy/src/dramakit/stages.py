"""The stages a production package is written in, and the parts of the package each one writes."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from dramakit.rules import Mode
from dramakit.validate import require_text

# A footage-only piece has no cast, places or props to invent; the clips belong to the other two.
_INVENTED = (Mode.GENERATED, Mode.MIXED)
_FILMED = (Mode.FOOTAGE, Mode.MIXED)
_EVERY_MODE = tuple(Mode)

# The part that names the script file; a run reads the file only from the stage that writes it.
SCRIPT_PART = "script.file"

# The skill that adds findings to the tail whatever stage the package is at.
REVIEW_SKILL = "drama-review"

# The parts written by the stage a reader works at and the ones before it, by path; later ones wait.
Needs = frozenset[str]


@dataclass(frozen=True)
class Part:
    """A member of the package file that a stage writes, named by its path in the file."""

    path: str
    # The brief modes in which its stage must write it; in the others it may stay out, and the
    # stage still owns it, so an early package cannot be told to hold none of it.
    needed_in: tuple[Mode, ...] = _EVERY_MODE
    # The command that fills the part in from the files on disk; until it has, an empty object
    # in its place does not count as written.
    filled_by: str | None = None

    def is_needed_in(self, mode: Mode) -> bool:
        return mode in self.needed_in


@dataclass(frozen=True)
class Stage:
    """One step of the workflow: the skill that runs it and the parts of the package it writes."""

    name: str
    skill: str
    parts: tuple[Part, ...]

    @property
    def label(self) -> str:
        return f"the stage {self.name} (skill {self.skill})"


# In workflow order; this table is the one place that order is written down.
STAGES: tuple[Stage, ...] = (
    Stage(
        "brief",
        "drama-brief",
        (Part("brief"), Part("footage", _FILMED), Part("owner_notes", ())),
    ),
    # Facts came with 0.11, so a story written before them is still complete.
    Stage("story", "drama-story", (Part("script.beats"), Part("script.facts", ()))),
    Stage(
        "bible",
        "drama-bible",
        (
            Part("characters", _INVENTED),
            Part("locations", _INVENTED),
            Part("props", _INVENTED),
            Part("assets", _INVENTED),
        ),
    ),
    Stage(
        "script",
        "drama-script",
        (
            Part("script.format"),
            Part(SCRIPT_PART),
            Part("script.sha256"),
            Part("script.words", ()),
        ),
    ),
    Stage("shots", "drama-shots", (Part("scenes"), Part("shots"), Part("versions", ()))),
    Stage("audio", "drama-audio", (Part("narration"), Part("audio_cues"), Part("overlays"))),
    # Only an episode of a series writes the delta and the canon stamp, so neither is ever needed.
    Stage(
        "package",
        "drama-package",
        (
            Part("series_delta", ()),
            Part("tail.provenance", filled_by="dramakit package seal"),
            Part("tail.canon", ()),
        ),
    ),
)

_WRITERS = {part.path: stage for stage in STAGES for part in stage.parts}
_PARTS = {part.path: part for stage in STAGES for part in stage.parts}
_OWNERS = {stage.skill: stage for stage in STAGES}


def stage_names() -> tuple[str, ...]:
    return tuple(stage.name for stage in STAGES)


def stage_named(name: str) -> Stage:
    """The stage with this name; an unknown name is refused with the names there are."""
    for stage in STAGES:
        if stage.name == name:
            return stage
    raise ValueError(f"unknown stage {name!r}; choose from {list(stage_names())}")


def writer_of(path: str) -> Stage:
    """The stage that writes the part of the package file at `path`."""
    try:
        return _WRITERS[path]
    except KeyError:
        raise ValueError(
            f"{path!r} is no part a stage writes; the parts are {list(_WRITERS)}"
        ) from None


def part_at(path: str) -> Part:
    """The part of the package file at `path`."""
    writer_of(path)
    return _PARTS[path]


def require_parts(*paths: str) -> Needs:
    """The parts a reader insists on, each checked to be a part of some stage."""
    for path in paths:
        writer_of(path)
    return frozenset(paths)


def needs_through(stage: Stage) -> Needs:
    """Every part that `stage` and the stages before it write."""
    last = STAGES.index(stage)
    return frozenset(part.path for each in STAGES[: last + 1] for part in each.parts)


def due_at(stage: Stage, skill: str) -> bool:
    """Whether the rules of `skill` are checked on a package written up to `stage`."""
    require_text(skill, "the skill of a rule")
    if skill == REVIEW_SKILL:
        return True
    owner = _OWNERS.get(skill)
    if owner is None:
        raise ValueError(f"the skill {skill!r} writes no stage; the skills are {list(_OWNERS)}")
    return STAGES.index(owner) <= STAGES.index(stage)


def member_at(document: object, path: str) -> object | None:
    """What the package file holds at the part `path`, or None where it holds nothing there."""
    node = document
    for name in path.split("."):
        if not isinstance(node, Mapping) or name not in node:
            return None
        node = node[name]
    return node


def absent_parts(present: Callable[[str], bool]) -> list[tuple[Stage, Part]]:
    """The parts that `present` does not find in a package, in stage order."""
    return [(stage, part) for stage in STAGES for part in stage.parts if not present(part.path)]
