"""The manifest checker: what it finds in a manifest, in which order, and what it never does."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import logging
import math
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, cast

import pytest
from dvrkit import manifest as checks
from dvrkit.conform_manifest import (
    LoudnessTarget,
    Series,
    SeriesClip,
    SeriesLook,
    read_manifest,
)
from dvrkit.errors import ResolveError
from dvrkit.manifest import (
    SCHEMA_PATH,
    CheckReport,
    Finding,
    ManifestChecker,
    media_path,
    not_json_report,
)
from dvrkit.manifest_checks import Level, file_findings, semantic_findings
from dvrkit.optional import MissingPackageError, install_text
from dvrkit.paths import DATA_DIR
from dvrkit.report import clipped
from dvrkit.strict_json import loads_strict
from manifest_docs import (
    READ_VERSIONS,
    Doc,
    cue,
    fake_sha256,
    full_manifest,
    insert,
    manifest,
    shot,
    stem,
    write_media,
)

Pin = tuple[str, str, str, str]
Schema = dict[str, Any]

SOURCE_FOLDER = Path(checks.__file__).resolve().parents[1]
# The half frame at 8 fps is exact in binary, so the limits below are exact too.
EIGHT_FPS = 8
HALF_FRAME_AT_EIGHT = 0.5 / EIGHT_FPS
needs_permissions = pytest.mark.skipif(
    os.geteuid() == 0, reason="root reads files whatever their mode"
)


def pins(report: CheckReport) -> list[Pin]:
    return [(f.level, f.code, f.path, f.message) for f in report.findings]


def places(report: CheckReport) -> list[tuple[str, str, str]]:
    return [(f.level, f.code, f.path) for f in report.findings]


def codes(report: CheckReport) -> list[str]:
    return [f.code for f in report.findings]


def fail(code: str, path: str, message: str) -> Pin:
    return ("fail", code, path, message)


def warn(code: str, path: str, message: str) -> Pin:
    return ("warn", code, path, message)


def without(document: Doc, *keys: str) -> Doc:
    return {key: value for key, value in document.items() if key not in keys}


def footage(shot_id: str, order: int, **fields: object) -> Doc:
    """A planned footage shot with the clip and the range the schema asks for."""
    base = {"origin": "footage", "clip_id": "f1", "in_s": 0, "out_s": 2}
    return shot(shot_id, order, **{**base, **fields})


def taken(folder: Path, shot_id: str = "s1", order: int = 1, **fields: object) -> Doc:
    """A finished shot whose file lies under `folder` and whose recorded hash is right."""
    name = str(fields.pop("name", "plates/s1.mp4"))
    data = fields.pop("data", b"take")
    assert isinstance(data, bytes)
    base = {"status": "ok", "file": name, "sha256": write_media(folder, name, data)}
    return shot(shot_id, order, **{**base, **fields})


def object_at(document: Doc, pointer: str) -> Doc:
    """The object a JSON Pointer names; test documents hold nothing but dicts and lists."""
    node: Any = document
    for part in pointer.split("/")[1:]:
        node = node[int(part)] if isinstance(node, list) else node[part]
    assert isinstance(node, dict)
    return node


def nested(containers: int) -> object:
    """A list inside a list, `containers` deep in all."""
    value: object = []
    for _ in range(containers - 1):
        value = [value]
    return value


def case(name: str, build: Callable[[], Doc], *expected: Pin) -> object:
    return pytest.param(build, list(expected), id=name)


def clean(name: str, build: Callable[[], Doc]) -> object:
    return pytest.param(build, id=name)


@pytest.fixture(scope="session")
def checker() -> ManifestChecker:
    return ManifestChecker.bundled()


@pytest.fixture
def media(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The folder of a manifest; its path is short so that messages quoting it are not cut."""
    return tmp_path_factory.mktemp("m")


@pytest.fixture
def real_schema() -> Schema:
    schema = loads_strict(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert isinstance(schema, dict)
    return schema


@contextlib.contextmanager
def locked(path: Path) -> Iterator[None]:
    """Takes every right to `path` away, and gives them back so the folder can be removed."""
    mode = path.stat().st_mode
    path.chmod(0)
    try:
        if os.access(path, os.R_OK):
            pytest.skip("the file system does not enforce modes here")
        yield
    finally:
        path.chmod(mode)


def schema_fields(root: Schema, node: Schema, trail: str = "") -> set[str]:
    """Every property the schema names, as a dotted path with [] for the items of a list."""
    while "$ref" in node:
        target: Any = root
        for part in str(node["$ref"]).removeprefix("#/").split("/"):
            target = target[part]
        node = target
    found: set[str] = set()
    for name, child in node.get("properties", {}).items():
        path = f"{trail}.{name}" if trail else name
        found.add(path)
        found |= schema_fields(root, child, path)
    if "items" in node:
        found |= schema_fields(root, node["items"], trail + "[]")
    return found


def document_fields(value: object, trail: str = "") -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        for name, child in value.items():
            path = f"{trail}.{name}" if trail else name
            found.add(path)
            found |= document_fields(child, path)
    elif isinstance(value, list):
        for item in value:
            found |= document_fields(item, trail + "[]")
    return found


RULES = [
    case(
        "a shot id used twice",
        lambda: manifest(shots=[shot("s1", 1), shot("s2", 2), shot("s1", 3)]),
        fail("duplicate_id", "/shots/2/shot_id", "shot_id 's1' already appears at index 0"),
    ),
    case(
        "a stem id used twice",
        lambda: manifest(stems=[stem("v1"), stem("v1")]),
        fail("duplicate_id", "/stems/1/stem_id", "stem_id 'v1' already appears at index 0"),
    ),
    case(
        "a cue id used twice",
        lambda: manifest(cues=[cue("c1"), cue("c2"), cue("c1")]),
        fail("duplicate_id", "/cues/2/cue_id", "cue_id 'c1' already appears at index 0"),
    ),
    case(
        "an id used three times names the first use twice",
        lambda: manifest(shots=[shot("s1", 1), shot("s1", 2), shot("s1", 3)]),
        fail("duplicate_id", "/shots/1/shot_id", "shot_id 's1' already appears at index 0"),
        fail("duplicate_id", "/shots/2/shot_id", "shot_id 's1' already appears at index 0"),
    ),
    case(
        "an order used twice",
        lambda: manifest(shots=[shot("a", 1), shot("b", 2), shot("c", 1)]),
        fail("duplicate_order", "/shots/2/order", "order 1 already belongs to shot 'a' at index 0"),
    ),
    case(
        "an order written as 1.0 is the order 1",
        lambda: manifest(shots=[shot("a", 1), {**shot("b", 2), "order": 1.0}]),
        fail("duplicate_order", "/shots/1/order", "order 1 already belongs to shot 'a' at index 0"),
    ),
    case(
        "continuity from a shot that is not there",
        lambda: manifest(shots=[shot("a", 1, continuity_from="zz")]),
        fail(
            "unknown_reference",
            "/shots/0/continuity_from",
            "continuity_from 'zz' names no shot of this manifest",
        ),
    ),
    case(
        "a stem of a shot that is not there",
        lambda: manifest(stems=[stem("v1", shot_id="nope")]),
        fail(
            "unknown_reference",
            "/stems/0/shot_id",
            "shot_id 'nope' names no shot of this manifest",
        ),
    ),
    case(
        "a cue of a shot that is not there",
        lambda: manifest(cues=[cue("c1", shot_id="nope")]),
        fail(
            "unknown_reference", "/cues/0/shot_id", "shot_id 'nope' names no shot of this manifest"
        ),
    ),
    case(
        "a cue of a stem that is not there",
        lambda: manifest(cues=[cue("c1", stem_id="v9")]),
        fail("unknown_reference", "/cues/0/stem_id", "stem_id 'v9' names no stem of this manifest"),
    ),
    case(
        "a cue that names a shot where a stem belongs",
        lambda: manifest(cues=[cue("c1", stem_id="s1")]),
        fail("unknown_reference", "/cues/0/stem_id", "stem_id 's1' names no stem of this manifest"),
    ),
    case(
        "a shot that continues from itself",
        lambda: manifest(shots=[shot("a", 1, continuity_from="a")]),
        fail("self_continuity", "/shots/0/continuity_from", "shot 'a' cannot continue from itself"),
    ),
    case(
        "continuing from a shot of a later order",
        lambda: manifest(shots=[shot("a", 2), shot("b", 1, continuity_from="a")]),
        warn(
            "continuity_order",
            "/shots/1/continuity_from",
            "continues from shot 'a' at order 2, which is not before order 1",
        ),
    ),
    case(
        "continuing from a shot of the same order",
        lambda: manifest(shots=[shot("a", 1), shot("b", 1, continuity_from="a")]),
        warn(
            "continuity_order",
            "/shots/1/continuity_from",
            "continues from shot 'a' at order 1, which is not before order 1",
        ),
        fail("duplicate_order", "/shots/1/order", "order 1 already belongs to shot 'a' at index 0"),
    ),
    case(
        "source frames that do not advance",
        lambda: manifest(shots=[shot("a", 1, source_in_frame=10, source_out_frame=10)]),
        fail(
            "shot_range_inverted",
            "/shots/0/source_out_frame",
            "source_out_frame 10 is not after source_in_frame 10",
        ),
    ),
    case(
        "source frames that run backwards",
        lambda: manifest(shots=[shot("a", 1, source_in_frame=10, source_out_frame=5)]),
        fail(
            "shot_range_inverted",
            "/shots/0/source_out_frame",
            "source_out_frame 5 is not after source_in_frame 10",
        ),
    ),
    case(
        "footage that ends where it starts",
        lambda: manifest(shots=[footage("a", 1, in_s=5, out_s=5)]),
        fail("footage_range_inverted", "/shots/0/out_s", "out_s 5 is not after in_s 5"),
    ),
    case(
        "footage that runs backwards",
        lambda: manifest(shots=[footage("a", 1, in_s=2.5, out_s=1.25)]),
        fail("footage_range_inverted", "/shots/0/out_s", "out_s 1.25 is not after in_s 2.5"),
    ),
    case(
        "footage with an end and no start, and footage with a start and no end",
        lambda: manifest(
            shots=[
                without(
                    footage("a", 1, status="ok", file="a.mov", sha256=fake_sha256("a")), "in_s"
                ),
                without(
                    footage("b", 2, status="ok", file="b.mov", sha256=fake_sha256("b")), "out_s"
                ),
            ]
        ),
        fail("schema.dependentRequired", "/shots/0", "'in_s' is a dependency of 'out_s'"),
        fail("schema.dependentRequired", "/shots/1", "'out_s' is a dependency of 'in_s'"),
    ),
    case(
        "a cue that ends where it starts",
        lambda: manifest(cues=[cue("c1", start_s=2, end_s=2)]),
        fail("cue_range_inverted", "/cues/0/end_s", "end_s 2 is not after start_s 2"),
    ),
    case(
        "a cue that outlasts its shot",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4)], cues=[cue("c1", shot_id="s1", end_s=4.5)]
        ),
        warn(
            "cue_beyond_shot",
            "/cues/0/end_s",
            "cue ends at 4.5 s, past the 4 s planned for shot 's1'",
        ),
    ),
    case(
        "a stem that outlasts its shot",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4), shot("s2", 2)],
            stems=[stem("v1", shot_id="s1", offset_s=3, duration_s=1.5)],
        ),
        warn(
            "stem_beyond_shot",
            "/stems/0/duration_s",
            "stem ends at 4.5 s, past the 4 s planned for shot 's1'",
        ),
    ),
    case(
        "a stem that outlasts its shot and its tail",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4), shot("s2", 2)],
            stems=[stem("v1", shot_id="s1", offset_s=3, duration_s=2, tail_s=0.5)],
        ),
        warn(
            "stem_beyond_shot",
            "/stems/0/duration_s",
            "stem ends at 5 s, past the 4 s planned for shot 's1' and its 0.5 s tail",
        ),
    ),
    case(
        "a voice line that outlasts the last shot of the film",
        lambda: manifest(
            shots=[shot("s1", 1), shot("s2", 2, planned_s=3.5)],
            stems=[stem("v1", shot_id="s2", offset_s=0.2, duration_s=3.631)],
        ),
        fail(
            "stem_beyond_film",
            "/stems/0/duration_s",
            "voice stem ends at 3.831 s, past the 3.5 s of 's2', the last shot, so the film ends "
            "mid-line: lengthen the shot, start the line earlier or shorten it",
        ),
    ),
    case(
        "a tail on the last shot, which nothing follows to carry it",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4)],
            stems=[stem("v1", shot_id="s1", offset_s=3, duration_s=1.5, tail_s=0.5)],
        ),
        fail(
            "stem_beyond_film",
            "/stems/0/duration_s",
            "voice stem ends at 4.5 s, past the 4 s of 's1', the last shot, so the film ends "
            "mid-line: lengthen the shot, start the line earlier or shorten it",
        ),
    ),
    case(
        "an insert after the last shot in order does not end the film",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4), insert("i1", 2, "s1", 1)],
            stems=[stem("v1", shot_id="s1", offset_s=3, duration_s=1.5)],
        ),
        fail(
            "stem_beyond_film",
            "/stems/0/duration_s",
            "voice stem ends at 4.5 s, past the 4 s of 's1', the last shot, so the film ends "
            "mid-line: lengthen the shot, start the line earlier or shorten it",
        ),
    ),
    case(
        "music past the last shot is only past its shot",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4)],
            stems=[stem("m1", kind="music", shot_id="s1", offset_s=3, duration_s=1.5)],
        ),
        warn(
            "stem_beyond_shot",
            "/stems/0/duration_s",
            "stem ends at 4.5 s, past the 4 s planned for shot 's1'",
        ),
    ),
    case(
        "a bed under a scene that no shot has",
        lambda: manifest(stems=[stem("b1", kind="ambience", bed_for=["sc1", "nowhere"])]),
        fail(
            "unknown_reference",
            "/stems/0/bed_for/1",
            "bed_for 'nowhere' names no scene of this manifest's shots",
        ),
    ),
    case(
        "a lead that starts a stem before the timeline",
        lambda: manifest(stems=[stem("v1", shot_id="s1", offset_s=0.5, lead_s=1.5)]),
        warn(
            "stem_lead_clamped",
            "/stems/0/lead_s",
            "a lead of 1.5 s would start the stem 1 s before the timeline: it starts at frame 0 "
            "and its file plays from 1 s",
        ),
    ),
    case(
        "a lead that starts a bed before the timeline, from its first run",
        lambda: manifest(
            shots=[shot("s1", 1), shot("s2", 2, scene_id="sc2")],
            stems=[stem("b1", kind="ambience", bed_for=["sc2"], lead_s=5)],
        ),
        warn(
            "stem_lead_clamped",
            "/stems/0/lead_s",
            "a lead of 5 s would start the stem 1 s before the timeline: it starts at frame 0 and "
            "its file plays from 1 s",
        ),
    ),
    case(
        "a stem without an offset starts at zero",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4), shot("s2", 2)],
            stems=[stem("v1", shot_id="s1", duration_s=4.5)],
        ),
        warn(
            "stem_beyond_shot",
            "/stems/0/duration_s",
            "stem ends at 4.5 s, past the 4 s planned for shot 's1'",
        ),
    ),
    case(
        "the noise of adding two times is rounded away in the message",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=0.25), shot("s2", 2)],
            stems=[stem("v1", shot_id="s1", offset_s=0.1, duration_s=0.2)],
        ),
        warn(
            "stem_beyond_shot",
            "/stems/0/duration_s",
            "stem ends at 0.3 s, past the 0.25 s planned for shot 's1'",
        ),
    ),
    case(
        "a frame rate that is not a whole number",
        lambda: manifest(timeline_fps=23.976),
        warn(
            "fractional_fps",
            "/project/timeline_fps",
            "timeline_fps 23.976 is not a whole number, and the conform counts whole non-drop "
            "rates only",
        ),
    ),
    case(
        "AI disclosure denied for a generated shot",
        lambda: manifest(disclosure={"ai_generated": False}),
        warn(
            "disclosure_mismatch",
            "/project/disclosure/ai_generated",
            "ai_generated is false, but shot 's1' has origin generated",
        ),
    ),
    case(
        "AI disclosure denied for several generated shots",
        lambda: manifest(
            shots=[shot("s1", 1), shot("s2", 2), shot("s3", 3)],
            disclosure={"ai_generated": False},
        ),
        warn(
            "disclosure_mismatch",
            "/project/disclosure/ai_generated",
            "ai_generated is false, but shot 's1' has origin generated and 2 more",
        ),
    ),
    case(
        "two generated shots that name one file",
        lambda: manifest(shots=[shot("s1", 1, file="a.mp4"), shot("s2", 2, file="a.mp4")]),
        warn(
            "shared_generated_file",
            "/shots/1/file",
            "file 'a.mp4' is also named by generated shot 's1' at index 0",
        ),
    ),
    case(
        "two generated shots that record one hash",
        lambda: manifest(
            shots=[
                shot("s1", 1, sha256=fake_sha256("a")),
                shot("s2", 2, sha256=fake_sha256("a")),
            ]
        ),
        warn(
            "shared_generated_file",
            "/shots/1/sha256",
            "sha256 aaaaaaaaaaaa… is also named by generated shot 's1' at index 0",
        ),
    ),
    case(
        "two generated shots that share a file and its hash",
        lambda: manifest(
            shots=[
                shot("s1", 1, file="a.mp4", sha256=fake_sha256("a")),
                shot("s2", 2, file="a.mp4", sha256=fake_sha256("a")),
            ]
        ),
        warn(
            "shared_generated_file",
            "/shots/1/file",
            "file 'a.mp4' is also named by generated shot 's1' at index 0",
        ),
        warn(
            "shared_generated_file",
            "/shots/1/sha256",
            "sha256 aaaaaaaaaaaa… is also named by generated shot 's1' at index 0",
        ),
    ),
    case(
        "a shot file that climbs out of the media root",
        lambda: manifest(shots=[shot("a", 1, file="../x.mp4")]),
        warn(
            "path_leaves_media_root",
            "/shots/0/file",
            "'../x.mp4' leaves the media root through '..'",
        ),
    ),
    case(
        "a stem file that climbs out after going in",
        lambda: manifest(stems=[stem("v1", file="a/../../x.wav")]),
        warn(
            "path_leaves_media_root",
            "/stems/0/file",
            "'a/../../x.wav' leaves the media root through '..'",
        ),
    ),
    case(
        "an alignment file that climbs out",
        lambda: manifest(stems=[stem("v1", voice={"alignment_file": "../a.json"})]),
        warn(
            "path_leaves_media_root",
            "/stems/0/voice/alignment_file",
            "'../a.json' leaves the media root through '..'",
        ),
    ),
    case(
        "AI disclosure denied for two generated shots",
        lambda: manifest(shots=[shot("s1", 1), shot("s2", 2)], disclosure={"ai_generated": False}),
        warn(
            "disclosure_mismatch",
            "/project/disclosure/ai_generated",
            "ai_generated is false, but shot 's1' has origin generated and 1 more",
        ),
    ),
    case(
        "a cue and a stem are judged by the length of the shot each one names",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=2), shot("s2", 2, planned_s=4)],
            stems=[stem("v1", shot_id="s2", duration_s=3)],
            cues=[cue("c1", shot_id="s1", end_s=3)],
        ),
        warn(
            "cue_beyond_shot",
            "/cues/0/end_s",
            "cue ends at 3 s, past the 2 s planned for shot 's1'",
        ),
    ),
    case(
        "source frames too large for a float to hold exactly",
        lambda: manifest(
            shots=[shot("a", 1, source_in_frame=2**53 + 1, source_out_frame=2**53 + 1)]
        ),
        fail(
            "shot_range_inverted",
            "/shots/0/source_out_frame",
            "source_out_frame 9007199254740993 is not after source_in_frame 9007199254740993",
        ),
    ),
    case(
        "times are shown to six decimals at most",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4)], cues=[cue("c1", shot_id="s1", end_s=4.123456789)]
        ),
        warn(
            "cue_beyond_shot",
            "/cues/0/end_s",
            "cue ends at 4.123457 s, past the 4 s planned for shot 's1'",
        ),
    ),
]

NEAREST_VALID = [
    clean(
        "a tail that lets a stem end past its shot",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4), shot("s2", 2)],
            stems=[stem("v1", shot_id="s1", offset_s=3, duration_s=1.5, tail_s=0.5)],
        ),
    ),
    clean(
        "a lead that moves a stem earlier, end included, inside the timeline",
        lambda: manifest(
            shots=[shot("s0", 1), shot("s1", 2)],
            stems=[stem("v1", shot_id="s1", duration_s=5, lead_s=1)],
        ),
    ),
    clean(
        "a bed under a scene the shots have, its lead reaching back to frame 0",
        lambda: manifest(
            shots=[shot("s1", 1), shot("s2", 2, scene_id="sc2")],
            stems=[stem("b1", kind="ambience", bed_for=["sc2"], lead_s=4)],
        ),
    ),
    clean(
        "ids that differ only in case",
        lambda: manifest(
            shots=[shot("S1", 1), shot("s1", 2)],
            stems=[stem("V1"), stem("v1")],
            cues=[cue("C1"), cue("c1")],
        ),
    ),
    clean(
        "one id in a shot, a stem and a cue",
        lambda: manifest(shots=[shot("x", 1)], stems=[stem("x")], cues=[cue("x")]),
    ),
    clean(
        "orders out of sequence and with gaps",
        lambda: manifest(shots=[shot("a", 3), shot("b", 1), shot("c", 7)]),
    ),
    clean(
        "continuity from an earlier shot that is listed later",
        lambda: manifest(shots=[shot("b", 2, continuity_from="a"), shot("a", 1)]),
    ),
    clean(
        "references that all resolve",
        lambda: manifest(
            stems=[stem("v1", shot_id="s1")], cues=[cue("c1", shot_id="s1", stem_id="v1")]
        ),
    ),
    clean(
        "source frames that advance by one",
        lambda: manifest(
            shots=[
                shot("a", 1, source_in_frame=10, source_out_frame=11),
                shot("b", 2, source_in_frame=0, source_out_frame=1),
            ]
        ),
    ),
    clean(
        "footage that advances",
        lambda: manifest(shots=[footage("a", 1, in_s=2.5, out_s=2.75)]),
    ),
    clean(
        "a cue that advances by a hair",
        lambda: manifest(cues=[cue("c1", start_s=0, end_s=0.001)]),
    ),
    clean(
        "a cue and a stem that end exactly where the shot does",
        lambda: manifest(
            shots=[shot("s1", 1, planned_s=4)],
            stems=[stem("v1", shot_id="s1", offset_s=1, duration_s=3)],
            cues=[cue("c1", shot_id="s1", end_s=4)],
        ),
    ),
    clean(
        "a cue with no shot ends wherever it likes",
        lambda: manifest(cues=[cue("c1", start_s=0, end_s=99)]),
    ),
    clean(
        "a stem with a shot but no duration, and one with a duration but no shot",
        lambda: manifest(stems=[stem("v1", shot_id="s1"), stem("v2", duration_s=99, offset_s=50)]),
    ),
    clean(
        "AI disclosure that agrees with the shots",
        lambda: manifest(disclosure={"ai_generated": True}),
    ),
    clean(
        "AI disclosure denied with no generated shot",
        lambda: manifest(
            shots=[footage("a", 1), shot("b", 2, origin="title")],
            disclosure={"ai_generated": False},
        ),
    ),
    clean(
        "generated shots on different files and hashes",
        lambda: manifest(
            shots=[
                shot("a", 1, file="a.mp4", sha256=fake_sha256("a")),
                shot("b", 2, file="b.mp4", sha256=fake_sha256("b")),
            ]
        ),
    ),
    clean(
        "one file named by a generated shot and a footage shot",
        lambda: manifest(shots=[shot("a", 1, file="a.mp4"), footage("b", 2, file="a.mp4")]),
    ),
    clean(
        "one file reused by two footage shots",
        lambda: manifest(shots=[footage("a", 1, file="a.mov"), footage("b", 2, file="a.mov")]),
    ),
    clean(
        "one hash named by a generated shot and a still",
        lambda: manifest(
            shots=[
                shot("a", 1, sha256=fake_sha256("a")),
                shot("b", 2, origin="still", sha256=fake_sha256("a")),
            ]
        ),
    ),
    clean(
        "stems and cues as empty lists",
        lambda: {**manifest(), "stems": [], "cues": []},
    ),
    clean(
        "a file name that equals the hash of another generated shot",
        lambda: manifest(
            shots=[shot("a", 1, file=fake_sha256("a")), shot("b", 2, sha256=fake_sha256("a"))]
        ),
    ),
]

CLEAN_PATHS = [
    "a/../b.mp4",
    "./x.mp4",
    "sub/x.mp4",
    "/abs/../x.mp4",
    "/../../x.mp4",
    "/a/../../../x.mp4",
    "..hidden/x.mp4",
    "a..b/x.mp4",
    "x..",
    "...",
]

HOSTILE = "line\nbreak\x00\x1b[31m\u202e" * 2000


class TestBuilders:
    def test_the_default_manifest_is_clean(self, checker: ManifestChecker) -> None:
        assert checker.check_document(manifest()).findings == ()

    def test_a_manifest_with_every_optional_field_is_clean(self, checker: ManifestChecker) -> None:
        assert checker.check_document(full_manifest()).findings == ()

    def test_the_full_manifest_sets_every_field_the_schema_has(self, real_schema: Schema) -> None:
        missing = schema_fields(real_schema, real_schema) - document_fields(full_manifest())

        assert missing == set()

    def test_the_builders_make_new_documents_on_every_call(self) -> None:
        first, second = manifest(), manifest()
        project = first["project"]
        assert isinstance(project, dict)
        project["width"] = 1

        assert object_at(second, "/project")["width"] == 1080
        assert shot() is not shot()
        assert full_manifest() == full_manifest()

    def test_a_section_left_out_is_not_in_the_document(self) -> None:
        assert set(manifest()) == {
            "contract_version",
            "manifest_id",
            "created_at",
            "project",
            "shots",
        }
        assert {"stems", "cues"} <= set(manifest(stems=[stem()], cues=[cue()]))

    @pytest.mark.parametrize("digit", ["", "ab", "g", "A", " "])
    def test_a_hash_digit_that_is_not_one_lowercase_hex_digit_is_refused(self, digit: str) -> None:
        with pytest.raises(ValueError, match="one lowercase hex digit"):
            fake_sha256(digit)

    def test_a_fake_hash_is_a_valid_one(self) -> None:
        assert fake_sha256("c") == "c" * 64


class TestRules:
    @pytest.mark.parametrize(("build", "expected"), RULES)
    def test_a_problem_is_reported_with_its_code_path_and_message(
        self, checker: ManifestChecker, build: Callable[[], Doc], expected: list[Pin]
    ) -> None:
        assert pins(checker.check_document(build())) == expected

    @pytest.mark.parametrize("build", NEAREST_VALID)
    def test_the_nearest_valid_document_gives_no_finding(
        self, checker: ManifestChecker, build: Callable[[], Doc]
    ) -> None:
        assert checker.check_document(build()).findings == ()

    @pytest.mark.parametrize("fps", [1, 24, 24.0, 25, 30, 60, 1000])
    def test_a_whole_frame_rate_is_not_fractional(
        self, checker: ManifestChecker, fps: float
    ) -> None:
        assert checker.check_document(manifest(timeline_fps=fps)).findings == ()

    @pytest.mark.parametrize(
        ("fps", "shown"),
        [
            (23.976, "23.976"),
            (29.97, "29.97"),
            (0.5, "0.5"),
            (24.5, "24.5"),
            (59.94, "59.94"),
            (30000 / 1001, "29.97003"),
            (24 + 1 / 3, "24.333333"),
        ],
    )
    def test_any_other_frame_rate_is_fractional(
        self, checker: ManifestChecker, fps: float, shown: str
    ) -> None:
        report = checker.check_document(manifest(timeline_fps=fps))

        assert [(f.level, f.code) for f in report.findings] == [("warn", "fractional_fps")]
        assert report.findings[0].message.startswith(f"timeline_fps {shown} is not")

    @pytest.mark.parametrize("path", CLEAN_PATHS)
    def test_a_path_that_stays_inside_the_root_is_not_flagged(
        self, checker: ManifestChecker, path: str
    ) -> None:
        document = manifest(
            shots=[shot("a", 1, file=path)],
            stems=[stem("v1", file=path, voice={"alignment_file": path})],
        )

        assert checker.check_document(document).findings == ()

    @pytest.mark.parametrize("path", ["..", "../x", "a/../../x", "a/b/../../../x", "../../x/y"])
    def test_a_relative_path_that_climbs_above_its_start_is_flagged(
        self, checker: ManifestChecker, path: str
    ) -> None:
        report = checker.check_document(manifest(shots=[shot("a", 1, file=path)]))

        assert places(report) == [("warn", "path_leaves_media_root", "/shots/0/file")]


class TestHalfFrameTolerance:
    """A cue or a stem may overrun its shot by half a frame, the rounding of a whole frame."""

    LIMIT = 4 + HALF_FRAME_AT_EIGHT
    BEYOND = math.nextafter(LIMIT, math.inf)

    def cue_ending_at(self, end: float, fps: float = EIGHT_FPS) -> Doc:
        return manifest(
            shots=[shot("s1", 1, planned_s=4)],
            cues=[cue("c1", shot_id="s1", end_s=end)],
            timeline_fps=fps,
        )

    def stem_ending_at(self, end: float, fps: float = EIGHT_FPS) -> Doc:
        return manifest(
            shots=[shot("s1", 1, planned_s=4), shot("s2", 2)],
            stems=[stem("v1", shot_id="s1", offset_s=1, duration_s=end - 1)],
            timeline_fps=fps,
        )

    @pytest.mark.parametrize(
        ("end", "code"),
        [(4, None), (LIMIT, None), (BEYOND, "cue_beyond_shot"), (5, "cue_beyond_shot")],
    )
    def test_a_cue_may_end_half_a_frame_late_and_no_later(
        self, checker: ManifestChecker, end: float, code: str | None
    ) -> None:
        assert codes(checker.check_document(self.cue_ending_at(end))) == ([code] if code else [])

    @pytest.mark.parametrize(
        ("end", "code"),
        [(4, None), (LIMIT, None), (BEYOND, "stem_beyond_shot"), (5, "stem_beyond_shot")],
    )
    def test_a_stem_may_end_half_a_frame_late_and_no_later(
        self, checker: ManifestChecker, end: float, code: str | None
    ) -> None:
        assert codes(checker.check_document(self.stem_ending_at(end))) == ([code] if code else [])

    @pytest.mark.parametrize(
        ("fps", "warned"), [(8, False), (4, False), (24, True), (30, True), (100, True)]
    )
    def test_the_margin_is_half_a_frame_of_the_timeline_rate(
        self, checker: ManifestChecker, fps: int, warned: bool
    ) -> None:
        # 0.04 s late is under half a frame at 8 fps and over it at 24 fps and up.
        report = checker.check_document(self.cue_ending_at(4.04, fps))

        assert codes(report) == (["cue_beyond_shot"] if warned else [])


class TestSeveralProblems:
    def broken(self) -> Doc:
        return manifest(
            shots=[
                shot("s1", 1, continuity_from="s1"),
                shot("s1", 1, continuity_from="zz"),
                shot("s2", 3, source_in_frame=5, source_out_frame=5),
            ],
            stems=[stem("v1", shot_id="nope")],
            cues=[cue("c1", start_s=1, end_s=0.5)],
            timeline_fps=23.976,
            disclosure={"ai_generated": False},
        )

    def test_every_problem_is_reported_in_one_run(self, checker: ManifestChecker) -> None:
        assert places(checker.check_document(self.broken())) == [
            ("fail", "cue_range_inverted", "/cues/0/end_s"),
            ("warn", "disclosure_mismatch", "/project/disclosure/ai_generated"),
            ("warn", "fractional_fps", "/project/timeline_fps"),
            ("fail", "self_continuity", "/shots/0/continuity_from"),
            ("fail", "unknown_reference", "/shots/1/continuity_from"),
            ("fail", "duplicate_order", "/shots/1/order"),
            ("fail", "duplicate_id", "/shots/1/shot_id"),
            ("fail", "shot_range_inverted", "/shots/2/source_out_frame"),
            ("fail", "unknown_reference", "/stems/0/shot_id"),
        ]

    def test_the_counts_add_up_the_findings(self, checker: ManifestChecker) -> None:
        report = checker.check_document(self.broken())

        assert report.counts == {"fail": 7, "warn": 2}
        assert (report.failed, report.warned) == (True, True)

    def test_one_problem_at_many_places_is_reported_at_each(self, checker: ManifestChecker) -> None:
        shots = [shot(f"s{n}", n, source_in_frame=4, source_out_frame=4) for n in range(1, 4)]

        report = checker.check_document(manifest(shots=shots))

        assert [f.path for f in report.findings] == [
            "/shots/0/source_out_frame",
            "/shots/1/source_out_frame",
            "/shots/2/source_out_frame",
        ]


class TestOrder:
    def test_indexes_sort_as_numbers_and_not_as_text(self, checker: ManifestChecker) -> None:
        shots = [shot("s1", n) for n in range(1, 13)]

        report = checker.check_document(manifest(shots=shots))

        assert [f.path for f in report.findings] == [f"/shots/{n}/shot_id" for n in range(1, 12)]

    def test_findings_at_one_path_are_ordered_by_code_and_not_by_how_they_were_found(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(
            shots=[shot("a", 1, file="../x.mp4"), shot("b", 2, file="../x.mp4")],
        )

        assert places(checker.check_document(document)) == [
            ("warn", "path_leaves_media_root", "/shots/0/file"),
            ("warn", "path_leaves_media_root", "/shots/1/file"),
            ("warn", "shared_generated_file", "/shots/1/file"),
        ]

    def test_a_longer_path_comes_after_the_path_it_extends(self) -> None:
        extended = Finding("fail", "a_code", "/cues/0/end_s", "m")
        base = Finding("fail", "b_code", "/cues/0", "m")

        assert CheckReport(None, (extended, base)).findings == (base, extended)

    def test_the_whole_document_comes_before_any_part_of_it(self, checker: ManifestChecker) -> None:
        document = manifest()
        document["extra"] = float("nan")

        assert [f.path for f in checker.check_document(document).findings] == ["", "/extra"]

    def test_indexes_come_before_names_and_names_sort_as_plain_text(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest()
        for key in ("a", "10", "B", "9"):
            document[key] = math.nan

        paths = [f.path for f in checker.check_document(document).findings]

        assert paths == ["", "/9", "/10", "/B", "/a"]

    def test_the_order_does_not_depend_on_the_order_of_keys_in_the_document(
        self, checker: ManifestChecker
    ) -> None:
        forward, backward = manifest(), manifest()
        for key in ("7", "007", "07"):
            forward[key] = math.nan
        for key in ("07", "007", "7"):
            backward[key] = math.nan

        assert checker.check_document(forward) == checker.check_document(backward)

    def test_the_same_document_gives_the_same_report_every_time(
        self, checker: ManifestChecker
    ) -> None:
        document = TestSeveralProblems().broken()

        assert checker.check_document(document) == checker.check_document(copy.deepcopy(document))

    def test_the_report_puts_its_findings_in_order_whatever_it_was_given(self) -> None:
        late = Finding("warn", "b_code", "/shots/10", "late")
        early = Finding("fail", "a_code", "/shots/2", "early")
        root = Finding("fail", "z_code", "", "root")

        assert CheckReport(None, (late, early, root)).findings == (root, early, late)
        assert CheckReport(None, (root, early, late)).findings == (root, early, late)

    def test_indexes_of_one_length_are_ordered_by_value_and_not_as_given(self) -> None:
        third = Finding("fail", "a_code", "/shots/3", "m")
        first = Finding("fail", "c_code", "/shots/1", "m")
        second = Finding("fail", "b_code", "/shots/2", "m")

        assert CheckReport(None, (third, first, second)).findings == (first, second, third)

    def test_findings_that_differ_only_in_their_message_are_ordered_by_it(self) -> None:
        second = Finding("fail", "schema.required", "", "'shots' is a required property")
        first = Finding("fail", "schema.required", "", "'project' is a required property")

        assert CheckReport(None, (second, first)).findings == (first, second)


class TestVersionGate:
    def test_another_contract_version_is_one_finding_and_nothing_else(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1), shot("s1", 1)])
        document["contract_version"] = "0.5.0"
        document["surprise"] = 1

        report = checker.check_document(document)

        assert pins(report) == [
            fail(
                "contract_version",
                "/contract_version",
                f"manifest says '0.5.0', this checker reads {READ_VERSIONS}",
            )
        ]
        assert report.manifest_id == "demo"

    @pytest.mark.parametrize(
        ("version", "shown"),
        [(1, "1"), (None, "None"), (["0.1.0"], "a list"), ("", "''"), ("0.1.0 ", "'0.1.0 '")],
    )
    def test_a_version_of_another_kind_is_a_mismatch_too(
        self, checker: ManifestChecker, version: object, shown: str
    ) -> None:
        document = manifest()
        document["contract_version"] = version

        assert pins(checker.check_document(document)) == [
            fail(
                "contract_version",
                "/contract_version",
                f"manifest says {shown}, this checker reads {READ_VERSIONS}",
            )
        ]

    @pytest.mark.parametrize(
        "version", ["0.1.0", "0.1.4", "0.2.0", "0.2.9", "0.3.0", "0.3.2", "0.4.0", "0.4.2"]
    )
    def test_a_patch_of_a_read_minor_passes_the_gate_and_the_schema(
        self, checker: ManifestChecker, version: str
    ) -> None:
        document = manifest()
        document["contract_version"] = version

        assert checker.check_document(document).findings == ()

    @pytest.mark.parametrize(
        "version",
        ["0.4.0", "1.0.0", "1.1.0", "1.2.7", "1.3.0", "1.4.0", "1.5.0", "1.6.0", "1.6.1"],
    )
    def test_a_checker_reads_every_earlier_minor_of_the_major_it_pins(
        self, real_schema: Schema, version: str
    ) -> None:
        real_schema["properties"]["contract_version"]["const"] = "1.6.0"
        document = manifest()
        document["contract_version"] = version

        assert ManifestChecker(real_schema).check_document(document).findings == ()

    @pytest.mark.parametrize("version", ["1.9.0", "2.0.0", "0.5.0"])
    def test_a_later_minor_and_another_major_are_named_with_every_minor_it_reads(
        self, real_schema: Schema, version: str
    ) -> None:
        real_schema["properties"]["contract_version"]["const"] = "1.8.0"
        document = manifest()
        document["contract_version"] = version
        reads = READ_VERSIONS

        assert pins(ManifestChecker(real_schema).check_document(document)) == [
            fail(
                "contract_version",
                "/contract_version",
                f"manifest says '{version}', this checker reads {reads}",
            )
        ]

    def test_the_right_version_goes_on_to_the_other_checks(self, checker: ManifestChecker) -> None:
        document = manifest(shots=[shot("s1", 1), shot("s1", 2)])

        assert codes(checker.check_document(document)) == ["duplicate_id"]

    def test_no_version_at_all_is_a_missing_field_and_not_a_mismatch(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest()
        del document["contract_version"]

        assert pins(checker.check_document(document)) == [
            fail("schema.required", "", "'contract_version' is a required property")
        ]

    @pytest.mark.parametrize("document", [[], "0.2.0", None, 3])
    def test_a_document_that_is_no_object_has_no_version_to_compare(
        self, checker: ManifestChecker, document: object
    ) -> None:
        assert codes(checker.check_document(document)) == ["schema.type"]


class TestTypedShotView:
    def test_a_manifest_of_1_1_0_reads_with_no_key_and_no_song_sync(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1)])
        document["contract_version"] = "1.1.0"

        assert checker.check_document(document).findings == ()
        (read,) = read_manifest(checker.lifted(document)).shots
        assert (read.key, read.song_sync) == (None, False)

    def test_a_key_and_song_sync_are_read_as_the_manifest_states_them(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(
            shots=[
                shot("s1", 1, key="turn", song_sync=True),
                shot("s2", 2, song_sync=False),
                shot("s3", 3, key="ending"),
            ]
        )

        assert checker.check_document(document).findings == ()
        read = [(entry.key, entry.song_sync) for entry in read_manifest(document).shots]
        assert read == [("turn", True), (None, False), ("ending", False)]


class TestTypedProjectView:
    def test_a_manifest_of_1_2_0_reads_with_no_series_and_no_loudness_target(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1)])
        document["contract_version"] = "1.2.0"

        assert checker.check_document(document).findings == ()
        project = read_manifest(checker.lifted(document)).project
        assert (project.series, project.loudness_target) == (None, None)

    def test_the_series_block_and_the_loudness_target_are_read_as_stated(
        self, checker: ManifestChecker
    ) -> None:
        document = full_manifest()

        assert checker.check_document(document).findings == ()
        project = read_manifest(document).project
        assert project.series == Series(
            series_id="light-keepers",
            episode=2,
            look=SeriesLook("series/look.cube", fake_sha256("6"), "lut"),
            intro=SeriesClip("series/intro.mov", fake_sha256("7"), 2.5),
            outro=SeriesClip("series/outro.mov", fake_sha256("8"), 3.0),
        )
        assert project.loudness_target == LoudnessTarget(-14.0, -1.0)

    def test_a_series_without_library_files_and_a_target_without_a_peak_read_none(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(
            series={"series_id": "light-keepers", "episode": 1},
            loudness_target={"integrated_lufs": -16},
        )

        assert checker.check_document(document).findings == ()
        project = read_manifest(document).project
        assert project.series == Series(series_id="light-keepers", episode=1)
        assert project.loudness_target == LoudnessTarget(-16.0, None)


class TestSchemaStage:
    def broken(self) -> Doc:
        document = full_manifest()
        del document["project"]
        document["extra"] = 1
        document["created_at"] = "yesterday"
        shots = document["shots"]
        assert isinstance(shots, list)
        shots[0]["origin"] = "movie"
        shots[0]["planned_s"] = "4"
        shots[0]["generation"]["reference_ids"] = ["a", "a"]
        shots[1]["note"] = ""
        shots[2]["attempt"] = 0
        shots[3]["source_in_frame"] = 3
        shots[4]["order"] = 1.5
        stems = document["stems"]
        assert isinstance(stems, list)
        stems[1]["duration_s"] = 0
        return document

    def test_every_error_of_the_validator_is_reported_and_not_only_the_best(
        self, checker: ManifestChecker, real_schema: Schema
    ) -> None:
        import jsonschema

        document = self.broken()
        stock = {
            (
                f"schema.{error.validator}",
                "".join(f"/{part}" for part in error.absolute_path),
                clipped(error.message),
            )
            for error in jsonschema.Draft202012Validator(real_schema).iter_errors(document)
        }

        report = checker.check_document(document)

        assert {(f.code, f.path, f.message) for f in report.findings} == stock
        assert len(report.findings) == len(stock)
        assert len(stock) > 5
        assert not any(f.level == "warn" for f in report.findings)

    @pytest.mark.parametrize(
        ("edit", "expected"),
        [
            (
                lambda d: d.pop("project"),
                fail("schema.required", "", "'project' is a required property"),
            ),
            (
                lambda d: d.update(extra=1),
                fail(
                    "schema.additionalProperties",
                    "",
                    "Additional properties are not allowed ('extra' was unexpected)",
                ),
            ),
            (
                lambda d: object_at(d, "/shots/0").update(shot_id="s 1"),
                fail(
                    "schema.pattern",
                    "/shots/0/shot_id",
                    "'s 1' does not match '^[A-Za-z0-9][A-Za-z0-9_.-]*$'",
                ),
            ),
            (
                lambda d: object_at(d, "/project").update(width="1080"),
                fail("schema.type", "/project/width", "'1080' is not of type 'integer'"),
            ),
            (
                lambda d: object_at(d, "/shots/0").update(origin="movie"),
                fail(
                    "schema.enum",
                    "/shots/0/origin",
                    "'movie' is not one of ['generated', 'footage', 'title', 'still']",
                ),
            ),
        ],
        ids=["required", "additionalProperties", "pattern", "type", "enum"],
    )
    def test_each_kind_of_error_has_its_own_code_path_and_message(
        self,
        checker: ManifestChecker,
        edit: Callable[[Doc], object],
        expected: Pin,
    ) -> None:
        document = manifest()
        edit(document)

        assert pins(checker.check_document(document)) == [expected]

    def test_a_missing_field_is_reported_once_for_each_field(
        self, checker: ManifestChecker
    ) -> None:
        assert [f.message for f in checker.check_document({}).findings] == [
            "'contract_version' is a required property",
            "'created_at' is a required property",
            "'manifest_id' is a required property",
            "'project' is a required property",
            "'shots' is a required property",
        ]

    def test_a_condition_of_the_schema_is_reported_where_it_applies(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1, status="ok")])

        assert pins(checker.check_document(document)) == [
            fail("schema.required", "/shots/0", "'file' is a required property"),
            fail("schema.required", "/shots/0", "'sha256' is a required property"),
        ]

    def test_a_forbidden_field_is_reported_at_its_shot(self, checker: ManifestChecker) -> None:
        document = manifest(shots=[shot("s1", 1, origin="title", clip_id="f1")])

        assert places(checker.check_document(document)) == [("fail", "schema.not", "/shots/0")]

    def test_a_long_message_is_cut_to_one_line(self, checker: ManifestChecker) -> None:
        document = manifest(shots=[shot("s1", 1, origin="title", clip_id="f1", note="x" * 5000)])

        message = checker.check_document(document).findings[0].message

        assert message.endswith("…")
        assert len(message) == 240
        assert "\n" not in message

    def test_a_field_with_a_boolean_where_a_number_belongs_is_a_type_error(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1, planned_s=True)])

        assert pins(checker.check_document(document)) == [
            fail("schema.type", "/shots/0/planned_s", "True is not of type 'number'")
        ]

    def test_the_semantic_checks_wait_until_the_shape_is_right(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1), shot("s1", 1)], timeline_fps=23.976)
        document["extra"] = 1

        assert codes(checker.check_document(document)) == ["schema.additionalProperties"]

    def test_the_semantic_checks_run_once_the_shape_is_right(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1), shot("s1", 1)], timeline_fps=23.976)

        assert codes(checker.check_document(document)) == [
            "fractional_fps",
            "duplicate_order",
            "duplicate_id",
        ]

    def test_files_are_not_looked_at_while_the_shape_is_wrong(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[shot("s1", 1, status="ok", file="gone.mp4")])

        report = checker.check_document(document, base=media, verify_files=True)

        assert codes(report) == ["schema.required"]


class TestStrictPatterns:
    @pytest.mark.parametrize(
        "shot_id", ["s1\n", "\ns1", "s1 ", " s1", "s-é", "\uff11\uff12", "ثلاثة", "s1\u200b"]
    )
    def test_an_id_with_a_newline_or_a_non_ascii_character_is_refused(
        self, checker: ManifestChecker, shot_id: str
    ) -> None:
        report = checker.check_document(manifest(shots=[shot(shot_id, 1)]))

        assert places(report) == [("fail", "schema.pattern", "/shots/0/shot_id")]

    @pytest.mark.parametrize("shot_id", ["s1", "S", "0", "a.b-c_d", "A" * 128, "9x"])
    def test_an_id_of_ascii_letters_digits_and_the_three_marks_is_accepted(
        self, checker: ManifestChecker, shot_id: str
    ) -> None:
        assert checker.check_document(manifest(shots=[shot(shot_id, 1)])).findings == ()

    @pytest.mark.parametrize("shot_id", ["A" * 129, "A" * 5000])
    def test_an_id_too_long_for_a_file_name_is_refused(
        self, checker: ManifestChecker, shot_id: str
    ) -> None:
        report = checker.check_document(manifest(shots=[shot(shot_id, 1)]))

        assert places(report) == [("fail", "schema.maxLength", "/shots/0/shot_id")]

    @pytest.mark.parametrize("bad", [".s1", "-s1", "_s1", ""])
    def test_an_id_must_start_with_a_letter_or_a_digit(
        self, checker: ManifestChecker, bad: str
    ) -> None:
        report = checker.check_document(manifest(shots=[shot(bad, 1)]))

        assert places(report) == [("fail", "schema.pattern", "/shots/0/shot_id")]

    @pytest.mark.parametrize(
        "digest", ["a" * 63, "a" * 65, "a" * 64 + "\n", "A" * 64, "g" * 64, "\u0663" * 64]
    )
    def test_a_hash_is_exactly_64_lowercase_hex_digits(
        self, checker: ManifestChecker, digest: str
    ) -> None:
        document = manifest(shots=[shot("s1", 1, sha256=digest)])

        assert places(checker.check_document(document)) == [
            ("fail", "schema.pattern", "/shots/0/sha256")
        ]

    @pytest.mark.parametrize(
        "stamp",
        [
            "2026-10-19T12:00:00Z",
            "2026-10-19T12:00:00.5Z",
            "2026-10-19T12:00:00.123456+02:00",
            "2026-10-19T12:00:00-05:30",
            "2026-12-31T23:59:59Z",
        ],
    )
    def test_a_timestamp_with_a_zone_is_accepted(
        self, checker: ManifestChecker, stamp: str
    ) -> None:
        document = manifest()
        document["created_at"] = stamp

        assert checker.check_document(document).findings == ()

    @pytest.mark.parametrize(
        "stamp",
        [
            "2026-10-19 12:00:00Z",
            "2026-10-19T12:00:00",
            "2026-10-19T12:00:00Z\n",
            "\u0662\u0660\u0662\u0666-10-19T12:00:00Z",
            "2026-10-19T12:00:00.Z",
            "2026-13-19T12:00:00Z",
            "2026-10-32T12:00:00Z",
            "2026-10-19T24:00:00Z",
            "2026-10-19T12:60:00Z",
            "2026-10-19T12:00:60Z",
            "2026-10-19T12:00:00+24:00",
            "",
        ],
    )
    def test_a_timestamp_that_is_not_in_the_exact_form_is_refused(
        self, checker: ManifestChecker, stamp: str
    ) -> None:
        document = manifest()
        document["created_at"] = stamp

        assert places(checker.check_document(document)) == [
            ("fail", "schema.pattern", "/created_at")
        ]

    @pytest.mark.parametrize(
        ("pattern", "manifest_id", "accepted"),
        [
            ("[0-9]$", "demo1", True),
            ("[0-9]$", "1demo", False),
            ("[0-9]$", "demo1\n", False),
            ("\\$", "a$b", True),
            ("\\$", "ab", False),
            ("\\\\$", "a\\", True),
            ("\\\\$", "a\\\n", False),
            ("^a|b$", "ab\n", True),
            ("^a|b$", "xb\n", False),
            ("^a|b$", "xb", True),
            ("^a$$", "a", True),
            ("^a$$", "a\n", False),
            ("x", "axb", True),
            ("x", "ab", False),
            ("\\d", "\u0663", False),
            ("\\d", "3", True),
        ],
    )
    def test_any_pattern_is_read_as_the_standard_reads_it(
        self,
        real_schema: Schema,
        pattern: str,
        manifest_id: str,
        accepted: bool,
    ) -> None:
        real_schema["properties"]["manifest_id"] = {"type": "string", "pattern": pattern}
        document = manifest()
        document["manifest_id"] = manifest_id

        report = ManifestChecker(real_schema).check_document(document)

        assert (report.findings == ()) is accepted
        assert [f.path for f in report.findings] == ([] if accepted else ["/manifest_id"])


class TestNonFiniteNumbers:
    @pytest.mark.parametrize(
        ("where", "value"),
        [
            ("/shots/0/planned_s", math.nan),
            ("/shots/0/planned_s", math.inf),
            ("/project/timeline_fps", math.nan),
            ("/project/timeline_fps", math.inf),
            ("/stems/0/gain_db", math.nan),
            ("/stems/0/gain_db", math.inf),
            ("/stems/0/gain_db", -math.inf),
            ("/cues/0/end_s", math.nan),
            ("/cues/0/end_s", math.inf),
        ],
    )
    def test_a_number_that_is_not_finite_is_reported_where_it_is(
        self, checker: ManifestChecker, where: str, value: float
    ) -> None:
        document = manifest(stems=[stem("v1")], cues=[cue("c1")])
        parent, _, key = where.rpartition("/")
        object_at(document, parent)[key] = value

        assert pins(checker.check_document(document)) == [
            fail("non_finite_number", where, f"{value!r} is not a finite number")
        ]

    def test_minus_infinity_below_a_bound_is_a_bound_error_as_well(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1, planned_s=-math.inf)])

        assert places(checker.check_document(document)) == [
            ("fail", "non_finite_number", "/shots/0/planned_s"),
            ("fail", "schema.exclusiveMinimum", "/shots/0/planned_s"),
        ]

    def test_an_integer_too_large_for_a_number_is_reported(self, checker: ManifestChecker) -> None:
        document = manifest(shots=[shot("s1", 10**400)])

        assert pins(checker.check_document(document)) == [
            fail(
                "non_finite_number",
                "/shots/0/order",
                "an integer of 1329 bits is too large to be a number",
            )
        ]

    @pytest.mark.parametrize("where", ["/project/timeline_fps", "/shots/0/planned_s"])
    def test_an_integer_past_the_range_of_a_float_never_reaches_the_rules(
        self, checker: ManifestChecker, where: str
    ) -> None:
        # The schema accepts it, and the rules turn numbers into floats, which would raise.
        document = manifest()
        parent, _, key = where.rpartition("/")
        object_at(document, parent)[key] = 10**400

        assert codes(checker.check_document(document)) == ["non_finite_number"]

    def test_a_large_integer_that_fits_a_float_is_a_number(self, checker: ManifestChecker) -> None:
        document = manifest(shots=[shot("s1", 1, planned_s=10**300)])

        assert checker.check_document(document).findings == ()

    def test_a_boolean_is_not_mistaken_for_a_number_here(self, checker: ManifestChecker) -> None:
        document = manifest(shots=[shot("s1", 1, planned_s=True)])

        assert codes(checker.check_document(document)) == ["schema.type"]

    def test_the_schema_errors_are_reported_beside_it(self, checker: ManifestChecker) -> None:
        document = manifest(shots=[shot("s1", 1, planned_s=math.nan)])
        document["extra"] = 1

        assert places(checker.check_document(document)) == [
            ("fail", "schema.additionalProperties", ""),
            ("fail", "non_finite_number", "/shots/0/planned_s"),
        ]

    def test_the_semantic_checks_do_not_run_over_it(self, checker: ManifestChecker) -> None:
        document = manifest(
            shots=[shot("s1", 1, planned_s=math.nan), shot("s1", 1)],
            timeline_fps=math.inf,
        )

        assert codes(checker.check_document(document)) == ["non_finite_number"] * 2

    def test_a_number_under_a_key_of_the_wrong_kind_is_found_and_its_path_is_escaped(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest()
        document["a/b"] = math.inf
        document["c~d"] = [math.nan]
        document["e~/f"] = {"g": -math.inf}

        assert [(f.code, f.path) for f in checker.check_document(document).findings] == [
            ("schema.additionalProperties", ""),
            ("non_finite_number", "/a~1b"),
            ("non_finite_number", "/c~0d/0"),
            ("non_finite_number", "/e~0~1f/g"),
        ]

    def test_a_key_that_is_no_text_still_has_a_path(self, checker: ManifestChecker) -> None:
        document = cast("dict[object, object]", manifest())
        document[7] = math.nan

        report = checker.check_document(document)

        assert ("non_finite_number", "/7") in [(f.code, f.path) for f in report.findings]


class TestNesting:
    def under_an_unknown_key(self, containers: int) -> Doc:
        document = manifest()
        document["zz"] = nested(containers)
        return document

    def test_nesting_at_the_limit_is_left_to_the_schema(self, checker: ManifestChecker) -> None:
        # The document itself is the first level, so 31 lists under it make 32.
        report = checker.check_document(self.under_an_unknown_key(31))

        assert codes(report) == ["schema.additionalProperties"]

    def test_nesting_past_the_limit_is_reported_where_it_goes_too_deep(
        self, checker: ManifestChecker
    ) -> None:
        report = checker.check_document(self.under_an_unknown_key(32))

        assert pins(report) == [
            fail(
                "too_deep",
                "/zz" + "/0" * 31,
                "nested deeper than 32 levels, which no manifest is",
            )
        ]

    def test_a_document_nested_far_deeper_than_the_validator_can_follow_is_still_reported(
        self, checker: ManifestChecker
    ) -> None:
        deep = '{"zz":' + "[" * 900 + "]" * 900 + "}"

        report = checker.check_text(deep)

        assert codes(report) == ["too_deep"]

    def test_a_document_that_contains_itself_is_reported_and_not_followed_forever(
        self, checker: ManifestChecker
    ) -> None:
        looping: Doc = {}
        looping["a"] = looping

        assert codes(checker.check_document(looping)) == ["too_deep"]

    def test_every_branch_that_goes_too_deep_is_reported(self, checker: ManifestChecker) -> None:
        document = manifest()
        document["x"] = nested(32)
        document["y"] = nested(32)

        paths = [f.path for f in checker.check_document(document).findings]
        assert [path.split("/")[1] for path in paths] == ["x", "y"]


class TestNotJson:
    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("", "Expecting value: line 1 column 1 (char 0)"),
            ("{", "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"),
            ("{} x", "Extra data: line 1 column 4 (char 3)"),
            (
                "{'a': 1}",
                "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)",
            ),
            ("\ufeff{}", "Unexpected UTF-8 BOM (decode using utf-8-sig): line 1 column 1 (char 0)"),
            ('{\n  "a": 1,\n  "a": 2\n}', "the key 'a' appears twice in one object"),
            ('{"a": NaN}', "NaN is not a finite JSON number"),
            ('{"a": [1e999]}', "1e999 is not a finite JSON number"),
            ("[" * 100_000, "the text is nested too deeply to read"),
        ],
        ids=[
            "empty",
            "cut short",
            "text after the document",
            "single quotes",
            "byte order mark",
            "repeated key",
            "NaN",
            "past a float",
            "nested past the parser",
        ],
    )
    def test_text_that_is_not_json_is_one_finding_with_the_parsers_words(
        self, checker: ManifestChecker, text: str, message: str
    ) -> None:
        report = checker.check_text(text)

        assert pins(report) == [fail("json", "", message)]
        assert report.manifest_id is None

    def test_an_integer_of_thousands_of_digits_is_not_json_either(
        self, checker: ManifestChecker
    ) -> None:
        report = checker.check_text('{"order": ' + "9" * 5000 + "}")

        # Refused as past a float before int() trips on its length, and shown by its start.
        assert pins(report) == [
            fail("json", "", "999999999999... (5000 characters) is not a finite JSON number")
        ]

    def test_valid_text_is_checked_like_the_document_it_holds(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1), shot("s1", 2)])

        from_text = checker.check_text(json.dumps(document))

        assert from_text == checker.check_document(document)
        assert codes(from_text) == ["duplicate_id"]

    def test_a_json_value_that_is_no_object_is_a_schema_problem_and_not_a_json_one(
        self, checker: ManifestChecker
    ) -> None:
        assert places(checker.check_text("[1, 2]")) == [("fail", "schema.type", "")]

    def test_the_report_of_text_that_is_not_json_can_be_made_directly(self) -> None:
        assert not_json_report("bad") == CheckReport(None, (Finding("fail", "json", "", "bad"),))


class TestOddDocuments:
    @pytest.mark.parametrize(
        "document",
        [
            [],
            [[]],
            [None],
            "",
            "manifest",
            None,
            0,
            2.5,
            True,
            False,
            b"{}",
            (),
            set(),
            object(),
            {1, 2},
            {"shots": []},
            {"shots": "x", "project": [], "contract_version": ["0.1.0"]},
        ],
    )
    def test_a_document_that_is_no_manifest_fails_without_raising(
        self, checker: ManifestChecker, document: object
    ) -> None:
        report = checker.check_document(document)

        assert report.failed
        assert report.manifest_id is None
        assert all(
            f.level == "fail" and f.code.startswith(("schema.", "contract_"))
            for f in report.findings
        )

    def test_an_empty_object_misses_all_five_required_fields(
        self, checker: ManifestChecker
    ) -> None:
        report = checker.check_document({})

        assert codes(report) == ["schema.required"] * 5

    @pytest.mark.parametrize("name", ["Shot_Id", "", "ключ", "a b", "\n", "$ref", "__proto__"])
    def test_a_key_the_contract_does_not_know_is_refused_whatever_it_is_called(
        self, checker: ManifestChecker, name: str
    ) -> None:
        document = manifest()
        object_at(document, "/shots/0")[name] = 1

        assert places(checker.check_document(document)) == [
            ("fail", "schema.additionalProperties", "/shots/0")
        ]

    def test_a_key_of_a_different_case_is_a_different_key(self, checker: ManifestChecker) -> None:
        document = manifest()
        object_at(document, "/shots/0")["Note"] = "text"

        assert codes(checker.check_document(document)) == ["schema.additionalProperties"]

    @pytest.mark.parametrize(
        "pointer",
        [
            "",
            "/project",
            "/sources",
            "/project/disclosure",
            "/project/loudness_target",
            "/project/series",
            "/project/series/look",
            "/project/series/intro",
            "/project/series/outro",
            "/shots/0",
            "/shots/0/generation",
            "/shots/0/qc/0",
            "/stems/0",
            "/stems/0/voice",
            "/cues/0",
        ],
    )
    def test_an_extra_key_is_refused_at_every_level_of_the_contract(
        self, checker: ManifestChecker, pointer: str
    ) -> None:
        document = full_manifest()
        object_at(document, pointer)["unknown_key"] = 1

        report = checker.check_document(document)

        assert places(report) == [("fail", "schema.additionalProperties", pointer)]
        assert "'unknown_key'" in report.findings[0].message

    def test_the_manifest_id_is_known_whenever_it_is_readable(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest()
        document["manifest_id"] = "not a valid id!"

        report = checker.check_document(document)

        assert report.manifest_id == "not a valid id!"
        assert codes(report) == ["schema.pattern"]

    @pytest.mark.parametrize("value", [None, 5, "", ["demo"], {"id": "demo"}, True])
    def test_a_manifest_id_that_is_no_text_is_no_id(
        self, checker: ManifestChecker, value: object
    ) -> None:
        document = manifest()
        document["manifest_id"] = value

        assert checker.check_document(document).manifest_id is None

    def test_an_id_is_taken_from_a_document_that_fails_the_version_gate(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest()
        document["contract_version"] = "9"

        assert checker.check_document(document).manifest_id == "demo"


class TestWhoseReport:
    """A report names its manifest whichever stage found the problems."""

    @pytest.mark.parametrize(
        "build",
        [
            clean("the version gate", lambda: {**manifest(), "contract_version": "9"}),
            clean("the scan for numbers", lambda: {**manifest(), "extra": math.nan}),
            clean("the schema", lambda: {**manifest(), "extra": 1}),
            clean("the rules", lambda: manifest(shots=[shot("s1", 1), shot("s1", 2)])),
        ],
    )
    def test_the_id_comes_with_the_findings_of_every_stage(
        self, checker: ManifestChecker, build: Callable[[], Doc]
    ) -> None:
        report = checker.check_document(build())

        assert report.failed
        assert report.manifest_id == "demo"

    def test_the_id_comes_with_the_findings_about_files(
        self, checker: ManifestChecker, tmp_path: Path
    ) -> None:
        gone = shot("s1", 1, status="ok", file="gone.mp4", sha256=fake_sha256("a"))

        report = checker.check_document(manifest(shots=[gone]), base=tmp_path, verify_files=True)

        assert codes(report) == ["file_missing"]
        assert report.manifest_id == "demo"

    def test_the_id_comes_with_warnings_alone(self, checker: ManifestChecker) -> None:
        report = checker.check_document(manifest(timeline_fps=23.976))

        assert (report.failed, report.warned, report.manifest_id) == (False, True, "demo")


class TestUnicode:
    def test_text_in_any_script_is_fine_where_the_contract_wants_text(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(
            shots=[shot("s1", 1, note="кадр 一 ✓", file="кадры/один.mp4")],
            stems=[stem("v1", note="שלום", voice={"text": "مرحبا", "language": "ar"})],
            cues=[cue("c1", text="Привет, 世界 e\u0301 🎬", end_s=2)],
            name="Фильм",
        )

        assert checker.check_document(document).findings == ()

    @pytest.mark.parametrize("bad_id", ["кадр", "s\u0301", "å", "s\u00a01", "\U0001f3ac"])
    def test_an_id_outside_ascii_is_refused(self, checker: ManifestChecker, bad_id: str) -> None:
        document = manifest(
            shots=[shot("s1", 1)], cues=[cue("c1", shot_id="s1", speaker_id=bad_id)]
        )

        assert places(checker.check_document(document)) == [
            ("fail", "schema.pattern", "/cues/0/speaker_id")
        ]

    def test_a_file_name_in_a_message_is_shown_as_it_is_written(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(shots=[shot("s1", 1, file="../Привет.mp4")])

        assert checker.check_document(document).findings[0].message == (
            "'../Привет.mp4' leaves the media root through '..'"
        )


class TestHostileText:
    def test_a_file_name_of_the_same_kind_is_cut_in_the_message_about_it(
        self, checker: ManifestChecker
    ) -> None:
        name = "../" + HOSTILE

        message = (
            checker.check_document(manifest(shots=[shot("a", 1, file=name)])).findings[0].message
        )

        assert message.isprintable()
        assert message.endswith("… leaves the media root through '..'")
        assert len(message) < 120

    def test_a_key_of_the_same_kind_cannot_break_the_message_about_it(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest()
        document[HOSTILE] = 1

        message = checker.check_document(document).findings[0].message

        assert message.isprintable()
        assert len(message) <= 240

    def test_a_path_through_such_a_key_is_one_short_line_too(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest()
        document[HOSTILE] = math.nan

        path = checker.check_document(document).findings[-1].path

        assert path.isprintable()
        assert len(path) <= 240

    def test_a_repeated_key_of_the_same_kind_cannot_break_the_json_message(
        self, checker: ManifestChecker
    ) -> None:
        key = json.dumps(HOSTILE)

        message = checker.check_text("{" + f"{key}: 1, {key}: 2" + "}").findings[0].message

        assert message.isprintable()
        assert len(message) <= 240

    def test_the_id_of_the_manifest_is_whatever_the_document_says(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest()
        document["manifest_id"] = HOSTILE

        report = checker.check_document(document)

        assert report.manifest_id == HOSTILE
        assert codes(report) == ["schema.maxLength", "schema.pattern"]


class TestLargeManifests:
    def test_two_thousand_shots_with_stems_and_cues_check_clean(
        self, checker: ManifestChecker
    ) -> None:
        count = 2000
        shots = [shot("s1", 1)] + [
            shot(f"s{n}", n, continuity_from=f"s{n - 1}") for n in range(2, count + 1)
        ]
        stems = [stem(f"v{n}", shot_id=f"s{n}", duration_s=1) for n in range(1, count + 1)]
        cues = [cue(f"c{n}", shot_id=f"s{n}", stem_id=f"v{n}") for n in range(1, count + 1)]

        report = checker.check_document(manifest(shots=shots, stems=stems, cues=cues))

        assert report.findings == ()

    def test_two_thousand_repeats_are_all_reported_once(self, checker: ManifestChecker) -> None:
        shots = [shot("same", n) for n in range(1, 2001)]

        report = checker.check_document(manifest(shots=shots))

        assert len(report.findings) == 1999
        assert report.findings[-1].path == "/shots/1999/shot_id"
        assert report.findings[-1].message == "shot_id 'same' already appears at index 0"


class TestFileChecks:
    def verified(self, checker: ManifestChecker, document: Doc, folder: Path) -> CheckReport:
        return checker.check_document(document, base=folder, verify_files=True)

    def test_files_that_are_there_and_unchanged_give_no_finding(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(
            shots=[
                taken(media, "s1", 1),
                taken(media, "s2", 2, name="plates/s2.mp4", data=b"two", status="stale"),
            ],
            stems=[
                stem(
                    "v1",
                    status="ok",
                    file="voice/v1.wav",
                    sha256=write_media(media, "voice/v1.wav", b"voice"),
                )
            ],
        )

        assert self.verified(checker, document, media).findings == ()

    def test_a_missing_file_is_reported_with_where_it_was_sought(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="plates/s1.mp4", sha256=fake_sha256("a"))]
        )

        assert pins(self.verified(checker, document, media)) == [
            fail(
                "file_missing",
                "/shots/0/file",
                "'plates/s1.mp4' is missing or not a regular file, "
                f"looked for {media}/plates/s1.mp4",
            )
        ]

    def test_text_is_checked_for_files_like_a_document(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[taken(media, "s1", 1, file="plates/gone.mp4")])

        report = checker.check_text(json.dumps(document), base=media, verify_files=True)

        assert places(report) == [("fail", "file_missing", "/shots/0/file")]

    def test_a_missing_stem_file_is_reported_at_the_stem(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(stems=[stem("v1", status="ok", file="v1.wav", sha256=fake_sha256("a"))])

        assert places(self.verified(checker, document, media)) == [
            ("fail", "file_missing", "/stems/0/file")
        ]

    def test_a_file_that_changed_is_reported_with_both_hashes(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[taken(media, "s1", 1, sha256=fake_sha256("0"))])
        actual = hashlib.sha256(b"take").hexdigest()[:12]

        assert pins(self.verified(checker, document, media)) == [
            fail(
                "hash_mismatch",
                "/shots/0/sha256",
                f"'plates/s1.mp4' hashes to {actual}…, the manifest records 000000000000…",
            )
        ]

    def test_a_stem_that_changed_is_reported_at_the_stem(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(
            stems=[stem("v1", status="stale", file="v1.wav", sha256=fake_sha256("0"))]
        )
        write_media(media, "v1.wav", b"voice")

        assert places(self.verified(checker, document, media)) == [
            ("fail", "hash_mismatch", "/stems/0/sha256")
        ]

    def test_an_empty_file_hashes_to_the_hash_of_nothing(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        empty = hashlib.sha256(b"").hexdigest()
        document = manifest(shots=[taken(media, "s1", 1, data=b"", sha256=empty)])

        assert self.verified(checker, document, media).findings == ()

    def test_an_empty_file_is_not_the_file_that_was_recorded(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[taken(media, "s1", 1, data=b"", sha256=fake_sha256("a"))])

        assert places(self.verified(checker, document, media)) == [
            ("fail", "hash_mismatch", "/shots/0/sha256")
        ]

    def test_a_file_longer_than_one_read_is_hashed_whole(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[taken(media, "s1", 1, data=bytes(range(256)) * 2800)])

        assert self.verified(checker, document, media).findings == ()

    def test_a_link_to_a_file_is_the_file(self, checker: ManifestChecker, media: Path) -> None:
        real = write_media(media, "real.mp4", b"take")
        (media / "link.mp4").symlink_to(media / "real.mp4")
        document = manifest(shots=[shot("s1", 1, status="ok", file="link.mp4", sha256=real)])

        assert self.verified(checker, document, media).findings == ()

    def test_a_link_to_nothing_is_a_missing_file(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        (media / "link.mp4").symlink_to(media / "gone.mp4")
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="link.mp4", sha256=fake_sha256("a"))]
        )

        assert places(self.verified(checker, document, media)) == [
            ("fail", "file_missing", "/shots/0/file")
        ]

    def test_links_that_lead_round_in_a_circle_are_a_missing_file(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        (media / "a.mp4").symlink_to(media / "b.mp4")
        (media / "b.mp4").symlink_to(media / "a.mp4")
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="a.mp4", sha256=fake_sha256("a"))]
        )

        assert codes(self.verified(checker, document, media)) == ["file_missing"]

    def test_a_folder_named_like_the_file_is_a_missing_file(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        (media / "plates").mkdir()
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="plates", sha256=fake_sha256("a"))]
        )

        assert codes(self.verified(checker, document, media)) == ["file_missing"]

    def test_a_pipe_is_not_opened_and_is_a_missing_file(
        self, checker: ManifestChecker, media: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        os.mkfifo(media / "pipe.mp4")
        # Opening a pipe nobody writes to blocks for good, so a regression must fail fast.
        monkeypatch.setattr(Path, "open", lambda *_, **__: pytest.fail("the pipe was opened"))
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="pipe.mp4", sha256=fake_sha256("a"))]
        )

        assert codes(self.verified(checker, document, media)) == ["file_missing"]

    def test_a_file_name_with_a_null_byte_is_a_missing_file(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="a\x00b.mp4", sha256=fake_sha256("a"))]
        )

        assert codes(self.verified(checker, document, media)) == ["file_missing"]

    @needs_permissions
    def test_a_file_that_cannot_be_read_is_reported_with_the_reason(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[taken(media, "s1", 1)])

        with locked(media / "plates" / "s1.mp4"):
            report = self.verified(checker, document, media)

        assert pins(report) == [
            fail(
                "file_unreadable",
                "/shots/0/file",
                "'plates/s1.mp4' cannot be read: Permission denied",
            )
        ]

    @needs_permissions
    def test_a_file_in_a_folder_that_cannot_be_entered_cannot_be_read_either(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[taken(media, "s1", 1)])

        with locked(media / "plates"):
            report = self.verified(checker, document, media)

        assert places(report) == [("fail", "file_unreadable", "/shots/0/file")]

    def test_the_reason_a_file_cannot_be_read_is_cut_to_one_short_line(
        self, checker: ManifestChecker, media: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def failing(handle: io.BufferedReader, name: str) -> object:
            raise OSError(5, "disk\nfailure " * 40)

        monkeypatch.setattr(hashlib, "file_digest", failing)
        document = manifest(shots=[taken(media, "s1", 1)])

        report = self.verified(checker, document, media)

        reason = " ".join(["disk", "failure"] * 40)[:79] + "\u2026"
        assert pins(report) == [
            fail("file_unreadable", "/shots/0/file", f"'plates/s1.mp4' cannot be read: {reason}")
        ]

    def test_a_name_too_long_for_the_file_system_cannot_be_read(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="a" * 300, sha256=fake_sha256("a"))]
        )

        report = self.verified(checker, document, media)

        assert places(report) == [("fail", "file_unreadable", "/shots/0/file")]
        assert report.findings[0].message.endswith(" cannot be read: File name too long")

    @pytest.mark.parametrize("status", ["planned", "missing", "refused"])
    def test_an_entry_that_has_no_file_yet_is_not_looked_for(
        self, checker: ManifestChecker, media: Path, status: str
    ) -> None:
        document = manifest(
            shots=[shot("s1", 1, status=status, file="gone.mp4", sha256=fake_sha256("a"))],
            stems=[stem("v1", status=status, file="gone.wav", sha256=fake_sha256("a"))],
        )

        assert self.verified(checker, document, media).findings == ()

    def test_a_shot_without_a_file_such_as_a_title_is_not_looked_for(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[shot("s1", 1, origin="title", status="ok")])

        assert self.verified(checker, document, media).findings == ()

    def test_the_alignment_file_of_a_voice_is_left_alone(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(stems=[stem("v1", voice={"alignment_file": "gone.json"})])

        assert self.verified(checker, document, media).findings == ()

    def test_files_are_not_looked_at_unless_asked_for(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="gone.mp4", sha256=fake_sha256("a"))]
        )

        assert checker.check_document(document, base=media).findings == ()
        assert checker.check_document(document).findings == ()

    def test_a_file_named_by_several_entries_is_read_once(
        self, checker: ManifestChecker, media: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        digest = write_media(media, "one.bin", b"shared")
        reads: list[str] = []
        real = hashlib.file_digest

        def counting(handle: io.BufferedReader, name: str) -> object:
            reads.append(str(handle.name))
            return real(handle, name)

        monkeypatch.setattr(hashlib, "file_digest", counting)
        document = manifest(
            shots=[
                shot("s1", 1, status="ok", origin="footage", file="one.bin", sha256=digest),
                shot("s2", 2, status="ok", origin="footage", file="one.bin", sha256=digest),
            ],
            stems=[stem("v1", status="stale", file="one.bin", sha256=digest)],
        )

        report = self.verified(checker, document, media)

        assert report.findings == ()
        assert reads == [str(media / "one.bin")]

    def test_a_file_that_is_missing_is_reported_at_every_entry_that_names_it(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(
            shots=[
                shot("s1", 1, status="ok", origin="footage", file="x.bin", sha256=fake_sha256("a")),
                shot("s2", 2, status="ok", origin="footage", file="x.bin", sha256=fake_sha256("a")),
            ]
        )

        assert [f.path for f in self.verified(checker, document, media).findings] == [
            "/shots/0/file",
            "/shots/1/file",
        ]

    def test_checking_changes_nothing_on_disk(self, checker: ManifestChecker, media: Path) -> None:
        document = manifest(
            shots=[
                taken(media, "s1", 1),
                taken(media, "s2", 2, name="b.mp4", sha256=fake_sha256("a")),
            ]
        )
        before = sorted(
            (p, p.stat().st_mtime_ns, p.read_bytes()) for p in media.rglob("*") if p.is_file()
        )
        names = sorted(media.rglob("*"))

        self.verified(checker, document, media)

        assert sorted(media.rglob("*")) == names
        after = sorted(
            (p, p.stat().st_mtime_ns, p.read_bytes()) for p in media.rglob("*") if p.is_file()
        )
        assert after == before

    def test_the_same_document_gives_the_same_findings_with_files_or_without(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(
            shots=[taken(media, "s1", 1), taken(media, "s1", 2, name="b.mp4", data=b"other")],
            timeline_fps=23.976,
        )

        without = checker.check_document(document)
        with_files = self.verified(checker, document, media)

        assert with_files == without
        assert codes(with_files) == ["fractional_fps", "duplicate_id"]

    def test_semantic_and_file_findings_come_in_one_ordered_report(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(
            shots=[
                shot("s1", 1, status="ok", file="gone.mp4", sha256=fake_sha256("a")),
                shot("s1", 2),
            ],
        )

        assert places(self.verified(checker, document, media)) == [
            ("fail", "file_missing", "/shots/0/file"),
            ("fail", "duplicate_id", "/shots/1/shot_id"),
        ]

    def test_a_long_path_in_a_message_is_cut(
        self, checker: ManifestChecker, tmp_path: Path
    ) -> None:
        deep = tmp_path.joinpath(*["d" * 30] * 6)
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="x.mp4", sha256=fake_sha256("a"))]
        )

        message = self.verified(checker, document, deep).findings[0].message

        assert message.endswith("…")
        assert len(message) == len("'x.mp4' is missing or not a regular file, looked for ") + 100


class TestWhereFilesAre:
    def test_a_relative_file_is_looked_for_under_the_folder_of_the_manifest(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[taken(media, "s1", 1)])

        assert checker.check_document(document, base=media, verify_files=True).findings == ()

    def test_a_relative_media_root_starts_at_the_folder_of_the_manifest(
        self, checker: ManifestChecker, media: Path
    ) -> None:
        document = manifest(shots=[taken(media / "clips", "s1", 1)], media_root="clips")

        assert checker.check_document(document, base=media, verify_files=True).findings == ()

    def test_an_absolute_media_root_is_used_as_it_is(
        self, checker: ManifestChecker, media: Path, tmp_path: Path
    ) -> None:
        elsewhere = tmp_path / "elsewhere"
        document = manifest(shots=[taken(elsewhere, "s1", 1)], media_root=str(elsewhere))

        assert checker.check_document(document, base=media, verify_files=True).findings == ()

    def test_the_media_root_is_the_only_place_looked_in(
        self, checker: ManifestChecker, media: Path, tmp_path: Path
    ) -> None:
        document = manifest(shots=[taken(media, "s1", 1)], media_root=str(tmp_path / "empty"))

        assert codes(checker.check_document(document, base=media, verify_files=True)) == [
            "file_missing"
        ]

    def test_an_absolute_file_is_used_as_it_is(
        self, checker: ManifestChecker, media: Path, tmp_path: Path
    ) -> None:
        digest = write_media(tmp_path / "far", "x.mp4")
        document = manifest(
            shots=[shot("s1", 1, status="ok", file=str(tmp_path / "far" / "x.mp4"), sha256=digest)],
            media_root=str(tmp_path / "nowhere"),
        )

        assert checker.check_document(document, base=media, verify_files=True).findings == ()

    def test_a_file_in_a_sibling_folder_is_found_and_still_flagged(
        self, checker: ManifestChecker, tmp_path: Path
    ) -> None:
        project = tmp_path / "project"
        project.mkdir()
        digest = write_media(tmp_path, "shared/x.mp4")
        document = manifest(
            shots=[shot("s1", 1, status="ok", file="../shared/x.mp4", sha256=digest)]
        )

        report = checker.check_document(document, base=project, verify_files=True)

        assert places(report) == [("warn", "path_leaves_media_root", "/shots/0/file")]

    def test_a_unicode_file_name_is_found(self, checker: ManifestChecker, media: Path) -> None:
        document = manifest(shots=[taken(media, "s1", 1, name="кадры/один 🎬.mp4")])

        assert checker.check_document(document, base=media, verify_files=True).findings == ()


class TestMediaPath:
    BASE = Path("/base")

    @pytest.mark.parametrize(
        ("project", "file", "expected"),
        [
            ({}, "a.mp4", "/base/a.mp4"),
            ({}, "sub/a.mp4", "/base/sub/a.mp4"),
            ({"media_root": "/media"}, "a.mp4", "/media/a.mp4"),
            ({"media_root": "clips"}, "a.mp4", "/base/clips/a.mp4"),
            ({"media_root": "clips/deep"}, "a.mp4", "/base/clips/deep/a.mp4"),
            ({"media_root": "/media"}, "/abs/a.mp4", "/abs/a.mp4"),
            ({"media_root": "clips"}, "/abs/a.mp4", "/abs/a.mp4"),
            ({}, "/abs/a.mp4", "/abs/a.mp4"),
            ({"media_root": "../shared"}, "a.mp4", "/base/../shared/a.mp4"),
            ({"media_root": "/media"}, "sub/../a.mp4", "/media/sub/../a.mp4"),
            ({"media_root": "/media"}, "кадр.mp4", "/media/кадр.mp4"),
        ],
    )
    def test_a_relative_file_starts_at_the_media_root_else_at_the_base(
        self, project: Doc, file: str, expected: str
    ) -> None:
        assert media_path({"project": project}, self.BASE, file) == Path(expected)

    def test_a_document_without_a_project_falls_back_to_the_base(self) -> None:
        assert media_path({}, self.BASE, "a.mp4") == Path("/base/a.mp4")

    def test_a_manifest_made_by_the_builder_is_read_the_same_way(self) -> None:
        assert media_path(manifest(media_root="/m"), self.BASE, "a.mp4") == Path("/m/a.mp4")
        assert media_path(manifest(), self.BASE, "a.mp4") == Path("/base/a.mp4")

    def test_a_relative_base_gives_a_relative_path(self) -> None:
        assert media_path({}, Path("."), "a.mp4") == Path("a.mp4")
        assert media_path({"project": {"media_root": "m"}}, Path("sub"), "a.mp4") == Path(
            "sub/m/a.mp4"
        )

    @pytest.mark.parametrize(
        ("document", "base", "file", "message"),
        [
            ([], Path("/b"), "a", "document must be a manifest object, got a list"),
            (None, Path("/b"), "a", "document must be a manifest object, got None"),
            ({}, "/b", "a", "base must be a Path, got '/b'"),
            ({}, None, "a", "base must be a Path, got None"),
            ({}, Path("/b"), "", "file must be a non-empty text, got ''"),
            ({}, Path("/b"), None, "file must be a non-empty text, got None"),
            ({}, Path("/b"), 5, "file must be a non-empty text, got 5"),
            ({"project": []}, Path("/b"), "a", "project must be an object, got a list"),
            (
                {"project": {"media_root": ""}},
                Path("/b"),
                "a",
                "project.media_root must be a non-empty text, got ''",
            ),
            (
                {"project": {"media_root": 3}},
                Path("/b"),
                "a",
                "project.media_root must be a non-empty text, got 3",
            ),
        ],
    )
    def test_arguments_that_make_no_sense_are_refused_by_name(
        self, document: object, base: object, file: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
            media_path(cast("Doc", document), cast("Path", base), cast("str", file))


class TestDocumentsThatSkippedTheSchema:
    """The rules take a manifest the schema passed; other kinds of value are not theirs to judge."""

    @pytest.mark.parametrize(
        "sections",
        [
            pytest.param({"shots": [{"shot_id": 5}, {"shot_id": 5}]}, id="ids that are numbers"),
            pytest.param(
                {"shots": [{}, {}], "stems": [{}, {}], "cues": [{}, {}]}, id="entries without ids"
            ),
            pytest.param(
                {
                    "shots": [
                        {"shot_id": "a", "order": True},
                        {"shot_id": "b", "order": 1},
                        {"shot_id": "c", "order": "2"},
                        {"shot_id": "d", "order": "2"},
                    ]
                },
                id="orders that are booleans or text",
            ),
            pytest.param(
                {
                    "shots": [
                        {
                            "shot_id": "a",
                            "source_in_frame": True,
                            "source_out_frame": True,
                            "in_s": "5",
                            "out_s": "1",
                        }
                    ],
                    "cues": [
                        {
                            "cue_id": "c",
                            "start_s": "2",
                            "end_s": "1",
                        }
                    ],
                },
                id="ranges that are booleans or text",
            ),
            pytest.param(
                {
                    "shots": [
                        {"shot_id": "a", "source_out_frame": 5},
                        {"shot_id": "b", "source_in_frame": 5},
                        {"shot_id": "c", "in_s": 3},
                        {"shot_id": "d", "out_s": 3},
                    ],
                    "cues": [{"cue_id": "c", "start_s": 1}, {"cue_id": "d", "end_s": 1}],
                },
                id="ranges with one end",
            ),
            pytest.param(
                {
                    "shots": [
                        {"shot_id": "a"},
                        {"shot_id": "b", "order": 2, "continuity_from": "a"},
                        {"shot_id": "c", "order": 1},
                        {"shot_id": "d", "continuity_from": "c"},
                    ]
                },
                id="continuity between shots without an order",
            ),
            pytest.param(
                {
                    "shots": [{"shot_id": "a"}],
                    "stems": [{"stem_id": "v", "shot_id": "a", "duration_s": 9}],
                    "cues": [{"cue_id": "c", "shot_id": "a", "start_s": 0, "end_s": 9}],
                },
                id="a stem and a cue of a shot with no plan",
            ),
            pytest.param(
                {
                    "shots": [{"shot_id": "a", "planned_s": 1}],
                    "cues": [{"cue_id": "c", "shot_id": "a"}],
                },
                id="a cue with no end",
            ),
            pytest.param(
                {"shots": "x", "stems": {"a": 1}, "cues": 5}, id="sections that are no lists"
            ),
        ],
    )
    def test_a_value_of_the_wrong_kind_is_ignored(self, sections: Doc) -> None:
        assert semantic_findings({"project": {"timeline_fps": 24}, **sections}) == []

    def test_a_disclosure_that_is_no_object_says_nothing(self) -> None:
        document = {"project": {"timeline_fps": 24, "disclosure": "no"}, "shots": [shot("a", 1)]}

        assert semantic_findings(document) == []


class TestRulesOnTheirOwn:
    @pytest.mark.parametrize(
        ("document", "shown"), [([], "a list"), (None, "None"), ("x", "'x'"), (5, "5")]
    )
    def test_a_document_that_is_no_object_is_refused_by_name(
        self, document: object, shown: str
    ) -> None:
        with pytest.raises(ValueError, match=rf"^document must be a manifest object, got {shown}$"):
            semantic_findings(cast("Doc", document))


class TestFileFindingsOnTheirOwn:
    def test_an_entry_that_records_no_hash_is_only_looked_for(self, tmp_path: Path) -> None:
        write_media(tmp_path, "a.mp4")
        document = {"shots": [{"status": "ok", "file": "a.mp4"}]}

        assert file_findings(document, tmp_path) == []

    @pytest.mark.parametrize(
        ("base", "shown"), [("x", "'x'"), (None, "None"), (5, "5"), (["x"], "a list")]
    )
    def test_a_base_that_is_no_path_is_refused(self, base: object, shown: str) -> None:
        with pytest.raises(ValueError, match=rf"^base must be a Path, got {shown}$"):
            file_findings({}, cast("Path", base))

    @pytest.mark.parametrize(
        ("document", "shown"), [([], "a list"), (None, "None"), ("x", "'x'"), (5, "5")]
    )
    def test_a_document_that_is_no_object_is_refused_by_name(
        self, tmp_path: Path, document: object, shown: str
    ) -> None:
        with pytest.raises(ValueError, match=rf"^document must be a manifest object, got {shown}$"):
            file_findings(cast("Doc", document), tmp_path)


class TestArguments:
    @pytest.mark.parametrize("text", [None, 5, b"{}", ["{}"], {"a": 1}])
    def test_text_that_is_no_str_is_refused(self, checker: ManifestChecker, text: object) -> None:
        with pytest.raises(ValueError, match=r"^text must be a str, got "):
            checker.check_text(cast("str", text))

    @pytest.mark.parametrize("base", ["/tmp", 5, ["/tmp"]])
    def test_a_base_that_is_no_path_is_refused(
        self, checker: ManifestChecker, base: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^base must be a Path or None, got "):
            checker.check_document(manifest(), base=cast("Path", base))
        with pytest.raises(ValueError, match=r"^base must be a Path or None, got "):
            checker.check_text("{}", base=cast("Path", base))

    @pytest.mark.parametrize("flag", ["yes", 1, 0, None, []])
    def test_a_flag_that_is_no_bool_is_refused(
        self, checker: ManifestChecker, flag: object
    ) -> None:
        with pytest.raises(ValueError, match=r"^verify_files must be True or False, got "):
            checker.check_document(manifest(), base=Path("."), verify_files=cast("bool", flag))

    def test_checking_files_needs_the_folder_of_the_manifest(
        self, checker: ManifestChecker
    ) -> None:
        with pytest.raises(ValueError, match=r"^verify_files needs base"):
            checker.check_document(manifest(), verify_files=True)
        with pytest.raises(ValueError, match=r"^verify_files needs base"):
            checker.check_text("{}", verify_files=True)

    def test_a_bad_argument_is_refused_even_when_the_document_is_bad_too(
        self, checker: ManifestChecker
    ) -> None:
        with pytest.raises(ValueError, match=r"^verify_files needs base"):
            checker.check_document([], verify_files=True)
        with pytest.raises(ValueError, match=r"^verify_files needs base"):
            checker.check_text("not json", verify_files=True)

    def test_a_base_without_the_flag_is_accepted(self, checker: ManifestChecker) -> None:
        assert checker.check_document(manifest(), base=Path("/nowhere")).findings == ()


class TestConstruction:
    def test_the_bundled_checker_reads_the_schema_that_ships_with_the_plugin(self) -> None:
        assert SCHEMA_PATH == DATA_DIR / "contracts" / "assembly-manifest.schema.json"
        assert SCHEMA_PATH.is_file()

    def test_the_bundled_checker_and_one_made_from_the_same_schema_agree(
        self, checker: ManifestChecker, real_schema: Schema
    ) -> None:
        document = TestSeveralProblems().broken()

        assert ManifestChecker(real_schema).check_document(document) == checker.check_document(
            document
        )

    def test_the_bundled_checker_reads_the_version_from_the_schema(
        self, checker: ManifestChecker, real_schema: Schema
    ) -> None:
        document = manifest()
        document["contract_version"] = "7.7.7"
        real_schema["properties"]["contract_version"]["const"] = "7.7.7"

        assert checker.check_document(document).findings[0].code == "contract_version"
        assert ManifestChecker(real_schema).check_document(document).findings == ()

    def test_the_bundled_schema_is_read_as_utf8_whatever_the_locale_of_the_machine(
        self, tmp_path: Path, real_schema: Schema
    ) -> None:
        real_schema["description"] = "Aufnahmen f\u00fcr den Schnitt"
        copy_of_schema = tmp_path / "schema.json"
        copy_of_schema.write_text(json.dumps(real_schema, ensure_ascii=False), encoding="utf-8")
        code = (
            "import sys; from pathlib import Path; import dvrkit.manifest as m; "
            "m.SCHEMA_PATH = Path(sys.argv[1]); m.ManifestChecker.bundled(); print('read')"
        )

        done = run_python(
            code,
            str(copy_of_schema),
            flags=["-X", "utf8=0"],
            env={"LC_ALL": "C", "PYTHONCOERCECLOCALE": "0"},
        )

        assert (done.returncode, done.stdout) == (0, "read\n")

    def test_a_schema_copy_that_is_no_object_is_refused(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        copy_of_schema = tmp_path / "schema.json"
        copy_of_schema.write_text("[]", encoding="utf-8")
        monkeypatch.setattr(checks, "SCHEMA_PATH", copy_of_schema)

        with pytest.raises(
            ValueError, match=re.escape(f"{copy_of_schema} must hold a JSON object")
        ):
            ManifestChecker.bundled()

    def test_a_schema_that_is_no_object_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"^schema must be a JSON object, got a list$"):
            ManifestChecker([])  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "schema",
        [
            {},
            {"properties": "x"},
            {"properties": {}},
            {"properties": {"contract_version": {}}},
            {"properties": {"contract_version": {"const": 1}}},
            {"properties": {"contract_version": {"const": ""}}},
            {"properties": {"contract_version": {"enum": ["1"]}}},
            {"properties": {"contract_version": "1"}},
        ],
    )
    def test_a_schema_that_does_not_pin_the_version_is_refused(self, schema: Schema) -> None:
        with pytest.raises(ValueError, match=r"must pin properties\.contract_version"):
            ManifestChecker(schema)

    def test_a_schema_that_is_no_schema_is_refused_and_is_no_finding(self) -> None:
        schema = {"properties": {"contract_version": {"const": "1"}}, "type": 12}

        with pytest.raises(ValueError, match=r"^the manifest schema is not a valid JSON Schema: "):
            ManifestChecker(schema)

    def test_a_pattern_that_is_no_regular_expression_is_refused_when_the_checker_is_built(
        self,
    ) -> None:
        schema = {
            "properties": {
                "contract_version": {"const": "1"},
                "manifest_id": {"type": "string", "pattern": "["},
            }
        }

        with pytest.raises(
            ValueError, match=r"^the manifest schema is not a valid JSON Schema: .*regex"
        ):
            ManifestChecker(schema)

    def test_the_reason_a_schema_is_refused_is_cut_to_one_short_line(self) -> None:
        schema = {"properties": {"contract_version": {"const": "1"}}, "type": "x" * 5000}

        with pytest.raises(ValueError, match=r"^the manifest schema is not a valid") as raised:
            ManifestChecker(schema)

        assert len(str(raised.value)) < 300

    def test_a_schema_that_lets_through_what_the_rules_need_is_a_program_error(self) -> None:
        schema = {"properties": {"contract_version": {"const": "1"}}}
        checker = ManifestChecker(schema)

        with pytest.raises(
            ValueError, match=r"^semantic checks need a manifest that passed the schema$"
        ):
            checker.check_document({"contract_version": "1"})
        with pytest.raises(
            ValueError,
            match=r"^semantic checks need project\.timeline_fps, so the schema comes first$",
        ):
            checker.check_document({"contract_version": "1", "project": {}})

    def test_the_schema_is_not_changed_by_building_a_checker_or_checking(
        self, real_schema: Schema
    ) -> None:
        before = copy.deepcopy(real_schema)

        ManifestChecker(real_schema).check_document(TestSeveralProblems().broken())

        assert real_schema == before

    def test_the_documents_are_not_changed_by_checking(self, checker: ManifestChecker) -> None:
        document = TestSeveralProblems().broken()
        before = copy.deepcopy(document)

        checker.check_document(document)

        assert document == before


class TestWithoutTheSchemaPackage:
    def test_the_module_imports_without_the_package(self) -> None:
        code = (
            "import sys; sys.modules['jsonschema'] = None; "
            "import dvrkit.manifest, dvrkit.manifest_checks; print('imported')"
        )

        done = run_python(code)

        assert (done.returncode, done.stdout, done.stderr) == (0, "imported\n", "")

    def test_the_module_does_not_load_the_package_just_by_being_imported(self) -> None:
        code = "import sys; import dvrkit.manifest; print('jsonschema' in sys.modules)"

        assert run_python(code).stdout == "False\n"

    def test_building_a_checker_says_what_to_install(
        self, monkeypatch: pytest.MonkeyPatch, real_schema: Schema
    ) -> None:
        monkeypatch.setitem(sys.modules, "jsonschema", None)

        with pytest.raises(MissingPackageError) as raised:
            ManifestChecker(real_schema)

        assert str(raised.value) == (
            "jsonschema is not installed, but checking a manifest against its schema needs it; "
            f"install it with: {install_text('jsonschema')}"
        )

    def test_the_missing_package_is_a_refusal_of_the_tool_and_not_a_finding(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(sys.modules, "jsonschema", None)

        with pytest.raises(ResolveError) as raised:
            ManifestChecker.bundled()

        assert isinstance(raised.value, MissingPackageError)
        assert raised.value.module == "jsonschema"


def run_python(
    code: str,
    *args: str,
    flags: Sequence[str] = (),
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    child_env = {**os.environ, "PYTHONPATH": str(SOURCE_FOLDER), **(env or {})}
    return subprocess.run(
        [sys.executable, "-B", *flags, "-c", code, *args],
        capture_output=True,
        text=True,
        env=child_env,
        timeout=60,
        check=False,
    )


class TestFinding:
    def test_a_finding_keeps_what_it_was_given(self) -> None:
        finding = Finding("warn", "some_code", "/shots/0", "something is off")

        assert (finding.level, finding.code, finding.path, finding.message) == (
            "warn",
            "some_code",
            "/shots/0",
            "something is off",
        )

    def test_the_path_of_the_whole_document_is_the_empty_text(self) -> None:
        assert Finding("fail", "c", "", "m").path == ""

    @pytest.mark.parametrize("level", ["error", "FAIL", "", None, 1])
    def test_a_level_other_than_warn_or_fail_is_refused(self, level: object) -> None:
        with pytest.raises(ValueError, match=r"^level must be 'warn' or 'fail', got "):
            Finding(cast("Level", level), "c", "", "m")

    @pytest.mark.parametrize("code", ["", "  ", None, 5])
    def test_a_code_must_be_a_text(self, code: object) -> None:
        with pytest.raises(ValueError, match=r"^code must be a non-empty text, got "):
            Finding("fail", cast("str", code), "", "m")

    @pytest.mark.parametrize("path", [None, 5, ["a"]])
    def test_a_path_must_be_a_text(self, path: object) -> None:
        with pytest.raises(ValueError, match=r"^path must be a text, got "):
            Finding("fail", "c", cast("str", path), "m")

    @pytest.mark.parametrize("message", ["", " \n ", None, 5])
    def test_a_message_must_be_a_text(self, message: object) -> None:
        with pytest.raises(ValueError, match=r"^message must be a non-empty text, got "):
            Finding("fail", "c", "", cast("str", message))

    def test_a_message_is_made_one_line_and_cut(self) -> None:
        finding = Finding("fail", "c", "", "two\nlines\tand\x00" + "x" * 500)

        assert finding.message.startswith("two lines and?xxx")
        assert len(finding.message) == 240
        assert finding.message.endswith("…")

    def test_a_finding_cannot_be_changed(self) -> None:
        finding = Finding("fail", "c", "", "m")

        with pytest.raises(AttributeError):
            finding.code = "other"  # type: ignore[misc]

    def test_findings_with_the_same_content_are_equal(self) -> None:
        assert Finding("fail", "c", "/a", "m") == Finding("fail", "c", "/a", "m")
        assert Finding("fail", "c", "/a", "m") != Finding("warn", "c", "/a", "m")


class TestCheckReport:
    def report(self, *levels: Literal["warn", "fail"]) -> CheckReport:
        findings = (Finding(level, f"code_{n}", f"/{n}", "m") for n, level in enumerate(levels))
        return CheckReport("demo", tuple(findings))

    def test_no_findings_is_neither_failed_nor_warned(self) -> None:
        report = self.report()

        assert (report.failed, report.warned, report.counts) == (
            False,
            False,
            {"fail": 0, "warn": 0},
        )

    def test_the_counts_list_failures_first(self) -> None:
        assert list(self.report("warn").counts) == ["fail", "warn"]

    def test_warnings_alone_do_not_fail_the_report(self) -> None:
        report = self.report("warn", "warn")

        assert (report.failed, report.warned, report.counts) == (
            False,
            True,
            {"fail": 0, "warn": 2},
        )

    def test_one_failure_among_warnings_fails_the_report(self) -> None:
        report = self.report("warn", "fail", "warn")

        assert (report.failed, report.warned, report.counts) == (True, True, {"fail": 1, "warn": 2})

    def test_failures_alone_fail_it_without_a_warning(self) -> None:
        report = self.report("fail")

        assert (report.failed, report.warned, report.counts) == (
            True,
            False,
            {"fail": 1, "warn": 0},
        )

    @pytest.mark.parametrize("manifest_id", [5, ["a"], b"a"])
    def test_a_manifest_id_must_be_a_text_or_none(self, manifest_id: object) -> None:
        with pytest.raises(ValueError, match=r"^manifest_id must be a text or None, got "):
            CheckReport(cast("str", manifest_id), ())

    @pytest.mark.parametrize("finding", ["fail", ("fail", "c", "", "m"), None])
    def test_the_findings_must_be_finding_objects(self, finding: object) -> None:
        with pytest.raises(ValueError, match=r"^findings must hold Finding objects, got "):
            CheckReport(None, (cast("Finding", finding),))

    def test_a_report_cannot_be_changed(self) -> None:
        with pytest.raises(AttributeError):
            self.report("fail").manifest_id = "other"  # type: ignore[misc]


class TestLogging:
    def records(self, caplog: pytest.LogCaptureFixture) -> list[tuple[str, str]]:
        return [
            (r.levelname, r.getMessage()) for r in caplog.records if r.name == "dvrkit.manifest"
        ]

    def test_a_version_mismatch_is_logged_as_a_warning(
        self, checker: ManifestChecker, caplog: pytest.LogCaptureFixture
    ) -> None:
        document = manifest()
        document["contract_version"] = "9"

        with caplog.at_level(logging.DEBUG, logger="dvrkit.manifest"):
            checker.check_document(document)

        assert self.records(caplog) == [
            (
                "WARNING",
                f"manifest says '9', this checker reads {READ_VERSIONS}; nothing else is checked",
            )
        ]

    def test_skipping_the_semantic_checks_is_logged(
        self, checker: ManifestChecker, caplog: pytest.LogCaptureFixture
    ) -> None:
        document = manifest()
        document["extra"] = 1

        with caplog.at_level(logging.DEBUG, logger="dvrkit.manifest"):
            checker.check_document(document)

        assert self.records(caplog) == [
            ("INFO", "semantic checks skipped: 1 problem(s) in the shape of the manifest")
        ]

    def test_text_that_is_not_json_is_logged_as_a_warning(
        self, checker: ManifestChecker, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger="dvrkit.manifest"):
            checker.check_text("{")

        assert [level for level, _ in self.records(caplog)] == ["WARNING"]

    def test_the_semantic_pass_logs_how_much_it_looked_at(
        self, checker: ManifestChecker, caplog: pytest.LogCaptureFixture
    ) -> None:
        document = manifest(shots=[shot("a", 1), shot("a", 2)], stems=[stem("v1")])

        with caplog.at_level(logging.DEBUG, logger="dvrkit.manifest_checks"):
            checker.check_document(document)

        assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
            ("INFO", "semantic checks over 2 shot(s), 1 stem(s), 0 cue(s) found 1 problem(s)")
        ]

    def test_a_clean_manifest_logs_nothing_at_the_top_level(
        self, checker: ManifestChecker, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.DEBUG, logger="dvrkit.manifest"):
            checker.check_document(manifest())

        assert self.records(caplog) == []
