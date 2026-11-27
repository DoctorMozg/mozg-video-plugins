"""Which channel layout each audio track of a plan needs, and the tracks no single layout fits."""

from __future__ import annotations

from pathlib import Path

import pytest
from conform_docs import Rig, clip_of, film, finding_codes, finding_of, sound_of, with_sound
from dvrkit.conform_audio import track_sounds
from dvrkit.conform_model import ConformPlan
from manifest_docs import Doc


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def shot_with(rig: Rig, shot_id: str, order: int, channels: int | None) -> Doc:
    return rig.ok_shot(shot_id, order, clip=with_sound(clip_of(), channels=channels))


def stem_with(rig: Rig, stem_id: str, channels: int | None, **fields: float) -> Doc:
    clip = with_sound(sound_of(), channels=channels)
    return rig.ok_stem(stem_id, kind="music", clip=clip, **fields)


def layouts(plan: ConformPlan) -> dict[int, str | None]:
    return {sound.track: sound.subtype for sound in track_sounds(plan)}


def two_stems_on_a2(rig: Rig, first: int | None, second: int | None) -> ConformPlan:
    """Music stems m1 and m2 one after the other, so both land on A2."""
    stems = [
        stem_with(rig, "m1", first, offset_s=0, duration_s=2),
        stem_with(rig, "m2", second, offset_s=2, duration_s=2),
    ]
    return film(rig, stems)


class TestLayouts:
    def test_each_track_takes_the_layout_its_files_share(self, rig: Rig) -> None:
        stems = [rig.ok_stem("v", clip=with_sound(sound_of(), channels=1)), stem_with(rig, "m", 2)]
        plan = film(rig, stems)

        assert layouts(plan) == {1: "stereo", 2: "mono", 3: "stereo"}
        assert "track_channels" not in finding_codes(plan)

    def test_mono_pictures_make_a_mono_a1(self, rig: Rig) -> None:
        plan = film(rig, shots=[shot_with(rig, "a", 1, 1), shot_with(rig, "b", 2, 1)])

        assert layouts(plan) == {1: "mono"}

    def test_silent_pictures_leave_a1_out(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1, clip=clip_of(sound=False))]
        plan = film(rig, [stem_with(rig, "m", 1)], shots=shots)

        assert layouts(plan) == {2: "mono"}

    @pytest.mark.parametrize(
        ("sound", "expected"),
        [
            pytest.param("under", {1: "stereo"}, id="under places nothing"),
            pytest.param("add", {1: "stereo", 2: "mono"}, id="add sets its lane"),
            pytest.param("own", {1: None}, id="own shares a1 with the pictures"),
        ],
    )
    def test_the_sound_of_a_mono_insert_counts_where_it_is_placed(
        self, rig: Rig, sound: str, expected: dict[int, str | None]
    ) -> None:
        clip = with_sound(clip_of(25), channels=1)
        insert = rig.ok_insert("i", 3, "a", 0, clip=clip, insert_sound=sound)
        plan = film(rig, shots=[rig.ok_shot("a", 1), rig.ok_shot("b", 2), insert])

        assert layouts(plan) == expected


class TestRefusals:
    @pytest.mark.parametrize(
        ("first", "second", "message"),
        [
            pytest.param(
                1,
                2,
                "A2 plays sound of 1 and 2 channels (stem:m1 1 ch, stem:m2 2 ch), and one track "
                "takes one channel layout",
                id="mixed",
            ),
            pytest.param(
                None,
                2,
                "A2 plays stem:m1, whose channel count is unknown, so the track cannot be added "
                "as mono or stereo: plan again from a probed file",
                id="unknown",
            ),
            pytest.param(
                6,
                6,
                "A2 plays sound of 6 channels, and the conform adds mono and stereo tracks only: "
                "run dvr-prepare, which refuses or keeps such sound",
                id="more than two",
            ),
        ],
    )
    def test_a_stem_track_no_single_layout_fits_blocks_the_plan(
        self, rig: Rig, first: int | None, second: int | None, message: str
    ) -> None:
        plan = two_stems_on_a2(rig, first, second)

        found = finding_of(plan, "track_channels")
        assert (found.level, found.path, found.message) == ("fail", "/media/2", message)
        assert plan.blocked
        assert layouts(plan) == {1: "stereo", 2: None}

    def test_pictures_of_mixed_channels_block_a1(self, rig: Rig) -> None:
        plan = film(rig, shots=[shot_with(rig, "a", 1, 1), shot_with(rig, "b", 2, 2)])

        found = finding_of(plan, "track_channels")
        assert (found.path, found.message) == (
            "/media/0",
            "A1 plays sound of 1 and 2 channels (shot:a 1 ch, shot:b 2 ch), and one track "
            "takes one channel layout",
        )

    def test_every_track_no_layout_fits_is_named(self, rig: Rig) -> None:
        shots = [shot_with(rig, "a", 1, 1), shot_with(rig, "b", 2, 2)]
        plan = film(rig, [stem_with(rig, "m", 6)], shots=shots)

        assert finding_codes(plan, "fail").count("track_channels") == 2


class TestTrackSounds:
    def test_a1_lists_the_pictures_then_the_own_inserts(self, rig: Rig) -> None:
        owner = rig.ok_shot("a", 1)
        insert = rig.ok_insert("i", 3, "a", 0, insert_sound="own")
        plan = film(rig, shots=[owner, rig.ok_reuse("b", 2, owner, (0, 2)), insert])

        assert [[file.key for file in sound.files] for sound in track_sounds(plan)] == [
            ["shot:a", "shot:b", "shot:i"]
        ]

    def test_anything_but_a_plan_is_refused(self) -> None:
        with pytest.raises(ValueError, match="plan must be a ConformPlan"):
            track_sounds("plan.json")  # type: ignore[arg-type]
