"""The manifest checks for takes and windows: take_from, in_s and out_s on generated shots."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dvrkit.manifest import CheckReport, ManifestChecker
from manifest_docs import Doc, fake_sha256, manifest, reuse, shot

Pin = tuple[str, str, str, str]


@pytest.fixture(scope="session")
def checker() -> ManifestChecker:
    return ManifestChecker.bundled()


def pins(report: CheckReport) -> list[Pin]:
    return [(f.level, f.code, f.path, f.message) for f in report.findings]


def codes(report: CheckReport) -> list[str]:
    return [f.code for f in report.findings]


def window_of(shot_id: str, order: int, start: float, end: float, **fields: object) -> Doc:
    """A generated shot that plays the window `start` to `end` of its own take."""
    length = round(end - start, 6)
    return shot(shot_id, order, in_s=start, out_s=end, planned_s=length, **fields)


def made(shot_id: str, order: int, name: str, digit: str, **fields: object) -> Doc:
    """A generated shot that is finished: a file with a hash, as bind writes it."""
    base = {"status": "ok", "file": name, "sha256": fake_sha256(digit)}
    return shot(shot_id, order, **{**base, **fields})


EARLIER_BUILDERS: list[Callable[[], Doc]] = [
    lambda: manifest([shot("a", 1), shot("b", 2)]),
    lambda: manifest([shot("f", 1, origin="footage", clip_id="c", in_s=0, out_s=2)]),
]


class TestTakeFromReferences:
    def test_a_shot_that_plays_a_window_of_a_generated_take_is_clean(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([shot("a", 1), reuse("b", 2, "a", (1, 3))])

        assert checker.check_document(document).findings == ()

    def test_two_shots_may_play_windows_of_one_take(self, checker: ManifestChecker) -> None:
        document = manifest(
            [shot("a", 1), reuse("b", 2, "a", (0, 1)), reuse("c", 3, "a", (2, 3.5))]
        )

        assert checker.check_document(document).findings == ()

    def test_a_shot_may_come_before_the_take_it_plays_a_window_of(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([reuse("b", 1, "a", (0, 1)), shot("a", 2)])

        assert checker.check_document(document).findings == ()

    def test_a_shot_that_names_no_shot_of_the_manifest_is_refused(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([shot("a", 1), reuse("b", 2, "zz", (0, 1))])

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "unknown_reference",
                "/shots/1/take_from",
                "take_from 'zz' names no shot of this manifest",
            )
        ]

    def test_a_shot_cannot_take_its_window_from_itself(self, checker: ManifestChecker) -> None:
        document = manifest([reuse("a", 1, "a", (0, 1))])

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "self_take",
                "/shots/0/take_from",
                "shot 'a' cannot take its window from itself",
            )
        ]

    @pytest.mark.parametrize("origin", ["footage", "title", "still"])
    def test_only_a_generated_shot_has_a_take(self, checker: ManifestChecker, origin: str) -> None:
        other = shot("f", 1, origin=origin, clip_id="c", in_s=0, out_s=2)
        if origin != "footage":
            other = shot("f", 1, origin=origin)
        document = manifest([other, reuse("b", 2, "f", (0, 1))])

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "take_from_not_generated",
                "/shots/1/take_from",
                f"take_from 'f' names a {origin} shot, and only a generated shot has a take",
            )
        ]

    def test_a_window_of_a_window_is_refused_and_names_the_shot_with_the_take(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([shot("a", 1), reuse("b", 2, "a", (0, 1)), reuse("c", 3, "b", (0, 1))])

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "take_from_reuse",
                "/shots/2/take_from",
                "take_from 'b' names a shot that itself takes from 'a'; "
                "name the shot that has the take",
            )
        ]

    def test_two_shots_that_take_from_each_other_are_both_refused(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([reuse("a", 1, "b", (0, 1)), reuse("b", 2, "a", (0, 1))])

        report = checker.check_document(document)

        assert [(f.code, f.path) for f in report.findings] == [
            ("take_from_reuse", "/shots/0/take_from"),
            ("take_from_reuse", "/shots/1/take_from"),
        ]

    def test_an_id_that_two_shots_share_is_read_as_the_first_of_them(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([shot("a", 1), shot("a", 2), reuse("b", 3, "a", (0, 1))])

        assert codes(checker.check_document(document)) == ["duplicate_id"]

    def test_a_shot_that_takes_from_another_is_not_a_shared_file_of_generated_shots(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(
            [
                made("a", 1, "plates/a.mp4", "1"),
                made("b", 2, "plates/a.mp4", "1", take_from="a", in_s=0, out_s=1, planned_s=1),
            ]
        )

        assert checker.check_document(document).findings == ()

    def test_two_takes_of_one_file_are_still_a_shared_file(self, checker: ManifestChecker) -> None:
        document = manifest([made("a", 1, "plates/a.mp4", "1"), made("b", 2, "plates/a.mp4", "1")])

        assert "shared_generated_file" in codes(checker.check_document(document))


class TestFilesOfOneTake:
    def reused_with(self, **fields: object) -> Doc:
        return manifest(
            [
                made("a", 1, "plates/a.mp4", "1", attempt=2),
                made("b", 2, "plates/a.mp4", "1", attempt=2, take_from="a", in_s=0, out_s=1)
                | fields,
            ]
        )

    def test_shots_that_show_one_file_follow_the_same_take(self, checker: ManifestChecker) -> None:
        assert checker.check_document(self.reused_with(planned_s=1)).findings == ()

    def test_a_shot_that_lists_the_old_file_of_a_retaken_take_is_reported(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(
            [
                made("a", 1, "plates/a_a2.mp4", "2", attempt=2),
                made("b", 2, "plates/a.mp4", "1", attempt=1, take_from="a", in_s=0, out_s=1)
                | {"planned_s": 1},
            ]
        )

        assert pins(checker.check_document(document)) == [
            (
                "warn",
                "take_file_differs",
                "/shots/1/take_from",
                "sha256 of the shot is not the sha256 of shot 'a', whose take it shows a window of",
            )
        ]

    def test_without_hashes_the_file_names_are_compared(self, checker: ManifestChecker) -> None:
        document = manifest(
            [
                shot("a", 1, status="ok", file="plates/new.mp4", sha256=fake_sha256("2")),
                shot("b", 2, status="planned", file="plates/old.mp4")
                | {"take_from": "a", "in_s": 0, "out_s": 1, "planned_s": 1},
            ]
        )

        assert codes(checker.check_document(document)) == ["take_file_differs"]

    def test_a_planned_shot_without_a_file_has_nothing_to_differ(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([made("a", 1, "plates/a.mp4", "1"), reuse("b", 2, "a", (0, 1))])

        assert checker.check_document(document).findings == ()


class TestWindowOfAGeneratedShot:
    def test_a_window_that_runs_forward_is_clean(self, checker: ManifestChecker) -> None:
        assert checker.check_document(manifest([window_of("a", 1, 0.4, 2.82)])).findings == ()

    @pytest.mark.parametrize(("start", "end"), [(2, 1), (1.5, 1.5)])
    def test_a_window_that_ends_before_it_starts_is_reported_as_a_window(
        self, checker: ManifestChecker, start: float, end: float
    ) -> None:
        document = manifest([shot("a", 1, in_s=start, out_s=end, planned_s=1)])

        assert pins(checker.check_document(document)) == [
            (
                "fail",
                "window_range_inverted",
                "/shots/0/out_s",
                f"out_s {end:g} is not after in_s {start:g}",
            )
        ]

    def test_footage_keeps_its_own_code_for_a_backwards_range(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest(
            [shot("f", 1, origin="footage", clip_id="c", in_s=3, out_s=1, planned_s=2)]
        )

        assert codes(checker.check_document(document)) == ["footage_range_inverted"]

    @pytest.mark.parametrize("fps", [24, 30])
    def test_a_planned_length_in_fractions_of_a_second_is_the_window_it_spans(
        self, checker: ManifestChecker, fps: int
    ) -> None:
        document = manifest([window_of("a", 1, 0.4, 2.82)], timeline_fps=fps)

        assert checker.check_document(document).findings == ()

    def test_a_planned_length_that_is_not_the_window_is_reported(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([shot("a", 1, in_s=0.4, out_s=2.82, planned_s=3)])

        assert pins(checker.check_document(document)) == [
            (
                "warn",
                "window_length_differs",
                "/shots/0/planned_s",
                "planned_s 3 is not the 2.42 s that in_s 0.4 to out_s 2.82 span",
            )
        ]

    @pytest.mark.parametrize(("planned", "reported"), [(2.0, False), (2.0625, False), (2.07, True)])
    def test_a_planned_length_off_by_more_than_half_a_frame_is_reported(
        self, checker: ManifestChecker, planned: float, reported: bool
    ) -> None:
        # At 8 fps half a frame is 0.0625 s, exact in binary.
        document = manifest([shot("a", 1, in_s=0, out_s=2, planned_s=planned)], timeline_fps=8)

        assert ("window_length_differs" in codes(checker.check_document(document))) is reported

    @pytest.mark.parametrize("missing", ["in_s", "out_s"])
    def test_half_a_window_is_refused_by_the_schema(
        self, checker: ManifestChecker, missing: str
    ) -> None:
        window = {"in_s": 0, "out_s": 2}
        del window[missing]
        document = manifest([shot("a", 1, **window)])

        assert codes(checker.check_document(document)) == ["schema.dependentRequired"]

    def test_a_shot_that_takes_from_another_must_state_its_window(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([shot("a", 1), shot("b", 2, take_from="a")])

        report = checker.check_document(document)

        assert sorted(f.message for f in report.findings) == [
            "'in_s' is a required property",
            "'out_s' is a required property",
        ]

    @pytest.mark.parametrize("origin", ["title", "still"])
    def test_a_title_or_a_still_has_no_window(self, checker: ManifestChecker, origin: str) -> None:
        document = manifest([shot("a", 1, origin=origin, in_s=0, out_s=1)])

        assert codes(checker.check_document(document)) == ["schema.not"]

    def test_footage_cannot_take_from_a_shot(self, checker: ManifestChecker) -> None:
        footage = shot("f", 1, origin="footage", clip_id="c", in_s=0, out_s=2, take_from="a")
        document = manifest([shot("a", 2), footage])

        assert codes(checker.check_document(document)) == ["schema.not"]


class TestEarlierMinor:
    @pytest.mark.parametrize("build", EARLIER_BUILDERS)
    def test_a_manifest_of_0_1_is_read_as_before(
        self, checker: ManifestChecker, build: Callable[[], Doc]
    ) -> None:
        document = build()
        document["contract_version"] = "0.1.0"

        assert checker.check_document(document).findings == ()

    def test_a_manifest_of_0_1_with_a_window_is_checked_by_the_same_rules(
        self, checker: ManifestChecker
    ) -> None:
        document = manifest([shot("a", 1), reuse("b", 2, "zz", (0, 1))])
        document["contract_version"] = "0.1.0"

        assert codes(checker.check_document(document)) == ["unknown_reference"]
