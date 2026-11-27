"""Which files dvr-prepare looks at: from a manifest, a list of files or a folder."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest
from dvrkit.manifest import CheckReport, ManifestChecker
from dvrkit.prepare_io import PrepareInputError
from dvrkit.prepare_model import Made, shown
from dvrkit.prepare_select import (
    Candidate,
    Refusal,
    Selection,
    select_files,
    select_folder,
    select_manifest,
)
from dvrkit.probe import Rate
from manifest_docs import Doc, fake_sha256, insert, manifest, reuse, shot, stem

HASH = fake_sha256()
VIDEO = [".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mxf", ".mpg", ".mpeg", ".ts", ".mts"]
VIDEO += [".m2ts", ".wmv", ".flv", ".3gp", ".ogv"]
SOUND = [".wav", ".wave", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".aif", ".aiff"]
SOUND += [".aifc", ".wma", ".caf", ".ac3", ".mka"]
STILLS = [".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".exr", ".heic"]


def hash_of(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()


def ok_shot(shot_id: str = "s1", order: int = 1, **fields: object) -> Doc:
    base = {"status": "ok", "file": f"plates/{shot_id}.mp4", "sha256": hash_of(shot_id)}
    return shot(shot_id, order, **{**base, **fields})


def ok_stem(stem_id: str = "v1", **fields: object) -> Doc:
    base = {"status": "ok", "file": f"audio/{stem_id}.wav", "sha256": hash_of(stem_id)}
    return stem(stem_id, **{**base, **fields})


def write_manifest(folder: Path, document: object, name: str = "manifest.json") -> Path:
    path = folder / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def pairs(selection: Selection) -> list[tuple[str, str]]:
    return [(candidate.kind, candidate.key) for candidate in selection.candidates]


class _LenientChecker(ManifestChecker):
    """Passes any text, to show what the tool does with names the real checker would refuse."""

    def __init__(self) -> None:
        pass

    def check_text(
        self, text: str, base: Path | None = None, verify_files: bool = False
    ) -> CheckReport:
        return CheckReport(None, ())


def refusals(selection: Selection) -> list[tuple[str, str | None]]:
    return [
        (candidate.key, candidate.refusal.code if candidate.refusal else None)
        for candidate in selection.candidates
    ]


class TestFiles:
    def test_each_file_is_keyed_by_its_name_without_the_extension(self, tmp_path: Path) -> None:
        selection = select_files([tmp_path / "s1.mp4", tmp_path / "voice.m4a"])

        assert pairs(selection) == [("file", "s1"), ("file", "voice")]
        assert [candidate.path for candidate in selection.candidates] == [
            (tmp_path / "s1.mp4").resolve(),
            (tmp_path / "voice.m4a").resolve(),
        ]

    def test_a_relative_path_becomes_an_absolute_one(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        selection = select_files([Path("s1.mp4")])

        assert selection.candidates[0].path == tmp_path.resolve() / "s1.mp4"

    def test_a_link_is_followed_but_keeps_its_own_name_as_the_key(self, tmp_path: Path) -> None:
        real = tmp_path / "take_0042.mp4"
        real.write_bytes(b"x")
        (tmp_path / "s1.mp4").symlink_to(real)

        selection = select_files([tmp_path / "s1.mp4"])

        assert selection.candidates[0].key == "s1"
        assert selection.candidates[0].path == real.resolve()

    def test_a_dotdot_after_a_link_is_read_the_way_the_system_reads_it(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "real" / "deep").mkdir(parents=True)
        (tmp_path / "link").symlink_to(tmp_path / "real" / "deep")

        selection = select_files([tmp_path / "link" / ".." / "s1.mp4"])

        assert selection.candidates[0].path == tmp_path.resolve() / "real" / "s1.mp4"

    def test_a_link_that_leads_back_to_itself_is_kept_so_that_the_planner_can_refuse_it(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "a.mp4").symlink_to(tmp_path / "b.mp4")
        (tmp_path / "b.mp4").symlink_to(tmp_path / "a.mp4")
        monkeypatch.chdir(tmp_path)

        selection = select_files([Path("a.mp4")])

        assert selection.candidates[0].path == tmp_path.resolve() / "a.mp4"

    def test_nothing_given_selects_nothing_at_the_default_rate(self) -> None:
        assert select_files([]) == Selection()
        assert Selection().audio_rate == 48000

    @pytest.mark.parametrize("name", ["my clip.mp4", "кадр.mp4", ".hidden", "a" * 129 + ".mp4"])
    def test_a_name_that_cannot_be_a_prepared_file_name_is_refused(
        self, tmp_path: Path, name: str
    ) -> None:
        selection = select_files([tmp_path / name])

        assert refusals(selection) == [(Path(name).stem, "unsafe_key")]
        assert selection.candidates[0].refusal is not None
        assert "cannot be the name of a prepared file" in selection.candidates[0].refusal.reason

    def test_the_refusal_of_a_name_says_what_a_name_may_be(self, tmp_path: Path) -> None:
        selection = select_files([tmp_path / "my clip.mp4"])

        assert selection.candidates[0].refusal == Refusal(
            "unsafe_key",
            "the name 'my clip' cannot be the name of a prepared file; use letters, digits, "
            "'.', '_' and '-', at most 128 of them, starting with a letter or a digit",
        )

    def test_the_refused_name_is_shown_on_one_clipped_line(self, tmp_path: Path) -> None:
        name = "a\nb\x1b[31m" + "x" * 400 + ".mp4"

        selection = select_files([tmp_path / name])

        reason = selection.candidates[0].refusal.reason  # type: ignore[union-attr]
        assert "\n" not in reason
        assert "\x1b" not in reason
        assert len(reason) < 400

    def test_two_files_with_one_key_leave_one_refused_entry_naming_both(
        self, tmp_path: Path
    ) -> None:
        selection = select_files([tmp_path / "a.mp4", tmp_path / "b.mp4", tmp_path / "a.mov"])

        assert refusals(selection) == [("a", "duplicate_key"), ("b", None)]
        assert selection.candidates[0].path == (tmp_path / "a.mp4").resolve()
        refusal = selection.candidates[0].refusal
        assert refusal is not None
        assert refusal.reason.startswith("the key 'a' is used by 2 files: ")
        assert "a.mp4" in refusal.reason
        assert "a.mov" in refusal.reason

    def test_a_key_used_by_exactly_three_files_names_them_all_and_counts_none(
        self, tmp_path: Path
    ) -> None:
        names = [f"{number}/a.mp4" for number in range(3)]

        selection = select_files([tmp_path / name for name in names])

        refusal = selection.candidates[0].refusal
        assert refusal is not None
        listed = ", ".join(shown((tmp_path / name).resolve()) for name in names)
        assert refusal.reason == f"the key 'a' is used by 3 files: {listed}"

    def test_a_key_used_by_many_files_names_three_and_counts_the_rest(self, tmp_path: Path) -> None:
        names = [f"{number}/a.mp4" for number in range(5)]

        selection = select_files([tmp_path / name for name in names])

        refusal = selection.candidates[0].refusal
        assert refusal is not None
        assert refusal.reason.endswith(" and 2 more")


class TestFolder:
    def test_media_files_are_taken_by_name(self, tmp_path: Path) -> None:
        for name in ("b.mp4", "a.MOV", "c.wav"):
            (tmp_path / name).write_bytes(b"x")

        selection = select_folder(tmp_path)

        assert pairs(selection) == [("file", "a"), ("file", "b"), ("file", "c")]
        assert selection.skipped == ()

    def test_every_video_and_sound_suffix_is_media(self, tmp_path: Path) -> None:
        suffixes = [*VIDEO, *SOUND]
        for number, suffix in enumerate(suffixes):
            (tmp_path / f"f{number}{suffix}").write_bytes(b"x")

        selection = select_folder(tmp_path)

        assert sorted(each.key for each in selection.candidates) == sorted(
            f"f{number}" for number in range(len(suffixes))
        )
        assert selection.skipped == ()

    def test_every_still_suffix_is_a_still_image_that_is_left_out(self, tmp_path: Path) -> None:
        for number, suffix in enumerate(STILLS):
            (tmp_path / f"f{number}{suffix}").write_bytes(b"x")

        selection = select_folder(tmp_path)

        assert selection.candidates == ()
        assert {each.reason for each in selection.skipped} == {"a still image is not prepared"}
        assert len(selection.skipped) == len(STILLS)

    def test_the_case_of_a_suffix_does_not_matter_to_what_is_said_of_it(
        self, tmp_path: Path
    ) -> None:
        for name in ("COVER.PNG", "NOTES.TXT"):
            (tmp_path / name).write_bytes(b"x")

        selection = select_folder(tmp_path)

        assert [(entry.key, entry.reason) for entry in selection.skipped] == [
            ("COVER.PNG", "a still image is not prepared"),
            ("NOTES.TXT", "not a media file by its extension '.txt'"),
        ]

    def test_a_folder_named_like_a_clip_is_a_folder_and_a_broken_link_is_said_to_be_one(
        self, tmp_path: Path
    ) -> None:
        (tmp_path / "clips.mp4").mkdir()
        (tmp_path / "gone.mov").symlink_to(tmp_path / "nowhere.mov")
        (tmp_path / "gone.wav").symlink_to(tmp_path / "nowhere.wav")

        selection = select_folder(tmp_path)

        assert selection.candidates == ()
        assert [(entry.key, entry.reason) for entry in selection.skipped] == [
            ("clips.mp4", "a folder; only the files directly in the folder are read"),
            ("gone.mov", "not a file that exists; a link may lead nowhere"),
            ("gone.wav", "not a file that exists; a link may lead nowhere"),
        ]

    def test_everything_else_is_listed_as_skipped_with_its_reason(self, tmp_path: Path) -> None:
        for name in ("s1.mp4", "cover.png", "notes.txt", ".DS_Store", "prepare_report.json"):
            (tmp_path / name).write_bytes(b"x")
        (tmp_path / "old").mkdir()

        selection = select_folder(tmp_path)

        assert pairs(selection) == [("file", "s1")]
        assert [(entry.key, entry.reason) for entry in selection.skipped] == [
            ("cover.png", "a still image is not prepared"),
            ("notes.txt", "not a media file by its extension '.txt'"),
            ("old", "a folder; only the files directly in the folder are read"),
            ("prepare_report.json", "not a media file by its extension '.json'"),
        ]

    def test_a_folder_that_is_not_there_is_an_input_error(self, tmp_path: Path) -> None:
        with pytest.raises(PrepareInputError, match="does not exist or is not a folder"):
            select_folder(tmp_path / "missing")

    def test_a_file_in_place_of_the_folder_is_an_input_error(self, tmp_path: Path) -> None:
        (tmp_path / "f").write_bytes(b"x")

        with pytest.raises(PrepareInputError, match="does not exist or is not a folder"):
            select_folder(tmp_path / "f")

    def test_a_media_name_that_cannot_be_a_key_is_refused_not_dropped(self, tmp_path: Path) -> None:
        (tmp_path / "my clip.mp4").write_bytes(b"x")

        assert refusals(select_folder(tmp_path)) == [("my clip", "unsafe_key")]

    def test_a_folder_with_spaces_and_unicode_in_its_name_is_read(self, tmp_path: Path) -> None:
        folder = tmp_path / "кадры 1 é"
        folder.mkdir()
        (folder / "s1.mp4").write_bytes(b"x")

        assert pairs(select_folder(folder)) == [("file", "s1")]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can read a folder with no permissions")
    def test_a_folder_that_cannot_be_listed_is_an_input_error(self, tmp_path: Path) -> None:
        closed = tmp_path / "closed"
        closed.mkdir()
        closed.chmod(0)
        try:
            with pytest.raises(
                PrepareInputError,
                match=r"the folder '.*closed' cannot be read \(Permission denied\)",
            ):
                select_folder(closed)
        finally:
            closed.chmod(0o700)


class TestManifest:
    def selected(self, tmp_path: Path, document: object) -> Selection:
        return select_manifest(write_manifest(tmp_path, document))

    def test_shots_and_stems_with_a_file_are_selected_in_the_order_of_the_manifest(
        self, tmp_path: Path
    ) -> None:
        document = manifest(
            shots=[ok_shot("s2", 2), ok_shot("s1", 1, status="stale")], stems=[ok_stem("v1")]
        )

        selection = self.selected(tmp_path, document)

        assert pairs(selection) == [("shot", "s2"), ("shot", "s1"), ("stem", "v1")]
        assert [each.path.relative_to(tmp_path.resolve()) for each in selection.candidates] == [
            Path("plates/s2.mp4"),
            Path("plates/s1.mp4"),
            Path("audio/v1.wav"),
        ]
        assert selection.manifest_findings == ()

    def test_a_shot_brings_what_the_probe_needs_to_judge_its_sound(self, tmp_path: Path) -> None:
        document = manifest(
            shots=[
                ok_shot("s1", audio_content="speech_lipsync"),
                ok_shot("s2", 2, origin="footage", clip_id="c1", in_s=0, out_s=2),
            ]
        )

        selection = self.selected(tmp_path, document)

        assert [(c.audio_content, c.origin) for c in selection.candidates] == [
            ("speech_lipsync", "generated"),
            ("none", "footage"),
        ]

    def test_an_insert_is_selected_like_any_shot_with_its_own_file_and_sound_expectation(
        self, tmp_path: Path
    ) -> None:
        made = insert(
            "i1",
            2,
            "s1",
            1,
            status="ok",
            file="plates/i1.mp4",
            sha256=hash_of("i1"),
            insert_sound="add",
            audio_content="ambience",
        )
        selection = self.selected(tmp_path, manifest(shots=[ok_shot("s1"), made]))

        assert pairs(selection) == [("shot", "s1"), ("shot", "i1")]
        assert selection.candidates[1].path == tmp_path.resolve() / "plates" / "i1.mp4"
        assert selection.candidates[1].audio_content == "ambience"

    def test_an_insert_that_is_not_made_yet_is_skipped_like_any_shot(self, tmp_path: Path) -> None:
        selection = self.selected(tmp_path, manifest(shots=[ok_shot("s1"), insert("i1", 2, "s1")]))

        assert pairs(selection) == [("shot", "s1")]
        assert [(s.key, s.reason) for s in selection.skipped] == [
            ("i1", "shot: status 'planned' has no usable file")
        ]

    def test_a_reuse_insert_with_a_file_of_its_own_is_prepared_apart_from_its_owner(
        self, tmp_path: Path
    ) -> None:
        window = reuse(
            "i1",
            2,
            "s1",
            (1, 2),
            insert_over="s1",
            at_s=0,
            status="ok",
            file="plates/i1.mp4",
            sha256=hash_of("i1"),
        )
        selection = self.selected(tmp_path, manifest(shots=[ok_shot("s1"), window]))

        assert pairs(selection) == [("shot", "s1"), ("shot", "i1")]

    @pytest.mark.parametrize("status", ["planned", "missing", "refused"])
    def test_a_shot_without_a_usable_file_is_skipped_saying_why(
        self, tmp_path: Path, status: str
    ) -> None:
        selection = self.selected(tmp_path, manifest(shots=[shot("s1", status=status)]))

        assert selection.candidates == ()
        assert [(s.key, s.reason) for s in selection.skipped] == [
            ("s1", f"shot: status '{status}' has no usable file")
        ]

    def test_a_title_over_another_shot_is_not_prepared(self, tmp_path: Path) -> None:
        over = insert("t1", 2, "s1", status="ok", origin="title")
        document = manifest(shots=[ok_shot("s1"), over])

        selection = self.selected(tmp_path, document)

        assert pairs(selection) == [("shot", "s1")]
        assert [s.reason for s in selection.skipped] == [
            "shot: a title over another shot is not prepared"
        ]

    @pytest.mark.parametrize(
        ("fps", "planned_s", "frames", "exact"),
        [
            (24, 3, 72, Rate(24, 1)),
            (23.976, 3, 72, Rate(24000, 1001)),
            (29.97, 0.5, 15, Rate(30000, 1001)),
            (25, 0.01, 1, Rate(25, 1)),
        ],
    )
    def test_a_still_is_counted_at_the_whole_rate_and_plays_at_the_exact_one(
        self, tmp_path: Path, fps: float, planned_s: float, frames: int, exact: Rate
    ) -> None:
        still = ok_shot("s1", origin="still", file="t.png", planned_s=planned_s)

        selection = self.selected(tmp_path, manifest(shots=[still], timeline_fps=fps))

        (candidate,) = selection.candidates
        assert (candidate.origin, candidate.made) == ("still", Made("loop", frames))
        assert selection.fps == exact

    def test_a_shot_that_moves_asks_for_no_made_clip(self, tmp_path: Path) -> None:
        selection = self.selected(tmp_path, manifest(shots=[ok_shot("s1")]))

        assert selection.candidates[0].made is None

    def test_a_still_without_a_usable_file_is_skipped_for_its_status(self, tmp_path: Path) -> None:
        document = manifest(shots=[shot("s1", origin="still", status="missing")])

        selection = self.selected(tmp_path, document)

        assert [(s.key, s.reason) for s in selection.skipped] == [
            ("s1", "shot: status 'missing' has no usable file")
        ]

    def test_a_stem_without_a_usable_file_is_skipped_saying_why(self, tmp_path: Path) -> None:
        selection = self.selected(tmp_path, manifest(stems=[stem("v1")]))

        assert (selection.skipped[-1].key, selection.skipped[-1].reason) == (
            "v1",
            "stem: status 'planned' has no usable file",
        )

    def test_a_shot_and_a_stem_may_share_an_id(self, tmp_path: Path) -> None:
        selection = self.selected(tmp_path, manifest(shots=[ok_shot("x")], stems=[ok_stem("x")]))

        assert pairs(selection) == [("shot", "x"), ("stem", "x")]
        assert [c.refusal for c in selection.candidates] == [None, None]

    def test_paths_start_at_the_folder_of_the_manifest(self, tmp_path: Path) -> None:
        selection = self.selected(tmp_path, manifest(shots=[ok_shot("s1")]))

        assert selection.candidates[0].path == tmp_path.resolve() / "plates" / "s1.mp4"

    def test_paths_start_at_the_media_root_when_the_project_names_one(self, tmp_path: Path) -> None:
        root = tmp_path / "media"
        document = manifest(shots=[ok_shot("s1")], media_root=str(root))

        selection = self.selected(tmp_path, document)

        assert selection.candidates[0].path == root.resolve() / "plates" / "s1.mp4"

    @pytest.mark.parametrize("status", ["missing", "planned", "refused"])
    def test_a_shot_that_is_not_ok_is_skipped_even_when_it_names_a_file(
        self, tmp_path: Path, status: str
    ) -> None:
        document = manifest(shots=[ok_shot("s1", status=status)])

        selection = self.selected(tmp_path, document)

        assert selection.candidates == ()
        assert [(s.key, s.reason) for s in selection.skipped] == [
            ("s1", f"shot: status '{status}' has no usable file")
        ]

    def test_a_stem_that_is_not_ok_is_skipped_even_when_it_names_a_file(
        self, tmp_path: Path
    ) -> None:
        selection = self.selected(tmp_path, manifest(stems=[ok_stem("v1", status="missing")]))

        assert pairs(selection) == []
        assert (selection.skipped[-1].key, selection.skipped[-1].reason) == (
            "v1",
            "stem: status 'missing' has no usable file",
        )

    def test_a_manifest_named_by_a_relative_path_is_found_and_recorded_by_its_full_one(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_manifest(tmp_path, manifest(shots=[ok_shot("s1")]))
        monkeypatch.chdir(tmp_path)

        selection = select_manifest(Path("manifest.json"))

        assert selection.manifest is not None
        assert selection.manifest.path == tmp_path.resolve() / "manifest.json"
        assert selection.candidates[0].path == tmp_path.resolve() / "plates" / "s1.mp4"

    def test_the_warnings_of_a_manifest_that_passes_are_kept_beside_what_it_selects(
        self, tmp_path: Path
    ) -> None:
        document = manifest(shots=[ok_shot("s1")], timeline_fps=29.97)

        selection = self.selected(tmp_path, document)

        assert pairs(selection) == [("shot", "s1")]
        assert [(finding.level, finding.code) for finding in selection.manifest_findings] == [
            ("warn", "fractional_fps")
        ]

    def test_the_checker_that_is_given_is_the_one_that_decides(self, tmp_path: Path) -> None:
        path = write_manifest(tmp_path, manifest(shots=[ok_shot("my clip")]))

        assert select_manifest(path).candidates == ()
        selection = select_manifest(path, _LenientChecker())

        assert refusals(selection) == [("my clip", "unsafe_key")]

    def test_the_sound_rate_is_the_projects_or_48000(self, tmp_path: Path) -> None:
        assert self.selected(tmp_path, manifest(audio_rate=44100)).audio_rate == 44100
        other = tmp_path / "other"
        other.mkdir()
        assert self.selected(other, manifest()).audio_rate == 48000

    def test_the_manifest_is_named_by_its_resolved_path_and_the_hash_of_its_bytes(
        self, tmp_path: Path
    ) -> None:
        path = write_manifest(tmp_path, manifest())

        selection = select_manifest(path)

        assert selection.manifest is not None
        assert selection.manifest.path == path.resolve()
        assert selection.manifest.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()

    def test_a_manifest_that_fails_its_checks_selects_nothing_and_says_why(
        self, tmp_path: Path
    ) -> None:
        document = manifest(shots=[ok_shot("s1"), ok_shot("s1")])

        selection = self.selected(tmp_path, document)

        assert selection.candidates == ()
        assert selection.manifest is not None
        assert any(finding.level == "fail" for finding in selection.manifest_findings)

    def test_text_that_is_no_json_is_a_finding_and_not_an_error(self, tmp_path: Path) -> None:
        path = tmp_path / "manifest.json"
        path.write_text("{not json", encoding="utf-8")

        selection = select_manifest(path)

        assert selection.candidates == ()
        assert [finding.level for finding in selection.manifest_findings] == ["fail"]

    def test_bytes_that_are_no_utf8_are_a_finding_too(self, tmp_path: Path) -> None:
        path = tmp_path / "manifest.json"
        path.write_bytes(b'{"a": "\xff"}')

        selection = select_manifest(path)

        assert [(finding.code, finding.message) for finding in selection.manifest_findings] == [
            ("json", "the file is not UTF-8 text: invalid start byte at byte 7")
        ]

    def test_a_manifest_that_is_not_there_is_an_input_error(self, tmp_path: Path) -> None:
        with pytest.raises(PrepareInputError, match=r"the manifest .* does not exist"):
            select_manifest(tmp_path / "missing.json")

    @pytest.mark.parametrize("path", [Path("s1.mp4"), "/clips/s1.mp4"], ids=["relative", "text"])
    def test_a_candidate_needs_an_absolute_path(self, path: object) -> None:
        with pytest.raises(ValueError, match="must be absolute"):
            Candidate("s1", "shot", path)  # type: ignore[arg-type]
