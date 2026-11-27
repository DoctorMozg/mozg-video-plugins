"""The manifest checks for fills: a generated shot that covers the gap a kept picture leaves."""

from __future__ import annotations

import pytest
from dvrkit.manifest import CheckReport, ManifestChecker
from manifest_docs import Doc, insert, manifest, shot

Pin = tuple[str, str, str]


@pytest.fixture(scope="session")
def checker() -> ManifestChecker:
    return ManifestChecker.bundled()


def pins(report: CheckReport) -> list[Pin]:
    return [(f.level, f.code, f.path) for f in report.findings]


def film(*fills: Doc) -> Doc:
    """One shot, a fill of it right after, and the last shot."""
    return manifest([shot("a", 1), *fills, shot("z", 9)])


class TestAFillThatPasses:
    def test_a_generated_shot_after_its_parent_is_clean(self, checker: ManifestChecker) -> None:
        document = film(shot("a-fill", 2, fills="a"))

        assert checker.check_document(document).findings == ()

    def test_two_fills_of_one_shot_are_clean(self, checker: ManifestChecker) -> None:
        document = film(shot("f1", 2, fills="a"), shot("f2", 3, fills="a"))

        assert checker.check_document(document).findings == ()


class TestAFillThatIsRefused:
    def test_a_parent_that_is_no_shot(self, checker: ManifestChecker) -> None:
        report = checker.check_document(film(shot("f", 2, fills="zz")))

        assert pins(report) == [("fail", "unknown_reference", "/shots/1/fills")]

    def test_a_shot_that_fills_after_itself(self, checker: ManifestChecker) -> None:
        report = checker.check_document(film(shot("f", 2, fills="f")))

        assert pins(report) == [("fail", "self_fill", "/shots/1/fills")]

    def test_a_fill_of_a_fill(self, checker: ManifestChecker) -> None:
        document = film(shot("f1", 2, fills="a"), shot("f2", 3, fills="f1"))

        assert pins(checker.check_document(document)) == [
            ("fail", "fills_parent", "/shots/2/fills")
        ]

    def test_a_parent_that_is_an_insert(self, checker: ManifestChecker) -> None:
        document = manifest(
            [shot("a", 1), insert("i", 2, "a", 1), shot("f", 3, fills="i"), shot("z", 9)]
        )

        assert pins(checker.check_document(document)) == [
            ("fail", "fills_parent", "/shots/2/fills")
        ]

    def test_a_parent_that_is_footage(self, checker: ManifestChecker) -> None:
        footage = shot("a", 1, origin="footage", clip_id="f1", in_s=0, out_s=4)
        document = manifest([footage, shot("f", 2, fills="a")])

        assert pins(checker.check_document(document)) == [
            ("fail", "fills_parent", "/shots/1/fills")
        ]

    def test_a_fill_that_is_footage(self, checker: ManifestChecker) -> None:
        footage = shot("f", 2, origin="footage", clip_id="f1", in_s=0, out_s=4, fills="a")

        assert ("fail", "fills_not_generated", "/shots/1/fills") in pins(
            checker.check_document(film(footage))
        )

    def test_a_fill_that_is_an_insert(self, checker: ManifestChecker) -> None:
        document = film(insert("f", 2, "a", 1, fills="a"))

        assert ("fail", "fills_not_generated", "/shots/1/fills") in pins(
            checker.check_document(document)
        )

    def test_a_fill_that_comes_before_its_parent(self, checker: ManifestChecker) -> None:
        document = manifest([shot("f", 1, fills="a"), shot("a", 2)])

        assert pins(checker.check_document(document)) == [("fail", "fills_order", "/shots/0/fills")]

    def test_a_fill_at_the_order_of_its_parent(self, checker: ManifestChecker) -> None:
        document = manifest([shot("a", 1), shot("f", 1, fills="a")])

        assert ("fail", "fills_order", "/shots/1/fills") in pins(checker.check_document(document))
