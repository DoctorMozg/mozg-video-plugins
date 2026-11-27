"""A stem plays as its ducked bed only when the bed dips where this plan lowers the stem."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest
from conform_docs import Rig, clip_of, finding_codes, findings_with, report_item, sound_of
from dvrkit.conform_describe import describe_plan
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_values import StemPlacement
from manifest_docs import Doc, manifest

Window = tuple[int, int]


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


@dataclass(frozen=True)
class Baked:
    """How a bed was baked: its dips, where its stem started, the rate and its length."""

    windows: Sequence[Window] = ((24, 36),)
    start_frame: int = 0
    fps: int = 24
    seconds: float = 4.0


AS_PLANNED = Baked()


def bed_of(rig: Rig, stem: Doc, baked: Baked = AS_PLANNED, **fields: object) -> Doc:
    """The report item of the bed dvr-prepare baked of `stem`; `fields` override the item."""
    key = str(stem["stem_id"])
    name = f"prepared/{key}.ducked.wav"
    digest = rig.file(name, sound_of(baked.seconds), data=f"bed {key}".encode())
    dips = {
        "windows": [list(window) for window in baked.windows],
        "start_frame": baked.start_frame,
        "fps": baked.fps,
        "depth_db": 8.0,
        "attack_s": 0.15,
        "release_s": 0.35,
    }
    made = {"prepared": str(rig.path(name)), "prepared_sha256": digest, "duck": dips}
    return report_item("bed", key, source_sha256=stem["sha256"], **{**made, **fields})


class Film:
    """Two shots of 4 s, a music bed under the whole of the first and a hit above it at 1 s."""

    def __init__(self, rig: Rig, inserts: Sequence[Doc] = ()) -> None:
        self.rig = rig
        self.shots = [rig.ok_shot("a", 1), rig.ok_shot("b", 2)]
        self.inserts = list(inserts)
        self.bed = rig.ok_stem("bed", kind="music", duck_priority=1)
        self.hit = rig.ok_stem("hit", kind="sfx", duck_priority=2, offset_s=1, duration_s=0.5)

    def plan(self, *beds: Doc, stems: Sequence[Doc] | None = None) -> ConformPlan:
        stems = [self.bed, self.hit] if stems is None else stems
        items = [self.rig.prepared("shot", shot) for shot in self.shots]
        items += [self.rig.prepared("shot", over, clip=clip_of(25)) for over in self.inserts]
        items += [self.rig.prepared("stem", stem) for stem in stems]
        shots = [*self.shots, *self.inserts]
        return self.rig.plan_with_report(manifest(shots, stems), [*items, *beds])

    def ducked(self, plan: ConformPlan) -> dict[str, bool]:
        return {each.stem_id: each.ducked for each in plan.stems}


def placed(plan: ConformPlan, stem_id: str) -> tuple[StemPlacement, str]:
    stem = next(each for each in plan.stems if each.stem_id == stem_id)
    return stem, next(item.path for item in plan.media if item.key == stem.media_key)


class TestABedThatFits:
    def test_the_stem_plays_its_bed_and_says_it_is_ducked(self, rig: Rig) -> None:
        film = Film(rig)
        bed = bed_of(rig, film.bed)

        plan = film.plan(bed)

        stem, path = placed(plan, "bed")
        assert (stem.ducked, path) == (True, bed["prepared"])
        assert film.ducked(plan) == {"bed": True, "hit": False}
        assert "ducked_bed_stale" not in finding_codes(plan)

    def test_the_bed_keeps_the_place_track_and_length_of_the_plain_stem(self, rig: Rig) -> None:
        film = Film(rig)
        plain, _ = placed(film.plan(), "bed")

        stem, _ = placed(film.plan(bed_of(rig, film.bed)), "bed")

        assert (stem.track, stem.start_frame, stem.frames) == (
            plain.track,
            plain.start_frame,
            plain.frames,
        )

    @pytest.mark.parametrize(("mode", "dips"), [("own", True), ("duck", True), ("add", False)])
    def test_an_insert_that_lowers_the_stems_gives_its_span_as_a_window(
        self, rig: Rig, mode: str, dips: bool
    ) -> None:
        over = rig.ok_insert("i", 3, "a", 2, insert_sound=mode)
        film = Film(rig, [over])

        plan = film.plan(bed_of(rig, film.bed, Baked(windows=((24, 36), (48, 72)))))

        assert film.ducked(plan)["bed"] is dips


class TestThePlanPage:
    """The page says which stems a ducked bed lowers and which stay carried, not applied."""

    BOTH_DIPS = Baked(windows=((24, 36), (48, 72)))

    @pytest.mark.parametrize(
        ("mode", "said"),
        [
            ("own", "its sound plays instead of the sound under it, stems under it lowered by"),
            ("duck", "its sound is added on A4, stems under it lowered by their ducked beds\n"),
        ],
    )
    def test_an_insert_over_a_ducked_bed_says_the_stems_are_lowered(
        self, rig: Rig, mode: str, said: str
    ) -> None:
        film = Film(rig, [rig.ok_insert("i", 3, "a", 2, insert_sound=mode)])

        page = describe_plan(film.plan(bed_of(rig, film.bed, self.BOTH_DIPS)))

        assert said in page
        assert "carried, not applied" not in page

    def test_only_a_dipping_stem_under_it_without_a_bed_is_named(self, rig: Rig) -> None:
        film = Film(rig, [rig.ok_insert("i", 3, "a", 2, insert_sound="duck")])
        pad = rig.ok_stem("pad", kind="sfx", duck_priority=1, offset_s=2, duration_s=1)
        room = rig.ok_stem("room", kind="sfx", offset_s=2, duration_s=1)
        late = rig.ok_stem("late", kind="sfx", duck_priority=1, offset_s=3.5, duration_s=0.5)
        stems = [film.bed, film.hit, pad, room, late]

        page = describe_plan(film.plan(bed_of(rig, film.bed, self.BOTH_DIPS), stems=stems))

        assert "lowered by their ducked beds but pad (carried, not applied)\n" in page

    def test_the_audio_tracks_mark_the_stem_that_plays_its_bed(self, rig: Rig) -> None:
        film = Film(rig)

        page = describe_plan(film.plan(bed_of(rig, film.bed)))

        marked = [line.split()[0] for line in page.splitlines() if line.endswith("  ducked bed")]
        assert marked == ["bed"]


class TestABedThatDoesNotFit:
    @pytest.mark.parametrize(
        ("baked", "fields", "why"),
        [
            pytest.param(
                Baked(windows=((24, 37),)),
                {},
                "it dips in frames 24-37 for a stem from frame 0, and this plan lowers it in "
                "frames 24-36 from frame 0",
                id="other-windows",
            ),
            pytest.param(
                Baked(start_frame=12),
                {},
                "it dips in frames 24-36 for a stem from frame 12, and this plan lowers it in "
                "frames 24-36 from frame 0",
                id="other-start",
            ),
            pytest.param(
                Baked(fps=25),
                {},
                "it was baked at 25 fps and the timeline runs at 24",
                id="other-rate",
            ),
            pytest.param(Baked(), {"duck": None}, "the report gives the bed no dips", id="no-dips"),
            pytest.param(
                Baked(seconds=2.0), {}, "the bed holds 48 frames and the stem plays 96", id="short"
            ),
            pytest.param(
                Baked(),
                {"prepared_sha256": "0" * 64},
                "the bed is unusable (hash_changed:",
                id="changed",
            ),
        ],
    )
    def test_the_plain_stem_plays_and_the_plan_says_why(
        self, rig: Rig, baked: Baked, fields: dict[str, object], why: str
    ) -> None:
        film = Film(rig)

        plan = film.plan(bed_of(rig, film.bed, baked, **fields))

        (found,) = findings_with(plan, "ducked_bed_stale")
        assert (found.level, found.path) == ("warn", "/stems/0")
        assert found.message.startswith(f"stem bed plays its plain file, not the ducked bed: {why}")
        assert placed(plan, "bed")[0].ducked is False

    def test_a_stem_whose_lead_is_cut_at_frame_0_plays_its_file_not_the_bed(self, rig: Rig) -> None:
        film = Film(rig)
        film.bed = {**film.bed, "lead_s": 0.5}

        plan = film.plan(bed_of(rig, film.bed))

        (found,) = findings_with(plan, "ducked_bed_stale")
        assert found.message.endswith("and the bed dips from the file's start")
        stem, _ = placed(plan, "bed")
        assert (stem.ducked, stem.source_in) == (False, 12)

    def test_a_bed_where_this_plan_lowers_nothing_is_not_played(self, rig: Rig) -> None:
        film = Film(rig)

        plan = film.plan(bed_of(rig, film.bed), stems=[film.bed])

        (found,) = findings_with(plan, "ducked_bed_stale")
        assert found.message.endswith("and this plan lowers it nowhere from frame 0")


class TestNoBed:
    def test_a_stem_without_a_bed_plays_its_file_without_a_word(self, rig: Rig) -> None:
        film = Film(rig)

        plan = film.plan()

        assert film.ducked(plan) == {"bed": False, "hit": False}
        assert "ducked_bed_stale" not in finding_codes(plan)
