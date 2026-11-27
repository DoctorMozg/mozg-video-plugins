"""Fixtures for the family table: parameters, templates, camera, face, style and action words,
register holds."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

import pytest
from document_edits import Json
from dramakit.band import Band
from dramakit.catalog import Catalog
from dramakit.evidence import Evidence
from dramakit.facts import Fact, FactTable
from dramakit.families import Families, FamilyParams, Template
from dramakit.families_loader import load_families, parse_families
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
)
from dramakit.package_terms import TextMode, Turn
from dramakit.rates import RatePack
from dramakit.rules import Mode

# A few phrases of each kind, so that a test can say one or another of them in a style line.
STYLE_PHRASES = {
    StyleKind.SETTING: ("basketball court", "1990s", "neon sign"),
    StyleKind.EDIT: ("hard cuts", "montage"),
    StyleKind.COLOUR: ("near-monochrome", "teal and orange"),
}


def style_words_json() -> Json:
    """Decoded JSON of the optional section `style_words`, a row for each kind; edit the copy."""
    return {
        kind.value: {
            "what": f"The {kind.value} words of a style line.",
            "words": list(phrases),
            "evidence": _evidence(),
        }
        for kind, phrases in STYLE_PHRASES.items()
    }


# A few verbs of each list, so that a test can write an action that holds one or another of them.
ONE_SHOT = ("nods", "sits down", "stands up")
STATIC = ("stands", "waits")
OPPOSITES = (("sits down", "stands up"), ("opens", "closes"))
PRE_POSES = (
    PrePose("stands up", "seated"),
    PrePose("turns around", "back to the camera", Turn.BACK),
)
TAKE_VERBS = ("takes", "picks up")


def actions_json() -> Json:
    """Decoded JSON of the optional section `actions`, a row for each list; edit the copy."""

    def row(name: ActionRow, key: str, items: list[object]) -> Json:
        return {"what": f"The {name.value} row.", key: items, "evidence": _evidence()}

    poses: list[object] = [
        {"verb": pose.verb, "start": pose.start} | ({"turn": pose.turn.value} if pose.turn else {})
        for pose in PRE_POSES
    ]
    return {
        ActionRow.ONE_SHOT.value: row(ActionRow.ONE_SHOT, "words", list(ONE_SHOT)),
        ActionRow.STATIC.value: row(ActionRow.STATIC, "words", list(STATIC)),
        ActionRow.OPPOSITES.value: row(
            ActionRow.OPPOSITES, "pairs", [list(pair) for pair in OPPOSITES]
        ),
        ActionRow.PRE_POSES.value: row(ActionRow.PRE_POSES, "poses", poses),
        ActionRow.TAKE_VERBS.value: row(ActionRow.TAKE_VERBS, "words", list(TAKE_VERBS)),
    }


def action_words(**changes: object) -> ActionWords:
    """The action words of the lists above, with the given lists in place of theirs."""
    fields: dict[str, object] = {
        "one_shot": ONE_SHOT,
        "static": STATIC,
        "opposites": OPPOSITES,
        "pre_poses": PRE_POSES,
        "take_verbs": TAKE_VERBS,
    }
    return ActionWords(**{**fields, **changes})  # type: ignore[arg-type]


def sound_json() -> Json:
    """Decoded JSON of the optional parameter `sound`, the social family its own; edit the copy."""
    return {
        "what": "How far sound runs past a cut.",
        "default": {"bed_lead_s": 1, "bed_tail_s": 1.5, "voice_over_lead_s": 0.5},
        "by_family": {"social": {"bed_lead_s": 0, "bed_tail_s": 0.5, "voice_over_lead_s": 0}},
        "evidence": _evidence(),
    }


def coverage_json() -> Json:
    """Decoded JSON of the optional parameter `coverage`, the social family its own; edit a copy."""
    return {
        "what": "What a scene shows of its place.",
        "default": {
            "scene_shots": 3,
            "far_sizes": ["wide"],
            "near_sizes": ["close-up"],
            "size_step": 1,
        },
        "by_family": {
            "social": {
                "scene_shots": 4,
                "far_sizes": ["wide"],
                "near_sizes": ["medium", "close-up"],
                "size_step": 2,
            }
        },
        "evidence": _evidence(),
    }


def inserts_json() -> Json:
    """Decoded JSON of the optional parameter `inserts`, the social family its own; edit a copy."""
    return {
        "what": "How many inserts a brief that asks for them gets.",
        "default": {"scene_s": 6, "every_s": 5, "anchor_s": 0.5},
        "by_family": {"social": {"scene_s": 8, "every_s": 4, "anchor_s": 1}},
        "evidence": _evidence(),
    }


# Round seconds of no source, so a test reads which band it met; urgent is the short one.
HOLD_BANDS = {
    "elegiac": (4, 3, 7),
    "reverent": (3.5, 2, 6),
    "dreamlike": (3, 1.5, 5),
    "wry": (2, 1, 4),
    "urgent": (1, 0.5, 2.5),
}


def registers_json() -> Json:
    """Decoded JSON of the optional section `registers`, a band for each register; edit the copy."""
    return {
        "what": "How long a shot holds in each register.",
        "bands": {
            name: {"base_s": base, "min_s": low, "max_s": high}
            for name, (base, low, high) in HOLD_BANDS.items()
        },
        "evidence": _evidence(),
    }


def _evidence() -> list[Json]:
    return [
        {
            "kind": "definition",
            "source": "the design",
            "population": "every piece",
            "n": None,
            "verified_on": "2026-10-19",
        }
    ]


@pytest.fixture
def make_params() -> Callable[..., FamilyParams]:
    """The parameters of a family called narrative, with every number a check can read."""

    def make(**changes: object) -> FamilyParams:
        fields: dict[str, object] = {
            "family": "narrative",
            "runtime_s": Band(30, 300),
            "beats_per_minute": Band(4, 6),
            "hook_deadline": Deadline(share=0.1),
            "speech_bands": {
                TextMode.VISUAL_FIRST: Band(0, 60),
                TextMode.BALANCED: Band(60, 75),
                TextMode.SPEECH_FIRST: Band(75, 155),
            },
            "speaker_limits": SpeakerLimits((SpeakerLimit(120, 2), SpeakerLimit(300, 3))),
            "location_changes_per_minute": 1,
            "shot_counts": {
                Mode.GENERATED: Curve((CurvePoint(30, Band(2, 7)), CurvePoint(60, Band(4, 15)))),
                Mode.FOOTAGE: Curve((CurvePoint(30, Band(8, 20)), CurvePoint(60, Band(15, 30)))),
            },
            "same_size_run": 3,
            "close_up_run": 2,
            "dialogue_only_share": {
                TextMode.VISUAL_FIRST: 0.34,
                TextMode.BALANCED: 0.67,
                TextMode.SPEECH_FIRST: 1,
            },
        }
        return FamilyParams(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_template() -> Callable[..., Template]:
    def make(**changes: object) -> Template:
        fields: dict[str, object] = {
            "id": "one-act",
            "revision": 1,
            "families": ("narrative",),
            "stages": ("hook", "catalyst", "development", "turn", "ending"),
            "hook_stage": "hook",
            "catalyst": Placement("catalyst", Band(0.1, 0.2)),
            "exposition": Placement("catalyst", Band(0, 0.25)),
        }
        return Template(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_camera() -> Callable[..., CameraVocabulary]:
    def make(**changes: object) -> CameraVocabulary:
        fields: dict[str, object] = {
            "sizes": ("wide", "medium", "close-up"),
            "angles": ("eye level", "low angle"),
            "movements": ("static", "push in"),
            "close_sizes": frozenset({"close-up"}),
            "still_movements": frozenset({"static"}),
            "people_first_sizes": frozenset({"medium", "close-up"}),
        }
        return CameraVocabulary(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_faces() -> Callable[..., FaceWords]:
    def make(**changes: object) -> FaceWords:
        fields: dict[str, object] = {
            "wide_sizes": frozenset({"wide"}),
            "open_mouth": ("mouth open", "mid-word"),
        }
        return FaceWords(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def make_families(
    make_params: Callable[..., FamilyParams],
    make_template: Callable[..., Template],
    make_camera: Callable[..., CameraVocabulary],
    make_faces: Callable[..., FaceWords],
    make_evidence: Callable[..., Evidence],
) -> Callable[..., Families]:
    """A table of the family narrative with one template; `names` and `params` change together."""

    def make(**changes: object) -> Families:
        fields: dict[str, object] = {
            "names": ("narrative",),
            "params": {"narrative": make_params()},
            "templates": (make_template(),),
            "camera": make_camera(),
            "faces": make_faces(),
            "facts": FactTable(
                {
                    "camera": Fact("The camera words.", (make_evidence(),)),
                    "faces": Fact("The face words.", (make_evidence(),)),
                }
            ),
        }
        return Families(**{**fields, **changes})  # type: ignore[arg-type]

    return make


@pytest.fixture
def faces_catalog(
    shipped_catalog: Catalog,
    make_catalog: Callable[..., Catalog],
    make_faces: Callable[..., FaceWords],
) -> Callable[..., Catalog]:
    """The shipped data with the face words made in the test, such as `wide_sizes={'medium'}`."""

    def make(**changes: object) -> Catalog:
        families = replace(shipped_catalog.families, faces=make_faces(**changes))
        return make_catalog(families=families)

    return make


@pytest.fixture
def families_json() -> Callable[[], Json]:
    """Decoded JSON of a small valid family table (two families, two templates, no style words);
    edit the copy.
    """

    def bands(low: float, high: float) -> Json:
        return {"low": low, "high": high}

    def curve(*points: tuple[float, float, float]) -> list[Json]:
        return [{"runtime_s": at, "low": low, "high": high} for at, low, high in points]

    def parameter(default: object, **own: object) -> Json:
        data: Json = {"what": "A number the checks need.", "default": default}
        if own:
            data["by_family"] = own
        return {**data, "evidence": _evidence()}

    def make() -> Json:
        return {
            "families": ["narrative", "social"],
            "parameters": {
                "runtime_s": parameter(bands(30, 300), social=bands(10, 120)),
                "beats_per_minute": parameter(bands(4, 6)),
                "hook_deadline": parameter({"share": 0.1}, social={"seconds": 3}),
                "speech_band": parameter(
                    {
                        "visual_first": bands(0, 60),
                        "balanced": {"rate": "density.doctrine"},
                        "speech_first": bands(75, 155),
                    }
                ),
                "speaker_limits": parameter(
                    [{"up_to_s": 120, "speakers": 2}, {"up_to_s": 300, "speakers": 3}]
                ),
                "location_changes_per_minute": parameter(1),
                "shot_count_generated": parameter(curve((30, 2, 7), (60, 4, 15))),
                "shot_count_footage": parameter(
                    curve((30, 8, 20), (60, 15, 30)), social=curve((30, 8, 15), (60, 15, 30))
                ),
                "same_size_run": parameter(3),
                "close_up_run": parameter(2),
                "dialogue_only_share": parameter(
                    {"visual_first": 0.34, "balanced": 0.67, "speech_first": 1}
                ),
            },
            "templates": [
                {
                    "id": "one-act",
                    "revision": 1,
                    "families": ["narrative", "social"],
                    "what": "A piece of one idea from a hook to an ending.",
                    "stages": ["hook", "catalyst", "development", "turn", "ending"],
                    "hook_stage": "hook",
                    "catalyst": {"stage": "catalyst", "share": bands(0.1, 0.2)},
                    "exposition": None,
                    "evidence": _evidence(),
                },
                {
                    "id": "recap",
                    "revision": 2,
                    "families": ["social"],
                    "what": "A recap of work shown in footage.",
                    "stages": ["teardown", "work", "result"],
                    "evidence": _evidence(),
                },
            ],
            "camera": {
                "what": "The camera words.",
                "sizes": ["wide", "medium", "close-up"],
                "angles": ["eye level", "low angle"],
                "movements": ["static", "push in"],
                "close_sizes": ["close-up"],
                "still_movements": ["static"],
                "people_first_sizes": ["medium", "close-up"],
                "evidence": _evidence(),
            },
            "faces": {
                "what": "The face words.",
                "wide_sizes": ["wide"],
                "open_mouth": ["mouth open", "mid-word"],
                "evidence": _evidence(),
            },
        }

    return make


@pytest.fixture
def small_families(families_json: Callable[[], Json], small_pack: RatePack) -> Families:
    return parse_families(families_json(), "the small table", small_pack)


@pytest.fixture(scope="session")
def shipped_families(shipped_pack: RatePack) -> Families:
    return load_families(shipped_pack)
