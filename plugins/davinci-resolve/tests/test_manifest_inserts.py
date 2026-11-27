"""The manifest checks for inserts: insert_over, at_s and insert_sound on a shot."""

from __future__ import annotations

import pytest
from dvrkit.manifest import CheckReport, ManifestChecker
from manifest_docs import Doc, cue, fake_sha256, insert, manifest, reuse, shot, stem

Pin = tuple[str, str, str, str]
HALF_FRAME = 0.5 / 24


@pytest.fixture(scope="session")
def checker() -> ManifestChecker:
    return ManifestChecker.bundled()


def pins(report: CheckReport) -> list[Pin]:
    return [(f.level, f.code, f.path, f.message) for f in report.findings]


def base_film(*extra: Doc) -> Doc:
    """Two shots of 4 s, 8 s in all, and whatever else is given."""
    return manifest([shot("a", 1), shot("b", 3), *extra])


class TestFormThatPasses:
    def test_an_insert_inside_its_anchor_is_clean(self, checker: ManifestChecker) -> None:
        assert checker.check_document(base_film(insert("i", 2, "a", 1.5))).findings == ()

    def test_an_insert_may_start_at_the_very_start_of_its_anchor(
        self, checker: ManifestChecker
    ) -> None:
        assert checker.check_document(base_film(insert("i", 2, "a", 0))).findings == ()

    def test_an_insert_may_run_on_over_a_cut_into_the_next_shot(
        self, checker: ManifestChecker
    ) -> None:
        document = base_film(insert("i", 2, "a", 3.5, planned_s=2))

        assert checker.check_document(document).findings == ()

    def test_an_insert_may_end_exactly_at_the_end_of_the_piece(
        self, checker: ManifestChecker
    ) -> None:
        document = base_film(insert("i", 4, "b", 3))

        assert checker.check_document(document).findings == ()

    def test_an_insert_may_pass_the_end_by_less_than_half_a_frame(
        self, checker: ManifestChecker
    ) -> None:
        document = base_film(insert("i", 4, "b", 3 + HALF_FRAME * 0.9))

        assert checker.check_document(document).findings == ()

    def test_inserts_may_overlap_each_other(self, checker: ManifestChecker) -> None:
        document = base_film(insert("i", 2, "a", 1), insert("j", 4, "a", 1.5))

        assert checker.check_document(document).findings == ()

    def test_an_insert_may_sit_in_another_scene_than_its_anchor(
        self, checker: ManifestChecker
    ) -> None:
        document = base_film(insert("i", 2, "a", 1, scene_id="sc9"))

        assert checker.check_document(document).findings == ()

    def test_an_insert_may_come_before_its_anchor_in_the_list(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([insert("i", 2, "a", 1), shot("a", 1), shot("b", 3)])

        assert checker.check_document(document).findings == ()

    @pytest.mark.parametrize("sound", ["under", "add", "own"])
    def test_every_sound_mode_is_clean(self, checker: ManifestChecker, sound: str) -> None:
        document = base_film(insert("i", 2, "a", 1, insert_sound=sound))

        assert checker.check_document(document).findings == ()

    def test_a_reuse_insert_plays_a_window_of_another_take(self, checker: ManifestChecker) -> None:
        document = base_film(reuse("i", 2, "b", (1, 2), insert_over="a", at_s=1))

        assert checker.check_document(document).findings == ()

    def test_a_footage_insert_is_checked_like_any_footage_shot(
        self, checker: ManifestChecker
    ) -> None:
        footage = insert("i", 2, "a", 1, origin="footage", clip_id="f1", in_s=0, out_s=1)

        assert checker.check_document(base_film(footage)).findings == ()

    def test_an_insert_that_joins_by_a_cut_is_clean(self, checker: ManifestChecker) -> None:
        document = base_film(insert("i", 2, "a", 1, transition_in="cut"))

        assert checker.check_document(document).findings == ()


class TestAnchor:
    def test_an_anchor_that_is_no_shot_is_refused(self, checker: ManifestChecker) -> None:
        assert pins(checker.check_document(base_film(insert("i", 2, "zz", 1)))) == [
            (
                "fail",
                "unknown_reference",
                "/shots/2/insert_over",
                "insert_over 'zz' names no shot of this manifest",
            )
        ]

    def test_a_shot_cannot_be_an_insert_over_itself(self, checker: ManifestChecker) -> None:
        assert pins(checker.check_document(base_film(insert("i", 2, "i", 1)))) == [
            (
                "fail",
                "self_insert",
                "/shots/2/insert_over",
                "shot 'i' cannot be an insert over itself",
            )
        ]

    def test_an_anchor_that_is_an_insert_is_refused_without_a_second_complaint(
        self, checker: ManifestChecker
    ) -> None:
        document = base_film(insert("i", 2, "a", 1), insert("j", 4, "i", 0.5))

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "insert_over_insert",
                "/shots/3/insert_over",
                "insert_over 'i' names an insert; an insert is anchored to a shot that is not one",
            )
        ]


class TestEnd:
    def test_an_insert_one_frame_past_the_end_is_refused(self, checker: ManifestChecker) -> None:
        document = base_film(insert("i", 4, "b", 3 + 1 / 24))

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "insert_beyond_timeline",
                "/shots/2/at_s",
                "insert runs 7.041667 s to 8.041667 s, past the 8 s where the shots end",
            )
        ]

    def test_an_insert_that_starts_past_the_end_is_refused(self, checker: ManifestChecker) -> None:
        document = base_film(insert("i", 4, "b", 9))

        assert [f.code for f in checker.check_document(document).findings] == [
            "insert_beyond_timeline"
        ]

    def test_inserts_add_no_time_to_the_piece(self, checker: ManifestChecker) -> None:
        # Three inserts of 4 s would stretch a piece that counted them; the piece is still 8 s.
        document = base_film(
            insert("i", 2, "a", 0, planned_s=4),
            insert("j", 4, "b", 0, planned_s=4),
            insert("k", 5, "b", 0, planned_s=4),
        )

        assert checker.check_document(document).findings == ()

    def test_the_main_line_runs_by_order_not_by_place_in_the_list(
        self, checker: ManifestChecker
    ) -> None:
        # b comes first on the timeline (order 1), so the insert over a lies 4 s to 5 s late.
        document = manifest(
            [shot("a", 2), shot("b", 1, planned_s=6), insert("i", 3, "a", 3, planned_s=2)]
        )

        assert [f.code for f in checker.check_document(document).findings] == [
            "insert_beyond_timeline"
        ]

    def test_an_insert_over_a_missing_anchor_has_no_end_to_judge(
        self, checker: ManifestChecker
    ) -> None:
        document = base_film(insert("i", 4, "zz", 99))

        assert [f.code for f in checker.check_document(document).findings] == ["unknown_reference"]


class TestJoin:
    @pytest.mark.parametrize("transition", ["dissolve", "continuous"])
    def test_an_insert_that_does_not_cut_in_is_refused(
        self, checker: ManifestChecker, transition: str
    ) -> None:
        document = base_film(insert("i", 2, "a", 1, transition_in=transition))

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "insert_transition",
                "/shots/2/transition_in",
                f"an insert joins by a cut, and transition_in is '{transition}'",
            )
        ]

    def test_an_insert_that_continues_from_a_shot_is_refused(
        self, checker: ManifestChecker
    ) -> None:
        document = base_film(insert("i", 2, "a", 1, continuity_from="a"))

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "insert_continuity",
                "/shots/2/continuity_from",
                "an insert continues from nothing, and continuity_from names 'a'",
            )
        ]

    def test_a_shot_that_continues_from_an_insert_is_refused(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(
            [shot("a", 1), insert("i", 2, "a", 1), shot("b", 3, continuity_from="i")]
        )

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "continuity_from_insert",
                "/shots/2/continuity_from",
                "continuity_from 'i' names an insert, and nothing continues from an insert",
            )
        ]

    def test_a_shot_may_continue_from_the_shot_its_insert_covers(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(
            [shot("a", 1), insert("i", 2, "a", 1), shot("b", 3, continuity_from="a")]
        )

        assert checker.check_document(document).findings == ()


class TestStemsAndCuesOnAnInsert:
    def test_a_stem_on_an_insert_counts_from_the_start_of_the_insert(
        self, checker: ManifestChecker
    ) -> None:
        # The insert is 1 s long: ending at 0.9 s is inside it, and would be far inside its anchor.
        voice = stem("v1", shot_id="i", offset_s=0.4, duration_s=0.5)

        document = manifest([shot("a", 1), insert("i", 2, "a", 2)], [voice])

        assert checker.check_document(document).findings == ()

    def test_a_stem_that_outlasts_its_insert_is_warned_about(
        self, checker: ManifestChecker
    ) -> None:
        voice = stem("v1", shot_id="i", offset_s=0.4, duration_s=1.5)

        document = manifest([shot("a", 1), insert("i", 2, "a", 2)], [voice])

        assert pins(checker.check_document(document)) == [
            (
                "warn",
                "stem_beyond_shot",
                "/stems/0/duration_s",
                "stem ends at 1.9 s, past the 1 s planned for shot 'i'",
            )
        ]

    def test_a_cue_on_an_insert_counts_from_the_start_of_the_insert(
        self, checker: ManifestChecker
    ) -> None:
        late = cue("c1", shot_id="i", start_s=0.2, end_s=1.4)

        document = manifest([shot("a", 1), insert("i", 2, "a", 2)], cues=[late])

        assert pins(checker.check_document(document)) == [
            (
                "warn",
                "cue_beyond_shot",
                "/cues/0/end_s",
                "cue ends at 1.4 s, past the 1 s planned for shot 'i'",
            )
        ]


class TestSchemaGuardsOfTheInsertFields:
    def test_at_s_may_not_be_negative(self, checker: ManifestChecker) -> None:
        document = base_film(insert("i", 2, "a", -0.5))

        assert [f.code for f in checker.check_document(document).findings] == ["schema.minimum"]

    def test_at_s_needs_an_anchor(self, checker: ManifestChecker) -> None:
        document = base_film(shot("i", 2, at_s=1))

        assert [f.code for f in checker.check_document(document).findings] == [
            "schema.dependentRequired"
        ]

    def test_an_insert_needs_its_at_s(self, checker: ManifestChecker) -> None:
        document = base_film(shot("i", 2, insert_over="a"))

        assert [f.code for f in checker.check_document(document).findings] == [
            "schema.dependentRequired"
        ]

    def test_a_sound_mode_needs_an_insert(self, checker: ManifestChecker) -> None:
        document = base_film(shot("i", 2, insert_sound="own"))

        assert [f.code for f in checker.check_document(document).findings] == [
            "schema.dependentRequired"
        ]

    def test_an_unknown_sound_mode_is_refused(self, checker: ManifestChecker) -> None:
        document = base_film(insert("i", 2, "a", 1, insert_sound="mute"))

        assert [f.code for f in checker.check_document(document).findings] == ["schema.enum"]

    def test_a_finished_insert_carries_a_file_and_a_hash_like_any_shot(
        self, checker: ManifestChecker
    ) -> None:
        made = insert("i", 2, "a", 1, status="ok", file="i.mp4", sha256=fake_sha256("5"))

        assert checker.check_document(base_film(made)).findings == ()
