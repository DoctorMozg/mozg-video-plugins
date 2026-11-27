"""The content families: what each one allows in a piece, and the structure templates it can use."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from dramakit.band import Band
from dramakit.evidence import Evidence
from dramakit.facts import FactTable
from dramakit.family_terms import (
    ActionWords,
    CameraVocabulary,
    Curve,
    Deadline,
    FaceWords,
    Placement,
    SpeakerLimits,
    StyleWords,
)
from dramakit.package_terms import Register, TextMode
from dramakit.rules import Mode
from dramakit.validate import (
    require_non_negative,
    require_positive,
    require_text,
    require_whole,
)

_WORD = re.compile(r"[a-z][a-z0-9-]*")


def _words(values: tuple[str, ...], what: str) -> tuple[str, ...]:
    kept = tuple(values)
    for value in kept:
        if not isinstance(value, str) or not _WORD.fullmatch(value):
            raise ValueError(f"{what} are lower case words joined by dashes; got {value!r}")
    if len(set(kept)) != len(kept):
        raise ValueError(f"{what} list a word twice: {list(kept)}")
    return kept


def family_names(values: tuple[str, ...]) -> tuple[str, ...]:
    """The names of the families, checked: at least one, each a lower case word, none twice."""
    if not values:
        raise ValueError("the family table needs at least one family")
    return _words(values, "the family names")


@dataclass(frozen=True)
class Template:
    """A structure a piece can follow: its stages in order, and where the hook and catalyst sit."""

    id: str
    revision: int
    families: tuple[str, ...]
    stages: tuple[str, ...]
    hook_stage: str | None = None
    catalyst: Placement | None = None
    exposition: Placement | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _WORD.fullmatch(self.id):
            raise ValueError(f"a template id is a lower case word with dashes; got {self.id!r}")
        object.__setattr__(
            self, "revision", require_whole(self.revision, f"the revision of {self.id}", least=1)
        )
        object.__setattr__(self, "families", _words(self.families, f"the families of {self.id}"))
        object.__setattr__(self, "stages", _words(self.stages, f"the stages of {self.id}"))
        if not self.families:
            raise ValueError(f"{self.id} must serve at least one family")
        if len(self.stages) < 2:
            raise ValueError(f"{self.id} needs at least two stages, got {list(self.stages)}")
        for label, stage in (
            ("hook stage", self.hook_stage),
            ("catalyst stage", None if self.catalyst is None else self.catalyst.stage),
            ("exposition stage", None if self.exposition is None else self.exposition.stage),
        ):
            if stage is not None and stage not in self.stages:
                raise ValueError(f"the {label} of {self.id} is {stage!r}, not one of its stages")

    @property
    def ref(self) -> str:
        """The way a brief names the template: `one-act@1`."""
        return f"{self.id}@{self.revision}"


@dataclass(frozen=True)
class SoundDefaults:
    """How far sound may run past a cut: a location's bed before its first scene and after its
    last, and a voice-over ahead of a change into a dialogue scene. Zero keeps each on its cut.
    """

    bed_lead_s: float = 0
    bed_tail_s: float = 0
    voice_over_lead_s: float = 0

    def __post_init__(self) -> None:
        for name, label in (
            ("bed_lead_s", "the lead of a bed"),
            ("bed_tail_s", "the tail of a bed"),
            ("voice_over_lead_s", "the lead of a voice-over"),
        ):
            object.__setattr__(self, name, require_non_negative(getattr(self, name), label))


@dataclass(frozen=True)
class Coverage:
    """What a scene shows of its place: from `scene_shots` shots on, at least one far and one near
    size, and `size_step` steps of the size ladder between two shots cut together.
    """

    scene_shots: int
    far_sizes: tuple[str, ...]
    near_sizes: tuple[str, ...]
    size_step: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "scene_shots", require_whole(self.scene_shots, "the scene shots", least=2)
        )
        object.__setattr__(
            self, "size_step", require_whole(self.size_step, "the size step", least=1)
        )
        for name in ("far_sizes", "near_sizes"):
            sizes = tuple(getattr(self, name))
            if not sizes:
                raise ValueError(f"{name} of the coverage names no size")
            object.__setattr__(self, name, sizes)
        shared = set(self.far_sizes) & set(self.near_sizes)
        if shared:
            raise ValueError(f"a size is far or near, not both: {sorted(shared)}")


@dataclass(frozen=True)
class InsertFloors:
    """How many inserts a brief that asks for them gets: `key_moments` one over each scene whose
    main line plays `scene_s` or more, `dense` one for every `every_s` of the main line; and how
    far, in seconds, an insert may start from a moment the piece marks and still land on it.
    """

    scene_s: float
    every_s: float
    anchor_s: float

    def __post_init__(self) -> None:
        for name, label in (
            ("scene_s", "the scene length that asks an insert"),
            ("every_s", "the seconds of main line for each dense insert"),
            ("anchor_s", "the reach of an insert anchor"),
        ):
            object.__setattr__(self, name, require_positive(getattr(self, name), label))


@dataclass(frozen=True)
class HoldBand:
    """How long a shot of one register holds on screen: its usual length and the band around it."""

    base_s: float
    min_s: float
    max_s: float

    def __post_init__(self) -> None:
        for name, label in (
            ("base_s", "the base hold"),
            ("min_s", "the shortest hold"),
            ("max_s", "the longest hold"),
        ):
            object.__setattr__(self, name, require_positive(getattr(self, name), label))
        if not self.min_s <= self.base_s <= self.max_s:
            raise ValueError(
                f"a hold band runs from its shortest hold over its base to its longest; got "
                f"min {self.min_s:g} s, base {self.base_s:g} s, max {self.max_s:g} s"
            )


@dataclass(frozen=True)
class FamilyParams:
    """Every number the checks take from one family, the default where it has none of its own."""

    family: str
    runtime_s: Band
    beats_per_minute: Band
    hook_deadline: Deadline
    speech_bands: Mapping[TextMode, Band]
    speaker_limits: SpeakerLimits
    location_changes_per_minute: float
    shot_counts: Mapping[Mode, Curve]
    same_size_run: int
    close_up_run: int
    dialogue_only_share: Mapping[TextMode, float]
    sound: SoundDefaults = SoundDefaults()
    # None while the table has no coverage row, and the coverage rules then do not apply.
    coverage: Coverage | None = None
    # None while the table has no inserts row, and the insert rules then do not apply.
    inserts: InsertFloors | None = None
    # None while the table has no uncut limit, and the uncut rule then does not apply.
    max_uncut_s: float | None = None
    # None while the table has no end card hold, and the hold rule then does not apply.
    end_card_s: float | None = None
    # None while the table has no brand deadline, and the brand-early rule then does not apply.
    brand_by_s: float | None = None
    # None while the table has no floor for a cut-down, and the version length rule then does not
    # apply.
    version_min_s: float | None = None

    def __post_init__(self) -> None:
        require_text(self.family, "the name of a family")
        if self.max_uncut_s is not None:
            object.__setattr__(
                self,
                "max_uncut_s",
                require_positive(self.max_uncut_s, "the longest stretch without a cut"),
            )
        if self.end_card_s is not None:
            object.__setattr__(
                self, "end_card_s", require_positive(self.end_card_s, "the hold of an end card")
            )
        if self.brand_by_s is not None:
            object.__setattr__(
                self,
                "brand_by_s",
                require_positive(self.brand_by_s, "the second the brand shows by"),
            )
        if self.version_min_s is not None:
            object.__setattr__(
                self,
                "version_min_s",
                require_positive(self.version_min_s, "the shortest cut-down"),
            )
        object.__setattr__(
            self,
            "location_changes_per_minute",
            require_positive(self.location_changes_per_minute, "the location changes per minute"),
        )
        object.__setattr__(
            self, "same_size_run", require_whole(self.same_size_run, "the same-size run", least=1)
        )
        object.__setattr__(
            self, "close_up_run", require_whole(self.close_up_run, "the close-up run", least=1)
        )
        for label, by_mode in (
            ("speech bands", self.speech_bands),
            ("dialogue-only shares", self.dialogue_only_share),
        ):
            if set(by_mode) != set(TextMode):
                raise ValueError(f"the {label} of {self.family} must cover every text mode")
        if set(self.shot_counts) != {Mode.GENERATED, Mode.FOOTAGE}:
            raise ValueError(f"the shot counts of {self.family} must cover generated and footage")
        for mode, share in self.dialogue_only_share.items():
            if not 0 <= share <= 1:
                raise ValueError(
                    f"the dialogue-only share of {self.family} for {mode.value} lies between "
                    f"0 and 1, got {share!r}"
                )
        object.__setattr__(self, "speech_bands", MappingProxyType(dict(self.speech_bands)))
        object.__setattr__(
            self, "dialogue_only_share", MappingProxyType(dict(self.dialogue_only_share))
        )
        object.__setattr__(self, "shot_counts", MappingProxyType(dict(self.shot_counts)))

    def speech_band(self, text_mode: TextMode) -> Band:
        return self.speech_bands[text_mode]

    def shot_count_band(self, mode: Mode, runtime_s: float) -> Band:
        """The shots to expect; a mixed piece may count like either kind, so it gets the wider."""
        if mode is not Mode.MIXED:
            return self.shot_counts[mode].at(runtime_s)
        generated = self.shot_counts[Mode.GENERATED].at(runtime_s)
        footage = self.shot_counts[Mode.FOOTAGE].at(runtime_s)
        return Band(min(generated.low, footage.low), max(generated.high, footage.high))


@dataclass(frozen=True)
class Families:
    """The family table: the parameters of each family, the templates, the camera and face words,
    and the style words, action words and hold bands of the registers when the file has them.
    """

    names: tuple[str, ...]
    params: Mapping[str, FamilyParams]
    templates: tuple[Template, ...]
    camera: CameraVocabulary
    faces: FaceWords
    facts: FactTable
    style: StyleWords | None = None
    actions: ActionWords | None = None
    registers: Mapping[Register, HoldBand] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "names", family_names(self.names))
        if self.registers is not None:
            if set(self.registers) != set(Register):
                raise ValueError(
                    f"the hold bands must cover the registers {[each.value for each in Register]}, "
                    f"got {[str(each) for each in self.registers]}"
                )
            object.__setattr__(self, "registers", MappingProxyType(dict(self.registers)))
        object.__setattr__(self, "templates", tuple(self.templates))
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))
        if set(self.params) != set(self.names):
            raise ValueError(
                f"the parameters must cover the families {list(self.names)}, "
                f"got {list(self.params)}"
            )
        for name, params in self.params.items():
            if params.family != name:
                raise ValueError(
                    f"the parameters filed under {name!r} are those of {params.family!r}"
                )
            self._require_ladder_sizes(name, params.coverage)
        self._require_consistent_templates()
        if not self.faces.wide_sizes <= set(self.camera.sizes):
            raise ValueError(
                f"the wide sizes {sorted(self.faces.wide_sizes)} are not all among the camera sizes"
            )

    def _require_ladder_sizes(self, family: str, coverage: Coverage | None) -> None:
        if coverage is None:
            return
        stray = [
            size
            for size in (*coverage.far_sizes, *coverage.near_sizes)
            if size not in self.camera.sizes
        ]
        if stray:
            raise ValueError(
                f"the coverage of {family} names sizes outside the camera sizes: {stray}"
            )

    def _require_consistent_templates(self) -> None:
        refs = [template.ref for template in self.templates]
        if len(set(refs)) != len(refs):
            raise ValueError(f"the templates list one twice: {refs}")
        for template in self.templates:
            unknown = [name for name in template.families if name not in self.names]
            if unknown:
                raise ValueError(f"{template.ref} serves unknown families {unknown}")
        for name in self.names:
            if not self.templates_of(name):
                raise ValueError(f"no template serves the family {name!r}")

    def params_of(self, family: str) -> FamilyParams:
        try:
            return self.params[family]
        except KeyError:
            raise ValueError(
                f"there is no family {family!r}; the families are {list(self.names)}"
            ) from None

    def template(self, template_id: str, revision: int) -> Template | None:
        for template in self.templates:
            if (template.id, template.revision) == (template_id, revision):
                return template
        return None

    def templates_of(self, family: str) -> tuple[Template, ...]:
        return tuple(template for template in self.templates if family in template.families)

    def function_names(self, family: str, template: Template | None = None) -> frozenset[str]:
        """The names a beat may carry as its function: the stages of the template, or of all the
        templates of the family when none is chosen. Planting is a field of the beat, not a name.
        """
        chosen = (template,) if template is not None else self.templates_of(family)
        return frozenset(stage for each in chosen for stage in each.stages)

    def rows(self) -> Iterator[tuple[str, tuple[Evidence, ...]]]:
        return self.facts.rows()
