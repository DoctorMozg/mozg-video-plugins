"""dvr-manifest bind, end to end: windows of generated takes and shots that play such a take."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from bind_docs import take_facts
from bind_rig import Rig
from dvrkit.manifest_bind import BindResult
from dvrkit.manifest_bind_folder import NameBook
from dvrkit.manifest_bind_io import BindRefused, StreamingHasher
from dvrkit.manifest_bind_ledger import REPEAT
from dvrkit.manifest_bind_shot import SHOT_KEYS, unjudged_record
from dvrkit.probe import MediaProber
from ledger_docs import STAMP, Doc, delivered, ledger_document, ledger_entry
from manifest_docs import manifest, reuse, shot
from media_files import ClipSpec, make_clip, requires_ffmpeg

TEN_SECONDS = 240


class CountingHasher:
    """The real hasher, which remembers every file it was asked to read."""

    def __init__(self) -> None:
        self.paths: list[Path] = []
        self._hasher = StreamingHasher()

    def digest(self, path: Path) -> str:
        self.paths.append(path)
        return self._hasher.digest(path)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def plan(*shots: Doc, fps: int = 24) -> Doc:
    """A skeleton of a 1920x1080 project, which the stand-in takes fit."""
    return manifest(list(shots), width=1920, height=1080, timeline_fps=fps)


def own(shot_id: str, order: int, window: tuple[float, float], **fields: object) -> Doc:
    """A generated shot that plays a window of the take it makes itself."""
    start, end = window
    return shot(shot_id, order, in_s=start, out_s=end, planned_s=round(end - start, 6), **fields)


def with_take(rig: Rig, name: str = "a.mp4", frames: int = TEN_SECONDS, fps: int = 24) -> Path:
    """A file of the folder that probes as a take of this length."""
    path = rig.clip(name)
    rig.prober.answer(name, take_facts(frames, fps))
    return path


def hash_of(name: str) -> str:
    """The hash of a stand-in file, whose bytes are its name."""
    return hashlib.sha256(name.encode()).hexdigest()


def qc_of(rig: Rig, shot_id: str) -> list[Doc]:
    return cast("list[Doc]", rig.shots()[shot_id].get("qc", []))


def frames(document: Doc) -> tuple[object, object]:
    return document.get("source_in_frame"), document.get("source_out_frame")


class TestAShotBindsToTheTakeItNames:
    def test_it_takes_the_file_the_hash_the_attempt_and_its_own_frames(self, rig: Rig) -> None:
        with_take(rig)
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5)))

        result = rig.bind(skeleton=skeleton)

        shots = rig.shots()
        for name in ("a", "b"):
            assert shots[name]["status"] == "ok"
            assert shots[name]["file"] == "clips/a.mp4"
            assert shots[name]["sha256"] == hash_of("a.mp4")
            assert shots[name]["attempt"] == 1
        assert frames(shots["a"]) == (0, 48)
        assert frames(shots["b"]) == (72, 120)
        assert shots["b"]["take_from"] == "a"
        assert result.findings == ()
        assert result.attention == ()
        assert rig.check_written() == []

    def test_the_keys_of_the_written_shot_follow_the_schema(self, rig: Rig) -> None:
        with_take(rig)

        rig.bind(skeleton=plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5))))

        keys = list(rig.shots()["b"])
        assert keys == sorted(keys, key=SHOT_KEYS.index)
        assert keys.index("take_from") == keys.index("out_s") + 1

    def test_several_shots_play_windows_of_one_take_which_is_read_once(self, rig: Rig) -> None:
        hasher = CountingHasher()
        rig.tools = replace(rig.tools, hasher=hasher)
        path = with_take(rig)
        skeleton = plan(
            own("a", 1, (0, 1)),
            reuse("c", 2, "a", (2, 3)),
            reuse("b", 3, "a", (4, 5)),
            reuse("d", 4, "a", (4, 5.5)),
        )

        result = rig.bind(skeleton=skeleton)

        assert result.counts["ok"] == 4
        assert hasher.paths == [path.resolve()]
        assert rig.prober.names == ["a.mp4"]
        assert [frames(rig.shots()[name]) for name in ("c", "b", "d")] == [
            (48, 72),
            (96, 120),
            (96, 132),
        ]

    def test_a_shot_may_come_before_the_shot_that_makes_the_take(self, rig: Rig) -> None:
        with_take(rig)
        skeleton = plan(reuse("b", 1, "a", (3, 5)), own("a", 2, (0, 2)))

        rig.bind(skeleton=skeleton)

        assert [rig.shots()[name]["status"] for name in ("a", "b")] == ["ok", "ok"]
        assert frames(rig.shots()["b"]) == (72, 120)

    def test_a_shot_that_makes_no_window_of_its_own_still_serves_the_others(self, rig: Rig) -> None:
        with_take(rig, frames=48)
        skeleton = plan(shot("a", 1, planned_s=2), reuse("b", 2, "a", (0.5, 1.5)))

        rig.bind(skeleton=skeleton)

        shots = rig.shots()
        assert frames(shots["a"]) == (None, None)
        assert frames(shots["b"]) == (12, 36)
        assert shots["a"]["status"] == shots["b"]["status"] == "ok"

    def test_a_take_without_a_file_leaves_both_shots_planned(self, rig: Rig) -> None:
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5)))

        result = rig.bind(skeleton=skeleton)

        assert result.counts["planned"] == 2
        assert result.attention == ()
        assert rig.shots()["b"]["take_from"] == "a"
        assert "file" not in rig.shots()["b"]
        assert rig.check_written() == []

    def test_the_next_run_binds_both_shots_once_the_take_has_arrived(self, rig: Rig) -> None:
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5)))
        rig.bind(skeleton=skeleton)
        rig.out.rename(rig.out_dir / "first.json")
        with_take(rig)

        rig.bind(skeleton=skeleton)

        assert [rig.shots()[name]["status"] for name in ("a", "b")] == ["ok", "ok"]


class TestTheWindowFitsTheFileOrIsRefused:
    def test_a_window_that_ends_on_the_last_frame_is_placed(self, rig: Rig) -> None:
        with_take(rig, frames=120)

        result = rig.bind(skeleton=plan(own("a", 1, (0, 1)), reuse("b", 2, "a", (4, 5))))

        assert frames(rig.shots()["b"]) == (96, 120)
        assert result.counts["ok"] == 2

    def test_a_window_one_frame_past_the_end_refuses_that_shot_and_no_other(self, rig: Rig) -> None:
        with_take(rig, frames=120)
        # 5.0417 s is 121 frames at 24 fps.
        skeleton = plan(own("a", 1, (0, 1)), reuse("b", 2, "a", (4, 5.0417)))

        result = rig.bind(skeleton=skeleton)

        shots = rig.shots()
        assert [shots[name]["status"] for name in ("a", "b")] == ["ok", "refused"]
        assert [(item.shot_id, item.status) for item in result.attention] == [("b", "refused")]
        assert (
            result.attention[0].reason == "the range ends at frame 121 and the clip has 120 frames"
        )
        assert [
            (item["severity"], item["code"]) for item in cast("list[Doc]", shots["b"]["qc"])
        ] == [("blocker", "source_range_invalid")]
        assert (shots["b"]["in_s"], shots["b"]["out_s"], shots["b"]["take_from"]) == (
            4,
            5.0417,
            "a",
        )
        assert "source_in_frame" not in shots["b"]
        assert rig.check_written() == []

    def test_the_window_of_a_shot_that_makes_its_own_take_is_held_to_the_file_too(
        self, rig: Rig
    ) -> None:
        with_take(rig, frames=48)

        result = rig.bind(skeleton=plan(own("a", 1, (1, 3))))

        assert rig.shots()["a"]["status"] == "refused"
        assert result.attention[0].reason == "the range ends at frame 72 and the clip has 48 frames"

    def test_a_take_longer_than_the_plan_is_no_fault_when_the_shot_has_a_window(
        self, rig: Rig
    ) -> None:
        with_take(rig)

        result = rig.bind(skeleton=plan(own("a", 1, (1, 3))))

        assert [record["code"] for record in qc_of(rig, "a")] == ["qc_unknown"]
        assert result.attention == ()

    def test_a_take_whose_file_fails_the_probe_refuses_every_shot_that_plays_it(
        self, rig: Rig
    ) -> None:
        with_take(rig, frames=0)
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5)))

        result = rig.bind(skeleton=skeleton)

        assert [rig.shots()[name]["status"] for name in ("a", "b")] == ["refused", "refused"]
        reason = {item.shot_id: item.reason for item in result.attention}["b"]
        assert reason.startswith("the take of shot 'a' is no use: the probe fails the file")

    @pytest.mark.parametrize(
        ("fps", "first", "second"),
        [(24, (10, 68), (74, 109)), (30, (12, 85), (93, 137))],
    )
    def test_windows_in_fractions_of_a_second_fall_on_whole_frames(
        self, rig: Rig, fps: int, first: tuple[int, int], second: tuple[int, int]
    ) -> None:
        with_take(rig, frames=10 * fps, fps=fps)
        skeleton = plan(own("a", 1, (0.4, 2.82)), reuse("b", 2, "a", (3.1, 4.55)), fps=fps)

        result = rig.bind(skeleton=skeleton)

        assert (frames(rig.shots()["a"]), frames(rig.shots()["b"])) == (first, second)
        assert result.findings == ()


REDO_REVIEW: Doc = {"verdict": "redo", "reason": "the hands melt"}


def bound_to_the_first(rig: Rig) -> Doc:
    """A manifest bound to attempt 1 of shot a's take, which shot b plays a window of."""
    first = with_take(rig, "a_a1.mp4")
    bound: Doc = {"status": "ok", "attempt": 1, "file": str(first), "sha256": hash_of("a_a1.mp4")}
    return plan(own("a", 1, (0, 2), **bound), reuse("b", 2, "a", (3, 5), **bound))


def reviewed(path: Path, attempt: int, review: Doc) -> Doc:
    """A delivered call of shot a whose file the review judged."""
    files = [{**delivered(path), "review": review}]
    return ledger_entry(f"toolu_{attempt}", shot_id="a", files=files, attempt=attempt)


class TestARetakenTakeAndTheShotsThatPlayIt:
    def test_every_shot_follows_the_newest_attempt(self, rig: Rig) -> None:
        with_take(rig, "a_a1.mp4")
        with_take(rig, "a_a2.mp4")
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5)))

        result = rig.bind(skeleton=skeleton)

        shots = rig.shots()
        assert [(shots[name]["attempt"], shots[name]["file"]) for name in ("a", "b")] == [
            (2, "clips/a_a2.mp4"),
            (2, "clips/a_a2.mp4"),
        ]
        assert result.findings == ()

    def test_a_manifest_bound_to_the_first_attempt_keeps_it_over_an_unreviewed_second(
        self, rig: Rig
    ) -> None:
        with_take(rig, "a_a2.mp4")

        result = rig.bind(skeleton=bound_to_the_first(rig))

        shots = rig.shots()
        assert [(shots[name]["attempt"], shots[name]["sha256"]) for name in ("a", "b")] == [
            (1, hash_of("a_a1.mp4")),
            (1, hash_of("a_a1.mp4")),
        ]
        assert result.counts["ok"] == 2

    def test_a_second_attempt_whose_review_passed_moves_all_its_shots_to_it(self, rig: Rig) -> None:
        passed = reviewed(with_take(rig, "a_a2.mp4"), 2, {"verdict": "pass"})

        rig.bind(skeleton=bound_to_the_first(rig), ledger=ledger_document([passed]))

        shots = rig.shots()
        assert [(shots[name]["attempt"], shots[name]["sha256"]) for name in ("a", "b")] == [
            (2, hash_of("a_a2.mp4")),
            (2, hash_of("a_a2.mp4")),
        ]

    def test_a_kept_attempt_sent_back_is_refused_with_its_reason_and_not_moved(
        self, rig: Rig
    ) -> None:
        skeleton = bound_to_the_first(rig)
        with_take(rig, "a_a2.mp4")
        sent_back = reviewed(rig.clips / "a_a1.mp4", 1, REDO_REVIEW)

        result = rig.bind(skeleton=skeleton, ledger=ledger_document([sent_back]))

        assert [rig.shots()[name]["status"] for name in ("a", "b")] == ["refused", "refused"]
        reason = {item.shot_id: item.reason for item in result.attention}["a"]
        assert reason == (
            "attempt 1, which the skeleton keeps, is no use: the review says redo: the hands melt"
        )

    def test_a_second_attempt_the_probe_fails_leaves_every_shot_on_the_first(
        self, rig: Rig
    ) -> None:
        with_take(rig, "a_a1.mp4")
        with_take(rig, "a_a2.mp4", frames=0)
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5)))

        result = rig.bind(skeleton=skeleton)

        shots = rig.shots()
        assert [shots[name]["attempt"] for name in ("a", "b")] == [1, 1]
        assert frames(shots["b"]) == (72, 120)
        assert result.counts["ok"] == 2

    def test_a_window_that_does_not_fit_the_new_attempt_is_refused_and_not_moved_back(
        self, rig: Rig
    ) -> None:
        with_take(rig, "a_a1.mp4")
        with_take(rig, "a_a2.mp4", frames=100)
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (6, 7)))

        rig.bind(skeleton=skeleton)

        shots = rig.shots()
        assert (shots["b"]["attempt"], shots["b"]["status"]) == (2, "refused")
        assert shots["a"]["status"] == "ok"


OPEN_BLOCKER: Doc = {
    "code": "support",
    "category": "picture",
    "severity": "blocker",
    "disposition": "open",
    "source": "judge",
    "decided_by": "none",
}


def bound_from(rig: Rig, *entries: Doc) -> BindResult:
    """Binds shot a, which plays the first two seconds of its take, from the ledger alone."""
    return rig.bind(
        skeleton=plan(own("a", 1, (0, 2))), ledger=ledger_document(entries), folder=False
    )


class TestTheLedgerSaysWhichTakeMayBeUsed:
    def test_a_take_the_review_sent_back_gives_way_to_the_one_before(self, rig: Rig) -> None:
        first, second = with_take(rig, "a_a1.mp4"), with_take(rig, "a_a2.mp4")
        redo = {"verdict": "redo", "reason": "the hands melt"}
        bound_from(
            rig,
            ledger_entry("toolu_1", shot_id="a", files=[delivered(first)], attempt=1),
            ledger_entry(
                "toolu_2", shot_id="a", files=[{**delivered(second), "review": redo}], attempt=2
            ),
        )

        shot_a = rig.shots()["a"]
        assert (shot_a["status"], shot_a["attempt"], shot_a["file"]) == ("ok", 1, "clips/a_a1.mp4")

    def test_a_take_held_by_an_open_blocker_refuses_the_shot_with_its_reason(
        self, rig: Rig
    ) -> None:
        held = {**delivered(with_take(rig)), "qc": [OPEN_BLOCKER]}

        result = bound_from(rig, ledger_entry(shot_id="a", files=[held]))

        assert rig.shots()["a"]["status"] == "refused"
        assert [(item.shot_id, item.reason) for item in result.attention] == [
            ("a", "QC holds the take back with a blocker: support (open)")
        ]
        assert rig.check_written() == []

    def test_the_take_whose_review_passed_counts_over_a_newer_one_nobody_reviewed(
        self, rig: Rig
    ) -> None:
        first, second = with_take(rig, "a_a1.mp4"), with_take(rig, "a_a2.mp4")
        passed = {**delivered(first), "review": {"verdict": "pass"}}
        result = bound_from(
            rig,
            ledger_entry("toolu_1", shot_id="a", files=[passed], attempt=1),
            ledger_entry("toolu_2", shot_id="a", files=[delivered(second)], attempt=2),
        )

        assert (rig.shots()["a"]["attempt"], rig.shots()["a"]["file"]) == (1, "clips/a_a1.mp4")
        assert result.counts["ok"] == 1

    def test_of_two_passed_takes_the_one_the_ledger_keeps_counts_though_older(
        self, rig: Rig
    ) -> None:
        first, second = with_take(rig, "a_a1.mp4"), with_take(rig, "a_a2.mp4")
        passed = {"review": {"verdict": "pass"}}
        kept, newer = {**delivered(first), **passed, "kept": True}, {**delivered(second), **passed}
        result = bound_from(
            rig,
            ledger_entry("toolu_1", shot_id="a", files=[kept]),
            ledger_entry("toolu_2", shot_id="a", files=[newer], attempt=2),
        )

        assert (rig.shots()["a"]["attempt"], rig.shots()["a"]["file"]) == (1, "clips/a_a1.mp4")
        assert result.counts["ok"] == 1

    def test_a_crop_of_the_kept_take_binds_in_its_place_under_the_take_s_call(
        self, rig: Rig
    ) -> None:
        take = {
            **delivered(with_take(rig, "a_a1.mp4")),
            "review": {"verdict": "pass"},
            "kept": True,
        }
        crop = with_take(rig, "a_a1_crop.mp4")
        made = {**delivered(crop), "derived_from": {"sha256": take["sha256"], "how": "crop"}}

        result = bound_from(rig, ledger_entry("toolu_1", shot_id="a", files=[take, made]))

        shot_a = rig.shots()["a"]
        assert (shot_a["status"], shot_a["file"], shot_a["sha256"]) == (
            "ok",
            "clips/a_a1_crop.mp4",
            hash_of("a_a1_crop.mp4"),
        )
        assert cast("Doc", shot_a["generation"])["ledger_tool_use_id"] == "toolu_1"
        assert result.attention == ()

    def test_a_blocker_the_user_accepted_lets_the_take_through(self, rig: Rig) -> None:
        accepted = {**OPEN_BLOCKER, "disposition": "best_possible", "decided_by": "user"}
        held = {**delivered(with_take(rig)), "qc": [accepted]}

        bound_from(rig, ledger_entry(shot_id="a", files=[held]))

        assert rig.shots()["a"]["status"] == "ok"


class TestTheQcOfTheBoundTakeTravelsWithIt:
    def test_the_records_of_the_bound_bytes_come_first_as_the_ledger_wrote_them(
        self, rig: Rig
    ) -> None:
        accepted = {
            **OPEN_BLOCKER,
            "disposition": "best_possible",
            "decided_by": "user",
            "from_s": 1.5,
            "to_s": 2.0,
        }
        note = {**OPEN_BLOCKER, "code": "grain", "severity": "fyi", "category": "technical"}
        held = {**delivered(with_take(rig)), "qc": [accepted, note], "review": {"verdict": "pass"}}

        bound_from(rig, ledger_entry(shot_id="a", files=[held]))

        assert rig.shots()["a"]["qc"] == [accepted, note]
        assert rig.check_written() == []

    def test_a_record_without_its_required_members_is_weighed_but_not_carried(
        self, rig: Rig
    ) -> None:
        held = {**delivered(with_take(rig)), "qc": [{"code": "x", "severity": "fyi"}]}

        bound_from(rig, ledger_entry(shot_id="a", files=[held]))

        assert "qc" not in rig.shots()["a"]


class TestTakesNobodyJudged:
    def test_without_a_ledger_a_generated_take_is_refused_unless_the_user_accepts_it(
        self, rig: Rig
    ) -> None:
        with_take(rig)

        with pytest.raises(BindRefused, match="--accept-unjudged REASON"):
            rig.bind(skeleton=plan(own("a", 1, (0, 2))), accept_unjudged=None)
        assert not rig.out.exists()

    def test_an_accepted_take_carries_the_reason_as_the_users_decision(self, rig: Rig) -> None:
        with_take(rig)

        rig.bind(skeleton=plan(own("a", 1, (0, 2))), accept_unjudged="checked by eye")

        assert qc_of(rig, "a") == [unjudged_record("checked by eye")]
        assert (qc_of(rig, "a")[0]["decided_by"], rig.check_written()) == ("user", [])

    def test_footage_has_no_judge_to_wait_for(self, rig: Rig) -> None:
        with_take(rig, "s1.mp4")

        rig.bind(origin="footage", accept_unjudged=None)

        assert (rig.shots()["s1"]["status"], qc_of(rig, "s1")) == ("ok", [])


def take_entry(tool_use_id: str, path: Path, started_at: str = STAMP, **file: object) -> Doc:
    """A delivered call of shot a, whose export numbered it the first attempt of its home."""
    return ledger_entry(
        tool_use_id,
        shot_id="a",
        files=[{**delivered(path), **file}],
        attempt=1,
        started_at=started_at,
    )


class TestTakesFromSeveralLedgers:
    @pytest.mark.parametrize("newer_first", [False, True], ids=["older given first", "newer first"])
    def test_a_take_that_started_later_counts_after_the_earlier_one_however_given(
        self, rig: Rig, newer_first: bool
    ) -> None:
        first, second = with_take(rig, "a_old.mp4"), with_take(rig, "a_new.mp4")
        older = ledger_document([take_entry("toolu_1", first)])
        later = take_entry("toolu_2", second, started_at="2026-10-19T11:00:00Z")
        newer = ledger_document([later], ledger_id="ledger-2", created_at="2026-10-19T11:30:00Z")
        given = [newer, older] if newer_first else [older, newer]

        rig.bind(skeleton=plan(own("a", 1, (0, 2))), ledger=given, folder=False)

        shot_a = rig.shots()["a"]
        assert (shot_a["status"], shot_a["attempt"], shot_a["file"]) == (
            "ok",
            2,
            "clips/a_new.mp4",
        )
        assert rig.manifest()["sources"] == {"ledger_ids": ["ledger-1", "ledger-2"]}
        assert (qc_of(rig, "a"), rig.check_written()) == ([], [])

    def test_a_passed_review_in_the_earlier_ledger_outweighs_an_unreviewed_later_take(
        self, rig: Rig
    ) -> None:
        first, second = with_take(rig, "a_old.mp4"), with_take(rig, "a_new.mp4")
        older = ledger_document([take_entry("toolu_1", first, review={"verdict": "pass"})])
        newer = ledger_document([take_entry("toolu_2", second)], ledger_id="ledger-2")

        rig.bind(skeleton=plan(own("a", 1, (0, 2))), ledger=[older, newer], folder=False)

        assert (rig.shots()["a"]["attempt"], rig.shots()["a"]["file"]) == (1, "clips/a_old.mp4")

    def test_a_call_both_ledgers_hold_is_bound_once_and_its_repeat_listed(self, rig: Rig) -> None:
        call = take_entry("toolu_1", with_take(rig))

        result = rig.bind(
            skeleton=plan(own("a", 1, (0, 2))),
            ledger=[ledger_document([call]), ledger_document([call])],
            folder=False,
        )

        assert (rig.shots()["a"]["attempt"], rig.manifest()["sources"]) == (
            1,
            {"ledger_ids": ["ledger-1"]},
        )
        assert [(item.name, item.reason) for item in result.ignored] == [
            ("toolu_1 (fal-ai/test/video)", REPEAT)
        ]


class TestWhatNamesAShotThatHasNoFile:
    def test_a_file_named_for_such_a_shot_is_left_over_with_the_reason(self, rig: Rig) -> None:
        with_take(rig)
        rig.add("b.mp4", "b_a2.mp4")
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5)))

        result = rig.bind(skeleton=skeleton)

        reason = "shot 'b' plays a window of the take of shot 'a' and has no file of its own"
        assert [(item.name, item.reason) for item in result.ignored] == [
            ("b.mp4", reason),
            ("b_a2.mp4", reason),
        ]
        assert rig.shots()["b"]["file"] == "clips/a.mp4"

    def test_a_ledger_entry_for_such_a_shot_is_listed_and_binds_nothing(self, rig: Rig) -> None:
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5)))
        stray = ledger_entry(shot_id="b", files=[str(rig.clip("x.mp4"))])

        result = rig.bind(skeleton=skeleton, ledger=ledger_document([stray]), folder=False)

        assert rig.shots()["b"]["status"] == "planned"
        assert [(item.source, item.reason) for item in result.ignored] == [
            (
                "ledger",
                "is for shot 'b', which plays a window of the take of shot 'a' and makes no "
                "request of its own",
            )
        ]

    def test_a_file_the_skeleton_lists_for_such_a_shot_is_not_its_file(self, rig: Rig) -> None:
        with_take(rig)
        other = with_take(rig, "other.mp4")
        listed = reuse(
            "b", 2, "a", (3, 5), status="ok", file=str(other), sha256=hash_of("other.mp4")
        )
        skeleton = plan(own("a", 1, (0, 2)), listed)

        rig.bind(skeleton=skeleton)

        assert rig.shots()["b"]["file"] == "clips/a.mp4"
        assert rig.shots()["b"]["sha256"] == hash_of("a.mp4")

    def test_a_ledger_entry_for_the_shot_that_makes_the_take_serves_all_of_them(
        self, rig: Rig
    ) -> None:
        path = with_take(rig, "g1.mp4")
        data = path.read_bytes()
        delivered = {
            "path": str(path),
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        skeleton = plan(own("a", 1, (0, 2)), reuse("b", 2, "a", (3, 5)))
        entry = ledger_entry(shot_id="a", files=[delivered])

        result = rig.bind(skeleton=skeleton, ledger=ledger_document([entry]), folder=False)

        shots = rig.shots()
        assert [shots[name]["status"] for name in ("a", "b")] == ["ok", "ok"]
        assert cast("Doc", shots["b"]["generation"])["ledger_tool_use_id"] == "toolu_1"
        assert result.ignored == ()

    def test_names_of_such_shots_claim_no_file(self) -> None:
        names = NameBook.closed({"a": "generated"}, {}, {"b": "a"})

        assert names.claims("a_a2")[0].key == "a"
        assert names.claims("b") == ()
        assert names.claims("b_a2") == ()
        assert names.why_not("b_a2") == (
            "shot 'b' plays a window of the take of shot 'a' and has no file of its own"
        )
        assert names.why_not("c") == "names no shot or clip of the skeleton"


class TestASkeletonWithAWrongReferenceIsRefused:
    @pytest.mark.parametrize(
        ("shots", "code"),
        [
            ([own("a", 1, (0, 2)), reuse("b", 2, "zz", (0, 1))], "unknown_reference"),
            ([reuse("b", 1, "b", (0, 1))], "self_take"),
            (
                [
                    shot("f", 1, origin="footage", clip_id="cam", in_s=0, out_s=2),
                    reuse("b", 2, "f", (0, 1)),
                ],
                "take_from_not_generated",
            ),
            (
                [own("a", 1, (0, 2)), reuse("b", 2, "a", (0, 1)), reuse("c", 3, "b", (0, 1))],
                "take_from_reuse",
            ),
            ([shot("a", 1, planned_s=1, in_s=2, out_s=1)], "window_range_inverted"),
        ],
    )
    def test_the_skeleton_fails_the_checker_and_nothing_is_written(
        self, rig: Rig, shots: list[Doc], code: str
    ) -> None:
        with_take(rig)

        with pytest.raises(BindRefused) as raised:
            rig.bind(skeleton=plan(*shots))

        assert code in [finding.code for finding in raised.value.findings]
        assert not rig.out.exists()
        assert rig.prober.calls == []


@requires_ffmpeg
class TestRealTakes:
    @pytest.fixture
    def real(self, rig: Rig) -> Rig:
        rig.tools = replace(rig.tools, prober=MediaProber(), hasher=StreamingHasher())
        rig.clips.mkdir()
        return rig

    def bind(self, real: Rig, *shots: Doc) -> BindResult:
        return real.bind(skeleton=manifest(list(shots), width=64, height=36))

    def test_windows_of_a_real_take_are_placed_to_its_last_frame(self, real: Rig) -> None:
        make_clip(real.clips, ClipSpec(name="a.mp4", frames=48))

        result = self.bind(
            real,
            own("a", 1, (0, 1)),
            reuse("b", 2, "a", (1, 2)),
            reuse("c", 3, "a", (0.25, 0.75)),
        )

        shots = real.shots()
        assert [frames(shots[name]) for name in ("a", "b", "c")] == [(0, 24), (24, 48), (6, 18)]
        assert result.counts["ok"] == 3
        assert real.check_written() == []

    def test_a_window_one_frame_past_the_end_of_a_real_take_is_refused(self, real: Rig) -> None:
        make_clip(real.clips, ClipSpec(name="a.mp4", frames=48))

        self.bind(real, own("a", 1, (0, 1)), reuse("b", 2, "a", (1, 2.0417)))

        assert real.shots()["b"]["status"] == "refused"
        assert real.check_written() == []

    def test_a_real_take_at_30_fps_is_cut_where_the_conform_will_cut_it(self, real: Rig) -> None:
        make_clip(real.clips, ClipSpec(name="a.mp4", frames=60, rate="30"))
        skeleton = manifest(
            [own("a", 1, (0.25, 0.75)), reuse("b", 2, "a", (0.75, 1.25))],
            width=64,
            height=36,
            timeline_fps=30,
        )

        real.bind(skeleton=skeleton)

        shots = real.shots()
        assert (frames(shots["a"]), frames(shots["b"])) == ((8, 23), (23, 38))


class TestARedrawOfAShot:
    """A redraw is a request of its own, so the ledger counts its tries from 1, as the shot's."""

    def test_the_file_the_user_kept_binds_without_an_edit_of_the_ledger(self, rig: Rig) -> None:
        first, redrawn = with_take(rig, "a-t1.mp4"), with_take(rig, "a-redraw1-t1.mp4")
        kept = {**delivered(redrawn), "review": {"verdict": "pass"}, "kept": True}
        result = bound_from(
            rig,
            ledger_entry("toolu_1", shot_id="a", files=[delivered(first)], step_id="a", attempt=1),
            ledger_entry("toolu_2", shot_id="a", files=[kept], step_id="a-redraw1", attempt=1),
        )

        shot_a = rig.shots()["a"]
        assert (shot_a["status"], shot_a["attempt"], shot_a["file"]) == (
            "ok",
            2,
            "clips/a-redraw1-t1.mp4",
        )
        assert result.attention == ()

    def test_a_redraw_without_a_kept_file_still_counts_as_the_newer_attempt(self, rig: Rig) -> None:
        first, redrawn = with_take(rig, "a-t1.mp4"), with_take(rig, "a-redraw1-t1.mp4")
        bound_from(
            rig,
            ledger_entry("toolu_1", shot_id="a", files=[delivered(first)], step_id="a", attempt=1),
            ledger_entry(
                "toolu_2", shot_id="a", files=[delivered(redrawn)], step_id="a-redraw1", attempt=1
            ),
        )

        assert rig.shots()["a"]["file"] == "clips/a-redraw1-t1.mp4"
