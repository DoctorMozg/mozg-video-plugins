"""A manifest that uses most of what a plan can hold, so a change to the plan format has to
leave its main line as it was."""

from __future__ import annotations

from conform_docs import Rig, missing_shot
from dvrkit.conform_model import ConformPlan
from manifest_docs import cue, exported_lipsync_stem, manifest


def composite_plan(rig: Rig) -> ConformPlan:
    """Eight shots: a window, a stale file, a gap, a skip, footage and a lip-sync line."""
    b = rig.ok_shot("b", 2)
    shots = [
        rig.ok_shot("a", 1),
        b,
        rig.ok_reuse("w", 3, b, (1, 3)),
        missing_shot("c", 4, fallback="hold"),
        missing_shot("d", 5, fallback="skip"),
        rig.ok_shot("e", 6, status="stale"),
        rig.ok_shot("f", 7, origin="footage", planned_s=2, in_s=1, out_s=3),
        rig.ok_shot("g", 8, audio_content="speech_lipsync", transition_in="dissolve"),
    ]
    stems = [
        rig.ok_stem("narration", shot_id="a", offset_s=0.5, duration_s=2, duck_priority=3),
        rig.ok_stem("bed", kind="music", gain_db=-14, duck_priority=1),
        rig.ok_stem("whoosh", kind="sfx", shot_id="b", offset_s=1, duck_priority=2),
        rig.ok_stem("room", kind="ambience"),
        exported_lipsync_stem("line_g", "g"),
    ]
    cues = [
        cue("c1", shot_id="a", start_s=0.5, end_s=2.5),
        cue("c2", kind="title", text="HARBOUR", shot_id="b", start_s=0, end_s=1.5),
        cue("c3", start_s=12, end_s=14),
        cue("c4", text="  ", start_s=3, end_s=4),
    ]
    return rig.plan(manifest(shots, stems, cues, name="Composite"), shot_markers=True)
