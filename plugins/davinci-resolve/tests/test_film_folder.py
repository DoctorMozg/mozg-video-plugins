"""The film folder a manifest names, and the new names the tools pick inside it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dvrkit.cli_io import InputFileError
from dvrkit.film_folder import (
    MAX_VERSION,
    WORK_FOLDER,
    FilmFolderError,
    agreed_film_folder,
    film_folder_of,
    free_stem,
    named_film_folder,
    work_target,
)
from manifest_docs import manifest


@pytest.fixture
def film(tmp_path: Path) -> Path:
    folder = tmp_path / "MyFilm"
    (folder / "drama").mkdir(parents=True)
    return folder


def write_manifest(folder: Path, film_folder: object = "..", name: str = "manifest.json") -> Path:
    document = manifest()
    if film_folder is not None:
        document["film_folder"] = film_folder
    path = folder / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


class TestFilmFolderOf:
    def test_it_is_the_folder_the_manifest_names_counted_from_the_manifest(
        self, film: Path
    ) -> None:
        assert film_folder_of(write_manifest(film / "drama")) == film.resolve()

    def test_a_manifest_in_the_film_folder_itself_names_it_with_a_dot(self, film: Path) -> None:
        assert film_folder_of(write_manifest(film, ".")) == film.resolve()

    def test_an_absolute_folder_is_taken_as_it_is(self, film: Path, tmp_path: Path) -> None:
        elsewhere = tmp_path / "Other"
        elsewhere.mkdir()

        assert film_folder_of(write_manifest(film, str(elsewhere))) == elsewhere.resolve()

    def test_a_link_to_the_film_is_followed(self, film: Path, tmp_path: Path) -> None:
        (tmp_path / "shortcut").symlink_to(film)

        found = film_folder_of(write_manifest(film / "drama", "../../shortcut"))

        assert found == film.resolve()

    def test_a_relative_manifest_path_gives_an_absolute_folder(
        self, film: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_manifest(film / "drama")
        monkeypatch.chdir(film)

        assert film_folder_of(Path("drama/manifest.json")) == film.resolve()

    @pytest.mark.parametrize("named", [None, "", "  ", 3, ["."]], ids=repr)
    def test_a_manifest_that_names_no_usable_folder_is_refused_with_the_way_out(
        self, film: Path, named: object
    ) -> None:
        path = write_manifest(film, named)

        with pytest.raises(FilmFolderError, match=r"names no film_folder.*name it in the command"):
            film_folder_of(path)

    def test_a_folder_that_is_not_there_is_refused_and_named(self, film: Path) -> None:
        path = write_manifest(film, "Gone")

        with pytest.raises(
            FilmFolderError, match=r"film folder .*Gone.* does not exist or is not a folder"
        ):
            film_folder_of(path)

    def test_a_file_is_no_film_folder(self, film: Path) -> None:
        (film / "notes.txt").write_text("x", encoding="utf-8")
        path = write_manifest(film, "notes.txt")

        with pytest.raises(
            FilmFolderError, match=r"notes\.txt.* does not exist or is not a folder"
        ):
            film_folder_of(path)

    @pytest.mark.parametrize("text", ["not json", '{"film_folder": ".", "film_folder": ".."}'])
    def test_text_that_is_no_json_is_refused(self, film: Path, text: str) -> None:
        path = film / "manifest.json"
        path.write_text(text, encoding="utf-8")

        with pytest.raises(FilmFolderError, match="is not JSON"):
            film_folder_of(path)

    def test_json_that_is_no_object_names_no_folder(self, film: Path) -> None:
        path = film / "manifest.json"
        path.write_text("[]", encoding="utf-8")

        with pytest.raises(FilmFolderError, match="names no film_folder"):
            film_folder_of(path)

    def test_a_manifest_that_is_not_there_is_an_input_error(self, film: Path) -> None:
        with pytest.raises(InputFileError, match="the manifest not found"):
            film_folder_of(film / "gone.json")

    def test_the_manifest_must_be_a_path(self) -> None:
        with pytest.raises(ValueError, match="manifest must be a Path"):
            film_folder_of("manifest.json")  # type: ignore[arg-type]


class TestNamedFilmFolder:
    def test_a_folder_that_is_not_there_is_still_the_one_the_manifest_names(
        self, film: Path
    ) -> None:
        path = write_manifest(film, "Gone")

        assert named_film_folder(path) == (film / "Gone").resolve()

    @pytest.mark.parametrize("named", [None, "", "  ", 3], ids=repr)
    def test_a_manifest_that_names_none_gives_none(self, film: Path, named: object) -> None:
        assert named_film_folder(write_manifest(film, named)) is None

    def test_text_that_is_no_json_is_refused(self, film: Path) -> None:
        path = film / "manifest.json"
        path.write_text("not json", encoding="utf-8")

        with pytest.raises(FilmFolderError, match="is not JSON"):
            named_film_folder(path)


class TestAgreedFilmFolder:
    def test_with_no_folder_given_the_manifest_names_it(self, film: Path) -> None:
        assert agreed_film_folder(write_manifest(film / "drama"), None) == film.resolve()

    def test_with_no_folder_given_and_none_named_the_way_out_is_said(self, film: Path) -> None:
        with pytest.raises(FilmFolderError, match="names no film_folder"):
            agreed_film_folder(write_manifest(film, None), None)

    def test_a_folder_given_stands_in_when_the_manifest_names_none(self, film: Path) -> None:
        assert agreed_film_folder(write_manifest(film, None), film) == film.resolve()

    def test_the_same_folder_named_two_ways_is_accepted(self, film: Path) -> None:
        manifest = write_manifest(film / "drama")

        assert agreed_film_folder(manifest, film / "drama" / "..") == film.resolve()

    def test_a_folder_that_differs_from_the_manifests_is_refused_with_both(
        self, film: Path, tmp_path: Path
    ) -> None:
        other = tmp_path / "Other"
        other.mkdir()
        manifest = write_manifest(film / "drama")

        with pytest.raises(FilmFolderError, match=r"Other.* is not the one .*MyFilm.*same folder"):
            agreed_film_folder(manifest, other)

    def test_a_folder_given_that_is_not_there_is_refused(self, film: Path) -> None:
        with pytest.raises(FilmFolderError, match=r"Gone.* does not exist or is not a folder"):
            agreed_film_folder(write_manifest(film, None), film / "Gone")

    def test_a_given_folder_must_be_a_path(self, film: Path) -> None:
        with pytest.raises(ValueError, match="given must be a Path or None"):
            agreed_film_folder(write_manifest(film), str(film))  # type: ignore[arg-type]


class TestFreeStem:
    def test_a_stem_nothing_uses_is_kept(self, tmp_path: Path) -> None:
        assert free_stem(tmp_path, "plan", (".json",)) == "plan"

    def test_a_taken_stem_gets_the_next_version(self, tmp_path: Path) -> None:
        (tmp_path / "plan.json").write_text("x", encoding="utf-8")
        assert free_stem(tmp_path, "plan", (".json",)) == "plan_v2"
        (tmp_path / "plan_v2.json").write_text("x", encoding="utf-8")
        assert free_stem(tmp_path, "plan", (".json",)) == "plan_v3"

    def test_the_first_free_version_is_used_even_after_a_gap(self, tmp_path: Path) -> None:
        for name in ("plan.json", "plan_v3.json"):
            (tmp_path / name).write_text("x", encoding="utf-8")

        assert free_stem(tmp_path, "plan", (".json",)) == "plan_v2"

    def test_a_stem_is_taken_when_any_of_its_files_is(self, tmp_path: Path) -> None:
        (tmp_path / "film_cover.png").write_bytes(b"x")

        assert free_stem(tmp_path, "film", (".mp4", "_cover.png", "_qc.txt")) == "film_v2"

    def test_a_folder_and_a_dangling_link_count_as_taken(self, tmp_path: Path) -> None:
        (tmp_path / "prepared").mkdir()
        (tmp_path / "prepared_v2").symlink_to(tmp_path / "nowhere")

        assert free_stem(tmp_path, "prepared") == "prepared_v3"

    def test_a_folder_that_is_not_there_has_every_name_free(self, tmp_path: Path) -> None:
        assert free_stem(tmp_path / "nowhere", "plan", (".json",)) == "plan"

    def test_it_gives_up_after_the_last_version_and_says_so(self, tmp_path: Path) -> None:
        (tmp_path / "plan.json").write_text("x", encoding="utf-8")
        for number in range(2, MAX_VERSION + 1):
            (tmp_path / f"plan_v{number}.json").write_text("x", encoding="utf-8")

        with pytest.raises(FilmFolderError, match=f"{MAX_VERSION} versions of plan"):
            free_stem(tmp_path, "plan", (".json",))

    @pytest.mark.parametrize(
        ("stem", "suffixes", "message"),
        [
            (" ", (".json",), "stem must be a non-empty text"),
            ("plan", (), "suffixes must hold at least one text"),
            ("plan", (1,), "suffixes must hold at least one text"),
        ],
    )
    def test_a_call_that_makes_no_sense_is_refused(
        self, tmp_path: Path, stem: str, suffixes: tuple[object, ...], message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            free_stem(tmp_path, stem, suffixes)  # type: ignore[arg-type]

    def test_the_folder_must_be_a_path(self) -> None:
        with pytest.raises(ValueError, match="folder must be a Path"):
            free_stem("somewhere", "plan")  # type: ignore[arg-type]


class TestWorkTarget:
    def test_it_lies_in_the_resolve_folder_of_the_film(self, film: Path) -> None:
        path = write_manifest(film / "drama")

        assert work_target(path, "plan", ".json") == film.resolve() / WORK_FOLDER / "plan.json"

    def test_it_makes_no_folder(self, film: Path) -> None:
        work_target(write_manifest(film / "drama"), "plan", ".json")

        assert not (film / WORK_FOLDER).exists()

    def test_a_name_in_use_is_skipped(self, film: Path) -> None:
        (film / WORK_FOLDER).mkdir()
        (film / WORK_FOLDER / "plan.json").write_text("mine", encoding="utf-8")

        target = work_target(write_manifest(film / "drama"), "plan", ".json")

        assert target.name == "plan_v2.json"

    def test_a_folder_name_has_no_suffix(self, film: Path) -> None:
        assert work_target(write_manifest(film / "drama"), "prepared").name == "prepared"
