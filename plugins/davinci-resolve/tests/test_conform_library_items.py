"""Library items in an episode are ordinary stems and footage shots to the conform: where they
land, and what is checked against the timeline."""

from __future__ import annotations

from pathlib import Path

import pytest
from conform_docs import Rig, clip_of, finding_codes, finding_of
from conform_docs import film as plan_film
from dvrkit.conform_values import StemPlacement


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def stem_of(plan_stems: tuple[StemPlacement, ...], stem_id: str) -> StemPlacement:
    (found,) = [stem for stem in plan_stems if stem.stem_id == stem_id]
    return found


class TestThemeAndSounds:
    def test_a_theme_a_sting_and_a_voice_land_at_their_cue_times_with_the_voice_on_top(
        self, rig: Rig
    ) -> None:
        stems = [
            rig.ok_stem("theme", kind="music", seconds=8.0, duck_priority=1),
            rig.ok_stem("sting", kind="sfx", seconds=1.0, shot_id="b", offset_s=0.5),
            rig.ok_stem("line", shot_id="a", offset_s=1.0, seconds=2.0, duck_priority=3),
        ]

        plan = plan_film(rig, stems)

        placed = {s.stem_id: s for s in plan.stems}
        assert (placed["theme"].start_frame, placed["sting"].start_frame) == (0, 96 + 12)
        assert placed["line"].start_frame == 24
        # The voice has the lowest audio track of the three, the lanes of the music lie below it.
        assert placed["line"].track < placed["theme"].track
        assert (placed["theme"].duck_priority, placed["line"].duck_priority) == (1, 3)

    def test_a_theme_that_is_longer_than_the_pictures_is_cut_at_their_end(self, rig: Rig) -> None:
        plan = plan_film(rig, [rig.ok_stem("theme", kind="music", seconds=20.0)])

        assert stem_of(plan.stems, "theme").end_frame == plan.totals.frames


class TestLibraryFootage:
    @staticmethod
    def library_shot(rig: Rig, **clip: object) -> dict[str, object]:
        facts = clip_of(97, **clip)
        return rig.ok_shot("lib", 2, origin="footage", clip=facts, planned_s=4)

    def test_a_clip_of_another_rate_than_the_timeline_blocks_the_plan(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), self.library_shot(rig, fps=30)]

        plan = plan_film(rig, shots=shots)

        assert plan.blocked
        assert finding_of(plan, "frame_rate_not_timeline").path == "/shots/1"

    def test_a_clip_of_another_size_is_placed_and_the_timeline_scales_it(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), self.library_shot(rig, size=(1920, 1080))]

        plan = plan_film(rig, shots=shots)

        assert not plan.blocked
        assert [segment.shot_id for segment in plan.segments] == ["a", "lib"]
        assert plan.project.fit == "fill"

    @pytest.mark.parametrize(("content", "muted"), [("none", True), ("ambience", False)])
    def test_a_clip_with_sound_plays_it_unless_the_shot_says_it_carries_none(
        self, rig: Rig, content: str, muted: bool
    ) -> None:
        shots = [rig.ok_shot("a", 1), self.library_shot(rig, sound=True)]
        shots[1]["audio_content"] = content

        plan = plan_film(rig, shots=shots)

        library = next(s for s in plan.segments if s.shot_id == "lib")
        assert bool(library.muted) is muted

    def test_a_clip_without_sound_is_fine_for_a_shot_that_expects_none(self, rig: Rig) -> None:
        shots = [rig.ok_shot("a", 1), self.library_shot(rig, sound=False)]

        plan = plan_film(rig, shots=shots)

        assert "audio_missing" not in finding_codes(plan)
