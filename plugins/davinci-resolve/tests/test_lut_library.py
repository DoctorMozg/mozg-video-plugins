"""A look lands in both folders once, under a name made from its content, never overwritten."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn, cast

import pytest
from conftest import Studio
from dvrkit.errors import ResolveError
from dvrkit.lut_library import DIGEST_LENGTH, LutLibrary, safe_stem
from resolve_fakes import FakeItem

TEXT = 'TITLE "a"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n'
OTHER_LOOK = "someone else's look"


@pytest.fixture
def record(tmp_path: Path) -> Path:
    return tmp_path / "record"


@pytest.fixture
def library_dir(tmp_path: Path) -> Path:
    return tmp_path / "resolve" / "LUT"


@pytest.fixture
def make_library(record: Path, library_dir: Path) -> Callable[[str], LutLibrary]:
    def make(folder: str = "looks") -> LutLibrary:
        return LutLibrary(folder, record, library_dir)

    return make


@pytest.fixture
def library(make_library: Callable[[str], LutLibrary]) -> LutLibrary:
    return make_library("looks")


@pytest.fixture
def taken(library: LutLibrary, library_dir: Path) -> Path:
    """The place the look of TEXT would go in Resolve's folder, holding another look."""
    place = library_dir / library.relative_name("gritty", TEXT)
    place.parent.mkdir(parents=True)
    place.write_text(OTHER_LOOK)
    return place


class TestRelativeName:
    def test_it_is_the_folder_the_stem_and_a_digest_of_the_text(self, library: LutLibrary) -> None:
        name = library.relative_name("gritty", TEXT)

        folder, file = name.split("/")
        assert folder == "looks"
        assert file.startswith("gritty_")
        assert file.endswith(".cube")
        assert len(file) == len("gritty_.cube") + DIGEST_LENGTH

    def test_the_digest_is_ten_hex_characters_of_the_sha256_of_the_text(
        self, library: LutLibrary
    ) -> None:
        digest = hashlib.sha256(TEXT.encode("ascii")).hexdigest()[:10]

        assert library.relative_name("gritty", TEXT) == f"looks/gritty_{digest}.cube"

    def test_the_same_text_always_gives_the_same_name(self, library: LutLibrary) -> None:
        assert library.relative_name("gritty", TEXT) == library.relative_name("gritty", TEXT)

    def test_one_changed_digit_gives_another_name(self, library: LutLibrary) -> None:
        other = TEXT.replace("0 0 0", "0 0 1")

        assert library.relative_name("gritty", TEXT) != library.relative_name("gritty", other)

    def test_a_different_line_ending_is_a_different_look(self, library: LutLibrary) -> None:
        crlf = TEXT.replace("\n", "\r\n")

        assert library.relative_name("gritty", TEXT) != library.relative_name("gritty", crlf)

    def test_the_same_text_under_two_stems_differs_only_in_the_stem(
        self, library: LutLibrary
    ) -> None:
        first = library.relative_name("gritty", TEXT)
        second = library.relative_name("soft", TEXT)

        assert first.removeprefix("looks/gritty_") == second.removeprefix("looks/soft_")

    @pytest.mark.parametrize("stem", ["a", "x" * 40, "Under_Score9", "123", "_"])
    def test_a_stem_of_any_allowed_kind_and_length_is_taken(
        self, library: LutLibrary, stem: str
    ) -> None:
        assert library.relative_name(stem, TEXT).startswith(f"looks/{stem}_")

    @pytest.mark.parametrize(
        "bad",
        [
            "",
            "../up",
            "..",
            "a/b",
            "with space",
            "x" * 41,
            "dot.dot",
            "dash-ed",
            "back\\slash",
            "name\n",
            " a",
            "a ",
            "é",
            "名",
        ],
    )
    def test_a_stem_that_could_leave_the_folder_or_is_not_plain_ascii_is_refused(
        self, library: LutLibrary, bad: str
    ) -> None:
        with pytest.raises(ValueError, match="the LUT name must be 1 to 40 letters"):
            library.relative_name(bad, TEXT)

    @pytest.mark.parametrize("bad", [None, 5, b"stem"])
    def test_a_stem_that_is_not_text_is_refused(self, library: LutLibrary, bad: object) -> None:
        with pytest.raises(ValueError, match="the LUT name must be"):
            library.relative_name(cast("str", bad), TEXT)

    @pytest.mark.parametrize("empty", ["", " ", "\n\n", "\t \r\n"])
    def test_text_with_nothing_in_it_is_refused(self, library: LutLibrary, empty: str) -> None:
        with pytest.raises(ValueError, match="the LUT text is empty"):
            library.relative_name("gritty", empty)

    def test_text_that_is_not_ascii_is_refused_naming_the_character_and_place(
        self, library: LutLibrary
    ) -> None:
        with pytest.raises(ValueError, match="'é' at position 7 is not"):
            library.relative_name("gritty", 'TITLE "é"\n')

    @pytest.mark.parametrize("bad", [None, 5, b"0 0 0"])
    def test_text_that_is_not_a_str_is_refused(self, library: LutLibrary, bad: object) -> None:
        with pytest.raises(ValueError, match="the LUT text must be a str"):
            library.relative_name("gritty", cast("str", bad))

    def test_asking_for_a_name_writes_nothing(
        self, library: LutLibrary, record: Path, library_dir: Path
    ) -> None:
        library.relative_name("gritty", TEXT)

        assert not record.exists()
        assert not library_dir.exists()


class TestSafeStem:
    @pytest.mark.parametrize(
        ("name", "stem"),
        [
            ("harbour_warm", "harbour_warm"),
            ("series look-2", "series_look_2"),
            ("тёплый", "______"),
            ("x" * 50, "x" * 40),
        ],
    )
    def test_any_other_character_becomes_an_underscore_and_it_is_cut_to_forty(
        self, library: LutLibrary, name: str, stem: str
    ) -> None:
        assert safe_stem(name) == stem
        assert library.relative_name(safe_stem(name), TEXT).startswith(f"looks/{stem}_")

    @pytest.mark.parametrize("bad", ["", None, 3])
    def test_a_stem_that_is_no_text_is_refused(self, bad: object) -> None:
        with pytest.raises(ValueError, match="the stem must be a non-empty str"):
            safe_stem(cast("str", bad))


class TestInstall:
    def test_the_text_lands_in_the_record_and_in_resolves_library(
        self, library: LutLibrary, record: Path, library_dir: Path
    ) -> None:
        relative = library.install("gritty", TEXT)

        assert (library_dir / relative).read_text() == TEXT
        assert (record / Path(relative).name).read_text() == TEXT

    def test_the_record_keeps_no_folder_and_the_library_keeps_the_look_folder(
        self, library: LutLibrary, record: Path, library_dir: Path
    ) -> None:
        relative = library.install("gritty", TEXT)

        assert [p.relative_to(record).as_posix() for p in record.rglob("*.cube")] == [
            Path(relative).name
        ]
        assert [p.relative_to(library_dir).as_posix() for p in library_dir.rglob("*.cube")] == [
            relative
        ]

    def test_it_returns_the_name_it_would_have_given(self, library: LutLibrary) -> None:
        assert library.install("gritty", TEXT) == library.relative_name("gritty", TEXT)

    def test_the_bytes_are_the_text_exactly_without_any_line_ending_change(
        self, library: LutLibrary, library_dir: Path
    ) -> None:
        crlf = TEXT.replace("\n", "\r\n").rstrip("\r\n")

        relative = library.install("gritty", crlf)

        assert (library_dir / relative).read_bytes() == crlf.encode("ascii")

    def test_installing_the_same_look_twice_changes_nothing(
        self, library: LutLibrary, library_dir: Path
    ) -> None:
        relative = library.install("gritty", TEXT)
        written = (library_dir / relative).stat().st_mtime_ns

        assert library.install("gritty", TEXT) == relative
        assert (library_dir / relative).stat().st_mtime_ns == written

    def test_a_look_with_windows_line_endings_can_be_installed_again(
        self, library: LutLibrary
    ) -> None:
        crlf = TEXT.replace("\n", "\r\n")

        first = library.install("gritty", crlf)

        assert library.install("gritty", crlf) == first

    def test_a_look_without_a_final_newline_can_be_installed_again(
        self, library: LutLibrary
    ) -> None:
        text = TEXT.rstrip("\n")

        first = library.install("gritty", text)

        assert library.install("gritty", text) == first

    def test_many_repeated_installs_leave_one_file_in_each_folder(
        self, library: LutLibrary, record: Path, library_dir: Path
    ) -> None:
        for _ in range(5):
            library.install("gritty", TEXT)

        assert len(list(record.iterdir())) == 1
        assert len(list((library_dir / "looks").iterdir())) == 1

    def test_a_changed_look_gets_its_own_file_and_leaves_the_old_one(
        self, library: LutLibrary, library_dir: Path
    ) -> None:
        old = library.install("gritty", TEXT)

        new = library.install("gritty", TEXT.replace("1 1 1", "1 1 0.9"))

        assert new != old
        assert (library_dir / old).read_text() == TEXT

    def test_the_same_text_under_two_stems_is_two_files(
        self, library: LutLibrary, library_dir: Path
    ) -> None:
        library.install("gritty", TEXT)
        library.install("soft", TEXT)

        assert len(list((library_dir / "looks").iterdir())) == 2

    def test_two_folders_keep_their_own_copies_in_one_record(
        self, make_library: Callable[[str], LutLibrary], record: Path, library_dir: Path
    ) -> None:
        first = make_library("looks").install("gritty", TEXT)
        second = make_library("other").install("gritty", TEXT)

        assert first.split("/")[1] == second.split("/")[1]
        assert (library_dir / first).is_file()
        assert (library_dir / second).is_file()
        assert len(list(record.iterdir())) == 1

    def test_other_text_under_the_name_is_refused_and_left_alone(
        self, library: LutLibrary, taken: Path
    ) -> None:
        with pytest.raises(ResolveError, match="already holds another look under this name"):
            library.install("gritty", TEXT)

        assert taken.read_text() == OTHER_LOOK

    def test_an_empty_file_under_the_name_is_another_look(
        self, library: LutLibrary, taken: Path
    ) -> None:
        taken.write_bytes(b"")

        with pytest.raises(ResolveError, match="not overwriting it"):
            library.install("gritty", TEXT)

        assert taken.read_bytes() == b""

    @pytest.mark.parametrize(
        "held",
        [TEXT + "\n", TEXT.rstrip(), TEXT.replace("\n", "\r\n"), " " + TEXT, TEXT.upper()],
        ids=["extra_newline", "no_final_newline", "windows_endings", "leading_space", "upper_case"],
    )
    def test_a_file_that_differs_only_a_little_is_still_another_look(
        self, library: LutLibrary, taken: Path, held: str
    ) -> None:
        taken.write_bytes(held.encode("ascii"))

        with pytest.raises(ResolveError, match="not overwriting it"):
            library.install("gritty", TEXT)

        assert taken.read_bytes() == held.encode("ascii")

    def test_a_file_that_is_not_text_is_named_instead_of_crashing(
        self, library: LutLibrary, taken: Path
    ) -> None:
        taken.write_bytes(b"\xff\xfe\x00")

        with pytest.raises(ResolveError, match=r"not overwriting it"):
            library.install("gritty", TEXT)

        assert taken.read_bytes() == b"\xff\xfe\x00"

    def test_a_refusal_in_the_library_leaves_the_look_in_the_record(
        self, library: LutLibrary, record: Path, taken: Path
    ) -> None:
        with pytest.raises(ResolveError, match="not overwriting it"):
            library.install("gritty", TEXT)

        # The record is written first, so the user can see the look the library refused.
        assert [p.read_text() for p in record.iterdir()] == [TEXT]

    def test_other_text_in_the_record_is_refused_and_the_library_is_not_touched(
        self, library: LutLibrary, record: Path, library_dir: Path
    ) -> None:
        held = record / Path(library.relative_name("gritty", TEXT)).name
        record.mkdir()
        held.write_text(OTHER_LOOK)

        with pytest.raises(ResolveError, match=f"{held} already holds another look"):
            library.install("gritty", TEXT)

        assert held.read_text() == OTHER_LOOK
        assert not library_dir.exists()

    def test_a_look_already_in_the_library_but_not_in_the_record_is_recorded(
        self, library: LutLibrary, record: Path, library_dir: Path
    ) -> None:
        relative = library.install("gritty", TEXT)
        (record / Path(relative).name).unlink()
        written = (library_dir / relative).stat().st_mtime_ns

        assert library.install("gritty", TEXT) == relative
        assert (record / Path(relative).name).read_text() == TEXT
        assert (library_dir / relative).stat().st_mtime_ns == written

    def test_a_look_already_in_the_record_but_not_in_the_library_is_installed(
        self, library: LutLibrary, record: Path, library_dir: Path
    ) -> None:
        relative = library.install("gritty", TEXT)
        (library_dir / relative).unlink()

        assert library.install("gritty", TEXT) == relative
        assert (library_dir / relative).read_text() == TEXT

    def test_a_library_folder_that_cannot_be_made_is_named_with_its_path(
        self, record: Path, tmp_path: Path
    ) -> None:
        blocker = tmp_path / "not-a-folder"
        blocker.write_text("a file where the library should be")
        library = LutLibrary("looks", record, blocker / "LUT")

        with pytest.raises(ResolveError, match=r"cannot write the LUT .*not-a-folder"):
            library.install("gritty", TEXT)

    def test_a_record_folder_that_cannot_be_made_stops_before_the_library_is_written(
        self, library_dir: Path, tmp_path: Path
    ) -> None:
        blocker = tmp_path / "not-a-folder"
        blocker.write_text("a file where the record should be")
        library = LutLibrary("looks", blocker / "record", library_dir)

        with pytest.raises(ResolveError, match=r"cannot write the LUT .*not-a-folder"):
            library.install("gritty", TEXT)

        assert not library_dir.exists()

    def test_a_folder_in_the_place_of_the_file_is_named_instead_of_crashing(
        self, library: LutLibrary, library_dir: Path
    ) -> None:
        (library_dir / library.relative_name("gritty", TEXT)).mkdir(parents=True)

        with pytest.raises(ResolveError, match="cannot write the LUT"):
            library.install("gritty", TEXT)

    def test_a_refused_stem_writes_nothing(
        self, library: LutLibrary, record: Path, library_dir: Path
    ) -> None:
        with pytest.raises(ValueError, match="the LUT name"):
            library.install("../up", TEXT)

        assert not record.exists()
        assert not library_dir.exists()

    @pytest.mark.parametrize("text", ["", "  \n", "TITLE é"])
    def test_refused_text_writes_nothing(
        self, library: LutLibrary, record: Path, library_dir: Path, text: str
    ) -> None:
        with pytest.raises(ValueError, match=r"the LUT text|a \.cube must be ASCII"):
            library.install("gritty", text)

        assert not record.exists()
        assert not library_dir.exists()

    def test_what_is_written_and_what_is_already_there_are_logged_with_their_paths(
        self,
        library: LutLibrary,
        record: Path,
        library_dir: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        relative = library.relative_name("gritty", TEXT)
        files = [record / Path(relative).name, library_dir / relative]
        with caplog.at_level("INFO", logger="dvrkit.lut_library"):
            library.install("gritty", TEXT)
            library.install("gritty", TEXT)

        assert [entry.getMessage() for entry in caplog.records] == [
            *(f"LUT written: {path}" for path in files),
            *(f"LUT already in place: {path}" for path in files),
        ]

    def test_the_reason_a_write_failed_is_in_the_message_and_kept_as_the_cause(
        self, library: LutLibrary, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        reason = PermissionError("the folder is read-only")

        def refuse(*args: object, **kwargs: object) -> NoReturn:
            raise reason

        monkeypatch.setattr(Path, "mkdir", refuse)

        with pytest.raises(
            ResolveError, match=r"cannot write the LUT .*\.cube: the folder is read-only"
        ) as raised:
            library.install("gritty", TEXT)

        assert raised.value.__cause__ is reason

    def test_a_failed_write_is_logged_as_an_error(
        self, record: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        blocker = tmp_path / "not-a-folder"
        blocker.write_text("a file")
        library = LutLibrary("looks", record, blocker / "LUT")

        with caplog.at_level("ERROR", logger="dvrkit.lut_library"), pytest.raises(ResolveError):
            library.install("gritty", TEXT)

        assert "cannot write the LUT" in caplog.text


class TestResolveSeesTheInstalledLook:
    def test_the_name_install_returns_is_the_one_resolve_accepts_after_a_refresh(
        self, studio: Studio, library: LutLibrary, library_dir: Path
    ) -> None:
        timeline = studio.project.pool.CreateEmptyTimeline("graded")
        start = timeline.GetStartFrame()
        item = FakeItem(timeline, "video", 1, start, start + 30, (0, 30), "clip")
        timeline.add(item)
        studio.project.lut_root = library_dir
        relative = library.install("gritty", TEXT)
        graph = item.GetNodeGraph()

        assert graph.SetLUT(1, relative) is False

        studio.project.RefreshLUTList()
        assert graph.SetLUT(1, relative) is True
        assert graph.GetLUT(1) == relative


class TestConstruction:
    @pytest.mark.parametrize(
        "bad",
        ["", "..", "a/b", "/abs", "folder\n", "x" * 41, "with space", "é", "a.b", "a-b", "a\\b"],
    )
    def test_a_folder_that_could_leave_the_library_is_refused(
        self, record: Path, library_dir: Path, bad: str
    ) -> None:
        with pytest.raises(ValueError, match="the LUT folder must be 1 to 40 letters"):
            LutLibrary(bad, record, library_dir)

    @pytest.mark.parametrize("folder", ["a", "x" * 40, "Look_2", "7"])
    def test_a_folder_of_any_allowed_kind_and_length_is_taken(
        self, record: Path, library_dir: Path, folder: str
    ) -> None:
        name = LutLibrary(folder, record, library_dir).relative_name("s", TEXT)

        assert name.startswith(f"{folder}/")

    def test_a_folder_that_is_not_text_is_refused(self, record: Path, library_dir: Path) -> None:
        with pytest.raises(ValueError, match="the LUT folder must be"):
            LutLibrary(cast("str", None), record, library_dir)

    def test_a_record_folder_given_as_text_is_refused(self, library_dir: Path) -> None:
        with pytest.raises(ValueError, match=r"record_dir must be a pathlib\.Path"):
            LutLibrary("looks", cast("Path", "record"), library_dir)

    def test_a_library_folder_given_as_text_is_refused(self, record: Path) -> None:
        with pytest.raises(ValueError, match=r"library_dir must be a pathlib\.Path"):
            LutLibrary("looks", record, cast("Path", "library"))

    def test_nothing_is_created_by_building_a_library(
        self, record: Path, library_dir: Path
    ) -> None:
        LutLibrary("looks", record, library_dir)

        assert not record.exists()
        assert not library_dir.exists()
