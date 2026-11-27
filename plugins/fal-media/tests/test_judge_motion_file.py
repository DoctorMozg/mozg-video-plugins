"""The scan kept beside a take, which `judge record` reads back instead of scanning again."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from fal_motion_docs import event, scan_of
from falkit.judge_motion_file import SUFFIX, motion_path, read_motion, write_motion
from falkit.ledger_cli_write import Refusal

SHA = "ab" * 32
OTHER_SHA = "cd" * 32


@pytest.fixture
def take(tmp_path: Path) -> Path:
    path = tmp_path / "shot-t1.mp4"
    path.write_bytes(b"video")
    return path


@pytest.fixture
def kept(take: Path) -> Path:
    return write_motion(take, SHA, scan_of(60, event("cut", 30, 31), event("freeze", 40, 50)))


def edited(path: Path, **changes: object) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps(document | changes), encoding="utf-8")


class TestWhereItIsKept:
    def test_it_lies_beside_the_take_under_the_takes_own_name(self, take: Path) -> None:
        assert motion_path(take) == take.with_name("shot-t1.mp4" + SUFFIX)
        assert motion_path(take).name == "shot-t1.mp4.motion.json"

    def test_writing_it_leaves_one_new_file_and_nothing_else(self, take: Path, kept: Path) -> None:
        assert kept == motion_path(take)
        assert sorted(path.name for path in take.parent.iterdir()) == [
            "shot-t1.mp4",
            "shot-t1.mp4.motion.json",
        ]


class TestReadingItBack:
    def test_the_scan_comes_back_as_it_was_written(self, take: Path, kept: Path) -> None:
        scan = scan_of(60, event("cut", 30, 31), event("freeze", 40, 50))

        assert read_motion(take, SHA) == scan

    def test_a_second_sheet_of_the_same_take_replaces_the_scan(
        self, take: Path, kept: Path
    ) -> None:
        write_motion(take, SHA, scan_of(60))

        assert read_motion(take, SHA).events == ()

    def test_the_times_of_every_frame_are_kept_so_the_layout_can_be_made_again(
        self, take: Path, kept: Path
    ) -> None:
        assert len(read_motion(take, SHA).times) == 60


class TestWhatIsRefused:
    def test_no_scan_at_all_says_to_run_the_sheet_first(self, take: Path) -> None:
        with pytest.raises(
            Refusal, match=r"there is no scan of shot-t1.mp4 .*run `falkit judge sheet`"
        ):
            read_motion(take, SHA)

    def test_a_scan_made_for_other_bytes_is_not_used(self, take: Path, kept: Path) -> None:
        with pytest.raises(Refusal, match=r"was made for other bytes than shot-t1.mp4 holds now"):
            read_motion(take, OTHER_SHA)

    def test_text_that_is_not_json_is_refused_with_the_reason(self, take: Path, kept: Path) -> None:
        kept.write_text("{not json", encoding="utf-8")

        with pytest.raises(Refusal, match=r"shot-t1.mp4.motion.json cannot be read .*judge sheet"):
            read_motion(take, SHA)

    @pytest.mark.parametrize(
        ("first", "said"),
        [
            ('"sha256": "x"', "the key 'sha256' appears twice"),
            ('"pad": NaN', "NaN is not a finite JSON number"),
            ('"pad": -Infinity', "-Infinity is not a finite JSON number"),
            ('"pad": 1' + "0" * 400, "is not a finite JSON number"),
        ],
        ids=["repeated-key", "nan", "infinity", "past-float-range"],
    )
    def test_json_the_stock_parser_takes_but_the_strict_one_refuses_is_unreadable(
        self, take: Path, kept: Path, first: str, said: str
    ) -> None:
        kept.write_text("{" + first + ", " + kept.read_text(encoding="utf-8")[1:], encoding="utf-8")

        with pytest.raises(Refusal, match=rf"motion.json cannot be read \(.*{re.escape(said)}"):
            read_motion(take, SHA)

    def test_a_file_that_is_not_an_object_is_refused(self, take: Path, kept: Path) -> None:
        kept.write_text("[1, 2]", encoding="utf-8")

        with pytest.raises(Refusal, match="is not a scan this version wrote"):
            read_motion(take, SHA)

    def test_a_scan_of_another_version_is_refused(self, take: Path, kept: Path) -> None:
        edited(kept, schema_version=99)

        with pytest.raises(Refusal, match="is not a scan this version wrote"):
            read_motion(take, SHA)

    def test_a_scan_whose_times_do_not_match_its_frames_is_called_damaged(
        self, take: Path, kept: Path
    ) -> None:
        document = json.loads(kept.read_text(encoding="utf-8"))
        document["scan"]["times"] = document["scan"]["times"][:10]
        kept.write_text(json.dumps(document), encoding="utf-8")

        with pytest.raises(Refusal, match=r"is damaged: scan/times must hold 60 numbers"):
            read_motion(take, SHA)

    def test_a_scan_with_an_event_outside_the_take_is_called_damaged(
        self, take: Path, kept: Path
    ) -> None:
        document = json.loads(kept.read_text(encoding="utf-8"))
        document["scan"]["events"][0]["to_frame"] = 999
        kept.write_text(json.dumps(document), encoding="utf-8")

        with pytest.raises(Refusal, match="names frames 30 to 999 of 60"):
            read_motion(take, SHA)

    def test_a_sha_that_is_not_a_sha_is_refused_when_writing(self, take: Path) -> None:
        with pytest.raises(ValueError, match="sha256 must be 64 hex digits"):
            write_motion(take, "abc", scan_of(10))


class TestWhenTheFileCannotBeWritten:
    @pytest.mark.skipif(os.geteuid() == 0, reason="root writes anywhere")
    def test_a_folder_that_cannot_be_written_is_a_refusal_with_the_reason(self, take: Path) -> None:
        take.parent.chmod(0o500)
        try:
            with pytest.raises(Refusal, match="cannot be kept beside it"):
                write_motion(take, SHA, scan_of(10))
        finally:
            take.parent.chmod(0o700)

    def test_a_write_that_fails_half_way_leaves_no_temporary_file(
        self, take: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def broken(source: str, target: Path) -> None:
            raise OSError("disk full")

        monkeypatch.setattr("falkit.judge_motion_file.os.replace", broken)

        with pytest.raises(OSError, match="disk full"):
            write_motion(take, SHA, scan_of(10))

        assert [path.name for path in take.parent.iterdir()] == ["shot-t1.mp4"]
