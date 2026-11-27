"""A plan made with a prepare report: which items it takes, and when it refuses the report."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, NoReturn, cast

import pytest
from conform_docs import (
    Rig,
    clip_of,
    finding_of,
    findings_with,
    reasons,
    report_item,
    segment_of,
    sound_of,
)
from dvrkit import conform_inputs
from dvrkit.conform_model import ConformPlan
from dvrkit.conform_plan import PlanOptions, PlanRefused
from dvrkit.conform_values import PreparedRef
from manifest_docs import Doc, fake_sha256, manifest


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def plan_with(
    rig: Rig, shots: list[Doc], items: list[Doc], stems: list[Doc] | None = None
) -> ConformPlan:
    return rig.plan_with_report(manifest(shots, stems or []), items)


class TestItemsOfTheReport:
    def test_a_prepared_item_replaces_the_file_of_the_manifest(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1", clip=clip_of(98, codec="aac"))
        item = rig.prepared("shot", entry, clip=clip_of(97))
        plan = plan_with(rig, [entry], [item])
        assert reasons(plan) == {"s1": None}
        assert plan.media[0].path == item["prepared"]
        assert plan.media[0].sha256 == item["prepared_sha256"]
        assert plan.media[0].audio_codec == "pcm_s24le"
        assert not plan.blocked

    def test_the_report_is_recorded_by_path_and_hash(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        target = rig.write_manifest(manifest([entry]))
        report = rig.write_report([rig.prepared("shot", entry)], target)
        plan = rig.planner.plan(target, PlanOptions(prepared=report))
        assert plan.prepared == PreparedRef(str(report), rig.hasher(report))

    def test_an_unchanged_item_points_at_the_original(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        item = report_item(
            "shot",
            "s1",
            status="unchanged",
            source_sha256=entry["sha256"],
            prepared=str(rig.path("s1.mov")),
            prepared_sha256=entry["sha256"],
        )
        plan = plan_with(rig, [entry], [item])
        assert plan.media[0].path == str(rig.path("s1.mov"))

    def test_a_shot_the_report_lacks_is_a_gap(self, rig: Rig) -> None:
        listed, left_out = rig.ok_shot("s1", 1), rig.ok_shot("s2", 2)
        plan = plan_with(rig, [listed, left_out], [rig.prepared("shot", listed)])
        assert reasons(plan) == {"s1": None, "s2": "not_in_report"}
        assert "the prepare report has no shot 's2'" in finding_of(plan, "not_in_report").message

    @pytest.mark.parametrize("status", ["refused", "failed"])
    def test_a_refused_or_failed_item_is_a_gap_with_the_reports_reason(
        self, rig: Rig, status: str
    ) -> None:
        entry = rig.ok_shot("s1")
        item = report_item("shot", "s1", status=status, reason="10-bit HEVC cannot be turned")
        plan = plan_with(rig, [entry], [item])
        assert reasons(plan) == {"s1": "prepare_failed"}
        message = finding_of(plan, "prepare_failed").message
        assert f"dvr-prepare {status} it: 10-bit HEVC cannot be turned" in message

    def test_the_first_finding_of_the_item_is_the_reason_when_it_gives_none(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        findings = [{"level": "fail", "code": "disk_full", "message": "no room for the copy"}]
        item = report_item("shot", "s1", status="failed", findings=findings)
        plan = plan_with(rig, [entry], [item])
        assert "no room for the copy" in finding_of(plan, "prepare_failed").message

    @pytest.mark.parametrize(
        ("fields", "reason"),
        [
            ({}, "the report gives no reason"),
            ({"reason": "  ", "findings": [{"message": "second"}]}, "second"),
            ({"findings": [3, {"code": "x"}, {"message": " "}, {"message": "fourth"}]}, "fourth"),
            ({"findings": "none"}, "the report gives no reason"),
            ({"findings": [{"message": 5}]}, "the report gives no reason"),
        ],
    )
    def test_the_reason_of_an_item_is_the_first_thing_it_says(
        self, rig: Rig, fields: dict[str, Any], reason: str
    ) -> None:
        item = report_item("shot", "s1", status="refused", **fields)
        plan = plan_with(rig, [rig.ok_shot("s1")], [item])
        assert f"(dvr-prepare refused it: {reason})" in finding_of(plan, "prepare_failed").message

    def test_a_source_that_is_not_the_one_the_manifest_names_is_a_gap(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        item = rig.prepared("shot", entry, source_sha256=fake_sha256("c"))
        plan = plan_with(rig, [entry], [item])
        assert reasons(plan) == {"s1": "source_changed"}
        message = finding_of(plan, "source_changed").message
        assert f"read a file with sha256 {'c' * 12}" in message
        assert f"manifest names sha256 {str(entry['sha256'])[:12]}" in message

    def test_a_report_that_does_not_say_what_it_read_is_a_changed_source(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        item = rig.prepared("shot", entry, source_sha256=None)
        plan = plan_with(rig, [entry], [item])
        assert reasons(plan) == {"s1": "source_changed"}
        assert "read a file with no sha256" in finding_of(plan, "source_changed").message

    def test_a_prepared_file_that_changed_since_is_a_gap(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        item = rig.prepared("shot", entry, prepared_sha256=fake_sha256("d"))
        plan = plan_with(rig, [entry], [item])
        assert reasons(plan) == {"s1": "hash_changed"}

    def test_a_prepared_file_that_is_gone_is_unreadable(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        item = rig.prepared("shot", entry, prepared=str(rig.path("prepared/gone.mov")))
        plan = plan_with(rig, [entry], [item])
        assert reasons(plan) == {"s1": "file_unreadable"}

    def test_the_gate_judges_the_prepared_file_and_not_the_original(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        item = rig.prepared("shot", entry, clip=clip_of(98))
        plan = plan_with(rig, [entry], [item])
        assert reasons(plan) == {"s1": "frames_off_plan"}

    def test_a_shot_without_a_file_is_a_gap_for_want_of_one_before_the_report_is_asked(
        self, rig: Rig
    ) -> None:
        title = {
            "shot_id": "t1",
            "scene_id": "sc1",
            "order": 1,
            "origin": "title",
            "status": "ok",
            "planned_s": 2,
        }
        plan = plan_with(rig, [title], [])
        assert reasons(plan) == {"t1": "no_file"}


class TestStemsFromTheReport:
    def test_a_prepared_stem_is_used_in_place_of_the_manifests_file(self, rig: Rig) -> None:
        entry, voice = rig.ok_shot("s1"), rig.ok_stem("v1", clip=sound_of(4, codec="aac"))
        items = [rig.prepared("shot", entry), rig.prepared("stem", voice)]
        plan = plan_with(rig, [entry], items, [voice])
        assert [item.path for item in plan.media if item.key == "stem:v1"] == [items[1]["prepared"]]
        assert not plan.blocked

    def test_a_bed_beside_a_stem_is_read_and_the_plain_stem_is_placed(self, rig: Rig) -> None:
        entry, voice = rig.ok_shot("s1"), rig.ok_stem("v1")
        bed = report_item(
            "bed",
            "v1",
            source_sha256=voice["sha256"],
            prepared=str(rig.path("prepared/v1.ducked.wav")),
            prepared_sha256=fake_sha256("d"),
        )
        items = [rig.prepared("shot", entry), rig.prepared("stem", voice), bed]
        plan = plan_with(rig, [entry], items, [voice])
        assert [item.path for item in plan.media if item.key == "stem:v1"] == [items[1]["prepared"]]
        assert not plan.blocked

    def test_a_stem_the_report_lacks_is_left_out(self, rig: Rig) -> None:
        entry, voice = rig.ok_shot("s1"), rig.ok_stem("v1")
        plan = plan_with(rig, [entry], [rig.prepared("shot", entry)], [voice])
        assert plan.stems == ()
        assert "not_in_report" in finding_of(plan, "stem_unavailable").message

    def test_a_shot_and_a_stem_of_one_name_are_told_apart(self, rig: Rig) -> None:
        entry, voice = rig.ok_shot("x"), rig.ok_stem("x")
        items = [rig.prepared("shot", entry), rig.prepared("stem", voice)]
        plan = plan_with(rig, [entry], items, [voice])
        assert reasons(plan) == {"x": None}
        assert len(plan.stems) == 1


class TestStaleReport:
    def test_a_report_made_from_another_manifest_blocks_the_plan_and_the_plan_goes_on(
        self, rig: Rig
    ) -> None:
        entry = rig.ok_shot("s1")
        target = rig.write_manifest(manifest([entry]))
        other = rig.write_manifest(manifest([entry], name="Another"), "other.json")
        other_hash = rig.hasher(other)
        report = rig.write_report([rig.prepared("shot", entry)], other)
        plan = rig.planner.plan(target, PlanOptions(prepared=report))
        blocker = finding_of(plan, "report_stale")
        assert (blocker.level, blocker.path) == ("fail", "")
        assert blocker.message == (
            f"the prepare report was made from a manifest with sha256 {other_hash[:12]} and the "
            f"manifest now has {rig.hasher(target)[:12]}: run dvr-prepare again"
        )
        assert plan.blocked
        assert reasons(plan) == {"s1": None}

    def test_a_report_of_this_manifest_is_fresh(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        plan = plan_with(rig, [entry], [rig.prepared("shot", entry)])
        assert findings_with(plan, "report_stale") == []

    def test_a_report_that_names_no_manifest_cannot_be_stale(self, rig: Rig) -> None:
        entry = rig.ok_shot("s1")
        target = rig.write_manifest(manifest([entry]))
        report = rig.write_report([rig.prepared("shot", entry)], None)
        plan = rig.planner.plan(target, PlanOptions(prepared=report))
        assert findings_with(plan, "report_stale") == []
        assert segment_of(plan, "s1").kind == "shot"


def document_of(**changes: Any) -> Doc:  # noqa: ANN401
    base: Doc = {"tool": "dvr-prepare", "prepare_version": 1, "manifest": None, "items": []}
    return {**base, **changes}


def good_item(**changes: Any) -> Doc:  # noqa: ANN401
    sha = fake_sha256("e")
    item = report_item("shot", "s1", source_sha256=sha, prepared="/abs/s1.mov", prepared_sha256=sha)
    return {**item, **changes}


DIPS: Doc = {"windows": [[24, 36]], "start_frame": 0, "fps": 24}


def bed_item(**changes: Any) -> Doc:  # noqa: ANN401
    return good_item(kind="bed", key="v1", **changes)


BAD_REPORTS = [
    (document_of(items=None), "has no 'items' list"),
    ([], "has no 'items' list"),
    (document_of(items=[3]), "item 0 must be an object, got 3"),
    (
        document_of(items=[good_item(kind="clip")]),
        "kind must be one of shot, stem, file, bed, got 'clip'",
    ),
    (document_of(items=[good_item(key="")]), "key must be a non-empty text"),
    (document_of(items=[good_item(key=7)]), "key must be a non-empty text, got 7"),
    (
        document_of(items=[good_item(status="done")]),
        "status must be one of prepared, unchanged, refused, failed",
    ),
    (document_of(items=[good_item(), good_item()]), "lists the shot 's1' twice"),
    (
        document_of(items=[good_item(source_sha256="abc")]),
        "source_sha256 must be 64 lowercase hex digits or null",
    ),
    (
        document_of(items=[good_item(prepared_sha256="A" * 64)]),
        "prepared_sha256 must be 64 lowercase hex digits or null",
    ),
    (
        document_of(items=[good_item(prepared="rel/s1.mov")]),
        "prepared must be an absolute path or null",
    ),
    (
        document_of(items=[good_item(prepared=4)]),
        "prepared must be an absolute path or null, got 4",
    ),
    (
        document_of(items=[good_item(prepared=None)]),
        "a prepared item needs prepared and prepared_sha256",
    ),
    (
        document_of(items=[good_item(prepared_sha256=None)]),
        "a prepared item needs prepared and prepared_sha256",
    ),
    (
        document_of(items=[good_item(status="unchanged", prepared=None)]),
        "a unchanged item needs prepared",
    ),
    (document_of(items=[bed_item(duck=[])]), "duck must be an object or null, got"),
    *[
        (document_of(items=[bed_item(duck={**DIPS, "windows": windows})]), "windows must be")
        for windows in (None, [], [[24]], [[36, 24]], [[-1, 4]], [[0, 2.5]], [[True, 4]], [3])
    ],
    *[
        (document_of(items=[bed_item(duck={**DIPS, **change})]), "needs a start_frame")
        for change in ({"start_frame": -1}, {"fps": 0}, {"fps": "24"}, {"start_frame": None})
    ],
    (document_of(manifest="here"), "manifest must be null or hold a path and a sha256"),
    (
        document_of(manifest={"path": "/m.json"}),
        "manifest must be null or hold a path and a sha256",
    ),
    (
        document_of(manifest={"path": 3, "sha256": "a" * 64}),
        "manifest must be null or hold a path and a sha256",
    ),
]


class TestUnusableReports:
    @pytest.mark.parametrize(("document", "problem"), BAD_REPORTS)
    def test_a_report_that_is_not_one_is_refused_with_the_reason(
        self, rig: Rig, document: object, problem: str
    ) -> None:
        manifest_path = rig.write_manifest(manifest([rig.ok_shot("s1")]))
        report = rig.path("report.json")
        report.write_text(json.dumps(document), encoding="utf-8")
        with pytest.raises(PlanRefused, match=problem):
            rig.planner.plan(manifest_path, PlanOptions(prepared=report))

    @pytest.mark.parametrize(
        ("content", "problem"),
        [
            (b"{not json", "is not valid JSON"),
            (b'{"items": [], "items": []}', "is not valid JSON"),
            (b"\xff\xfe\x00", "is not UTF-8 text"),
            (b"", "is not valid JSON"),
        ],
    )
    def test_a_report_that_is_no_json_is_refused(
        self, rig: Rig, content: bytes, problem: str
    ) -> None:
        manifest_path = rig.write_manifest(manifest([rig.ok_shot("s1")]))
        report = rig.path("report.json")
        report.write_bytes(content)
        with pytest.raises(PlanRefused, match=problem):
            rig.planner.plan(manifest_path, PlanOptions(prepared=report))

    def test_a_report_that_is_not_there_is_refused(self, rig: Rig) -> None:
        manifest_path = rig.write_manifest(manifest([rig.ok_shot("s1")]))
        with pytest.raises(
            PlanRefused, match=r"the prepare report .*nowhere\.json' does not exist"
        ):
            rig.planner.plan(manifest_path, PlanOptions(prepared=rig.path("nowhere.json")))

    def test_a_folder_is_not_a_report(self, rig: Rig) -> None:
        manifest_path = rig.write_manifest(manifest([rig.ok_shot("s1")]))
        rig.path("report.json").mkdir()
        with pytest.raises(PlanRefused, match="is a folder, not a file"):
            rig.planner.plan(manifest_path, PlanOptions(prepared=rig.path("report.json")))

    @pytest.mark.parametrize(
        ("size", "problem"),
        [(32 * 2**20, "is not valid JSON"), (32 * 2**20 + 1, "is larger than 32 MiB")],
    )
    def test_the_size_limit_is_thirty_two_mebibytes_to_the_byte(
        self, rig: Rig, size: int, problem: str
    ) -> None:
        manifest_path = rig.write_manifest(manifest([rig.ok_shot("s1")]))
        report = rig.path("report.json")
        with report.open("wb") as handle:
            handle.truncate(size)
        with pytest.raises(PlanRefused, match=problem):
            rig.planner.plan(manifest_path, PlanOptions(prepared=report))

    def test_a_report_over_the_size_limit_is_refused_unread(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        manifest_path = rig.write_manifest(manifest([rig.ok_shot("s1")]))
        # Bigger than the manifest, which is read first and must stay under the limit.
        report = rig.write_report([{"padding": "x" * 10_000}])
        monkeypatch.setattr(conform_inputs, "MAX_JSON_BYTES", report.stat().st_size - 1)
        with pytest.raises(
            PlanRefused, match=r"the prepare report .*report\.json' is larger than 0 MiB"
        ):
            rig.planner.plan(manifest_path, PlanOptions(prepared=report))


class TestLoadJson:
    def test_it_wants_a_path_and_a_name_for_the_file(self, rig: Rig) -> None:
        with pytest.raises(ValueError, match=r"path must be a Path, got 'x\.json'"):
            conform_inputs.load_json(cast("Path", "x.json"), "the file")
        with pytest.raises(ValueError, match="what must be a non-empty text"):
            conform_inputs.load_json(rig.path("x.json"), " ")

    def test_a_file_that_cannot_be_looked_at_is_refused_with_the_reason(self, rig: Rig) -> None:
        loop = rig.path("loop.json")
        loop.symlink_to(loop)
        with pytest.raises(PlanRefused, match=r"cannot be read \(Too many levels of symbolic"):
            conform_inputs.load_json(loop, "the file")

    @pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
    def test_a_pipe_is_refused_before_anything_could_block_on_it(self, rig: Rig) -> None:
        pipe = rig.path("pipe.json")
        os.mkfifo(pipe)
        with pytest.raises(PlanRefused, match="is not a regular file; a pipe or a device could"):
            conform_inputs.load_json(pipe, "the file")

    def test_a_file_that_cannot_be_opened_is_refused_with_the_reason(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = rig.path("x.json")
        target.write_text("{}", encoding="utf-8")

        def deny(self: Path, *args: object, **kwargs: object) -> NoReturn:
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(Path, "open", deny)
        with pytest.raises(PlanRefused, match=r"cannot be read \(Permission denied\)"):
            conform_inputs.load_json(target, "the file")

    def test_the_hash_is_that_of_the_bytes_that_were_parsed(self, rig: Rig) -> None:
        target = rig.path("x.json")
        target.write_bytes(b'{"a": 1}\r\n')
        loaded = conform_inputs.load_json(target, "the file")
        assert (loaded.document, loaded.sha256) == ({"a": 1}, rig.hasher(target))
