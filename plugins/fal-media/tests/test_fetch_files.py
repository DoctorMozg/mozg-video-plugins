"""Names, the exclusive `.part`, and moves that never replace anything."""

from __future__ import annotations

import errno
import logging
import os
import stat
from pathlib import Path

import pytest
from falkit.fetch_files import (
    MAX_REJECTED_COPIES,
    MAX_STEM_CHARS,
    PathTakenError,
    Slot,
    discard_part,
    extension_for,
    named_by_type,
    numbered_stems,
    open_part,
    publish,
    quarantine,
    require_stem,
    reserve,
    safe_stem,
)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "out"
    path.mkdir()
    return path


@pytest.fixture
def slot(folder: Path) -> Slot:
    return reserve(folder, "clip", ".mp4")


def written(slot: Slot, content: bytes = b"video bytes") -> Slot:
    with open_part(slot) as part:
        part.write(content)
    return slot


def names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


class TestSafeStem:
    @pytest.mark.parametrize(
        ("text", "stem"),
        [
            ("clip", "clip"),
            ("fal-ai_bytedance.v2", "fal-ai_bytedance.v2"),
            ("my clip (1)", "my_clip_1"),
            ("a/b\\c", "a_b_c"),
            ("../../etc/passwd", "etc_passwd"),
            (".hidden", "hidden"),
            ("-rf", "rf"),
            ("a" + "ф" * 3 + "b", "a_b"),
            ("a\nb\x00c", "a_b_c"),
            ("a  \t b", "a_b"),
            ("x." * 3, "x.x.x"),
        ],
    )
    def test_anything_outside_letters_digits_and_dots_dashes_becomes_one_underscore(
        self, text: str, stem: str
    ) -> None:
        assert safe_stem(text) == stem

    @pytest.mark.parametrize("text", ["", "...", "---", "___", "фф", "/", ".-_"])
    def test_a_name_that_leaves_nothing_gets_the_fallback(self, text: str) -> None:
        assert safe_stem(text) == "file"
        assert safe_stem(text, "output") == "output"

    def test_a_long_name_is_cut_without_ending_in_a_separator(self) -> None:
        stem = safe_stem("a" * (MAX_STEM_CHARS - 1) + "-" + "b" * 50)

        assert stem == "a" * (MAX_STEM_CHARS - 1)

    def test_a_name_of_exactly_the_limit_is_kept(self) -> None:
        assert safe_stem("a" * MAX_STEM_CHARS) == "a" * MAX_STEM_CHARS


class TestRequireStem:
    @pytest.mark.parametrize("text", ["clip", "Shot_01-take.2", "a", "7up", "a" * MAX_STEM_CHARS])
    def test_a_plain_name_is_kept_as_it_is(self, text: str) -> None:
        assert require_stem(text) == text

    @pytest.mark.parametrize(
        "text",
        [
            "",
            ".hidden",
            "-rf",
            "_x",
            "a b",
            "a/b",
            "a\\b",
            "..",
            "a\nb",
            "café",
            "a" * (MAX_STEM_CHARS + 1),
            None,
            5,
            b"clip",
        ],
    )
    def test_a_name_that_would_need_changing_is_refused(self, text: object) -> None:
        with pytest.raises(ValueError, match="name must start with a letter or digit"):
            require_stem(text)


class TestNumberedStems:
    def test_one_file_keeps_the_name_as_it_is(self) -> None:
        assert numbered_stems("clip", 1) == ("clip",)

    def test_several_files_are_numbered_from_one(self) -> None:
        assert numbered_stems("clip", 3) == ("clip-1", "clip-2", "clip-3")

    def test_the_last_of_a_hundred_files_is_still_a_name_a_person_could_have_chosen(self) -> None:
        stems = numbered_stems("a" * MAX_STEM_CHARS, 100)

        assert stems[0] == "a" * 76 + "-1"
        assert stems[-1] == "a" * 76 + "-100"
        assert {len(stem) for stem in stems} <= set(range(1, MAX_STEM_CHARS + 1))
        assert len(set(stems)) == 100
        assert [require_stem(stem) for stem in stems] == list(stems)

    def test_a_name_is_cut_the_same_way_whatever_the_count(self) -> None:
        assert numbered_stems("b" * MAX_STEM_CHARS, 2) == ("b" * 76 + "-1", "b" * 76 + "-2")

    def test_a_name_that_ends_in_a_number_stays_unambiguous(self) -> None:
        assert numbered_stems("take-1", 2) == ("take-1-1", "take-1-2")

    @pytest.mark.parametrize("stem", ["", "../x", "a b", ".hidden", None, 5])
    def test_the_name_must_be_one_a_person_would_choose(self, stem: object) -> None:
        with pytest.raises(ValueError, match="name must start with a letter or digit"):
            numbered_stems(stem, 2)  # type: ignore[arg-type]

    @pytest.mark.parametrize("count", [0, -1, 101, True, False, 2.0, "2", None])
    def test_the_count_must_be_a_whole_number_from_one_to_a_hundred(self, count: object) -> None:
        with pytest.raises(ValueError, match="count must be a whole number from 1 to 100"):
            numbered_stems("clip", count)  # type: ignore[arg-type]

    def test_a_hundred_files_are_allowed(self) -> None:
        assert len(numbered_stems("clip", 100)) == 100


class TestExtension:
    @pytest.mark.parametrize(
        ("url", "kind", "extension"),
        [
            ("https://v3.fal.media/files/a/out.mp4", None, ".mp4"),
            ("https://v3.fal.media/files/a/OUT.MP4", "image", ".mp4"),
            ("https://v3.fal.media/files/a/out.webm?token=1", "video", ".webm"),
            ("https://v3.fal.media/files/a/out.jpeg", None, ".jpeg"),
            ("https://v3.fal.media/files/a/out%2Epng", None, ".png"),
            ("https://v3.fal.media/files/a/out.m4a", "music", ".m4a"),
            ("https://v3.fal.media/files/a/out", "video", ".mp4"),
            ("https://v3.fal.media/files/a/out", "image", ".png"),
            ("https://v3.fal.media/files/a/out", "speech", ".mp3"),
            ("https://v3.fal.media/files/a/out", "music", ".mp3"),
            ("https://v3.fal.media/files/a/out", "sound", ".bin"),
            ("https://v3.fal.media/files/a/out.wav", "sound", ".wav"),
            ("https://v3.fal.media/files/a/out", None, ".bin"),
            ("https://v3.fal.media/files/a/out.bin", "video", ".mp4"),
            ("https://v3.fal.media/files/a/out.sh", None, ".bin"),
            ("https://v3.fal.media/files/a/out.exe", "other", ".bin"),
            ("https://[bad/out.mp4", "video", ".mp4"),
        ],
    )
    def test_url_suffix_then_kind_then_a_neutral_one(
        self, url: str, kind: str | None, extension: str
    ) -> None:
        assert extension_for(url, kind) == extension

    @pytest.mark.parametrize(
        "suffix",
        [
            *(".mp4", ".mov", ".webm", ".mkv"),
            *(".png", ".jpg", ".jpeg", ".webp", ".gif"),
            *(".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"),
        ],
    )
    def test_every_media_suffix_is_taken_from_the_url(self, suffix: str) -> None:
        assert extension_for(f"https://v3.fal.media/files/a/out{suffix}", None) == suffix


class TestASoundNamedByItsType:
    @pytest.mark.parametrize(
        ("content_type", "name"),
        [
            ("audio/wav", "bed.wav"),
            ("audio/x-wav", "bed.wav"),
            ("Audio/WAV; charset=binary", "bed.wav"),
            ("audio/mpeg", "bed.mp3"),
            ("audio/flac", "bed.flac"),
            ("audio/ogg", "bed.ogg"),
            ("audio/mp4", "bed.m4a"),
            ("application/octet-stream", "bed.bin"),
            ("video/mp4", "bed.bin"),
            ("", "bed.bin"),
            (None, "bed.bin"),
        ],
    )
    def test_a_sound_named_bin_takes_the_suffix_of_its_audio_type(
        self, folder: Path, content_type: str | None, name: str
    ) -> None:
        slot = reserve(folder, "bed", ".bin")

        named = named_by_type(slot, "sound", content_type)

        assert (named.final.name, named.part) == (name, slot.part)

    def test_a_suffix_the_link_gave_is_kept(self, folder: Path) -> None:
        slot = reserve(folder, "bed", ".flac")

        assert named_by_type(slot, "sound", "audio/wav") == slot

    @pytest.mark.parametrize("kind", ["video", "image", "speech", "music", None])
    def test_only_a_sound_is_named_by_its_type(self, folder: Path, kind: str | None) -> None:
        slot = reserve(folder, "bed", ".bin")

        assert named_by_type(slot, kind, "audio/wav") == slot


class TestReserve:
    def test_a_free_name_gives_a_final_path_and_a_part_next_to_it(self, folder: Path) -> None:
        slot = reserve(folder, "clip", ".mp4")

        assert slot.final == folder / "clip.mp4"
        assert slot.part == folder / "clip.mp4.part"
        assert names(folder) == []

    def test_a_missing_folder_is_made_with_its_parents(self, tmp_path: Path) -> None:
        slot = reserve(tmp_path / "a" / "b", "clip", ".mp4")

        assert slot.final.parent.is_dir()

    def test_a_folder_that_is_a_file_is_refused_in_words(self, tmp_path: Path) -> None:
        (tmp_path / "taken").write_text("x", encoding="utf-8")

        with pytest.raises(PathTakenError, match="exists and is not a folder"):
            reserve(tmp_path / "taken", "clip", ".mp4")

    def test_a_folder_below_a_file_is_refused_in_words(self, tmp_path: Path) -> None:
        (tmp_path / "taken").write_text("x", encoding="utf-8")

        with pytest.raises(PathTakenError, match="exists and is not a folder"):
            reserve(tmp_path / "taken" / "inner", "clip", ".mp4")

    def test_a_file_that_is_there_is_never_replaced(self, folder: Path) -> None:
        (folder / "clip.mp4").write_bytes(b"precious")

        with pytest.raises(PathTakenError, match="already exists and is never replaced"):
            reserve(folder, "clip", ".mp4")

        assert (folder / "clip.mp4").read_bytes() == b"precious"

    def test_a_part_that_is_there_blocks_the_name_too(self, folder: Path) -> None:
        (folder / "clip.mp4.part").write_bytes(b"someone else's download")

        with pytest.raises(PathTakenError, match=r"clip\.mp4\.part already exists"):
            reserve(folder, "clip", ".mp4")

    def test_a_folder_at_the_name_blocks_it(self, folder: Path) -> None:
        (folder / "clip.mp4").mkdir()

        with pytest.raises(PathTakenError):
            reserve(folder, "clip", ".mp4")

    def test_a_dangling_link_at_the_name_blocks_it(self, folder: Path) -> None:
        (folder / "clip.mp4").symlink_to(folder / "nowhere")

        with pytest.raises(PathTakenError):
            reserve(folder, "clip", ".mp4")

        assert not (folder / "nowhere").exists()

    def test_a_link_to_a_file_at_the_name_blocks_it(self, folder: Path, tmp_path: Path) -> None:
        target = tmp_path / "elsewhere.mp4"
        target.write_bytes(b"keep")
        (folder / "clip.mp4").symlink_to(target)

        with pytest.raises(PathTakenError):
            reserve(folder, "clip", ".mp4")

        assert target.read_bytes() == b"keep"

    def test_the_refusal_is_logged(self, folder: Path, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_files")
        (folder / "clip.mp4").write_bytes(b"x")

        with pytest.raises(PathTakenError):
            reserve(folder, "clip", ".mp4")

        assert [r.getMessage() for r in caplog.records] == ["name refused: clip.mp4 is taken"]

    @pytest.mark.parametrize("stem", ["", "../x", "a b", ".x", None])
    def test_a_stem_that_is_not_plain_is_refused(self, folder: Path, stem: object) -> None:
        with pytest.raises(ValueError, match="name must start"):
            reserve(folder, stem, ".mp4")  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "extension", ["", "mp4", ".MP4", "..mp4", ".mp4/", ".a.b", ".", ".toolongext"]
    )
    def test_an_extension_that_is_not_a_plain_suffix_is_refused(
        self, folder: Path, extension: str
    ) -> None:
        with pytest.raises(ValueError, match="extension must look like"):
            reserve(folder, "clip", extension)

    @pytest.mark.parametrize("directory", ["out", None, 5])
    def test_a_folder_that_is_not_a_path_is_refused(self, directory: object) -> None:
        with pytest.raises(ValueError, match="directory must be a Path"):
            reserve(directory, "clip", ".mp4")  # type: ignore[arg-type]


class TestOpenPart:
    def test_the_part_is_created_with_the_usual_file_mode(self, slot: Slot) -> None:
        with open_part(slot) as part:
            part.write(b"abc")

        assert slot.part.read_bytes() == b"abc"
        assert stat.S_IMODE(slot.part.stat().st_mode) == 0o644 & ~current_umask()

    def test_a_second_open_fails_and_leaves_the_first_download_alone(self, slot: Slot) -> None:
        with open_part(slot) as first:
            first.write(b"first")
            with pytest.raises(PathTakenError, match="already exists"):
                open_part(slot)

        assert slot.part.read_bytes() == b"first"

    def test_a_dangling_link_at_the_part_is_not_followed(self, slot: Slot, folder: Path) -> None:
        target = folder / "target"
        slot.part.symlink_to(target)

        with pytest.raises(PathTakenError):
            open_part(slot)

        assert not target.exists()

    def test_a_link_to_a_file_at_the_part_does_not_touch_the_file(
        self, slot: Slot, tmp_path: Path
    ) -> None:
        victim = tmp_path / "victim.txt"
        victim.write_bytes(b"mine")
        slot.part.symlink_to(victim)

        with pytest.raises(PathTakenError):
            open_part(slot)

        assert victim.read_bytes() == b"mine"


def take_rejected_names(folder: Path, last: int = MAX_REJECTED_COPIES) -> None:
    (folder / "clip.mp4.rejected").write_bytes(b"x")
    for number in range(2, last + 1):
        (folder / f"clip.mp4.rejected.{number}").write_bytes(b"x")


def current_umask() -> int:
    previous = os.umask(0)
    os.umask(previous)
    return previous


class TestPublish:
    def test_the_part_becomes_the_final_file_with_the_same_bytes(
        self, slot: Slot, folder: Path
    ) -> None:
        written(slot, b"abc")

        final = publish(slot)

        assert final == slot.final
        assert final.read_bytes() == b"abc"
        assert names(folder) == ["clip.mp4"]

    def test_a_name_that_was_taken_meanwhile_is_not_replaced_and_is_not_blamed_on_links(
        self, slot: Slot, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_files")
        written(slot, b"new")
        slot.final.write_bytes(b"older")

        with pytest.raises(PathTakenError, match="already exists and is never replaced"):
            publish(slot)

        assert slot.final.read_bytes() == b"older"
        assert slot.part.read_bytes() == b"new"
        assert caplog.records == []

    def test_a_dangling_link_that_appeared_meanwhile_is_not_followed(
        self, slot: Slot, folder: Path
    ) -> None:
        written(slot)
        slot.final.symlink_to(folder / "nowhere")

        with pytest.raises(PathTakenError):
            publish(slot)

        assert not (folder / "nowhere").exists()
        assert slot.part.exists()

    def test_without_hard_links_a_checked_rename_is_used(
        self,
        slot: Slot,
        folder: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_files")
        written(slot, b"abc")
        no_links(monkeypatch)

        publish(slot)

        assert slot.final.read_bytes() == b"abc"
        assert names(folder) == ["clip.mp4"]
        assert "no hard links here (Operation not permitted), moving with a rename" in [
            r.getMessage() for r in caplog.records
        ]

    def test_a_link_error_without_a_text_is_logged_as_unsupported(
        self, slot: Slot, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_files")
        written(slot)
        no_links(monkeypatch, OSError())

        publish(slot)

        assert "no hard links here (unsupported), moving with a rename" in [
            r.getMessage() for r in caplog.records
        ]

    def test_without_hard_links_a_taken_name_is_still_not_replaced(
        self, slot: Slot, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        written(slot, b"new")
        slot.final.write_bytes(b"older")
        no_links(monkeypatch)

        with pytest.raises(PathTakenError, match="already exists"):
            publish(slot)

        assert (slot.final.read_bytes(), slot.part.read_bytes()) == (b"older", b"new")

    def test_a_missing_part_is_an_os_error_and_not_a_silent_success(self, slot: Slot) -> None:
        with pytest.raises(FileNotFoundError):
            publish(slot)

        assert not slot.final.exists()

    def test_publishing_is_logged(self, slot: Slot, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_files")
        written(slot)

        publish(slot)

        assert [r.getMessage() for r in caplog.records] == ["published as clip.mp4"]


def no_links(monkeypatch: pytest.MonkeyPatch, error: OSError | None = None) -> None:
    refusal = error or PermissionError(errno.EPERM, os.strerror(errno.EPERM))

    def refuse(source: object, target: object) -> None:
        raise refusal

    monkeypatch.setattr(os, "link", refuse)


class TestQuarantine:
    def test_a_rejected_file_is_kept_next_to_the_name_it_did_not_get(
        self, slot: Slot, folder: Path
    ) -> None:
        written(slot, b"html page")

        kept = quarantine(slot)

        assert kept == folder / "clip.mp4.rejected"
        assert kept.read_bytes() == b"html page"
        assert names(folder) == ["clip.mp4.rejected"]

    def test_a_second_rejected_file_gets_a_number_and_the_first_stays(self, folder: Path) -> None:
        first = written(reserve(folder, "clip", ".mp4"), b"one")
        quarantine(first)
        second = written(reserve(folder, "clip", ".mp4"), b"two")

        kept = quarantine(second)

        assert kept.name == "clip.mp4.rejected.2"
        assert (folder / "clip.mp4.rejected").read_bytes() == b"one"
        assert kept.read_bytes() == b"two"

    def test_the_rejected_name_does_not_match_a_media_glob(self, slot: Slot, folder: Path) -> None:
        written(slot)
        quarantine(slot)

        assert list(folder.glob("*.mp4")) == []

    def test_a_link_at_a_rejected_name_is_skipped_and_not_followed(
        self, slot: Slot, folder: Path
    ) -> None:
        (folder / "clip.mp4.rejected").symlink_to(folder / "nowhere")
        written(slot)

        kept = quarantine(slot)

        assert kept.name == "clip.mp4.rejected.2"
        assert not (folder / "nowhere").exists()

    def test_when_every_number_is_taken_the_file_stays_a_part(
        self, slot: Slot, folder: Path
    ) -> None:
        take_rejected_names(folder)
        written(slot, b"keep me")

        with pytest.raises(PathTakenError, match="copies already"):
            quarantine(slot)

        assert slot.part.read_bytes() == b"keep me"

    def test_the_last_number_is_still_free_to_use(self, slot: Slot, folder: Path) -> None:
        take_rejected_names(folder, last=98)
        written(slot, b"last one")

        assert quarantine(slot).name == "clip.mp4.rejected.99"

    def test_the_limits_are_eighty_characters_and_ninety_nine_copies(self) -> None:
        assert (MAX_STEM_CHARS, MAX_REJECTED_COPIES) == (80, 99)

    def test_quarantine_works_without_hard_links_too(
        self, slot: Slot, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (slot.final.parent / "clip.mp4.rejected").write_bytes(b"older")
        written(slot, b"new")
        no_links(monkeypatch)

        kept = quarantine(slot)

        assert (kept.name, kept.read_bytes()) == ("clip.mp4.rejected.2", b"new")

    def test_quarantine_is_logged_as_a_warning(
        self, slot: Slot, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.WARNING, logger="falkit.fetch_files")
        written(slot)

        quarantine(slot)

        assert [r.getMessage() for r in caplog.records] == [
            "download kept as clip.mp4.rejected because it failed verification"
        ]


class TestDiscard:
    def test_only_the_part_is_removed(self, slot: Slot, folder: Path) -> None:
        (folder / "other.mp4").write_bytes(b"other")
        written(slot)

        discard_part(slot)

        assert names(folder) == ["other.mp4"]

    def test_a_part_that_is_already_gone_is_no_error_and_no_news(
        self, slot: Slot, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_files")

        discard_part(slot)

        assert caplog.records == []

    def test_a_final_file_is_never_removed(self, slot: Slot) -> None:
        slot.final.write_bytes(b"keep")

        discard_part(slot)

        assert slot.final.read_bytes() == b"keep"

    def test_the_removal_is_logged(self, slot: Slot, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="falkit.fetch_files")
        written(slot)

        discard_part(slot)

        assert [r.getMessage() for r in caplog.records] == ["removed the unfinished clip.mp4.part"]
