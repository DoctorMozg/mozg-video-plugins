"""The rows of families.json as entries: family numbers, templates, camera, face, style, actions,
register holds."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from operator import attrgetter

from dramakit.data_entry import Entry
from dramakit.errors import DataFileError
from dramakit.facts import Fact
from dramakit.families import Families, FamilyParams, Template
from dramakit.family_terms import ActionRow, ActionWords, CameraVocabulary, FaceWords, StyleKind
from dramakit.rules import Mode

LOG = logging.getLogger(__name__)

CAMERA_ROW = "camera"
FACES_ROW = "faces"
REGISTERS_ROW = "registers"
_STYLE_ROWS = {kind.row: kind for kind in StyleKind}
_ACTION_ROWS = {row.row: row for row in ActionRow}

# What each parameter row of the file reads from the parameters of a family.
_PARAMETERS: Mapping[str, Callable[[FamilyParams], object]] = {
    "runtime_s": attrgetter("runtime_s"),
    "beats_per_minute": attrgetter("beats_per_minute"),
    "hook_deadline": attrgetter("hook_deadline"),
    "speech_band": attrgetter("speech_bands"),
    "speaker_limits": lambda params: params.speaker_limits.rows,
    "location_changes_per_minute": attrgetter("location_changes_per_minute"),
    "shot_count_generated": lambda params: params.shot_counts[Mode.GENERATED].points,
    "shot_count_footage": lambda params: params.shot_counts[Mode.FOOTAGE].points,
    "same_size_run": attrgetter("same_size_run"),
    "close_up_run": attrgetter("close_up_run"),
    "dialogue_only_share": attrgetter("dialogue_only_share"),
    "sound": attrgetter("sound"),
    "coverage": attrgetter("coverage"),
    "inserts": attrgetter("inserts"),
    "max_uncut_s": attrgetter("max_uncut_s"),
    "end_card_s": attrgetter("end_card_s"),
    "brand_by_s": attrgetter("brand_by_s"),
    "version_min_s": attrgetter("version_min_s"),
}


def template_row(template: Template) -> str:
    """The id of the row of a template, as a rule names it after `family:`."""
    return f"template.{template.id}.{template.revision}"


def family_entries(families: Families) -> tuple[Entry, ...]:
    """Every row of the file, by the id a rule names after `family:`, in the order it is read."""
    templates = {template_row(template): template for template in families.templates}
    entries = tuple(
        _family_entry(row_id, fact, families, templates)
        for row_id, fact in families.facts.facts.items()
    )
    LOG.info("%d rows in the family file", len(entries))
    return entries


def template_entries(families: Families) -> tuple[Entry, ...]:
    """The structure templates, each by the name a brief gives it, such as `one-act@1`."""
    return tuple(
        _template_entry(
            template.ref,
            template,
            families.facts.get(template_row(template)),
            aliases=(template.id,),
        )
        for template in families.templates
    )


def _family_entry(
    row_id: str, fact: Fact, families: Families, templates: Mapping[str, Template]
) -> Entry:
    if row_id in _PARAMETERS:
        read = _PARAMETERS[row_id]
        values = {name: read(families.params[name]) for name in families.names}
        return Entry(row_id, fact.what, values, evidence=fact.evidence)
    if row_id in templates:
        return _template_entry(row_id, templates[row_id], fact)
    if row_id == CAMERA_ROW:
        return Entry(row_id, fact.what, _camera_values(families.camera), evidence=fact.evidence)
    if row_id == FACES_ROW:
        return Entry(
            row_id, fact.what, _face_values(families.camera, families.faces), evidence=fact.evidence
        )
    if row_id in _STYLE_ROWS and families.style is not None:
        words = families.style.phrases[_STYLE_ROWS[row_id]]
        return Entry(row_id, fact.what, {"words": words}, evidence=fact.evidence)
    if row_id == REGISTERS_ROW and families.registers is not None:
        bands = {str(register): band for register, band in families.registers.items()}
        return Entry(row_id, fact.what, bands, evidence=fact.evidence)
    if row_id in _ACTION_ROWS and families.actions is not None:
        listed = _action_values(families.actions, _ACTION_ROWS[row_id])
        return Entry(row_id, fact.what, listed, evidence=fact.evidence)
    raise DataFileError(
        f"the family file has a row {row_id!r} that `data` cannot show; "
        "teach data_families.py what it holds"
    )


def _template_entry(
    entry_id: str, template: Template, fact: Fact, aliases: tuple[str, ...] = ()
) -> Entry:
    values = {
        "families": template.families,
        "stages": template.stages,
        "hook_stage": template.hook_stage,
        "catalyst": template.catalyst,
        "exposition": template.exposition,
    }
    return Entry(
        entry_id,
        fact.what,
        values,
        summary=", ".join(template.families),
        aliases=aliases,
        evidence=fact.evidence,
    )


def _camera_values(camera: CameraVocabulary) -> Mapping[str, object]:
    # The subsets follow the order of the full lists, since a set has no fixed order.
    return {
        "sizes": camera.sizes,
        "angles": camera.angles,
        "movements": camera.movements,
        "close_sizes": [size for size in camera.sizes if size in camera.close_sizes],
        "still_movements": [move for move in camera.movements if move in camera.still_movements],
        "people_first_sizes": [size for size in camera.sizes if size in camera.people_first_sizes],
    }


def _face_values(camera: CameraVocabulary, faces: FaceWords) -> Mapping[str, object]:
    return {
        "wide_sizes": [size for size in camera.sizes if size in faces.wide_sizes],
        "open_mouth": faces.open_mouth,
    }


def _action_values(actions: ActionWords, row: ActionRow) -> Mapping[str, object]:
    held: Mapping[ActionRow, Mapping[str, object]] = {
        ActionRow.ONE_SHOT: {"words": actions.one_shot},
        ActionRow.STATIC: {"words": actions.static},
        ActionRow.OPPOSITES: {"pairs": actions.opposites},
        ActionRow.PRE_POSES: {"poses": actions.pre_poses},
        ActionRow.TAKE_VERBS: {"words": actions.take_verbs},
    }
    return held[row]
