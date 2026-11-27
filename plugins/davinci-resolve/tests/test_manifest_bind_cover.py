"""dvr-manifest bind with a take a review kept under an insert: laid over its fault or held back."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from bind_docs import take_facts
from bind_rig import Rig
from dvrkit import manifest_bind_ledger
from dvrkit.manifest_bind_cover import InsertOver, uncovered
from dvrkit.manifest_bind_judge import StemSpec, _bare_fault
from dvrkit.manifest_bind_ledger import LedgerFile, UnderInsert, read_ledger
from ledger_docs import Doc, delivered, ledger_document, ledger_entry
from manifest_docs import insert, manifest, shot

UNDER = UnderInsert("i1", 1.0, 3.0)
PASSED: Doc = {"verdict": "pass"}


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def film(*extra: Doc) -> Doc:
    """A skeleton of one shot of 5 s, with these shots beside it."""
    return manifest([shot("a", 1, planned_s=5), *extra], width=1920, height=1080, timeline_fps=24)


def covered_insert(at_s: float = 1.0, planned_s: float = 2.0, over: str = "a") -> Doc:
    return insert("i1", 2, over, at_s, planned_s=planned_s)


def master(
    rig: Rig, under: Doc | None, review: Doc | None = PASSED, usable: list[Doc] | None = None
) -> Doc:
    file = delivered(rig.clip("a.mp4"))
    if usable is not None:
        file["usable"] = usable
    if review is not None:
        file["review"] = review
    if under is not None:
        file["under_insert"] = under
    return ledger_document([ledger_entry("toolu_a", shot_id="a", files=[file])])


def span(from_s: float = 1.0, to_s: float = 3.0) -> Doc:
    return {"insert": "i1", "from_s": from_s, "to_s": to_s}


class TestTheCoverBindChecks:
    def test_the_insert_laid_over_the_span_keeps_the_take(self, rig: Rig) -> None:
        rig.bind(skeleton=film(covered_insert()), ledger=master(rig, span()), folder=False)

        assert rig.shots()["a"]["status"] == "ok"

    def test_a_manifest_with_no_such_insert_holds_the_take_back(self, rig: Rig) -> None:
        result = rig.bind(skeleton=film(), ledger=master(rig, span()), folder=False)

        held = next(each for each in result.attention if each.shot_id == "a")
        assert "has no such insert over shot 'a'" in str(held.reason)
        assert rig.shots()["a"]["status"] == "refused"

    def test_the_span_counts_from_where_the_shot_starts_in_its_file(self, rig: Rig) -> None:
        window = manifest(
            [shot("a", 1, in_s=2, out_s=7, planned_s=5), covered_insert()],
            width=1920,
            height=1080,
            timeline_fps=24,
        )
        rig.prober.answer("a.mp4", take_facts(240))

        rig.bind(skeleton=window, ledger=master(rig, span(3.0, 5.0)), folder=False)
        assert rig.shots()["a"]["status"] == "ok"

    def test_a_span_before_the_window_of_the_shot_is_not_covered(self, rig: Rig) -> None:
        window = manifest(
            [shot("a", 1, in_s=2, out_s=7, planned_s=5), covered_insert()],
            width=1920,
            height=1080,
            timeline_fps=24,
        )
        rig.prober.answer("a.mp4", take_facts(240))

        rig.bind(skeleton=window, ledger=master(rig, span(1.0, 3.0)), folder=False)

        assert rig.shots()["a"]["status"] == "refused"

    def test_an_insert_over_another_shot_does_not_count(self, rig: Rig) -> None:
        other = shot("b", 3, planned_s=5)
        skeleton = manifest(
            [shot("a", 1, planned_s=5), other, covered_insert(over="b")],
            width=1920,
            height=1080,
            timeline_fps=24,
        )

        rig.bind(skeleton=skeleton, ledger=master(rig, span()), folder=False)

        assert rig.shots()["a"]["status"] == "refused"

    def test_an_insert_that_plays_elsewhere_than_the_review_covered_holds_it_back(
        self, rig: Rig
    ) -> None:
        result = rig.bind(
            skeleton=film(covered_insert(at_s=3.0)), ledger=master(rig, span()), folder=False
        )

        held = next(each for each in result.attention if each.shot_id == "a")
        assert "covered 1 to 3 s of this take" in str(held.reason)
        assert "plays over 3 to 5 s" in str(held.reason)

    def test_a_take_with_no_cover_is_not_looked_at_for_one(self, rig: Rig) -> None:
        rig.bind(skeleton=film(), ledger=master(rig, None), folder=False)

        assert rig.shots()["a"]["status"] == "ok"

    def test_a_take_sent_back_stays_sent_back_whatever_covers_it(self, rig: Rig) -> None:
        rig.bind(
            skeleton=film(covered_insert()),
            ledger=master(rig, span(), review={"verdict": "redo", "reason": "the hand melts"}),
            folder=False,
        )

        assert rig.shots()["a"]["status"] == "refused"


class TestTheSpanTheManifestPlays:
    @pytest.mark.parametrize(
        ("laid", "start", "held"),
        [
            (InsertOver("i1", 1.0, 2.0), 0.0, False),
            (InsertOver("i1", 1.03, 1.94), 0.0, False),
            (InsertOver("i1", 1.1, 2.0), 0.0, True),
            (InsertOver("i1", 1.0, 1.9), 0.0, True),
            (InsertOver("i1", 0.5, 2.0), 0.5, False),
            (InsertOver("i1", 0.5, 2.0), 0.0, True),
        ],
        ids=[
            "exact",
            "a frame short each side",
            "starts late",
            "ends early",
            "window shifts it",
            "no shift",
        ],
    )
    def test_the_insert_must_play_over_the_whole_span(
        self, laid: InsertOver, start: float, held: bool
    ) -> None:
        assert (uncovered(UNDER, [laid], start, "a") is not None) is held

    def test_the_insert_is_found_by_its_shot(self) -> None:
        other = InsertOver("i2", 1.0, 2.0)

        assert uncovered(UNDER, [other], 0.0, "a") is not None
        assert uncovered(UNDER, [other, InsertOver("i1", 1.0, 2.0)], 0.0, "a") is None


class TestWhatTheLedgerSays:
    def read(self, folder: Path, under: object) -> LedgerFile:
        plain = {"path": "s1.mp4", "bytes": 1, "sha256": "a" * 64, "under_insert": under}
        path = folder / "ledger.json"
        path.write_text(
            __import__("json").dumps(ledger_document([ledger_entry(files=[plain])])),
            encoding="utf-8",
        )
        return read_ledger(path).entries[0].files[0]

    def test_a_span_is_read(self, tmp_path: Path) -> None:
        assert self.read(tmp_path, span()).under_insert == UNDER

    @pytest.mark.parametrize(
        "raw",
        [
            "i1",
            {"insert": "i1", "from_s": 1.0},
            {"insert": "", "from_s": 1.0, "to_s": 2.0},
            {"insert": "i1", "from_s": 2.0, "to_s": 1.0},
            {"insert": "i1", "from_s": 1.0, "to_s": 1.0},
            {"insert": "i1", "from_s": -1.0, "to_s": 1.0},
            {"insert": "i1", "from_s": "1", "to_s": 2.0},
        ],
    )
    def test_a_field_that_is_no_span_is_not_weighed_and_says_so(
        self, tmp_path: Path, raw: object, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger=manifest_bind_ledger.LOG.name):
            file = self.read(tmp_path, raw)

        assert file.under_insert is None
        assert any("no insert and span" in record.getMessage() for record in caplog.records)


USABLE: list[Doc] = [{"from_s": 2.0, "to_s": 8.0, "source": "measure"}]


class TestTheWindowBindLays:
    """The insert is judged against the window fitted to the usable stretch, not the planned one."""

    def skeleton(self) -> Doc:
        window = shot("a", 1, in_s=0, out_s=4, planned_s=4)
        return manifest([window, covered_insert()], width=1920, height=1080, timeline_fps=24)

    def status(self, rig: Rig, under: Doc, usable: list[Doc] | None) -> object:
        rig.prober.answer("a.mp4", take_facts(192))
        rig.bind(skeleton=self.skeleton(), ledger=master(rig, under, usable=usable), folder=False)
        return rig.shots()["a"]["status"]

    def test_a_span_the_planned_window_covers_is_kept_without_a_move(self, rig: Rig) -> None:
        assert self.status(rig, span(1.0, 2.0), None) == "ok"

    def test_it_is_refused_when_the_fitted_window_leaves_the_span_bare(self, rig: Rig) -> None:
        assert self.status(rig, span(1.0, 2.0), USABLE) == "refused"

    def test_a_span_only_the_fitted_window_covers_is_kept(self, rig: Rig) -> None:
        assert self.status(rig, span(3.0, 4.0), USABLE) == "ok"

    def test_the_same_span_is_refused_on_the_planned_window(self, rig: Rig) -> None:
        assert self.status(rig, span(3.0, 4.0), None) == "refused"


class TestAStemHasNoInsert:
    def test_a_stem_kept_under_an_insert_is_held_back(self, tmp_path: Path) -> None:
        record = LedgerFile(tmp_path / "v1.wav", "a" * 64, under_insert=UNDER)

        assert "a stem under the insert 'i1'" in str(_bare_fault(StemSpec("v1"), record))

    def test_a_stem_with_no_cover_is_not_held(self, tmp_path: Path) -> None:
        assert _bare_fault(StemSpec("v1"), LedgerFile(tmp_path / "v1.wav", "a" * 64)) is None
