"""Assembly manifests for tests: each call builds a new dict that is valid as it comes."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from functools import cache
from pathlib import Path

Doc = dict[str, object]
SCHEMA_FILE = (
    Path(__file__).resolve().parents[1] / "data" / "contracts" / "assembly-manifest.schema.json"
)


# The minors the checker reads, as its version message lists them.
READ_VERSIONS = (
    "0.1.x, 0.2.x, 0.3.x, 0.4.x, 1.0.x, 1.1.x, 1.2.x, 1.3.x, 1.4.x, 1.5.x, 1.6.x, 1.7.x and 1.8.x"
)


@cache
def bundled_version() -> str:
    """The contract version the shipped schema pins, read as plain JSON and not through dvrkit."""
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    version: str = schema["properties"]["contract_version"]["const"]
    return version


def fake_sha256(digit: str = "a") -> str:
    """A well-formed hash that belongs to no file; one digit gives one hash."""
    if len(digit) != 1 or digit not in "0123456789abcdef":
        raise ValueError(f"digit must be one lowercase hex digit, got {digit!r}")
    return digit * 64


def write_media(folder: Path, name: str, data: bytes = b"take") -> str:
    """Writes a tiny file at `name` under `folder`, made if need be, and gives its SHA-256."""
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def shot(shot_id: str = "s1", order: int = 1, **fields: object) -> Doc:
    """A planned generated shot of 4 s; `fields` add to it or replace what it has."""
    document: Doc = {
        "shot_id": shot_id,
        "scene_id": "sc1",
        "order": order,
        "origin": "generated",
        "status": "planned",
        "planned_s": 4,
    }
    document.update(fields)
    return document


def reuse(
    shot_id: str, order: int, take: str, window: tuple[float, float], **fields: object
) -> Doc:
    """A planned generated shot that plays `window` (in_s, out_s) of the take of shot `take`."""
    start, end = window
    base: Doc = {
        "take_from": take,
        "in_s": start,
        "out_s": end,
        "planned_s": round(end - start, 6),
    }
    return shot(shot_id, order, **{**base, **fields})


def insert(shot_id: str, order: int, over: str, at_s: float = 0, **fields: object) -> Doc:
    """A planned generated shot of 1 s that covers shot `over` from `at_s` after its start."""
    base: Doc = {"planned_s": 1, "insert_over": over, "at_s": at_s}
    return shot(shot_id, order, **{**base, **fields})


def stem(stem_id: str = "v1", **fields: object) -> Doc:
    """A planned voice stem that belongs to no shot yet."""
    document: Doc = {"stem_id": stem_id, "kind": "voice", "status": "planned"}
    document.update(fields)
    return document


# Members that _voice_entry of dramaturgy's export_stems.py writes for a lip-sync line, 2026-10-28.
def exported_lipsync_stem(stem_id: str = "line_b1", shot_id: str = "b", **fields: object) -> Doc:
    document: Doc = {
        "stem_id": stem_id,
        "kind": "voice",
        "status": "planned",
        "shot_id": shot_id,
        "duration_s": 3.2,
        "lip_sync": True,
        "voice": {"speaker_id": "anna", "text": "Good morning."},
    }
    document.update(fields)
    return document


def cue(cue_id: str = "c1", **fields: object) -> Doc:
    """A caption that runs from 0 to 1 s of the timeline."""
    document: Doc = {
        "cue_id": cue_id,
        "kind": "caption",
        "text": "Hello.",
        "start_s": 0,
        "end_s": 1,
        "timing_source": "shot",
    }
    document.update(fields)
    return document


def logo_cue(cue_id: str = "mark", **fields: object) -> Doc:
    """A logo in the corner that runs from 0 to 1 s of the timeline; it shows no text."""
    logo = {
        "file": "graphics/logo.png",
        "sha256": fake_sha256("a"),
        "position": "bottom_right",
        "size": 0.15,
        "fade": {"in_s": 0.4, "out_s": 0.4},
    }
    document = {**cue(cue_id, kind="logo"), "logo": logo, **fields}
    if "text" not in fields:
        del document["text"]
    return document


def manifest(
    shots: Sequence[Doc] | None = None,
    stems: Sequence[Doc] = (),
    cues: Sequence[Doc] = (),
    **project_fields: object,
) -> Doc:
    """A 24 fps manifest of the given sections, or of one default shot; nothing is copied."""
    project: Doc = {"timeline_fps": 24, "width": 1080, "height": 1920}
    project.update(project_fields)
    document: Doc = {
        "contract_version": bundled_version(),
        "manifest_id": "demo",
        "created_at": "2026-10-19T12:00:00Z",
        "project": project,
        "shots": [shot()] if shots is None else list(shots),
    }
    if stems:
        document["stems"] = list(stems)
    if cues:
        document["cues"] = list(cues)
    return document


def full_manifest() -> Doc:
    """A manifest that sets every field the schema has and is still right in every rule."""
    document = manifest(
        shots=[
            shot(
                "s1",
                1,
                status="ok",
                attempt=2,
                file="plates/s1.mp4",
                sha256=fake_sha256("1"),
                source_in_frame=0,
                source_out_frame=97,
                transition_in="dissolve",
                audio_content="speech_lipsync",
                song_sync=False,
                generation={
                    "provider": "fal",
                    "model": "bytedance/seedance-2.5/text-to-video",
                    "seed": 42,
                    "prompt": "A lighthouse at dusk",
                    "reference_ids": ["a1"],
                    "request_id": "req-1",
                    "ledger_tool_use_id": "toolu_01",
                },
                key="opening",
                criticality="must",
                fallback="black",
                qc=[
                    {
                        "code": "fps-drift",
                        "category": "technical",
                        "severity": "issue",
                        "disposition": "best_possible",
                        "from_s": 0.5,
                        "to_s": 1.5,
                        "evidence": "average 23.9 fps",
                        "source": "check",
                        "decided_by": "user",
                        "decided_at": "2026-10-19T12:05:00Z",
                    }
                ],
                note="first take",
                keep_in_frame=["faces", "product"],
            ),
            shot(
                "s2",
                2,
                origin="footage",
                planned_s=3.5,
                clip_id="f1",
                graded=True,
                in_s=2.5,
                out_s=6,
                continuity_from="s1",
                transition_in="continuous",
            ),
            shot(
                "s3",
                3,
                scene_id="sc2",
                origin="footage",
                status="ok",
                planned_s=2,
                file="clips/a.mov",
                sha256=fake_sha256("2"),
                source_in_frame=60,
                source_out_frame=108,
            ),
            shot(
                "s4", 4, scene_id="sc2", origin="title", status="ok", planned_s=2, fallback="skip"
            ),
            shot(
                "s5",
                5,
                scene_id="sc2",
                origin="still",
                status="stale",
                planned_s=2,
                file="stills/end.png",
                sha256=fake_sha256("3"),
            ),
            reuse(
                "s6",
                6,
                "s1",
                (1, 3),
                scene_id="sc2",
                status="ok",
                attempt=2,
                file="plates/s1.mp4",
                sha256=fake_sha256("1"),
                source_in_frame=24,
                source_out_frame=72,
            ),
            shot(
                "s7",
                7,
                scene_id="sc2",
                planned_s=1,
                insert_over="s6",
                at_s=0.5,
                insert_sound="add",
            ),
            shot("s8", 8, scene_id="sc2", planned_s=1, fills="s1"),
        ],
        stems=[
            stem(
                "v1",
                status="ok",
                file="voice/v1.wav",
                sha256=fake_sha256("4"),
                shot_id="s1",
                offset_s=0.4,
                duration_s=1.4,
                gain_db=-3,
                duck_priority=0,
                lip_sync=True,
                voice={
                    "speaker_id": "anna",
                    "text": "It is time.",
                    "language": "en",
                    "voice_id": "voice-1",
                    "model": "eleven_v3",
                    "alignment_file": "voice/v1.json",
                },
                note="lip-synced to s1",
            ),
            stem(
                "m1",
                kind="music",
                target_lufs=-23,
                filter="phone",
                trim_from_s=2,
                fade_in_s=1,
                fade_out_s=2,
                loop=True,
                duck_priority=2,
            ),
            stem("a1", kind="ambience", bed_for=["sc2"], lead_s=0.5, tail_s=1),
        ],
        cues=[
            cue(
                "c1",
                text="It is time.",
                shot_id="s1",
                start_s=0.4,
                end_s=1.8,
                timing_source="alignment",
                speaker_id="anna",
                stem_id="v1",
            ),
            cue("c2", kind="title", text="Keep the light", shot_id="s4", start_s=0, end_s=2),
            cue(
                "c3",
                kind="title",
                text="The keepers",
                shot_id="s4",
                start_s=0.5,
                end_s=1.5,
                template={
                    "file": "graphics/title.setting",
                    "sha256": fake_sha256("9"),
                    "fields": {"place": "the lighthouse"},
                },
            ),
            logo_cue("c4", shot_id="s1", start_s=0, end_s=1),
            cue(
                "c5",
                kind="end_card",
                text="Book a table tonight",
                link="keepthelight.example",
                shot_id="s4",
                start_s=0,
                end_s=2,
            ),
            cue("c6", kind="legal", text="Tables subject to availability.", start_s=0, end_s=2),
        ],
        name="Keep the light",
        fps_reason="every clip is 24 fps",
        audio_rate=48000,
        language="en",
        platform="instagram_reels",
        loudness_target={"integrated_lufs": -14, "true_peak_dbtp": -1},
        disclosure={"ai_generated": True, "markers": True},
        gap_policy="hold",
        media_root="/work/demo",
        fit="fill",
        take_sound="by_content",
        vocal_stem={"file": "audio/vocals.wav", "sha256": fake_sha256("5")},
        series={
            "series_id": "light-keepers",
            "episode": 2,
            "look": {"file": "series/look.cube", "sha256": fake_sha256("6"), "kind": "lut"},
            "intro": {"file": "series/intro.mov", "sha256": fake_sha256("7"), "length_s": 2.5},
            "outro": {"file": "series/outro.mov", "sha256": fake_sha256("8"), "length_s": 3},
        },
        brand={
            "name": "Keep the Light",
            "logo": {"file": "brand/logo.png", "sha256": fake_sha256("b")},
            "colours": ["#0B3D5C", "#F2C14E"],
            "font": {"file": "brand/sign.ttf", "sha256": fake_sha256("c")},
            "clear_zone": 0.5,
        },
    )
    document["version"] = {"id": "v6", "master_manifest_id": "demo-master", "reframe": True}
    document["sources"] = {
        "package_id": "pkg-1",
        "plan_id": "plan-1",
        "ledger_ids": ["ledger-1"],
    }
    document["film_folder"] = ".."
    return document
