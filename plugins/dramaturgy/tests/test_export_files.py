"""The file a stem plays: what the manifest writes for it, and why a file is refused."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import pytest
from dramakit.export_context import ExportContext
from dramakit.export_files import file_fields, planned_stem
from dramakit.export_index import PackageIndex
from dramakit.export_model import Tally
from dramakit.export_refs import Folders
from dramakit.footage_files import Unhashable
from export_docs import MakeSubject
from fixtures_export import SONG_FILE, sha_of
from fixtures_export import pack as pack  # the fixture

SONG_SHA = sha_of(SONG_FILE)
WHERE = "audio_cues[1].file"

MakeContext = Callable[[Folders], ExportContext]


@pytest.fixture
def make_context(make_subject: MakeSubject) -> MakeContext:
    def make(folders: Folders) -> ExportContext:
        subject = make_subject()
        return ExportContext(subject, PackageIndex(subject.package), Tally(), folders)

    return make


class TestAFileThatIsThere:
    def test_the_stem_is_ok_with_the_path_and_the_hash_of_what_is_there(
        self, make_context: MakeContext, pack: Path
    ) -> None:
        ctx = make_context(Folders(pack, pack))
        assert file_fields(ctx, SONG_FILE, WHERE) == {
            "status": "ok",
            "file": SONG_FILE,
            "sha256": SONG_SHA,
        }
        assert ctx.tally.problems == ()

    def test_a_file_beyond_the_manifest_is_written_with_its_whole_path(
        self, make_context: MakeContext, pack: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        elsewhere = tmp_path_factory.mktemp("manifests")
        found = file_fields(make_context(Folders(pack, elsewhere)), SONG_FILE, WHERE)
        assert found == {
            "status": "ok",
            "file": str(pack / "audio" / "song.wav"),
            "sha256": SONG_SHA,
        }

    def test_an_absolute_file_is_found_wherever_the_package_lies(
        self, make_context: MakeContext, pack: Path, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        other = tmp_path_factory.mktemp("other-package")
        named = str(pack / "audio" / "song.wav")
        found = file_fields(make_context(Folders(other, other)), named, WHERE)
        assert found is not None
        assert (found["status"], found["sha256"]) == ("ok", SONG_SHA)

    def test_an_empty_file_has_the_hash_of_nothing(
        self, make_context: MakeContext, pack: Path
    ) -> None:
        (pack / "empty.wav").write_bytes(b"")
        found = file_fields(make_context(Folders(pack, pack)), "empty.wav", WHERE)
        assert found is not None
        assert found["sha256"] == hashlib.sha256(b"").hexdigest()


class TestAFileThatCannotBeUsed:
    def test_a_missing_file_is_a_problem_at_the_field_that_names_it(
        self, make_context: MakeContext, pack: Path
    ) -> None:
        ctx = make_context(Folders(pack, pack))
        assert file_fields(ctx, "audio/gone.wav", WHERE) is None
        assert [(each.path, each.message) for each in ctx.tally.problems] == [
            (WHERE, f"audio/gone.wav was not found at '{pack / 'audio' / 'gone.wav'}'")
        ]

    def test_a_folder_is_no_file(self, make_context: MakeContext, pack: Path) -> None:
        ctx = make_context(Folders(pack, pack))
        assert file_fields(ctx, "audio", WHERE) is None
        assert [each.message for each in ctx.tally.problems] == [
            f"audio is not a regular file at '{pack / 'audio'}'"
        ]

    def test_a_file_that_cannot_be_read_says_why(
        self, make_context: MakeContext, pack: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(path: Path) -> str:
            raise Unhashable(f"cannot be read at {path}: Permission denied")

        monkeypatch.setattr("dramakit.export_files.digest_of", refuse)
        ctx = make_context(Folders(pack, pack))
        assert file_fields(ctx, SONG_FILE, WHERE) is None
        assert [each.message for each in ctx.tally.problems] == [
            f"audio/song.wav cannot be read at {pack / 'audio' / 'song.wav'}: Permission denied"
        ]

    def test_every_missing_file_is_reported_not_only_the_first(
        self, make_context: MakeContext, pack: Path
    ) -> None:
        ctx = make_context(Folders(pack, pack))
        file_fields(ctx, "a.wav", "audio_cues[0].file")
        file_fields(ctx, "b.wav", "audio_cues[1].file")
        assert [each.path for each in ctx.tally.problems] == [
            "audio_cues[0].file",
            "audio_cues[1].file",
        ]


class TestARunThatLooksAtNoFile:
    @pytest.mark.parametrize("exists", [True, False], ids=["file exists", "file missing"])
    def test_without_a_package_folder_the_stem_stays_planned_with_the_path_as_given(
        self, make_context: MakeContext, pack: Path, exists: bool
    ) -> None:
        name = SONG_FILE if exists else "audio/gone.wav"
        ctx = make_context(Folders(output=pack))
        assert file_fields(ctx, name, WHERE) == {"status": "planned", "file": name}
        assert ctx.tally.problems == ()

    def test_a_planned_stem_has_only_a_status(self) -> None:
        assert planned_stem() == {"status": "planned"}

    def test_every_planned_stem_is_a_fresh_object(self) -> None:
        planned_stem()["file"] = "x"
        assert planned_stem() == {"status": "planned"}
