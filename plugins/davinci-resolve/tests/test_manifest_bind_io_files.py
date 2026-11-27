"""dvr-manifest bind, output side: path text, manifest ids and the write that never replaces."""

from __future__ import annotations

import errno
import os
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from dvrkit.errors import ResolveError
from dvrkit.manifest_bind_io import (
    BindInputError,
    BindRefused,
    PathBook,
    derive_manifest_id,
    write_new_file,
)
from dvrkit.manifest_checks import Finding

NOON = datetime(2026, 10, 19, 12, 0, tzinfo=UTC)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    return home


@pytest.fixture
def strict_umask() -> Iterator[None]:
    previous = os.umask(0o077)
    yield
    os.umask(previous)


def no_staged_files(home: Path) -> bool:
    return not any(entry.name.endswith(".tmp") for entry in home.iterdir())


class TestPathBook:
    def test_a_file_below_the_folder_is_written_relative_to_it(self, folder: Path) -> None:
        (folder / "clips").mkdir()
        (folder / "clips" / "a.mp4").write_bytes(b"x")

        assert PathBook(folder).file_text(folder / "clips" / "a.mp4") == "clips/a.mp4"

    def test_a_file_outside_the_folder_is_written_absolute(self, tmp_path: Path) -> None:
        book = PathBook(tmp_path / "home")
        (tmp_path / "other").mkdir()
        (tmp_path / "other" / "a.mp4").write_bytes(b"x")

        assert book.file_text(tmp_path / "other" / "a.mp4") == str(
            (tmp_path / "other" / "a.mp4").resolve()
        )

    def test_a_sibling_whose_name_starts_like_the_folder_is_outside(self, tmp_path: Path) -> None:
        (tmp_path / "home").mkdir()
        (tmp_path / "home2").mkdir()

        text = PathBook(tmp_path / "home").file_text(tmp_path / "home2" / "a.mp4")

        assert text == str((tmp_path / "home2" / "a.mp4").resolve())

    def test_the_media_root_replaces_the_folder_as_the_base(self, tmp_path: Path) -> None:
        (tmp_path / "home").mkdir()
        (tmp_path / "media" / "clips").mkdir(parents=True)
        book = PathBook(tmp_path / "home", tmp_path / "media")

        assert book.file_text(tmp_path / "media" / "clips" / "a.mp4") == "clips/a.mp4"
        assert book.file_text(tmp_path / "home" / "a.mp4") == str(
            (tmp_path / "home" / "a.mp4").resolve()
        )

    def test_a_link_that_leaves_the_folder_is_written_as_its_target(self, tmp_path: Path) -> None:
        (tmp_path / "home").mkdir()
        (tmp_path / "far").mkdir()
        (tmp_path / "far" / "real.mp4").write_bytes(b"x")
        (tmp_path / "home" / "link.mp4").symlink_to(tmp_path / "far" / "real.mp4")

        text = PathBook(tmp_path / "home").file_text(tmp_path / "home" / "link.mp4")

        assert text == str((tmp_path / "far" / "real.mp4").resolve())

    def test_a_link_from_outside_that_enters_the_folder_is_written_relative(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "home").mkdir()
        (tmp_path / "far").mkdir()
        (tmp_path / "home" / "real.mp4").write_bytes(b"x")
        (tmp_path / "far" / "link.mp4").symlink_to(tmp_path / "home" / "real.mp4")

        assert PathBook(tmp_path / "home").file_text(tmp_path / "far" / "link.mp4") == "real.mp4"

    def test_a_folder_given_through_a_link_is_the_folder_it_leads_to(self, tmp_path: Path) -> None:
        (tmp_path / "real").mkdir()
        (tmp_path / "alias").symlink_to(tmp_path / "real")
        (tmp_path / "real" / "a.mp4").write_bytes(b"x")

        assert PathBook(tmp_path / "alias").file_text(tmp_path / "real" / "a.mp4") == "a.mp4"

    def test_spaces_and_unicode_survive(self, tmp_path: Path) -> None:
        home = tmp_path / "мой проект"
        (home / "кадры 1").mkdir(parents=True)

        assert PathBook(home).file_text(home / "кадры 1" / "план é.mp4") == "кадры 1/план é.mp4"

    def test_a_relative_folder_is_taken_from_the_working_folder(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(folder)

        assert PathBook(Path(".")).folder == folder.resolve()
        assert PathBook(Path("."), Path("clips")).media_root == folder.resolve() / "clips"

    def test_the_base_is_the_folder_without_a_media_root_and_the_root_with_one(
        self, tmp_path: Path
    ) -> None:
        assert PathBook(tmp_path).base == tmp_path.resolve()
        assert PathBook(tmp_path, tmp_path / "m").base == (tmp_path / "m").resolve()

    @pytest.mark.parametrize(
        ("root", "text"),
        [
            (None, None),
            ("home", "."),
            ("home/footage", "footage"),
            ("home/a/b", "a/b"),
        ],
        ids=["none", "the folder itself", "below", "two levels below"],
    )
    def test_the_media_root_is_relative_when_it_lies_below_the_manifest_folder(
        self, tmp_path: Path, root: str | None, text: str | None
    ) -> None:
        (tmp_path / "home" / "a" / "b").mkdir(parents=True)
        (tmp_path / "home" / "footage").mkdir()
        book = PathBook(tmp_path / "home", None if root is None else tmp_path / root)

        assert book.media_root_text() == text

    def test_a_media_root_elsewhere_is_written_absolute(self, tmp_path: Path) -> None:
        (tmp_path / "home").mkdir()
        (tmp_path / "media").mkdir()

        book = PathBook(tmp_path / "home", tmp_path / "media")

        assert book.media_root_text() == str((tmp_path / "media").resolve())


class TestManifestId:
    SHOTS = (("s1", "a" * 64), ("s2", "b" * 64), ("s3", None))

    def test_it_is_a_date_and_eight_hex_digits(self) -> None:
        assert re.fullmatch(r"bind-2026-10-19-[0-9a-f]{8}", derive_manifest_id(self.SHOTS, NOON))

    def test_the_same_shots_give_the_same_id_in_any_order(self) -> None:
        assert derive_manifest_id(self.SHOTS, NOON) == derive_manifest_id(
            tuple(reversed(self.SHOTS)), NOON
        )

    def test_the_time_of_day_does_not_matter_and_the_date_does(self) -> None:
        later = NOON + timedelta(hours=5)
        tomorrow = NOON + timedelta(days=1)

        assert derive_manifest_id(self.SHOTS, later) == derive_manifest_id(self.SHOTS, NOON)
        assert derive_manifest_id(self.SHOTS, tomorrow).startswith("bind-2026-10-20-")
        assert (
            derive_manifest_id(self.SHOTS, tomorrow)[-8:]
            == derive_manifest_id(self.SHOTS, NOON)[-8:]
        )

    def test_the_date_is_the_utc_date(self) -> None:
        evening = datetime(2026, 10, 19, 23, 30, tzinfo=timezone(timedelta(hours=-5)))

        assert derive_manifest_id(self.SHOTS, evening).startswith("bind-2026-10-20-")

    @pytest.mark.parametrize(
        "other",
        [
            (("s1", "a" * 64), ("s2", "c" * 64), ("s3", None)),
            (("s1", "a" * 64), ("s2", "b" * 64), ("s4", None)),
            (("s1", "a" * 64), ("s2", "b" * 64)),
            (("s1", "a" * 64), ("s2", "b" * 64), ("s3", "d" * 64)),
        ],
        ids=["a hash changes", "an id changes", "a shot is gone", "a shot gets a file"],
    )
    def test_other_shots_or_other_hashes_give_another_id(
        self, other: tuple[tuple[str, str | None], ...]
    ) -> None:
        assert derive_manifest_id(other, NOON) != derive_manifest_id(self.SHOTS, NOON)

    def test_a_shot_without_a_file_counts_the_same_whether_none_or_empty(self) -> None:
        assert derive_manifest_id([("s1", None)], NOON) == derive_manifest_id([("s1", "")], NOON)

    def test_the_boundary_between_an_id_and_a_hash_is_not_blurred(self) -> None:
        assert derive_manifest_id([("s1", "ab")], NOON) != derive_manifest_id([("s1a", "b")], NOON)
        assert derive_manifest_id([("a", "x"), ("b", "")], NOON) != derive_manifest_id(
            [("a", ""), ("b", "x")], NOON
        )

    def test_a_time_without_a_zone_is_refused(self) -> None:
        with pytest.raises(ValueError, match=r"^when must be a timezone-aware time$"):
            derive_manifest_id(self.SHOTS, datetime(2026, 10, 19, 12, 0))

    def test_no_shots_still_give_an_id(self) -> None:
        assert re.fullmatch(r"bind-2026-10-19-[0-9a-f]{8}", derive_manifest_id([], NOON))


class TestWriting:
    def test_the_text_lands_in_the_file(self, folder: Path) -> None:
        write_new_file(folder / "m.json", '{"é": 1}\n')

        assert (folder / "m.json").read_text(encoding="utf-8") == '{"é": 1}\n'

    @pytest.mark.usefixtures("strict_umask")
    def test_the_mode_is_644_whatever_the_umask_says(self, folder: Path) -> None:
        write_new_file(folder / "m.json", "{}")

        assert (folder / "m.json").stat().st_mode & 0o777 == 0o644

    def test_nothing_but_the_file_is_left_behind(self, folder: Path) -> None:
        write_new_file(folder / "m.json", "{}")

        assert [entry.name for entry in folder.iterdir()] == ["m.json"]

    def test_the_file_is_linked_and_not_renamed_so_that_a_late_file_survives(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[str] = []
        real_link, real_replace = os.link, os.replace

        def spy_link(source: Path, target: Path) -> None:
            calls.append("link")
            real_link(source, target)

        def spy_replace(source: Path, target: Path) -> None:
            calls.append("replace")
            real_replace(source, target)

        monkeypatch.setattr(os, "link", spy_link)
        monkeypatch.setattr(os, "replace", spy_replace)

        write_new_file(folder / "m.json", "{}")

        assert calls == ["link"]

    def test_the_write_is_logged(self, folder: Path, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level("INFO", logger="dvrkit.manifest_bind_io"):
            write_new_file(folder / "m.json", "é{}")

        assert [record.getMessage() for record in caplog.records] == [
            f"wrote {folder / 'm.json'} (4 bytes)"
        ]

    def test_an_existing_file_is_refused_and_keeps_its_content(self, folder: Path) -> None:
        (folder / "m.json").write_text("old", encoding="utf-8")

        with pytest.raises(BindInputError) as raised:
            write_new_file(folder / "m.json", "new")

        assert (
            str(raised.value) == f"{folder / 'm.json'} already exists; bind never overwrites a file"
        )
        assert (folder / "m.json").read_text(encoding="utf-8") == "old"
        assert no_staged_files(folder)

    def test_a_link_to_nothing_counts_as_existing(self, folder: Path) -> None:
        (folder / "m.json").symlink_to(folder / "nowhere.json")

        with pytest.raises(BindInputError, match="already exists"):
            write_new_file(folder / "m.json", "new")

        assert not (folder / "nowhere.json").exists()

    def test_a_folder_of_that_name_counts_as_existing(self, folder: Path) -> None:
        (folder / "m.json").mkdir()

        with pytest.raises(BindInputError, match="already exists"):
            write_new_file(folder / "m.json", "new")

    def test_a_file_that_appears_while_the_text_is_written_is_not_overwritten(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = folder / "m.json"
        real_fsync = os.fsync

        def late_arrival(descriptor: int) -> None:
            target.write_text("intruder", encoding="utf-8")
            real_fsync(descriptor)

        monkeypatch.setattr(os, "fsync", late_arrival)

        with pytest.raises(BindInputError) as raised:
            write_new_file(target, "new")

        assert str(raised.value) == (
            f"{target} appeared while the manifest was built; it was not overwritten"
        )
        assert target.read_text(encoding="utf-8") == "intruder"
        assert no_staged_files(folder)

    def test_where_hard_links_are_not_possible_the_file_is_renamed_into_place(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def no_links(source: object, target: object) -> None:
            raise OSError(errno.EPERM, "Operation not permitted")

        monkeypatch.setattr(os, "link", no_links)

        with caplog.at_level("WARNING", logger="dvrkit.manifest_bind_io"):
            write_new_file(folder / "m.json", "{}")

        assert (folder / "m.json").read_text(encoding="utf-8") == "{}"
        assert (folder / "m.json").stat().st_mode & 0o777 == 0o644
        assert no_staged_files(folder)
        assert [record.getMessage() for record in caplog.records] == [
            f"no hard link for {folder / 'm.json'} ([Errno 1] Operation not permitted); "
            "renaming instead"
        ]

    def test_without_hard_links_a_file_that_appeared_meanwhile_is_still_not_overwritten(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        target = folder / "m.json"
        real_fsync = os.fsync

        def late_arrival(descriptor: int) -> None:
            target.write_text("intruder", encoding="utf-8")
            real_fsync(descriptor)

        def no_links(source: object, destination: object) -> None:
            raise OSError(errno.EPERM, "Operation not permitted")

        monkeypatch.setattr(os, "fsync", late_arrival)
        monkeypatch.setattr(os, "link", no_links)

        with pytest.raises(BindInputError, match="appeared while the manifest was built"):
            write_new_file(target, "new")

        assert target.read_text(encoding="utf-8") == "intruder"
        assert no_staged_files(folder)

    def test_a_folder_that_is_not_there_is_named(self, folder: Path) -> None:
        target = folder / "gone" / "m.json"

        with pytest.raises(BindInputError) as raised:
            write_new_file(target, "{}")

        assert str(raised.value) == f"cannot write next to {target}: No such file or directory"

    def test_a_full_disk_leaves_no_file_and_no_half_file(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def full(descriptor: int) -> None:
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(os, "fsync", full)

        with pytest.raises(BindInputError) as raised:
            write_new_file(folder / "m.json", "{}")

        assert str(raised.value) == (f"cannot write {folder / 'm.json'}: No space left on device")
        assert list(folder.iterdir()) == []


class TestRefusals:
    def test_a_refusal_carries_the_findings_that_caused_it(self) -> None:
        found = Finding("fail", "duplicate_id", "/shots/1/shot_id", "shot_id 's1' appears twice")

        refusal = BindRefused("the skeleton fails the checker", [found])

        assert str(refusal) == "the skeleton fails the checker"
        assert refusal.findings == (found,)

    def test_a_refusal_needs_no_findings(self) -> None:
        assert BindRefused("the frame rates differ").findings == ()

    def test_the_two_ways_to_stop_are_told_apart(self) -> None:
        assert issubclass(BindRefused, ResolveError)
        assert issubclass(BindInputError, ResolveError)
        assert not issubclass(BindRefused, BindInputError)
        assert not issubclass(BindInputError, BindRefused)
