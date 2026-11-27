"""dvr-manifest bind, the folder: names to shots and attempts, extensions, and the leftovers."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

import pytest
from dvrkit.manifest_bind_folder import (
    ATTEMPT_DIGITS,
    PICTURE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    Claim,
    FolderScan,
    Ignored,
    NameBook,
    ScannedFile,
    extensions_for,
    scan_folder,
    split_attempt,
)
from dvrkit.manifest_bind_io import ID_RULE, BindInputError
from dvrkit.report import quoted

ORIGIN_RULE = "origin must be one of generated, footage, title, still, got 'drawn'"

OPEN = NameBook.open("generated")
SKELETON = NameBook.closed(
    {"s1": "generated", "s1_a2": "generated", "s2": "generated", "t1": "still", "c1": "title"},
    {"f1": "cam_a01", "f2": "cam_a01", "f3": None},
)


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


def touch(folder: Path, *names: str) -> None:
    for name in names:
        (folder / name).write_bytes(b"x")


def names_of(scan: FolderScan) -> list[str]:
    return [file.path.name for file in scan.files]


def left_over(scan: FolderScan) -> dict[str, str]:
    return {item.name: item.reason for item in scan.ignored}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    home = tmp_path / "clips"
    home.mkdir()
    return home


class TestAttemptSuffix:
    @pytest.mark.parametrize(
        ("stem", "found"),
        [
            ("s1_a2", ("s1", 2)),
            ("s1-a2", ("s1", 2)),
            ("s1.a2", ("s1", 2)),
            ("s1_a02", ("s1", 2)),
            ("s1_a10", ("s1", 10)),
            ("s1_a1", ("s1", 1)),
            ("s1_a123456", ("s1", 123456)),
            ("s1_a2_a3", ("s1_a2", 3)),
            ("s1__a2", ("s1_", 2)),
            ("my-shot_a7", ("my-shot", 7)),
            ("a_a2", ("a", 2)),
        ],
    )
    def test_the_last_separator_a_number_is_the_attempt(
        self, stem: str, found: tuple[str, int]
    ) -> None:
        assert split_attempt(stem) == found

    @pytest.mark.parametrize(
        "stem",
        ["s1", "s1_a0", "s1_a00", "s1_a", "s1a2", "s1_A2", "_a2", "a2", "s1_a2x", "s1_a1234567"],
        ids=[
            "no suffix",
            "attempt 0",
            "attempt 00",
            "no number",
            "no separator",
            "capital A",
            "nothing before it",
            "only the suffix",
            "a letter after the number",
            "seven digits",
        ],
    )
    def test_anything_else_has_no_attempt(self, stem: str) -> None:
        assert split_attempt(stem) is None

    def test_the_longest_attempt_has_six_digits(self) -> None:
        assert ATTEMPT_DIGITS == 6


class TestExtensions:
    def test_video_origins_take_video_files(self) -> None:
        assert extensions_for("generated") == extensions_for("footage") == VIDEO_EXTENSIONS
        assert VIDEO_EXTENSIONS == (".mp4", ".mov", ".mkv", ".webm", ".m4v")

    def test_picture_origins_take_picture_files(self) -> None:
        assert extensions_for("still") == extensions_for("title") == PICTURE_EXTENSIONS
        assert PICTURE_EXTENSIONS == (".png", ".jpg", ".jpeg")

    def test_another_origin_is_refused(self) -> None:
        with pytest.raises(ValueError, match=exactly(ORIGIN_RULE)):
            extensions_for("drawn")


class TestIgnored:
    def test_it_says_where_what_and_why(self) -> None:
        item = Ignored("ledger", "toolu_1", "no shot")

        assert item.as_dict() == {"source": "ledger", "name": "toolu_1", "reason": "no shot"}

    def test_a_name_of_a_space_is_a_name(self) -> None:
        assert Ignored("folder", " ", "no extension").name == " "

    @pytest.mark.parametrize(
        ("source", "name", "reason", "message"),
        [
            ("disk", "a", "b", "source must be one of folder, ledger, got 'disk'"),
            ("folder", "", "b", "name must be a non-empty text, got ''"),
            ("folder", "a", "", "reason must be a non-empty text, got ''"),
            ("folder", "a", "  ", "reason must be a non-empty text, got '  '"),
        ],
        ids=["a source that does not exist", "no name", "no reason", "a blank reason"],
    )
    def test_a_part_that_is_missing_is_refused(
        self, source: str, name: str, reason: str, message: str
    ) -> None:
        with pytest.raises(ValueError, match=exactly(message)):
            Ignored(source, name, reason)


class TestOpenNames:
    @pytest.mark.parametrize("separator", ["_", "-", "."])
    def test_every_separator_marks_an_attempt(self, separator: str) -> None:
        assert OPEN.claims(f"s1{separator}a3") == (Claim("s1", 3, "generated"),)

    def test_a_plain_stem_is_attempt_one(self) -> None:
        assert OPEN.claims("s1") == (Claim("s1", 1, "generated"),)

    def test_one_attempt_suffix_is_stripped_and_no_more(self) -> None:
        assert OPEN.claims("s1_a2_a3") == (Claim("s1_a2", 3, "generated"),)

    def test_an_id_with_separators_in_it_is_whole(self) -> None:
        assert OPEN.claims("shot_a_b") == (Claim("shot_a_b", 1, "generated"),)
        assert OPEN.claims("my.shot-1") == (Claim("my.shot-1", 1, "generated"),)

    def test_attempt_zero_is_not_an_attempt_and_the_stem_is_the_id(self) -> None:
        assert OPEN.claims("s1_a0") == (Claim("s1_a0", 1, "generated"),)

    def test_the_origin_goes_to_every_claim(self) -> None:
        assert NameBook.open("still").claims("t1_a2") == (Claim("t1", 2, "still"),)

    def test_a_clip_of_footage_has_no_attempts(self) -> None:
        assert NameBook.open("footage").claims("cam_a01") == (Claim("cam_a01", 1, "footage"),)

    @pytest.mark.parametrize(
        "stem",
        ["", ".s1", "_s1", "s 1", "сцена", "s1\n", "s" * 129, "_a2", "-a2"],
        ids=[
            "empty",
            "leading dot",
            "leading underscore",
            "space",
            "cyrillic",
            "newline",
            "129 characters",
            "only an attempt",
            "only a dash attempt",
        ],
    )
    def test_a_stem_that_is_no_id_claims_nothing(self, stem: str) -> None:
        assert OPEN.claims(stem) == ()

    def test_the_longest_id_is_whole_and_its_attempt_suffix_may_not_fit(self) -> None:
        assert OPEN.claims("s" * 128) == (Claim("s" * 128, 1, "generated"),)
        assert OPEN.claims("s" * 125 + "_a2") == (Claim("s" * 125, 2, "generated"),)
        # The shot id would be 129 characters, so the stem is no attempt of it and no id either.
        assert OPEN.claims("s" * 129 + "_a2") == ()

    def test_the_reason_a_stem_is_left_over_names_the_rule(self) -> None:
        assert OPEN.why_not("my shot") == f"'my shot' is not a valid shot id: {ID_RULE}"

    def test_a_hostile_stem_is_shown_on_one_line(self) -> None:
        assert "\n" not in OPEN.why_not("a\nb")

    def test_an_origin_that_does_not_exist_is_refused(self) -> None:
        with pytest.raises(ValueError, match=exactly(ORIGIN_RULE)):
            NameBook.open("drawn")


class TestSkeletonNames:
    def test_a_stem_that_is_a_known_id_is_that_shot_at_attempt_one(self) -> None:
        assert SKELETON.claims("s1_a2") == (Claim("s1_a2", 1, "generated"),)

    def test_a_stem_that_is_not_an_id_is_an_attempt_of_the_shot_before_the_suffix(self) -> None:
        assert SKELETON.claims("s2_a2") == (Claim("s2", 2, "generated"),)
        assert SKELETON.claims("s1_a3") == (Claim("s1", 3, "generated"),)

    def test_every_separator_marks_an_attempt(self) -> None:
        assert SKELETON.claims("s2-a4") == (Claim("s2", 4, "generated"),)
        assert SKELETON.claims("s2.a4") == (Claim("s2", 4, "generated"),)

    def test_a_shot_keeps_its_own_origin(self) -> None:
        assert SKELETON.claims("t1") == (Claim("t1", 1, "still"),)
        assert SKELETON.claims("c1_a2") == (Claim("c1", 2, "title"),)

    def test_a_stem_of_no_shot_claims_nothing(self) -> None:
        assert SKELETON.claims("s3") == ()
        assert SKELETON.claims("s3_a2") == ()
        assert SKELETON.claims("s2_a2_a3") == ()

    def test_ids_are_case_sensitive(self) -> None:
        assert SKELETON.claims("S1") == ()

    def test_a_clip_is_found_by_its_whole_stem(self) -> None:
        assert SKELETON.claims("cam_a01") == (Claim("cam_a01", 1, "footage", clip=True),)

    def test_a_clip_has_no_attempts(self) -> None:
        assert SKELETON.claims("cam_a01_a2") == ()
        assert SKELETON.claims("cam_a02") == ()

    def test_a_stem_that_is_a_clip_and_a_shot_is_both(self) -> None:
        book = NameBook.closed({"s9": "generated"}, {"f1": "s9"})

        assert book.claims("s9") == (
            Claim("s9", 1, "footage", clip=True),
            Claim("s9", 1, "generated"),
        )

    def test_the_file_of_a_footage_shot_is_not_found_by_the_shot_id(self) -> None:
        assert SKELETON.claims("f1") == ()

    def test_the_reason_for_a_footage_shot_names_its_clip(self) -> None:
        assert SKELETON.why_not("f1") == (
            "shot 'f1' is footage and is found by its clip_id; it has clip_id 'cam_a01'"
        )

    def test_the_reason_for_a_footage_shot_without_a_clip_says_so(self) -> None:
        assert SKELETON.why_not("f3") == (
            "shot 'f3' is footage and is found by its clip_id; it has no clip_id"
        )

    def test_the_reason_for_a_stranger_is_that_the_skeleton_does_not_know_it(self) -> None:
        assert SKELETON.why_not("zzz") == "names no shot or clip of the skeleton"

    def test_an_origin_that_does_not_exist_is_refused(self) -> None:
        with pytest.raises(ValueError, match=exactly(ORIGIN_RULE)):
            NameBook.closed({"s1": "drawn"}, {})

    def test_the_book_does_not_follow_the_dictionary_it_was_made_from(self) -> None:
        shots = {"s1": "generated"}
        book = NameBook.closed(shots, {})
        shots["s2"] = "generated"

        assert book.claims("s2") == ()


class TestScanning:
    def test_files_come_in_natural_order(self, folder: Path) -> None:
        touch(folder, "s10.mp4", "s2.mp4", "s100.mp4", "s1.mp4")

        assert names_of(scan_folder(folder, OPEN)) == ["s1.mp4", "s2.mp4", "s10.mp4", "s100.mp4"]

    def test_a_file_carries_its_path_and_claims(self, folder: Path) -> None:
        touch(folder, "s1_a2.mov")

        assert scan_folder(folder, OPEN).files == (
            ScannedFile(folder / "s1_a2.mov", (Claim("s1", 2, "generated"),)),
        )

    @pytest.mark.parametrize("extension", [*VIDEO_EXTENSIONS, ".MP4", ".Mov", ".MKV"])
    def test_every_video_extension_serves_a_video_shot(self, folder: Path, extension: str) -> None:
        touch(folder, f"s1{extension}")

        assert names_of(scan_folder(folder, OPEN)) == [f"s1{extension}"]

    @pytest.mark.parametrize("extension", [*PICTURE_EXTENSIONS, ".PNG", ".JpG"])
    def test_every_picture_extension_serves_a_still(self, folder: Path, extension: str) -> None:
        touch(folder, f"s1{extension}")

        assert names_of(scan_folder(folder, NameBook.open("still"))) == [f"s1{extension}"]

    def test_a_picture_beside_a_clip_is_left_over_and_does_not_make_it_ambiguous(
        self, folder: Path
    ) -> None:
        touch(folder, "s1.mp4", "s1.png")

        scan = scan_folder(folder, OPEN)

        assert names_of(scan) == ["s1.mp4"]
        assert left_over(scan) == {"s1.png": "a picture cannot serve the generated shot 's1'"}

    def test_a_video_for_a_still_is_left_over(self, folder: Path) -> None:
        touch(folder, "t1.mp4")

        assert left_over(scan_folder(folder, NameBook.open("still"))) == {
            "t1.mp4": "a video cannot serve the still shot 't1'"
        }

    def test_a_video_named_for_a_clip_serves_the_clip(self, folder: Path) -> None:
        touch(folder, "cam_a01.mp4")

        assert scan_folder(folder, SKELETON).files[0].claims == (
            Claim("cam_a01", 1, "footage", clip=True),
        )

    def test_a_picture_for_a_clip_is_left_over_with_the_clip_named(self, folder: Path) -> None:
        touch(folder, "cam_a01.png")

        assert left_over(scan_folder(folder, SKELETON)) == {
            "cam_a01.png": "a picture cannot serve the footage clip 'cam_a01'"
        }

    def test_a_stem_that_is_a_clip_and_a_shot_keeps_only_the_claims_the_extension_fits(
        self, folder: Path
    ) -> None:
        book = NameBook.closed({"s9": "still"}, {"f1": "s9"})
        touch(folder, "s9.mp4", "s9.png")

        scan = scan_folder(folder, book)

        assert [(f.path.name, f.claims) for f in scan.files] == [
            ("s9.mp4", (Claim("s9", 1, "footage", clip=True),)),
            ("s9.png", (Claim("s9", 1, "still"),)),
        ]

    @pytest.mark.parametrize(
        ("name", "reason"),
        [
            ("notes.txt", "unknown extension '.txt'"),
            ("s1.mp4.part", "unknown extension '.part'"),
            ("s1.avi", "unknown extension '.avi'"),
            ("s1.gif", "unknown extension '.gif'"),
            ("s1.wav", "unknown extension '.wav'"),
            ("README", "no extension"),
            (".DS_Store", "no extension"),
            (".mp4", "no extension"),
            (" ", "no extension"),
            ("s1.", "no extension"),
        ],
    )
    def test_an_unknown_extension_is_listed_with_the_reason(
        self, folder: Path, name: str, reason: str
    ) -> None:
        touch(folder, name)

        assert left_over(scan_folder(folder, OPEN)) == {name: reason}

    def test_a_name_that_is_no_id_is_listed_with_the_rule(self, folder: Path) -> None:
        touch(folder, "my shot.mp4", "сцена 1.mp4", "._s1.mp4")

        scan = scan_folder(folder, OPEN)

        assert scan.files == ()
        assert [item.name for item in scan.ignored] == ["._s1.mp4", "my shot.mp4", "сцена 1.mp4"]
        assert all(item.reason.endswith(ID_RULE) for item in scan.ignored)

    def test_a_name_of_no_shot_of_the_skeleton_is_listed(self, folder: Path) -> None:
        touch(folder, "s1.mp4", "s7.mp4", "readme.mp4")

        scan = scan_folder(folder, SKELETON)

        assert names_of(scan) == ["s1.mp4"]
        assert left_over(scan) == {
            "readme.mp4": "names no shot or clip of the skeleton",
            "s7.mp4": "names no shot or clip of the skeleton",
        }

    def test_the_file_of_a_footage_shot_named_by_the_shot_is_listed_with_the_hint(
        self, folder: Path
    ) -> None:
        touch(folder, "f1.mp4")

        assert left_over(scan_folder(folder, SKELETON)) == {
            "f1.mp4": "shot 'f1' is footage and is found by its clip_id; it has clip_id 'cam_a01'"
        }

    def test_a_folder_is_listed_and_not_entered(self, folder: Path) -> None:
        (folder / "inside").mkdir()
        touch(folder / "inside", "s1.mp4")

        scan = scan_folder(folder, OPEN)

        assert scan.files == ()
        assert left_over(scan) == {"inside": "a folder; bind does not look inside folders"}

    def test_a_link_to_a_folder_is_a_folder(self, folder: Path, tmp_path: Path) -> None:
        (tmp_path / "elsewhere").mkdir()
        (folder / "s1.mp4").symlink_to(tmp_path / "elsewhere")

        assert left_over(scan_folder(folder, OPEN)) == {
            "s1.mp4": "a folder; bind does not look inside folders"
        }

    def test_a_pipe_is_listed_and_never_opened(self, folder: Path) -> None:
        os.mkfifo(folder / "s1.mp4")

        assert left_over(scan_folder(folder, OPEN)) == {
            "s1.mp4": "not a regular file (a pipe, a socket or a device)"
        }

    def test_a_link_to_a_file_is_a_file_and_keeps_the_name_of_the_link(
        self, folder: Path, tmp_path: Path
    ) -> None:
        (tmp_path / "real.mp4").write_bytes(b"x")
        (folder / "s1.mp4").symlink_to(tmp_path / "real.mp4")

        assert scan_folder(folder, OPEN).files == (
            ScannedFile(folder / "s1.mp4", (Claim("s1", 1, "generated"),)),
        )

    def test_a_link_to_nothing_still_claims_its_shot_so_that_the_hole_is_seen(
        self, folder: Path
    ) -> None:
        (folder / "s1.mp4").symlink_to(folder / "nowhere.mp4")

        assert names_of(scan_folder(folder, OPEN)) == ["s1.mp4"]

    def test_a_link_loop_is_a_link_to_nothing(self, folder: Path) -> None:
        (folder / "s1.mp4").symlink_to(folder / "s1.mp4")

        assert names_of(scan_folder(folder, OPEN)) == ["s1.mp4"]

    def test_an_empty_folder_has_nothing(self, folder: Path) -> None:
        assert scan_folder(folder, OPEN) == FolderScan((), ())

    def test_a_hostile_name_stays_on_one_line_in_its_reason(self, folder: Path) -> None:
        touch(folder, "a.t\nxt")

        (item,) = scan_folder(folder, OPEN).ignored

        assert item.name == "a.t\nxt"
        assert item.reason == "unknown extension '.t\\nxt'"

    def test_a_name_that_is_not_text_is_listed_and_its_reason_is_plain(self, folder: Path) -> None:
        with open(os.fsencode(folder) + b"/\xff.mp4", "wb") as handle:
            handle.write(b"x")

        (item,) = scan_folder(folder, OPEN).ignored

        assert item.name == "\udcff.mp4"
        assert item.reason.isascii()

    def test_a_folder_with_spaces_and_unicode_in_its_name_is_scanned(self, tmp_path: Path) -> None:
        home = tmp_path / "мой проект 1"
        home.mkdir()
        touch(home, "s1.mp4")

        assert names_of(scan_folder(home, OPEN)) == ["s1.mp4"]

    def test_the_scan_is_logged(self, folder: Path, caplog: pytest.LogCaptureFixture) -> None:
        touch(folder, "s1.mp4", "s2.mp4", "notes.txt")

        with caplog.at_level(logging.INFO, logger="dvrkit.manifest_bind_folder"):
            scan_folder(folder, OPEN)

        assert [record.getMessage() for record in caplog.records] == [
            f"folder {folder}: 2 file(s) belong to shots, 1 left over"
        ]

    def test_each_leftover_is_logged_at_debug_level(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        touch(folder, "notes.txt")

        with caplog.at_level(logging.DEBUG, logger="dvrkit.manifest_bind_folder"):
            scan_folder(folder, OPEN)

        assert "leaving 'notes.txt': unknown extension '.txt'" in [
            record.getMessage() for record in caplog.records
        ]

    def test_nothing_is_written_or_changed(self, folder: Path) -> None:
        touch(folder, "s1.mp4", "notes.txt")
        before = {entry.name: entry.stat().st_mtime_ns for entry in folder.iterdir()}

        scan_folder(folder, OPEN)

        assert before == {entry.name: entry.stat().st_mtime_ns for entry in folder.iterdir()}


class TestScanningFails:
    def test_a_folder_that_is_not_there_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(BindInputError) as raised:
            scan_folder(tmp_path / "gone", OPEN)

        assert str(raised.value) == (
            f"cannot list the folder {tmp_path / 'gone'}: No such file or directory"
        )

    def test_a_file_is_not_a_folder(self, folder: Path) -> None:
        touch(folder, "s1.mp4")

        with pytest.raises(BindInputError) as raised:
            scan_folder(folder / "s1.mp4", OPEN)

        assert str(raised.value) == f"cannot list the folder {folder / 's1.mp4'}: Not a directory"

    def test_arguments_of_the_wrong_kind_are_refused(self, folder: Path) -> None:
        with pytest.raises(
            ValueError, match=exactly(f"folder must be a Path, got {quoted(str(folder))}")
        ):
            scan_folder(str(folder), OPEN)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=exactly("names must be a NameBook, got None")):
            scan_folder(folder, None)  # type: ignore[arg-type]
