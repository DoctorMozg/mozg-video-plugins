"""The report `dvr-conform apply` leaves, and the write that never overwrites."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import IO, Any

import pytest
from dvrkit.cli_io import json_text
from dvrkit.conform_report import (
    REPORT_VERSION,
    UNTESTED,
    ConformReport,
    Counts,
    ItemRef,
    PlanRef,
    TimelineRef,
    write_new_file,
)
from dvrkit.manifest_checks import Finding
from dvrkit.track_items import ItemKey

COUNTS = Counts(
    pictures=4,
    gaps=1,
    inserts=0,
    inserts_left_out=0,
    stems=2,
    captions=1,
    markers_placed=1,
    markers_refused=0,
)
TIMELINE = TimelineRef("dvr r1 conform", None, 86400, 24, 1920, 1080)
REPORT = ConformReport(
    created_at="2027-01-15T08:00:00Z",
    status="built",
    plan=PlanRef("/work/plan.json", "a" * 64),
    project="harbour",
    run="r1",
    bin="dvr r1",
    timeline=TIMELINE,
    counts=COUNTS,
)
KEYS = [
    "conform_report_version",
    "created_at",
    "status",
    "plan",
    "project",
    "run",
    "bin",
    "timeline",
    "counts",
    "items",
    "findings",
    "untested",
]


class RefusingHandle:
    """A file opened for writing whose write fails, as a full disk does."""

    def __init__(self, real: IO[Any], path: Path, before: Callable[[Path], None]) -> None:
        self._real = real
        self._path = path
        self._before = before

    def write(self, data: bytes) -> int:
        self._before(self._path)
        raise OSError(28, "No space left on device")

    def __enter__(self) -> RefusingHandle:
        return self

    def __exit__(self, *exc: object) -> None:
        self._real.close()


INSERT = ItemRef(ItemKey("video", 2, 24, "i01"), "insert", "a1b2")
LANE = ItemRef(ItemKey("audio", 3, 24, "i01"), "lane", None)


def occupy(target: Path, kind: str) -> None:
    """Puts something of this kind where a report is to be written."""
    if kind == "file":
        target.write_text("mine")
    elif kind == "folder":
        target.mkdir()
    elif kind == "symlink":
        (target.parent / "elsewhere").write_text("mine")
        target.symlink_to("elsewhere")
    else:
        target.symlink_to("elsewhere")


def altered(value: Any, **changes: object) -> object:  # noqa: ANN401
    """The same value with fields set to what their types do not allow."""
    return replace(value, **changes)


class TestWriteNewFile:
    def test_the_text_is_written_as_utf_8(self, tmp_path: Path) -> None:
        target = tmp_path / "report.json"
        write_new_file(target, "кадр\n")
        assert target.read_bytes() == "кадр\n".encode()

    @pytest.mark.parametrize("kind", ["file", "folder", "symlink", "dangling"])
    def test_whatever_is_at_the_path_stays_and_nothing_new_appears(
        self, tmp_path: Path, kind: str
    ) -> None:
        target = tmp_path / "report.json"
        occupy(target, kind)
        before = sorted(os.listdir(tmp_path))

        with pytest.raises(FileExistsError):
            write_new_file(target, "new")

        assert sorted(os.listdir(tmp_path)) == before
        assert os.path.lexists(target)

    def test_an_existing_file_keeps_its_content(self, tmp_path: Path) -> None:
        target = tmp_path / "report.json"
        occupy(target, "file")
        with pytest.raises(FileExistsError):
            write_new_file(target, "new")
        assert target.read_text() == "mine"

    def test_a_folder_that_is_not_there_is_an_error_and_not_made(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            write_new_file(tmp_path / "missing" / "report.json", "x")
        assert not (tmp_path / "missing").exists()

    @pytest.mark.parametrize("before", [lambda path: None, Path.unlink], ids=["stays", "vanishes"])
    def test_a_write_that_fails_leaves_no_partial_file_and_raises_its_own_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, before: Callable[[Path], None]
    ) -> None:
        target = tmp_path / "report.json"
        real_open = Path.open
        monkeypatch.setattr(
            Path, "open", lambda self, mode="r": RefusingHandle(real_open(self, mode), self, before)
        )

        with pytest.raises(OSError, match="No space left"):
            write_new_file(target, "x")

        assert not target.exists()

    @pytest.mark.parametrize(
        ("path", "text", "message"),
        [
            ("report.json", "x", r"path must be a Path, got 'report.json'"),
            (Path("report.json"), b"x", "text must be a str, got a bytes"),
        ],
    )
    def test_a_path_or_a_text_of_the_wrong_kind_is_refused(
        self, path: object, text: object, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            write_new_file(path, text)  # type: ignore[arg-type]


class TestValues:
    @pytest.mark.parametrize(
        ("make", "message"),
        [
            (lambda: PlanRef(" ", "a" * 64), "path must be a non-empty text"),
            (lambda: PlanRef("/p", ""), "sha256 must be a non-empty text"),
            (lambda: altered(TIMELINE, name=""), "name must be a non-empty text"),
            (lambda: altered(TIMELINE, parked_as=" "), "parked_as must be a non-empty text"),
            (lambda: altered(TIMELINE, start_frame=-1), "start_frame must be a whole number"),
            (lambda: altered(TIMELINE, fps=24.5), "fps must be a whole number"),
            (lambda: altered(TIMELINE, width=-1), "width must be a whole number"),
            (lambda: altered(TIMELINE, height=True), "height must be a whole number"),
            (lambda: altered(COUNTS, pictures=-1), "pictures must be a whole number"),
            (lambda: altered(COUNTS, inserts=-1), "inserts must be a whole number"),
            (lambda: altered(COUNTS, inserts_left_out=0.5), "inserts_left_out must be a whole"),
            (lambda: altered(COUNTS, markers_refused=1.5), "markers_refused must be a whole"),
            (lambda: altered(REPORT, status="done"), "status must be one of built, failed"),
            (lambda: altered(REPORT, created_at=""), "created_at must be a non-empty text"),
            (lambda: altered(REPORT, project=" "), "project must be a non-empty text"),
            (lambda: altered(REPORT, run=""), "run must be a non-empty text"),
            (lambda: altered(REPORT, bin=""), "bin must be a non-empty text"),
            (lambda: altered(REPORT, findings=("fail",)), "findings must all be Finding"),
            (lambda: altered(INSERT, key="V2@24:i01"), "key must be an ItemKey, got 'V2@24:i01'"),
            (lambda: altered(INSERT, role="title"), "role must be one of picture, insert, sound"),
            (lambda: altered(INSERT, resolve_id=""), "resolve_id must be a non-empty text"),
            (lambda: altered(REPORT, items=("V2@24:i01",)), "items must all be ItemRef"),
            (
                lambda: altered(REPORT, items=(INSERT, replace(INSERT, role="picture"))),
                "items must not name one place twice",
            ),
        ],
    )
    def test_a_value_that_is_not_right_is_refused_when_made(
        self, make: Callable[[], object], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            make()

    def test_a_timeline_may_lack_its_start_and_a_name_it_was_parked_under(self) -> None:
        shown = replace(TIMELINE, start_frame=None, parked_as="dvr r1 conform (failed 101500)")
        assert (shown.start_frame, shown.parked_as) == (None, "dvr r1 conform (failed 101500)")

    def test_items_given_as_a_list_are_kept_as_a_tuple(self) -> None:
        assert replace(REPORT, items=[INSERT, LANE]).items == (INSERT, LANE)  # type: ignore[arg-type]

    def test_findings_given_as_a_list_are_kept_as_a_tuple(self) -> None:
        finding = Finding("warn", "marker_refused", "/markers/0", "refused")
        assert replace(REPORT, findings=[finding]).findings == (finding,)  # type: ignore[arg-type]

    def test_failed_follows_the_status(self) -> None:
        assert (REPORT.failed, replace(REPORT, status="failed").failed) == (False, True)


class TestJson:
    def test_the_keys_come_in_the_order_the_format_lists_them(self) -> None:
        assert list(REPORT.as_dict()) == KEYS

    def test_every_field_lands_under_its_own_key(self) -> None:
        assert REPORT.as_dict() == {
            "conform_report_version": 3,
            "created_at": "2027-01-15T08:00:00Z",
            "status": "built",
            "plan": {"path": "/work/plan.json", "sha256": "a" * 64},
            "project": "harbour",
            "run": "r1",
            "bin": "dvr r1",
            "timeline": {
                "name": "dvr r1 conform",
                "parked_as": None,
                "start_frame": 86400,
                "fps": 24,
                "width": 1920,
                "height": 1080,
            },
            "counts": {
                "pictures": 4,
                "gaps": 1,
                "inserts": 0,
                "inserts_left_out": 0,
                "stems": 2,
                "captions": 1,
                "markers_placed": 1,
                "markers_refused": 0,
            },
            "items": {},
            "findings": [],
            "untested": list(UNTESTED),
        }

    @pytest.mark.parametrize("status", ["built", "failed"])
    def test_the_status_is_the_one_the_report_has(self, status: str) -> None:
        assert replace(REPORT, status=status).as_dict()["status"] == status  # type: ignore[arg-type]

    def test_the_report_carries_the_version_and_what_was_never_tried_live(self) -> None:
        document = REPORT.as_dict()
        assert document["conform_report_version"] == REPORT_VERSION == 3
        assert document["untested"] == list(UNTESTED)

    @pytest.mark.parametrize(
        "call", ["AddTrack", "SetClipEnabled", "AddTransition", "GetUniqueId", "AddMarker"]
    )
    def test_each_call_the_conform_makes_without_a_live_run_is_named(self, call: str) -> None:
        assert call in " ".join(UNTESTED)

    @pytest.mark.parametrize(
        "measured", ["timeline-append-audio-range-unit", "timeline-append-video-sound-range"]
    )
    def test_a_range_unit_the_sandbox_measured_is_no_longer_listed(self, measured: str) -> None:
        assert measured not in " ".join(UNTESTED)

    def test_the_text_reads_back_as_the_same_values(self) -> None:
        finding = Finding("fail", "picture_missing", "/segments/1", "shot b is not on V1")
        report = replace(REPORT, status="failed", findings=(finding,))
        document = json.loads(report.to_json())
        assert document["findings"] == [
            {
                "level": "fail",
                "code": "picture_missing",
                "path": "/segments/1",
                "message": "shot b is not on V1",
            }
        ]
        assert document["timeline"]["start_frame"] == 86400
        assert document["counts"]["markers_placed"] == 1

    def test_each_item_lands_under_its_label_with_its_place_role_and_hint(self) -> None:
        document = json.loads(replace(REPORT, items=(INSERT, LANE)).to_json())

        assert document["items"] == {
            "V2@24:i01": {
                "kind": "video",
                "track": 2,
                "start_frame": 24,
                "owner": "i01",
                "role": "insert",
                "resolve_id": "a1b2",
            },
            "A3@24:i01": {
                "kind": "audio",
                "track": 3,
                "start_frame": 24,
                "owner": "i01",
                "role": "lane",
                "resolve_id": None,
            },
        }

    def test_a_run_that_made_no_timeline_says_null(self) -> None:
        assert json.loads(replace(REPORT, timeline=None).to_json())["timeline"] is None

    def test_the_text_is_the_shared_json_form_with_the_keys_in_report_order(self) -> None:
        text = REPORT.to_json()

        assert text == json_text(REPORT.as_dict())
        assert text.endswith("}\n")
        assert list(json.loads(text)) == KEYS

    def test_a_name_in_any_script_stays_readable_in_the_text(self) -> None:
        assert "кадр" in replace(REPORT, project="кадр").to_json()


class TestDescribe:
    def test_a_clean_run_says_what_was_built_and_how_much(self) -> None:
        assert REPORT.describe() == (
            "dvr-conform apply: built\n"
            "timeline 'dvr r1 conform': 1920x1080 at 24 fps, starting at frame 86400\n"
            "placed: 4 pictures, 1 gaps, 2 stems, 1 captions, 1 markers (0 refused)\n"
        )

    def test_inserts_are_counted_in_the_line_only_when_there_are_some(self) -> None:
        counts = replace(COUNTS, inserts=3, inserts_left_out=1)

        line = replace(REPORT, counts=counts).describe().splitlines()[-1]

        assert line == (
            "placed: 4 pictures, 1 gaps, 3 inserts (1 left out), 2 stems, 1 captions, "
            "1 markers (0 refused)"
        )

    def test_an_insert_left_out_is_counted_though_none_was_placed(self) -> None:
        counts = replace(COUNTS, inserts=0, inserts_left_out=2)

        line = replace(REPORT, counts=counts).describe().splitlines()[-1]

        assert "0 inserts (2 left out)" in line

    def test_a_parked_timeline_is_shown_under_its_new_name(self) -> None:
        parked = replace(TIMELINE, parked_as="dvr r1 conform (failed 101500)")
        text = replace(REPORT, status="failed", timeline=parked).describe()
        assert "timeline 'dvr r1 conform (failed 101500)'" in text.splitlines()[1]

    def test_a_timeline_whose_start_was_never_read_shows_no_start(self) -> None:
        text = replace(REPORT, timeline=replace(TIMELINE, start_frame=None)).describe()
        assert text.splitlines()[1] == "timeline 'dvr r1 conform': 1920x1080 at 24 fps"

    def test_a_run_without_a_timeline_has_no_timeline_line(self) -> None:
        lines = replace(REPORT, timeline=None).describe().splitlines()
        assert [line.split(":")[0] for line in lines] == ["dvr-conform apply", "placed"]

    @pytest.mark.parametrize(("path", "shown"), [("/segments/1", "/segments/1"), ("", "<plan>")])
    def test_each_finding_is_a_line_with_its_place_in_the_plan(self, path: str, shown: str) -> None:
        finding = Finding("fail", "picture_missing", path, "shot b is missing")
        lines = replace(REPORT, findings=(finding,)).describe().splitlines()
        assert lines[-1] == f"fail picture_missing {shown}: shot b is missing"

    def test_a_very_long_name_is_cut(self) -> None:
        long_name = replace(TIMELINE, name="n" * 1000)
        line = replace(REPORT, timeline=long_name).describe().splitlines()[1]
        assert len(line) < 400
        assert "…" in line
