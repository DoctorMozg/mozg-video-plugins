"""Beds in a prepare plan: a stem that dips on the planned layout is baked again beside itself."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from dvrkit.prepare_estimate import estimate_bytes
from dvrkit.prepare_model import Duck, Plan, PlanItem
from dvrkit.prepare_plan import PlanSettings
from dvrkit.prepare_select import Candidate, Selection, select_files, select_manifest
from dvrkit.probe import AudioFacts, MediaFacts, ProbeError
from manifest_docs import Doc, insert, manifest
from prepare_docs import aac_stem, provider_clip, sound_file
from prepare_fakes import Rig
from test_prepare_select import hash_of, ok_shot, ok_stem, write_manifest

SHOTS = [ok_shot("a", 1), ok_shot("b", 2)]


def stem_facts(path: Path, seconds: float | None = 3.0, channels: int = 2) -> MediaFacts:
    sound = AudioFacts(codec="pcm_s24le", sample_rate=48000, channels=channels, duration_s=seconds)
    return sound_file(path=path, audio=sound, duration_s=seconds)


def facts_for(
    candidate: Candidate, read: Mapping[str, MediaFacts | Exception]
) -> MediaFacts | Exception:
    """A shot reads as a clip; a stem as `read` says, else as 3 s of stereo sound."""
    if candidate.kind == "shot":
        return provider_clip(path=candidate.path)
    found = read.get(candidate.key, stem_facts(candidate.path))
    return replace(found, path=candidate.path) if isinstance(found, MediaFacts) else found


def planned(
    tmp_path: Path,
    stems: Sequence[Doc],
    shots: Sequence[Doc] = SHOTS,
    read: Mapping[str, MediaFacts | Exception] | None = None,
) -> Plan:
    """The plan of a 24 fps manifest of two 4 s shots, its files read on fakes."""
    selection = select_manifest(write_manifest(tmp_path, manifest(list(shots), list(stems))))
    return plan_of(tmp_path, selection, read or {})


def plan_of(
    tmp_path: Path, selection: Selection, read: Mapping[str, MediaFacts | Exception]
) -> Plan:
    rig = Rig(tmp_path / "out")
    rig.prober.facts.update({each.path: facts_for(each, read) for each in selection.candidates})
    return rig.planner.plan(selection, PlanSettings(rig.out))


def filed(shot_id: str) -> Doc:
    return {"file": f"plates/{shot_id}.mp4", "sha256": hash_of(shot_id)}


def beds(plan: Plan) -> dict[str, PlanItem]:
    return {item.key: item for item in plan.items if item.kind == "bed"}


def bed_duck(plan: Plan, key: str = "bed") -> Duck | None:
    recipe = beds(plan)[key].recipe
    return None if recipe is None else recipe.duck


SURROUND = stem_facts(Path("/x"), channels=6)
# The rules refuse to rewrite six channels, so this stem is never placed.
SURROUND_AAC = AudioFacts(codec="aac", sample_rate=44100, channels=6, duration_s=3.0)
BED = ok_stem("bed", kind="music", duck_priority=1)
HIT = ok_stem("hit", kind="sfx", duck_priority=2, offset_s=1, duration_s=0.5)


class TestBedOfAStemUnderAnother:
    def test_the_bed_is_planned_beside_the_plain_stem(self, tmp_path: Path) -> None:
        plan = planned(tmp_path, [BED, HIT])

        found = [(item.kind, item.key) for item in plan.items if item.kind != "shot"]

        assert found == [("stem", "bed"), ("stem", "hit"), ("bed", "bed")]

    def test_it_dips_where_the_stem_above_it_sounds(self, tmp_path: Path) -> None:
        assert bed_duck(planned(tmp_path, [BED, HIT])) == Duck(((24, 36),), 0, 24)

    def test_it_is_a_wav_of_the_stem_at_the_project_rate_in_its_own_name(
        self, tmp_path: Path
    ) -> None:
        plan = planned(tmp_path, [BED, HIT])
        (stem,) = [item for item in plan.items if (item.kind, item.key) == ("stem", "bed")]

        bed = beds(plan)["bed"]

        assert bed.recipe is not None
        assert (bed.source, bed.outcome, bed.target) == (
            stem.source,
            "prepare",
            tmp_path / "out" / "bed.ducked.wav",
        )
        assert (bed.recipe.container, bed.recipe.audio, bed.recipe.audio_rate) == (
            "wav",
            "pcm",
            48000,
        )
        assert bed.estimated_bytes == estimate_bytes(stem_facts(stem.source.path), bed.recipe)

    def test_its_action_names_the_recipe_and_says_it_is_untested(self, tmp_path: Path) -> None:
        (action,) = beds(planned(tmp_path, [BED, HIT]))["bed"].actions

        assert (action.code, action.reasons) == ("duck_bed", ("duck_priority",))
        assert action.detail == (
            "a copy 8 dB down in frames 24-36 of the planned layout, 0.15 s attack, 0.35 s "
            "release, after resolve-audio's duck-bed recipe (UNTESTED on a film)"
        )

    @pytest.mark.parametrize(
        ("read", "channels"),
        [
            pytest.param({"bed": stem_facts(Path("/x"), channels=1)}, 1, id="mono-unchanged"),
            pytest.param(
                {
                    "bed": aac_stem(
                        audio=AudioFacts(codec="aac", sample_rate=44100, channels=1, duration_s=3.0)
                    )
                },
                1,
                id="aac",
            ),
            pytest.param({}, 2, id="stereo"),
        ],
    )
    def test_it_keeps_the_channels_of_the_plain_copy(
        self, tmp_path: Path, read: dict[str, MediaFacts], channels: int
    ) -> None:
        recipe = beds(planned(tmp_path, [BED, HIT], read=read))["bed"].recipe

        assert recipe is not None
        assert recipe.audio_channels == channels

    def test_a_stem_of_six_channels_above_still_lowers_the_bed(self, tmp_path: Path) -> None:
        plan = planned(tmp_path, [BED, HIT], read={"hit": SURROUND})

        assert bed_duck(plan) == Duck(((24, 36),), 0, 24)

    def test_a_stem_on_a_shot_counts_its_windows_from_its_own_start(self, tmp_path: Path) -> None:
        late = ok_stem("bed", kind="music", duck_priority=1, shot_id="b")
        hit = ok_stem("hit", kind="sfx", duck_priority=2, shot_id="b", offset_s=0.5)

        assert bed_duck(planned(tmp_path, [late, hit])) == Duck(((108, 180),), 96, 24)

    def test_the_file_of_the_stem_above_cuts_its_window(self, tmp_path: Path) -> None:
        long = {**HIT, "duration_s": 4}
        read = {"hit": stem_facts(Path("/x"), seconds=0.5)}

        assert bed_duck(planned(tmp_path, [BED, long], read=read)) == Duck(((24, 36),), 0, 24)

    def test_several_stems_above_give_their_windows_in_time_order(self, tmp_path: Path) -> None:
        early = ok_stem("early", kind="sfx", duck_priority=3, offset_s=0.25, duration_s=0.25)

        found = bed_duck(planned(tmp_path, [BED, HIT, early]))

        assert found == Duck(((6, 12), (24, 36)), 0, 24)


class TestBedUnderAnInsert:
    @pytest.mark.parametrize(("mode", "dips"), [("own", True), ("duck", True), ("add", False)])
    def test_a_stem_dips_under_an_insert_that_lowers_the_stems(
        self, tmp_path: Path, mode: str, dips: bool
    ) -> None:
        over = insert("i", 3, "b", 0.5, insert_sound=mode, status="ok", **filed("i"))
        bed = ok_stem("bed", kind="music", duck_priority=0, shot_id="b")

        plan = planned(tmp_path, [bed], shots=[*SHOTS, over])

        assert {key: bed_duck(plan, key) for key in beds(plan)} == (
            {"bed": Duck(((108, 132),), 96, 24)} if dips else {}
        )


class TestBedOfScenes:
    """Scenes sc1, sc2, sc1: the bed of sc1 is laid twice, and a hit 1 s into the second run
    sounds over frames 120 to 132 of its file."""

    SHOTS = (ok_shot("a", 1), ok_shot("b", 2, scene_id="sc2"), ok_shot("c", 3))
    STEMS = (
        ok_stem("bed", kind="music", duck_priority=1, bed_for=["sc1"]),
        {**HIT, "shot_id": "c"},
    )

    def test_it_dips_in_the_frames_of_its_file_that_play_under_the_hit(
        self, tmp_path: Path
    ) -> None:
        read = {"bed": stem_facts(Path("/x"), seconds=10.0)}
        plan = planned(tmp_path, self.STEMS, self.SHOTS, read)

        assert bed_duck(plan) == Duck(((120, 132),), 0, 24)
        (action,) = beds(plan)["bed"].actions
        assert action.detail.startswith(
            "a copy 8 dB down in frames 120-132 of its file laid in 2 runs of its scenes, "
        )


class TestNoBed:
    @pytest.mark.parametrize(
        ("stems", "read"),
        [
            pytest.param([ok_stem("bed", kind="music"), HIT], {}, id="no-priority"),
            pytest.param([BED, {**HIT, "duck_priority": 1}], {}, id="equal-priority"),
            pytest.param([BED, {**HIT, "offset_s": 5}], {}, id="apart"),
            pytest.param([BED, HIT], {"hit": ProbeError("unreadable")}, id="above-unreadable"),
            pytest.param([BED, HIT], {"bed": ProbeError("unreadable")}, id="bed-unreadable"),
            pytest.param([BED, HIT], {"bed": SURROUND}, id="bed-of-six-channels"),
            pytest.param(
                [BED, HIT], {"hit": aac_stem(audio=SURROUND_AAC)}, id="above-refused-by-the-rules"
            ),
            pytest.param(
                [BED, {key: value for key, value in HIT.items() if key != "duration_s"}],
                {"hit": stem_facts(Path("/x"), seconds=None)},
                id="above-without-a-length",
            ),
            pytest.param([BED, {**HIT, "lip_sync": True, "shot_id": "a"}], {}, id="above-lip-sync"),
            pytest.param([BED, {**HIT, "status": "missing"}], {}, id="above-missing"),
            pytest.param([{**BED, "lead_s": 0.5}, HIT], {}, id="led-from-inside-its-file"),
        ],
    )
    def test_a_stem_with_nothing_above_it_or_no_bed_to_write_gets_none(
        self, tmp_path: Path, stems: list[Doc], read: dict[str, MediaFacts | Exception]
    ) -> None:
        plan = planned(tmp_path, stems, read=read)

        assert (plan.manifest_failed, beds(plan)) == (False, {})

    def test_files_given_without_a_manifest_get_no_bed(self, tmp_path: Path) -> None:
        stems = [tmp_path / "bed.wav", tmp_path / "hit.wav"]

        assert beds(plan_of(tmp_path, select_files(stems), {})) == {}
