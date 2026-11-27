"""Reads data/families.json into the family table and reports every faulty part, not one."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from dramakit.band import Band
from dramakit.errors import DataFileError
from dramakit.facts import Fact, FactTable
from dramakit.families import (
    Coverage,
    Families,
    FamilyParams,
    HoldBand,
    InsertFloors,
    SoundDefaults,
    Template,
    family_names,
)
from dramakit.family_terms import (
    ActionRow,
    ActionWords,
    CameraVocabulary,
    Curve,
    CurvePoint,
    Deadline,
    FaceWords,
    Placement,
    PrePose,
    SpeakerLimit,
    SpeakerLimits,
    StyleKind,
    StyleWords,
)
from dramakit.jsondata import (
    as_choice,
    as_list,
    as_number,
    as_object,
    as_text,
    as_texts,
    as_whole,
    broken,
    guarded,
    optional_number,
    optional_text,
    read_band,
    read_each,
    read_fact,
)
from dramakit.package_terms import Register, TextMode, Turn
from dramakit.rates import RatePack
from dramakit.rules import Mode
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "families.json"

# The table is read with the rates in hand, since a band of it may be a rate.
FamiliesSource = Callable[[RatePack], Families]

T = TypeVar("T")
Reader = Callable[[object, str], T]

_TOP_KEYS = ("families", "parameters", "templates", "camera", "faces")
_TOP_OPTIONAL_KEYS = ("style_words", "actions", "registers")
_PARAMETERS = (
    "runtime_s",
    "beats_per_minute",
    "hook_deadline",
    "speech_band",
    "speaker_limits",
    "location_changes_per_minute",
    "shot_count_generated",
    "shot_count_footage",
    "same_size_run",
    "close_up_run",
    "dialogue_only_share",
)
# A table without sound defaults keeps every stem on its cut, as before families gave any.
_OPTIONAL_PARAMETERS = (
    "sound",
    "coverage",
    "inserts",
    "max_uncut_s",
    "end_card_s",
    "brand_by_s",
    "version_min_s",
)
_SOUND_KEYS = ("bed_lead_s", "bed_tail_s", "voice_over_lead_s")
_COVERAGE_KEYS = ("scene_shots", "far_sizes", "near_sizes", "size_step")
_INSERT_KEYS = ("scene_s", "every_s", "anchor_s")
_TEMPLATE_KEYS = ("id", "revision", "families", "what", "stages", "evidence")
_TEMPLATE_OPTIONAL_KEYS = ("hook_stage", "catalyst", "exposition")
_CAMERA_KEYS = (
    "what",
    "sizes",
    "angles",
    "movements",
    "close_sizes",
    "still_movements",
    "people_first_sizes",
    "evidence",
)
_FACES_KEYS = ("what", "wide_sizes", "open_mouth", "evidence")
_STYLE_ROW_KEYS = ("what", "words", "evidence")
# What each row of the action words holds beside its statement and evidence.
_ACTION_ITEMS = {
    ActionRow.ONE_SHOT: "words",
    ActionRow.STATIC: "words",
    ActionRow.OPPOSITES: "pairs",
    ActionRow.PRE_POSES: "poses",
    ActionRow.TAKE_VERBS: "words",
}
_POSE_KEYS = ("verb", "start")
_REGISTERS_KEYS = ("what", "bands", "evidence")
_HOLD_KEYS = ("base_s", "min_s", "max_s")
_TEXT_MODES = [mode.value for mode in TextMode]


def load_families(rates: RatePack, path: Path | None = None) -> Families:
    """Loads the shipped table, or the file at `path`; a broken file raises DataFileError."""
    target = DEFAULT_PATH if path is None else path
    try:
        data = read_json_file(target, "the families file")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    table = parse_families(data, str(target), rates)
    LOG.info(
        "loaded %d families and %d templates from %s",
        len(table.names),
        len(table.templates),
        target,
    )
    return table


def parse_families(data: object, source: str, rates: RatePack) -> Families:
    """Builds the table from decoded JSON; `source` only names the file in messages."""
    try:
        top = as_object(data, "the file", _TOP_KEYS, _TOP_OPTIONAL_KEYS)
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    problems: list[str] = []
    facts: dict[str, Fact] = {}
    names: tuple[str, ...] = guarded(
        problems, lambda: family_names(as_texts(top["families"], "families")), ()
    )
    # Without names there is no family to give a value to, and every override would look stray.
    params = _parameters(top["parameters"], names, rates, facts, problems) if names else {}
    raw_templates: list[object] = guarded(
        problems, lambda: as_list(top["templates"], "templates"), []
    )
    templates = read_each(problems, "templates", raw_templates, lambda raw: _template(raw, facts))
    camera = guarded(problems, lambda: _camera(top["camera"], facts), None)
    faces = guarded(problems, lambda: _faces(top["faces"], facts), None)
    style = (
        guarded(problems, lambda: _style(top["style_words"], facts), None)
        if "style_words" in top
        else None
    )
    actions = (
        guarded(problems, lambda: _actions(top["actions"], facts), None)
        if "actions" in top
        else None
    )
    registers = (
        guarded(problems, lambda: _registers(top["registers"], facts), None)
        if "registers" in top
        else None
    )
    if problems or camera is None or faces is None:
        raise broken(source, problems)
    try:
        return Families(
            names,
            params,
            tuple(templates),
            camera,
            faces,
            FactTable(facts),
            style,
            actions,
            registers,
        )
    except ValueError as error:
        raise broken(source, [str(error)]) from error


def _built(what: str, make: Callable[[], T]) -> T:
    """Builds a value whose constructor checks it, and names the place of a refusal."""
    try:
        return make()
    except ValueError as error:
        raise ValueError(f"{what}: {error}") from None


class _Parameters:
    """The parameters of the file, read one by one; a fault is recorded and the rest is read."""

    def __init__(
        self,
        raw: dict[str, object],
        names: tuple[str, ...],
        facts: dict[str, Fact],
        problems: list[str],
    ) -> None:
        self._raw = raw
        self._names = names
        self._facts = facts
        self._problems = problems

    def of(self, parameter: str, read: Reader[T]) -> dict[str, T]:
        """The value of the parameter for each family; empty when its part of the file is faulty."""
        what = f"parameters.{parameter}"
        try:
            obj = as_object(
                self._raw[parameter], what, ("what", "default", "evidence"), ("by_family",)
            )
            fact = read_fact(obj, what)
            default = read(obj["default"], f"{what}.default")
            own = as_object(obj.get("by_family", {}), f"{what}.by_family", (), self._names)
            values = {
                name: read(own[name], f"{what}.by_family.{name}") if name in own else default
                for name in self._names
            }
        except ValueError as error:
            self._problems.append(str(error))
            return {}
        self._facts[parameter] = fact
        return values


def _parameters(
    value: object,
    names: tuple[str, ...],
    rates: RatePack,
    facts: dict[str, Fact],
    problems: list[str],
) -> dict[str, FamilyParams]:
    try:
        raw = as_object(value, "parameters", _PARAMETERS, _OPTIONAL_PARAMETERS)
    except ValueError as error:
        problems.append(str(error))
        return {}
    reading = _Parameters(raw, names, facts, problems)
    runtime = reading.of("runtime_s", read_band)
    beats = reading.of("beats_per_minute", read_band)
    hook = reading.of("hook_deadline", _deadline)
    speech = reading.of("speech_band", _speech_bands(rates))
    speakers = reading.of("speaker_limits", _speaker_limits)
    locations = reading.of("location_changes_per_minute", as_number)
    generated = reading.of("shot_count_generated", _curve)
    footage = reading.of("shot_count_footage", _curve)
    same_size = reading.of("same_size_run", as_whole)
    close_up = reading.of("close_up_run", as_whole)
    dialogue = reading.of("dialogue_only_share", _shares)
    sound = reading.of("sound", _sound) if "sound" in raw else {}
    coverage = reading.of("coverage", _coverage) if "coverage" in raw else {}
    inserts = reading.of("inserts", _insert_floors) if "inserts" in raw else {}
    uncut = reading.of("max_uncut_s", as_number) if "max_uncut_s" in raw else {}
    end_card = reading.of("end_card_s", as_number) if "end_card_s" in raw else {}
    brand_by = reading.of("brand_by_s", as_number) if "brand_by_s" in raw else {}
    shortest = reading.of("version_min_s", as_number) if "version_min_s" in raw else {}
    if problems:
        return {}
    try:
        return {
            name: FamilyParams(
                family=name,
                runtime_s=runtime[name],
                beats_per_minute=beats[name],
                hook_deadline=hook[name],
                speech_bands=speech[name],
                speaker_limits=speakers[name],
                location_changes_per_minute=locations[name],
                shot_counts={Mode.GENERATED: generated[name], Mode.FOOTAGE: footage[name]},
                same_size_run=same_size[name],
                close_up_run=close_up[name],
                dialogue_only_share=dialogue[name],
                sound=sound.get(name, SoundDefaults()),
                coverage=coverage.get(name),
                inserts=inserts.get(name),
                max_uncut_s=uncut.get(name),
                end_card_s=end_card.get(name),
                brand_by_s=brand_by.get(name),
                version_min_s=shortest.get(name),
            )
            for name in names
        }
    except ValueError as error:
        problems.append(str(error))
        return {}


def _deadline(value: object, what: str) -> Deadline:
    obj = as_object(value, what, (), ("seconds", "share"))
    seconds = optional_number(obj, "seconds", what)
    share = optional_number(obj, "share", what)
    return _built(what, lambda: Deadline(seconds=seconds, share=share))


def _band_or_rate(rates: RatePack) -> Reader[Band]:
    """A band written out, or `{"rate": id}` for the band of a rate, so a number has one home."""

    def read(value: object, what: str) -> Band:
        if not (isinstance(value, dict) and "rate" in value):
            return read_band(value, what)
        rate_id = as_text(as_object(value, what, ("rate",))["rate"], f"{what}.rate")
        rate = _built(what, lambda: rates.get(rate_id))
        low, high = _built(what, lambda: rate.band)
        return Band(low, high)

    return read


def _speech_bands(rates: RatePack) -> Reader[dict[TextMode, Band]]:
    read_one = _band_or_rate(rates)

    def read(value: object, what: str) -> dict[TextMode, Band]:
        obj = as_object(value, what, _TEXT_MODES)
        return {TextMode(mode): read_one(obj[mode], f"{what}.{mode}") for mode in _TEXT_MODES}

    return read


def _shares(value: object, what: str) -> dict[TextMode, float]:
    obj = as_object(value, what, _TEXT_MODES)
    return {TextMode(mode): as_number(obj[mode], f"{what}.{mode}") for mode in _TEXT_MODES}


def _sound(value: object, what: str) -> SoundDefaults:
    obj = as_object(value, what, _SOUND_KEYS)
    seconds = {key: as_number(obj[key], f"{what}.{key}") for key in _SOUND_KEYS}
    return _built(what, lambda: SoundDefaults(**seconds))


def _coverage(value: object, what: str) -> Coverage:
    obj = as_object(value, what, _COVERAGE_KEYS)
    return _built(
        what,
        lambda: Coverage(
            scene_shots=as_whole(obj["scene_shots"], f"{what}.scene_shots"),
            far_sizes=as_texts(obj["far_sizes"], f"{what}.far_sizes"),
            near_sizes=as_texts(obj["near_sizes"], f"{what}.near_sizes"),
            size_step=as_whole(obj["size_step"], f"{what}.size_step"),
        ),
    )


def _insert_floors(value: object, what: str) -> InsertFloors:
    obj = as_object(value, what, _INSERT_KEYS)
    seconds = {key: as_number(obj[key], f"{what}.{key}") for key in _INSERT_KEYS}
    return _built(what, lambda: InsertFloors(**seconds))


def _speaker_limits(value: object, what: str) -> SpeakerLimits:
    def row(item: object, place: str) -> SpeakerLimit:
        obj = as_object(item, place, ("up_to_s", "speakers"))
        up_to_s = as_number(obj["up_to_s"], f"{place}.up_to_s")
        speakers = as_whole(obj["speakers"], f"{place}.speakers")
        return _built(place, lambda: SpeakerLimit(up_to_s, speakers))

    rows = [row(item, f"{what}[{index}]") for index, item in enumerate(as_list(value, what))]
    return _built(what, lambda: SpeakerLimits(tuple(rows)))


def _curve(value: object, what: str) -> Curve:
    def point(item: object, place: str) -> CurvePoint:
        obj = as_object(item, place, ("runtime_s", "low", "high"))
        runtime_s = as_number(obj["runtime_s"], f"{place}.runtime_s")
        low = as_number(obj["low"], f"{place}.low")
        high = as_number(obj["high"], f"{place}.high")
        return _built(place, lambda: CurvePoint(runtime_s, Band(low, high)))

    points = [point(item, f"{what}[{index}]") for index, item in enumerate(as_list(value, what))]
    return _built(what, lambda: Curve(tuple(points)))


def _placement(value: object, what: str) -> Placement | None:
    if value is None:
        return None
    obj = as_object(value, what, ("stage", "share"))
    stage = as_text(obj["stage"], f"{what}.stage")
    share = read_band(obj["share"], f"{what}.share")
    return _built(what, lambda: Placement(stage, share))


def _template(raw: object, facts: dict[str, Fact]) -> Template:
    obj = as_object(raw, "the template", _TEMPLATE_KEYS, _TEMPLATE_OPTIONAL_KEYS)
    template = Template(
        id=as_text(obj["id"], "id"),
        revision=as_whole(obj["revision"], "revision"),
        families=as_texts(obj["families"], "families"),
        stages=as_texts(obj["stages"], "stages"),
        hook_stage=optional_text(obj, "hook_stage", "the template"),
        catalyst=_placement(obj.get("catalyst"), "catalyst"),
        exposition=_placement(obj.get("exposition"), "exposition"),
    )
    facts[f"template.{template.id}.{template.revision}"] = read_fact(obj, "the template")
    return template


def _camera(raw: object, facts: dict[str, Fact]) -> CameraVocabulary:
    obj = as_object(raw, "camera", _CAMERA_KEYS)
    sizes = as_texts(obj["sizes"], "camera.sizes")
    angles = as_texts(obj["angles"], "camera.angles")
    movements = as_texts(obj["movements"], "camera.movements")
    close_sizes = frozenset(as_texts(obj["close_sizes"], "camera.close_sizes"))
    still_movements = frozenset(as_texts(obj["still_movements"], "camera.still_movements"))
    people_first = frozenset(as_texts(obj["people_first_sizes"], "camera.people_first_sizes"))
    vocabulary = _built(
        "camera",
        lambda: CameraVocabulary(
            sizes, angles, movements, close_sizes, still_movements, people_first
        ),
    )
    facts["camera"] = read_fact(obj, "camera")
    return vocabulary


def _faces(raw: object, facts: dict[str, Fact]) -> FaceWords:
    obj = as_object(raw, "faces", _FACES_KEYS)
    wide_sizes = frozenset(as_texts(obj["wide_sizes"], "faces.wide_sizes"))
    open_mouth = tuple(as_texts(obj["open_mouth"], "faces.open_mouth"))
    words = _built("faces", lambda: FaceWords(wide_sizes, open_mouth))
    facts["faces"] = read_fact(obj, "faces")
    return words


def _style(raw: object, facts: dict[str, Fact]) -> StyleWords:
    """A row of facts for each kind of word, so that a rule can rest on one as style_words.edit."""
    obj = as_object(raw, "style_words", [kind.value for kind in StyleKind])
    phrases: dict[StyleKind, tuple[str, ...]] = {}
    for kind in StyleKind:
        row = as_object(obj[kind.value], kind.row, _STYLE_ROW_KEYS)
        phrases[kind] = as_texts(row["words"], f"{kind.row}.words")
        facts[kind.row] = read_fact(row, kind.row)
    return _built("style_words", lambda: StyleWords(phrases))


def _registers(raw: object, facts: dict[str, Fact]) -> dict[Register, HoldBand]:
    """The hold band of each register, one row of facts for all, so a rule rests on `registers`."""
    obj = as_object(raw, "registers", _REGISTERS_KEYS)
    names = [register.value for register in Register]
    bands = as_object(obj["bands"], "registers.bands", names)
    held = {Register(name): _hold_band(bands[name], f"registers.bands.{name}") for name in names}
    facts["registers"] = read_fact(obj, "registers")
    return held


def _hold_band(value: object, what: str) -> HoldBand:
    obj = as_object(value, what, _HOLD_KEYS)
    seconds = {key: as_number(obj[key], f"{what}.{key}") for key in _HOLD_KEYS}
    return _built(what, lambda: HoldBand(**seconds))


def _actions(raw: object, facts: dict[str, Fact]) -> ActionWords:
    """A row of facts for each list, so that a rule can rest on one as actions.pre_poses."""
    obj = as_object(raw, "actions", [row.value for row in ActionRow])
    items: dict[ActionRow, list[object]] = {}
    for row in ActionRow:
        key = _ACTION_ITEMS[row]
        fields = as_object(obj[row.value], row.row, ("what", key, "evidence"))
        items[row] = as_list(fields[key], f"{row.row}.{key}")
        facts[row.row] = read_fact(fields, row.row)
    words = {
        row: as_texts(items[row], f"{row.row}.words")
        for row in (ActionRow.ONE_SHOT, ActionRow.STATIC, ActionRow.TAKE_VERBS)
    }
    pairs = tuple(
        _pair(pair, f"{ActionRow.OPPOSITES.row}.pairs[{index}]")
        for index, pair in enumerate(items[ActionRow.OPPOSITES])
    )
    poses = tuple(
        _pre_pose(pose, f"{ActionRow.PRE_POSES.row}.poses[{index}]")
        for index, pose in enumerate(items[ActionRow.PRE_POSES])
    )
    return _built(
        "actions",
        lambda: ActionWords(
            one_shot=words[ActionRow.ONE_SHOT],
            static=words[ActionRow.STATIC],
            opposites=pairs,
            pre_poses=poses,
            take_verbs=words[ActionRow.TAKE_VERBS],
        ),
    )


def _pair(raw: object, what: str) -> tuple[str, str]:
    moves = as_texts(raw, what)
    if len(moves) != 2:
        raise ValueError(f"{what} holds two moves, got {len(moves)}")
    return moves[0], moves[1]


def _pre_pose(raw: object, what: str) -> PrePose:
    obj = as_object(raw, what, _POSE_KEYS, ("turn",))
    verb = as_text(obj["verb"], f"{what}.verb")
    start = as_text(obj["start"], f"{what}.start")
    turn = None if obj.get("turn") is None else as_choice(obj["turn"], f"{what}.turn", Turn)
    return _built(what, lambda: PrePose(verb, start, turn))
