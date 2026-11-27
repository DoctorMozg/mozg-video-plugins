"""The package index the exports read: shots on the timeline, subjects by name, parts by shot."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.export_index import PackageIndex, SubjectKind
from dramakit.package import AudioCue, Package, TimeRange
from dramakit.package_terms import CueKind
from face_view_docs import with_views
from frame_docs import ON_FRAME
from look_docs import LOOKS, TOWN

MakePackage = Callable[..., Package]


@pytest.fixture
def harbour_index(make_package: MakePackage) -> PackageIndex:
    return PackageIndex(make_package())


@pytest.fixture
def kitchen_index(make_package: MakePackage) -> PackageIndex:
    return PackageIndex(make_package(base="kitchen"))


@pytest.fixture
def looks_index(make_package: MakePackage) -> PackageIndex:
    return PackageIndex(make_package(LOOKS))


class TestTimeline:
    @pytest.mark.parametrize(
        ("shot_id", "start"), [("s01", 0), ("s02", 4), ("s03", 8), ("s04", 12)]
    )
    def test_each_shot_starts_where_the_shots_before_it_end(
        self, harbour_index: PackageIndex, shot_id: str, start: float
    ) -> None:
        assert harbour_index.start_of(shot_id) == start

    def test_the_runtime_is_the_sum_of_the_planned_seconds(
        self, harbour_index: PackageIndex, kitchen_index: PackageIndex
    ) -> None:
        assert harbour_index.runtime_s == 16
        assert kitchen_index.runtime_s == 15

    def test_a_shot_the_package_lacks_has_no_start(self, harbour_index: PackageIndex) -> None:
        assert harbour_index.start_of("s99") is None

    def test_shots_are_laid_out_by_their_order_and_not_by_their_place_in_the_list(
        self, make_package: MakePackage
    ) -> None:
        index = PackageIndex(make_package({"shots[0].order": 4, "shots[3].order": 1}))
        assert [listed.shot.id for listed in index.shots] == ["s04", "s02", "s03", "s01"]
        assert index.start_of("s04") == 0
        assert index.start_of("s01") == 12

    def test_the_path_of_a_shot_is_its_place_in_the_list(self, harbour_index: PackageIndex) -> None:
        assert harbour_index.shot_path("s03") == "shots[2]"
        assert harbour_index.shot_path("s99") is None


class TestNames:
    @pytest.mark.parametrize(
        ("subject_id", "name"),
        [
            ("fisherman", "The fisherman"),
            ("harbour", "Fishing harbour"),
            ("boat", "Small blue boat"),
            ("nobody", None),
            (None, None),
        ],
    )
    def test_a_character_a_location_or_a_prop_has_a_name(
        self, harbour_index: PackageIndex, subject_id: str | None, name: str | None
    ) -> None:
        assert harbour_index.name_of(subject_id) == name

    @pytest.mark.parametrize("look_id", ["fisherman-dry", "fisherman-town"])
    def test_a_look_is_named_by_its_wearer(self, looks_index: PackageIndex, look_id: str) -> None:
        assert looks_index.name_of(look_id) == "The fisherman"

    def test_a_look_the_package_lacks_has_no_name(self, harbour_index: PackageIndex) -> None:
        assert harbour_index.name_of("fisherman-town") is None


class TestKinds:
    @pytest.mark.parametrize(
        ("subject_id", "kind"),
        [
            ("fisherman", SubjectKind.CHARACTER),
            ("harbour", SubjectKind.LOCATION),
            ("boat", SubjectKind.PROP),
            ("harbour-plate", None),
            ("nobody", None),
            (None, None),
        ],
    )
    def test_an_id_names_a_character_a_location_or_a_prop_and_nothing_else(
        self, harbour_index: PackageIndex, subject_id: str | None, kind: SubjectKind | None
    ) -> None:
        assert harbour_index.kind_of(subject_id) == kind

    def test_an_id_shared_by_two_lists_is_read_from_the_first_for_name_and_kind(
        self, make_package: MakePackage
    ) -> None:
        index = PackageIndex(make_package({"props[0].id": "fisherman"}))
        assert (index.kind_of("fisherman"), index.name_of("fisherman")) == (
            SubjectKind.CHARACTER,
            "The fisherman",
        )

    @pytest.mark.parametrize("look_id", ["fisherman-dry", "fisherman-town"])
    def test_an_id_that_names_a_look_is_a_look(
        self, looks_index: PackageIndex, look_id: str
    ) -> None:
        assert looks_index.kind_of(look_id) == SubjectKind.LOOK

    def test_a_look_the_package_lacks_is_nothing(self, harbour_index: PackageIndex) -> None:
        assert harbour_index.kind_of("fisherman-town") is None

    @pytest.mark.parametrize(
        ("shared", "kind", "name"),
        [
            ("narrator", SubjectKind.CHARACTER, "The narrator"),
            ("harbour", SubjectKind.LOCATION, "Fishing harbour"),
            ("boat", SubjectKind.PROP, "Small blue boat"),
        ],
    )
    def test_a_look_that_shares_its_id_with_another_subject_is_read_as_that_subject(
        self, make_package: MakePackage, shared: str, kind: SubjectKind, name: str
    ) -> None:
        index = PackageIndex(make_package({"characters[0].looks": [TOWN | {"id": shared}]}))
        assert (index.kind_of(shared), index.name_of(shared)) == (kind, name)


class TestPartsByShot:
    def test_assets_are_found_by_the_subject_they_show_in_package_order(
        self, harbour_index: PackageIndex
    ) -> None:
        found = harbour_index.assets_of("fisherman")
        assert [asset.part.id for asset in found] == ["fisherman-ref"]
        assert [asset.path for asset in found] == ["assets[1]"]
        assert harbour_index.assets_of("boat") == []

    def test_a_face_view_is_no_plate_of_its_character(self, make_package: MakePackage) -> None:
        index = PackageIndex(make_package(with_views("front", "profile_left")))

        assert [asset.part.id for asset in index.assets_of("fisherman")] == ["fisherman-ref"]
        assert [asset.part.id for asset in index.assets] == [
            "harbour-plate",
            "fisherman-ref",
            "fisherman-ref-front",
            "fisherman-ref-profile_left",
        ]

    def test_an_asset_is_found_by_its_id_with_its_place(self, harbour_index: PackageIndex) -> None:
        found = harbour_index.asset_named("fisherman-ref")

        assert found is not None
        assert found.path == "assets[1]"
        assert harbour_index.asset_named("fisherman-sheet") is None

    def test_the_shot_a_frame_opens_is_the_one_that_names_it(
        self, make_package: MakePackage
    ) -> None:
        index = PackageIndex(make_package(ON_FRAME))
        opened = index.opening_shot("frame-1")

        assert opened is not None
        assert opened.id == "s02"
        assert index.opening_shot("fisherman-ref") is None

    def test_a_frame_that_two_shots_name_is_opened_by_the_one_that_plays_first(
        self, make_package: MakePackage
    ) -> None:
        edits = {**ON_FRAME, "shots[3].first_frame": "frame-1", "shots[1].order": 5}
        opened = PackageIndex(make_package(edits)).opening_shot("frame-1")

        assert opened is not None
        assert opened.id == "s04"

    def test_lines_are_found_by_shot_with_the_place_a_problem_names(
        self, harbour_index: PackageIndex
    ) -> None:
        found = harbour_index.lines_in("s01")
        assert [(line.part.id, line.path) for line in found] == [("narration_s01", "narration[0]")]
        assert harbour_index.lines_in("s02") == []

    def test_lip_sync_lines_are_the_lines_of_a_shot_in_that_delivery(
        self, make_package: MakePackage
    ) -> None:
        index = PackageIndex(make_package({"narration[0].delivery_mode": "lip_sync"}))
        assert [line.part.id for line in index.lip_sync_lines_in("s01")] == ["narration_s01"]
        assert PackageIndex(make_package()).lip_sync_lines_in("s01") == []

    def test_cues_are_found_by_shot_and_by_kind(self, kitchen_index: PackageIndex) -> None:
        assert [cue.part.id for cue in kitchen_index.cues_in("f01")] == ["cue_crash"]
        assert [cue.part.id for cue in kitchen_index.cues_in("f01", CueKind.SFX)] == ["cue_crash"]
        assert kitchen_index.cues_in("f01", CueKind.MUSIC) == []
        assert kitchen_index.cues_in("f02") == []


class TestCueLength:
    def cue(self, **fields: object) -> AudioCue:
        return AudioCue(id="c", kind=CueKind.MUSIC, **fields)  # type: ignore[arg-type]

    def test_a_cue_with_a_range_lasts_as_long_as_the_range(
        self, harbour_index: PackageIndex
    ) -> None:
        cue = self.cue(range_s=TimeRange(start_s=2, end_s=9.5))
        assert harbour_index.cue_length_s(cue) == 7.5

    def test_a_cue_in_a_shot_lasts_as_long_as_the_shot(self, harbour_index: PackageIndex) -> None:
        assert harbour_index.cue_length_s(self.cue(shot_id="s02")) == 4

    def test_the_range_wins_over_the_shot(self, harbour_index: PackageIndex) -> None:
        cue = self.cue(shot_id="s02", range_s=TimeRange(start_s=4, end_s=6))
        assert harbour_index.cue_length_s(cue) == 2

    @pytest.mark.parametrize("fields", [{}, {"shot_id": "s99"}])
    def test_a_cue_with_neither_a_range_nor_a_known_shot_has_no_length(
        self, harbour_index: PackageIndex, fields: dict[str, object]
    ) -> None:
        assert harbour_index.cue_length_s(self.cue(**fields)) is None
