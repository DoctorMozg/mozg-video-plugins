"""The report of a dvr-prepare run: its schema, its round trip and what it refuses to read."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from dvrkit.conform_inputs import BakedDips, read_report
from dvrkit.prepare_model import Duck, ManifestRef, Skipped
from dvrkit.prepare_report import (
    ITEM_FIELDS,
    REPORT_FIELDS,
    PrepareReport,
    ReportItem,
    write_report,
)
from dvrkit.probe_rules import QcFinding
from prepare_docs import (
    CLIPS,
    OUT,
    as_json,
    report_failed,
    report_of,
    report_prepared,
    report_refused,
    report_unchanged,
)

DUCK = Duck(((24, 36), (60, 72)), 12, 24)
BED = report_prepared("v1", kind="bed", duck=DUCK)
ONE_OF_EACH = (
    report_prepared("s1"),
    report_prepared("s5", shares="s1", prepared=OUT / "s1.mov", prepared_sha256="b" * 64),
    report_unchanged("s2"),
    report_refused("s3"),
    report_failed("s4"),
)


def written(path: Path) -> dict[str, Any]:
    found: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return found


def full_report(**changes: Any) -> PrepareReport:  # noqa: ANN401
    base = report_of(
        *ONE_OF_EACH,
        manifest=ManifestRef(Path("/m/manifest.json"), "f" * 64),
        skipped=(Skipped("t1", "shot: a title is not prepared"),),
    )
    return replace(base, **changes)


class TestSchema:
    def test_the_documented_report_fields_are_the_ones_that_are_written(self) -> None:
        assert set(full_report().as_dict()) == set(REPORT_FIELDS)

    @pytest.mark.parametrize("found", [*ONE_OF_EACH, BED], ids=lambda each: each.key)
    def test_the_documented_item_fields_are_the_ones_that_are_written(
        self, found: ReportItem
    ) -> None:
        assert set(found.as_dict()) == set(ITEM_FIELDS)

    def test_a_report_says_what_it_is_and_what_became_of_each_item(self) -> None:
        printed = full_report().as_dict()

        assert (printed["tool"], printed["mode"], printed["prepare_version"]) == (
            "dvr-prepare",
            "apply",
            1,
        )
        assert printed["counts"] == {
            "prepared": 2,
            "unchanged": 1,
            "refused": 1,
            "failed": 1,
            "skipped": 1,
        }
        assert printed["ok"] is False

    def test_a_prepared_item_is_printed_with_text_paths_and_both_probes(self) -> None:
        printed = report_prepared().as_dict()

        assert (printed["source"], printed["prepared"]) == ("/clips/s1.mp4", "/out/s1.mov")
        assert printed["facts_before"]["audio"]["codec"] == "aac"  # type: ignore[index]
        assert printed["facts_after"]["audio"]["codec"] == "pcm_s24le"  # type: ignore[index]
        assert printed["reason"] is None

    def test_a_bed_prints_where_it_dips_and_any_other_item_prints_null(self) -> None:
        assert (BED.as_dict()["duck"], report_prepared().as_dict()["duck"]) == (
            DUCK.as_dict(),
            None,
        )

    def test_a_failed_item_prints_the_message_of_its_first_failing_finding_as_the_reason(
        self,
    ) -> None:
        found = report_failed(
            findings=(
                QcFinding("warn", "container_tags_lost", "a tag was lost"),
                QcFinding("fail", "ffmpeg_failed", "ffmpeg failed"),
                QcFinding("fail", "prepared_size", "the size changed"),
            )
        )

        assert found.as_dict()["reason"] == "ffmpeg failed"


class TestItem:
    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"key": ""}, "key must be a non-empty text"),
            ({"kind": "clip"}, "kind must be one of shot, stem, file"),
            ({"status": "done"}, "status must be one of prepared, unchanged, refused, failed"),
            ({"source": Path("s1.mp4")}, "source must be an absolute path"),
            ({"source_sha256": "A" * 64}, "source_sha256 must be 64 lowercase hex digits"),
            ({"prepared_sha256": "b" * 63}, "prepared_sha256 must be 64 lowercase hex digits"),
            ({"prepared": None}, "prepared must be an absolute path"),
            ({"prepared": Path("s1.mov")}, "prepared must be an absolute path"),
            ({"prepared_sha256": None}, "needs both SHA-256 values"),
            ({"source_sha256": None}, "needs both SHA-256 values"),
            ({"status": "refused"}, "is refused and has no prepared file"),
            ({"duck": DUCK}, "item 's1' is a shot, and only a bed has dips"),
            ({"kind": "stem", "duck": DUCK}, "item 's1' is a stem, and only a bed has dips"),
            ({"kind": "bed", "duck": DUCK.as_dict()}, "the dips of item 's1' must be a Duck"),
        ],
    )
    def test_an_item_that_could_not_be_trusted_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            replace(report_prepared(), **changes)

    @pytest.mark.parametrize(
        "changes",
        [{"prepared": OUT / "x.mov"}, {"prepared_sha256": "b" * 64}],
        ids=["file", "hash"],
    )
    @pytest.mark.parametrize("builder", [report_refused, report_failed])
    def test_an_item_that_is_not_usable_has_neither_a_prepared_file_nor_the_hash_of_one(
        self, builder: Callable[..., ReportItem], changes: dict[str, Any]
    ) -> None:
        with pytest.raises(ValueError, match="has no prepared file"):
            replace(builder(), **changes)

    def test_an_unchanged_item_must_point_at_its_own_source(self) -> None:
        with pytest.raises(ValueError, match="is unchanged, so its prepared file is the source"):
            replace(report_unchanged(), prepared=OUT / "s2.mov")

    def test_an_unchanged_item_must_keep_the_hash_of_its_source(self) -> None:
        with pytest.raises(ValueError, match="is unchanged, so its prepared file is the source"):
            replace(report_unchanged(), prepared_sha256="d" * 64)

    @pytest.mark.parametrize("builder", [report_unchanged, report_refused])
    def test_only_a_prepared_or_failed_item_can_share_a_file(
        self, builder: Callable[..., ReportItem]
    ) -> None:
        with pytest.raises(ValueError, match="shares a file but is"):
            builder(shares="s1")

    def test_a_failed_item_may_say_which_file_it_would_have_shared(self) -> None:
        assert report_failed(shares="s1").shares == "s1"

    @pytest.mark.parametrize("builder", [report_refused, report_failed])
    def test_an_item_that_is_not_usable_needs_a_failing_finding_to_say_why(
        self, builder: Callable[..., ReportItem]
    ) -> None:
        with pytest.raises(ValueError, match="needs a failing finding"):
            builder(findings=(QcFinding("warn", "audio_rate", "44.1 kHz"),))


class TestReport:
    def test_a_report_is_ok_when_every_item_is_usable(self) -> None:
        assert report_of(report_prepared(), report_unchanged()).ok is True

    @pytest.mark.parametrize("bad", [report_refused(), report_failed()], ids=["refused", "failed"])
    def test_one_refused_or_failed_item_makes_the_report_not_ok(self, bad: ReportItem) -> None:
        assert report_of(report_prepared(), bad).ok is False

    def test_a_report_of_nothing_is_ok_and_counts_zero(self) -> None:
        empty = report_of()

        assert empty.ok is True
        assert empty.counts() == dict.fromkeys(
            ["prepared", "unchanged", "refused", "failed", "skipped"], 0
        )

    def test_a_kind_and_key_may_be_named_once(self) -> None:
        with pytest.raises(ValueError, match=r"names each \(kind, key\) once"):
            report_of(report_prepared("s1"), report_unchanged("s1"))

    def test_one_id_may_be_a_shot_and_a_stem(self) -> None:
        assert len(report_of(report_prepared("x"), report_failed("x")).items) == 2

    @pytest.mark.parametrize(
        ("changes", "message"),
        [
            ({"out": Path("out")}, "out must be an absolute path"),
            ({"silence": "mute"}, "silence must be one of add, leave"),
            ({"audio_rate": 0}, "audio_rate must be a whole number, 1 or more"),
            ({"created_at": ""}, "created_at"),
        ],
    )
    def test_a_report_with_a_bad_folder_silence_rate_or_time_is_refused(
        self, changes: dict[str, Any], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            report_of(**changes)


class TestWrittenFile:
    def test_the_file_holds_the_report_as_it_prints_itself(self, tmp_path: Path) -> None:
        report = full_report(out=tmp_path)

        path = write_report(report, tmp_path)

        assert path == tmp_path / "prepare_report.json"
        assert written(path) == as_json(report)

    def test_the_file_is_one_json_object_ending_in_a_newline(self, tmp_path: Path) -> None:
        text = write_report(full_report(), tmp_path).read_text(encoding="utf-8")

        assert text.startswith('{\n  "tool": "dvr-prepare",\n')
        assert text.endswith("}\n")
        assert json.loads(text)["tool"] == "dvr-prepare"

    def test_the_silence_and_the_rate_of_the_run_are_written(self, tmp_path: Path) -> None:
        report = full_report(out=tmp_path, silence="leave", audio_rate=44100)

        found = written(write_report(report, tmp_path))

        assert (found["silence"], found["audio_rate"]) == ("leave", 44100)

    def test_a_report_of_nothing_is_written_too(self, tmp_path: Path) -> None:
        report = report_of(out=tmp_path)

        assert written(write_report(report, tmp_path)) == as_json(report)

    @pytest.mark.parametrize("name", ["кадр 1 é.mp4", "tab\there.mp4"], ids=["unicode", "control"])
    def test_a_path_with_unusual_characters_survives(self, tmp_path: Path, name: str) -> None:
        report = report_of(report_unchanged("s2", source=CLIPS / name, prepared=CLIPS / name))

        assert written(write_report(report, tmp_path)) == as_json(report)

    def test_a_file_name_that_is_not_valid_text_survives(self, tmp_path: Path) -> None:
        name = Path(os.fsdecode(b"/clips/\xff.mov"))
        report = report_of(report_unchanged("s2", source=name, prepared=name))

        assert written(write_report(report, tmp_path)) == as_json(report)

    def test_an_existing_report_is_never_replaced(self, tmp_path: Path) -> None:
        (tmp_path / "prepare_report.json").write_text("mine", encoding="utf-8")

        with pytest.raises(FileExistsError):
            write_report(full_report(), tmp_path)

        assert (tmp_path / "prepare_report.json").read_text(encoding="utf-8") == "mine"
        assert sorted(each.name for each in tmp_path.iterdir()) == ["prepare_report.json"]

    def test_only_a_report_can_be_written(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="report must be a PrepareReport"):
            write_report({}, tmp_path)  # type: ignore[arg-type]


class TestConformReadsIt:
    def test_dvr_conform_finds_the_prepared_file_and_the_reason_of_each_item(
        self, tmp_path: Path
    ) -> None:
        path = write_report(full_report(out=tmp_path), tmp_path)

        read = read_report(path)

        assert read.manifest_path == "/m/manifest.json"
        assert read.manifest_sha256 == "f" * 64
        assert {key: each.status for key, each in read.items.items()} == {
            ("shot", "s1"): "prepared",
            ("shot", "s5"): "prepared",
            ("shot", "s2"): "unchanged",
            ("shot", "s3"): "refused",
            ("stem", "s4"): "failed",
        }
        assert read.items[("shot", "s1")].target == (OUT / "s1.mov", "b" * 64)
        assert read.items[("shot", "s5")].target == (OUT / "s1.mov", "b" * 64)
        assert read.items[("shot", "s2")].target == (CLIPS / "s2.mov", "c" * 64)
        assert read.items[("shot", "s3")].target is None
        assert (
            read.items[("shot", "s3")].reason
            == "the picture is 'vp9', which a MOV file cannot hold"
        )
        assert read.items[("stem", "s4")].reason == "ffmpeg failed on 's4.m4a' (exit code 1)"

    def test_dvr_conform_reads_the_dips_of_a_bed_and_of_nothing_else(self, tmp_path: Path) -> None:
        path = write_report(full_report(out=tmp_path, items=(*ONE_OF_EACH, BED)), tmp_path)

        read = read_report(path).items

        assert read[("bed", "v1")].dips == BakedDips(((24, 36), (60, 72)), 12, 24)
        assert {key for key, each in read.items() if each.dips is not None} == {("bed", "v1")}
