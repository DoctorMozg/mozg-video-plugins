"""What the export adds to a take from beside it, and which take of each shot it keeps."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fal_motion_docs import event, scan_of
from fal_qc_docs import lay, record_of, verdict
from falkit.estimate_render import JsonObject
from falkit.judge_motion_file import write_motion
from falkit.judge_scan import ScanEvent
from falkit.judge_take_scan import TakeScan
from falkit.ledger_export import mark_kept
from falkit.ledger_export_observed import TakeFactsBuilder
from falkit.metrics_file import Method, metrics_path, record_metrics

SHA = "a" * 64
OTHER_SHA = "b" * 64
LENGTH = 2.5
# An end state as `judge record` keeps it: the frame it was read from goes with it.
ON_THE_JOIN: JsonObject = {
    "at_s": 2.458,
    "from": "join",
    "join": "j1",
    "ref": "E1",
    "frame": 60,
    "subjects": [{"name": "fisherman", "holds": {"left": "nothing", "right": "rope"}}],
    "light": "low sun from the left",
}
AT_THE_END: JsonObject = {"at_s": 2.5, "from": "last_frame", "ref": "L", "frame": 60}
OPEN_ISSUE: JsonObject = {
    "code": "cup",
    "severity": "issue",
    "disposition": "open",
    "from_s": 0.5,
    "to_s": 0.75,
}


@pytest.fixture
def take(tmp_path: Path) -> Path:
    path = tmp_path / "s02.mp4"
    path.write_bytes(b"take")
    return path


def scanned(*events: ScanEvent, version: int = 2) -> TakeScan:
    """60 frames at 24 fps, by a scan of this version; 2 looks for impact onsets."""
    return replace(scan_of(60, *events), scan_version=version)


def facts(
    take: Path, *qc: JsonObject, rows: tuple[object, ...] = (), voice_pinned: bool = False
) -> JsonObject:
    builder = TakeFactsBuilder(rows)  # type: ignore[arg-type]
    return builder.facts(take.name, SHA, str(take.parent), list(qc), voice_pinned)


def stretch(start: float, end: float, source: str) -> JsonObject:
    return {"from_s": start, "to_s": end, "source": source}


class TestImpactOnsets:
    def test_each_onset_the_scan_found_is_exported_at_its_first_frame(self, take: Path) -> None:
        write_motion(take, SHA, scanned(event("impact", 20), event("impact", 41)))

        assert facts(take)["impacts"] == [{"at_s": 0.792}, {"at_s": 1.667}]

    def test_a_scan_that_looked_and_found_none_says_so(self, take: Path) -> None:
        write_motion(take, SHA, scanned())

        assert facts(take)["impacts"] == []

    def test_a_scan_made_before_onsets_were_looked_for_proves_nothing(self, take: Path) -> None:
        write_motion(take, SHA, scanned(version=1))

        assert "impacts" not in facts(take)

    def test_a_scan_of_other_bytes_adds_nothing(self, take: Path) -> None:
        write_motion(take, OTHER_SHA, scanned(event("impact", 20)))

        assert facts(take) == {}

    def test_a_take_with_nothing_beside_it_gets_nothing(self, take: Path) -> None:
        assert facts(take) == {}


class TestEndStates:
    def test_they_are_exported_as_the_contract_holds_them_in_time_order(self, take: Path) -> None:
        lay(take, record_of("pass", sha256=SHA) | {"observed": [ON_THE_JOIN, AT_THE_END]})

        assert facts(take)["observed"] == [
            {
                "at_s": 2.458,
                "subjects": [{"name": "fisherman", "holds": {"left": "nothing", "right": "rope"}}],
                "light": "low sun from the left",
            },
            {"at_s": 2.5},
        ]

    def test_a_record_of_other_bytes_says_nothing_of_them(self, take: Path) -> None:
        lay(take, record_of("pass", sha256=OTHER_SHA) | {"observed": [AT_THE_END]})

        assert "observed" not in facts(take)

    def test_a_record_that_described_none_leaves_them_out(self, take: Path) -> None:
        lay(take, record_of("pass", sha256=SHA))

        assert "observed" not in facts(take)


class TestUsableStretches:
    def test_without_a_judge_record_the_scan_sets_them(self, take: Path) -> None:
        write_motion(take, SHA, scanned(event("flash", 33)))

        assert facts(take)["usable"] == [
            stretch(0.0, 1.333, "scan"),
            stretch(1.375, LENGTH, "scan"),
        ]

    def test_a_bad_start_cuts_the_head_of_a_take_with_its_own_sound(self, take: Path) -> None:
        write_motion(take, SHA, scanned(event("bad_start", 1, 8)))

        assert facts(take)["usable"] == [stretch(0.333, LENGTH, "scan")]

    def test_a_take_pinned_to_a_voice_is_usable_from_its_first_frame(self, take: Path) -> None:
        write_motion(take, SHA, scanned(event("bad_start", 1, 8)))

        assert facts(take, voice_pinned=True)["usable"] == [stretch(0.0, LENGTH, "scan")]

    def test_a_stretch_the_user_chose_beats_the_voice_pin(self, take: Path) -> None:
        write_motion(take, SHA, scanned(event("bad_start", 1, 8)))
        chose = verdict(1.0, "user", sha256=SHA, usable=[{"from_s": 0.5, "to_s": 2.0}])

        assert facts(take, rows=(chose,), voice_pinned=True)["usable"] == [
            stretch(0.5, 2.0, "user")
        ]

    def test_an_open_finding_and_the_scans_events_are_both_left_out(self, take: Path) -> None:
        write_motion(take, SHA, scanned(event("flash", 33)))
        lay(take, record_of("flag", sha256=SHA))

        assert facts(take, OPEN_ISSUE)["usable"] == [
            stretch(0.0, 0.25, "judge"),
            stretch(1.0, 1.333, "judge"),
            stretch(1.375, LENGTH, "judge"),
        ]

    @pytest.mark.parametrize(
        ("severity", "disposition"),
        [("issue", "will_fix"), ("blocker", "open"), ("blocker", "will_fix")],
    )
    def test_a_finding_nobody_accepted_spoils_its_stretch(
        self, take: Path, severity: str, disposition: str
    ) -> None:
        write_motion(take, SHA, scanned())
        lay(take, record_of("flag", sha256=SHA))
        finding = OPEN_ISSUE | {"severity": severity, "disposition": disposition}

        assert facts(take, finding)["usable"] == [
            stretch(0.0, 0.25, "judge"),
            stretch(1.0, LENGTH, "judge"),
        ]

    @pytest.mark.parametrize(
        ("severity", "disposition"),
        [("fyi", "open"), ("issue", "best_possible"), ("blocker", "creative_intent")],
    )
    def test_a_note_or_an_accepted_finding_spoils_nothing(
        self, take: Path, severity: str, disposition: str
    ) -> None:
        write_motion(take, SHA, scanned())
        lay(take, record_of("flag", sha256=SHA))
        finding = OPEN_ISSUE | {"severity": severity, "disposition": disposition}

        assert facts(take, finding)["usable"] == [stretch(0.0, LENGTH, "judge")]

    def test_a_finding_the_judge_could_not_place_leaves_no_stretch(self, take: Path) -> None:
        write_motion(take, SHA, scanned())
        lay(take, record_of("flag", sha256=SHA))
        unplaced = {
            key: value for key, value in OPEN_ISSUE.items() if key not in ("from_s", "to_s")
        }

        assert facts(take, unplaced)["usable"] == []

    def test_the_users_stretch_wins_over_the_judge_and_the_scan(self, take: Path) -> None:
        write_motion(take, SHA, scanned(event("flash", 33)))
        lay(take, record_of("flag", sha256=SHA))
        chose = verdict(1.0, "user", sha256=SHA, usable=[{"from_s": 1.5, "to_s": 2.5}])

        assert facts(take, OPEN_ISSUE, rows=(chose,))["usable"] == [stretch(1.5, 2.5, "user")]

    def test_the_users_stretch_needs_no_scan(self, take: Path) -> None:
        chose = verdict(1.0, "user", sha256=SHA, usable=[{"from_s": 0.0, "to_s": 1.0}])

        assert facts(take, rows=(chose,)) == {"usable": [stretch(0.0, 1.0, "user")]}

    def test_a_verdict_on_other_bytes_chooses_nothing(self, take: Path) -> None:
        write_motion(take, SHA, scanned())
        chose = verdict(1.0, "user", sha256=OTHER_SHA, usable=[{"from_s": 1.5, "to_s": 2.5}])

        assert facts(take, rows=(chose,))["usable"] == [stretch(0.0, LENGTH, "scan")]


def clip(name: str, review: str | None = None, *qc: JsonObject, plays: bool = True) -> JsonObject:
    """A fetched file as the export writes it: a take, or a still where it does not play."""
    probe = {"duration_s": 4.0, "video_codec": "h264"} if plays else {"width": 720, "height": 1280}
    file: JsonObject = {"name": name, "probe": probe}
    if review is not None:
        file["review"] = {"verdict": review, "reason": "the cup floats"}
    if qc:
        file["qc"] = list(qc)
    return file


def call(shot: str | None, *files: JsonObject, state: str = "verified") -> JsonObject:
    return {
        "state": state,
        "links": {} if shot is None else {"shot_id": shot},
        "files": list(files),
    }


def kept(entries: list[JsonObject]) -> list[object]:
    return [
        file["name"]
        for entry in entries
        for file in entry["files"]  # type: ignore[attr-defined]
        if file.get("kept")
    ]


def finding(severity: str, disposition: str) -> JsonObject:
    return {"code": "cup", "severity": severity, "disposition": disposition}


class TestMeasuredWindow:
    def keep_window(self, take: Path, start: float, end: float) -> None:
        window = {"window": {"from_s": start, "to_s": end}}
        record_metrics(take, SHA, {"window": window}, [Method("falkit-window", "start-1")])

    def test_the_window_cuts_the_scans_stretch_down_and_names_its_source(self, take: Path) -> None:
        write_motion(take, SHA, scanned())
        self.keep_window(take, 0.5, 2.0)

        assert facts(take)["usable"] == [stretch(0.5, 2.0, "measure")]

    def test_a_window_with_no_scan_beside_the_take_is_the_stretch_alone(self, take: Path) -> None:
        self.keep_window(take, 0.5, 2.0)

        assert facts(take)["usable"] == [stretch(0.5, 2.0, "measure")]

    def test_a_window_inside_a_fault_of_the_judge_leaves_nothing_usable(self, take: Path) -> None:
        write_motion(take, SHA, scanned())
        lay(take, record_of("flag", sha256=SHA))
        self.keep_window(take, 0.5, 0.7)

        assert facts(take, OPEN_ISSUE)["usable"] == []

    def test_the_users_stretch_still_wins_over_the_window(self, take: Path) -> None:
        write_motion(take, SHA, scanned())
        self.keep_window(take, 0.5, 2.0)
        chose = verdict(1.0, "user", sha256=SHA, usable=[{"from_s": 1.5, "to_s": 2.5}])

        assert facts(take, rows=(chose,))["usable"] == [stretch(1.5, 2.5, "user")]

    def test_a_take_where_the_measure_found_nothing_keeps_the_scans_stretch(
        self, take: Path
    ) -> None:
        write_motion(take, SHA, scanned())
        record_metrics(take, SHA, {"window": {}}, [Method("falkit-window", "start-1")])

        assert facts(take)["usable"] == [stretch(0.0, LENGTH, "scan")]

    def test_a_window_that_ends_before_it_starts_is_not_believed(self, take: Path) -> None:
        write_motion(take, SHA, scanned())
        self.keep_window(take, 2.0, 1.0)

        assert facts(take)["usable"] == [stretch(0.0, LENGTH, "scan")]


class TestMeasures:
    def test_the_measures_of_these_bytes_are_exported_as_kept(self, take: Path) -> None:
        faces: list[object] = [{"person": "The fisherman", "readable": False}]
        record_metrics(take, SHA, {"faces": faces}, [Method("yunet", "2026may")])

        assert facts(take)["metrics"] == {
            "faces": faces,
            "method": [{"name": "yunet", "version": "2026may"}],
        }

    def test_measures_of_other_bytes_add_nothing(self, take: Path) -> None:
        record_metrics(take, OTHER_SHA, {"faces": []}, [Method("yunet", "2026may")])

        assert "metrics" not in facts(take)

    def test_a_damaged_metrics_file_leaves_them_out_and_the_rest_stands(
        self, take: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        write_motion(take, SHA, scanned(event("impact", 20)))
        metrics_path(take).write_text("{", encoding="utf-8")

        found = facts(take)

        assert "metrics" not in found
        assert found["impacts"] == [{"at_s": 0.792}]
        assert "the measures beside" in caplog.text


class TestTheKeptTake:
    def test_the_newest_that_passed_its_review_wins_over_newer_unreviewed_ones(self) -> None:
        entries = [call("s02", clip("t1", "pass")), call("s02", clip("t2"))]

        assert (mark_kept(entries), kept(entries)) == (1, ["t1"])

    def test_a_passed_redraw_of_the_shot_is_kept_over_the_passed_root_take(self) -> None:
        entries = [call("s01", clip("root-t2", "pass")), call("s01", clip("redraw2-t1", "pass"))]

        assert (mark_kept(entries), kept(entries)) == (1, ["redraw2-t1"])

    def test_with_none_passed_the_newest_that_plays_is_kept(self) -> None:
        entries = [call("s02", clip("t1")), call("s02", clip("t2"))]

        assert (mark_kept(entries), kept(entries)) == (1, ["t2"])

    @pytest.mark.parametrize(
        "newest",
        [
            clip("t2", "redo"),
            clip("t2", None, finding("blocker", "open")),
            clip("t2", None, finding("blocker", "will_fix")),
            clip("t2", plays=False),
        ],
        ids=["sent back", "open blocker", "blocker to fix", "a still"],
    )
    def test_a_take_that_is_held_or_does_not_play_is_passed_over(self, newest: JsonObject) -> None:
        entries = [call("s02", clip("t1")), call("s02", newest)]

        mark_kept(entries)

        assert kept(entries) == ["t1"]

    @pytest.mark.parametrize(
        "accepted",
        [
            finding("blocker", "best_possible"),
            finding("blocker", "creative_intent"),
            finding("issue", "will_fix"),
            finding("issue", "open"),
        ],
        ids=["blocker best possible", "blocker as meant", "issue to fix", "open issue"],
    )
    def test_an_accepted_blocker_or_an_issue_holds_nothing_back(self, accepted: JsonObject) -> None:
        entries = [call("s02", clip("t1")), call("s02", clip("t2", None, accepted))]

        mark_kept(entries)

        assert kept(entries) == ["t2"]

    @pytest.mark.parametrize("state", ["fetched", "verified"])
    def test_a_call_whose_files_arrived_counts(self, state: str) -> None:
        entries = [call("s02", clip("t1")), call("s02", clip("t2"), state=state)]

        mark_kept(entries)

        assert kept(entries) == ["t2"]

    def test_a_call_that_did_not_deliver_counts_for_nothing(self) -> None:
        entries = [call("s02", clip("t1")), call("s02", clip("t2"), state="failed")]

        mark_kept(entries)

        assert kept(entries) == ["t1"]

    def test_each_shot_keeps_one_take_of_its_own(self) -> None:
        entries = [call("s01", clip("a1")), call("s02", clip("b1")), call("s02", clip("b2"))]

        assert mark_kept(entries) == 2
        assert kept(entries) == ["a1", "b2"]

    def test_a_call_tied_to_no_shot_keeps_nothing(self) -> None:
        entries = [call(None, clip("plate"))]

        assert (mark_kept(entries), kept(entries)) == (0, [])

    def test_a_shot_with_no_take_to_keep_is_not_counted(self) -> None:
        entries = [call("s02", clip("t1", "redo"))]

        assert (mark_kept(entries), kept(entries)) == (0, [])
