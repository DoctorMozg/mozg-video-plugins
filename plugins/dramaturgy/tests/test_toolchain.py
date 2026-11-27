"""The toolchain a seal records: how the doctrine is hashed, and where the version comes from."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest
from dramakit import (
    families_loader,
    gates_loader,
    names_loader,
    premises,
    profiles_loader,
    rates_loader,
    review_loader,
    rules_loader,
)
from dramakit.errors import DataFileError
from dramakit.toolchain import (
    MANIFEST,
    SHIPPED_DATA,
    Toolchain,
    doctrine_files,
    doctrine_hash,
    plugin_version,
    shipped_toolchain,
)

# The files the hash takes in a folder that holds one of each kind, in the order it takes them.
SMALL_ORDER = [
    "rules.json",
    "rates/en.json",
    "families.json",
    "names.json",
    "premises.json",
    "producibility.json",
    "profiles/a-voice.json",
    "profiles/b-video.json",
    "contracts/one.schema.json",
    "contracts/two.schema.json",
]

# What lies in the data folder of the plugin and is read by no check of a package; the review page
# is shown, never read, and cut.json is read only by the checks of a bound cut, after the seal.
# The blockout page and its three.js only draw pictures; three.json pins them on its own.
THREE_PIN = json.loads((SHIPPED_DATA / "vendor" / "three.json").read_text(encoding="utf-8"))
NOT_READ_BY_CHECKS = {
    "gates.json",
    "review.json",
    "hard_rules.md",
    "review-page/index.html",
    "cut.json",
    "series_handbook.css",
    "blockout/page.html",
    "blockout/blockout.js",
    "vendor/three.json",
    # three.js is checked against its own pin by the blockout renderer, file by file.
    *(f"vendor/three/{name}" for name in THREE_PIN["files"]),
}


@pytest.fixture
def data_folder(tmp_path: Path) -> Path:
    """A data folder with one small file of each kind, written in the reverse of the hash order."""
    folder = tmp_path / "data"
    for name in reversed(SMALL_ORDER):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(f"content of {name}\n".encode())
    return folder


def recipe(folder: Path, names: list[str]) -> str:
    """The recipe in words: each file's name, its length and its bytes, one after the other."""
    digest = hashlib.sha256()
    for name in names:
        data = (folder / name).read_bytes()
        digest.update(f"{name}\0{len(data)}\0".encode() + data)
    return digest.hexdigest()


class TestDoctrineHash:
    def test_the_hash_follows_the_recipe_the_report_gives(self, data_folder: Path) -> None:
        assert doctrine_hash(data_folder) == recipe(data_folder, SMALL_ORDER)

    def test_the_files_are_taken_by_kind_and_by_name_whatever_order_they_were_written_in(
        self, data_folder: Path
    ) -> None:
        taken = [path.relative_to(data_folder).as_posix() for path in doctrine_files(data_folder)]

        assert taken == SMALL_ORDER

    @pytest.mark.parametrize("name", SMALL_ORDER)
    def test_a_changed_byte_in_any_file_changes_the_hash(
        self, data_folder: Path, name: str
    ) -> None:
        before = doctrine_hash(data_folder)

        (data_folder / name).write_bytes(b"content of another day\n")

        assert doctrine_hash(data_folder) != before

    def test_a_byte_that_moves_to_the_next_file_changes_the_hash(self, data_folder: Path) -> None:
        (data_folder / "rules.json").write_bytes(b"ab")
        (data_folder / "rates/en.json").write_bytes(b"c")
        before = doctrine_hash(data_folder)

        (data_folder / "rules.json").write_bytes(b"a")
        (data_folder / "rates/en.json").write_bytes(b"bc")

        assert doctrine_hash(data_folder) != before

    def test_a_renamed_file_changes_the_hash_though_its_bytes_do_not(
        self, data_folder: Path
    ) -> None:
        before = doctrine_hash(data_folder)

        (data_folder / "profiles/b-video.json").rename(data_folder / "profiles/c-video.json")

        assert doctrine_hash(data_folder) != before

    @pytest.mark.parametrize(
        "name", ["gates.json", "review.json", "hard_rules.md", "notes.txt", "profiles/readme.md"]
    )
    def test_a_file_that_no_check_reads_does_not_change_the_hash(
        self, data_folder: Path, name: str
    ) -> None:
        before = doctrine_hash(data_folder)

        (data_folder / name).write_bytes(b"anything at all")

        assert doctrine_hash(data_folder) == before

    def test_the_hash_is_the_same_for_the_same_bytes_in_another_folder(
        self, data_folder: Path, tmp_path: Path
    ) -> None:
        copy = tmp_path / "elsewhere" / "data"
        for name in SMALL_ORDER:
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            (copy / name).write_bytes((data_folder / name).read_bytes())

        assert doctrine_hash(copy) == doctrine_hash(data_folder)

    @pytest.mark.parametrize(
        ("name", "pattern"),
        [
            ("rules.json", "rules.json"),
            ("rates/en.json", "rates/*.json"),
            ("families.json", "families.json"),
            ("names.json", "names.json"),
            ("premises.json", "premises.json"),
            ("producibility.json", "producibility.json"),
            ("profiles/a-voice.json", "profiles/*.json"),
            ("contracts/one.schema.json", "contracts/*.schema.json"),
        ],
    )
    def test_a_kind_of_file_that_is_missing_is_named(
        self, data_folder: Path, name: str, pattern: str
    ) -> None:
        for path in (data_folder / name).parent.glob(Path(pattern).name):
            path.unlink()

        with pytest.raises(DataFileError, match=re.escape(f"matches {pattern}")):
            doctrine_hash(data_folder)

    def test_a_folder_that_is_not_there_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(DataFileError, match="data folder does not exist"):
            doctrine_hash(tmp_path / "gone")


class TestShippedDoctrine:
    def test_the_data_folder_is_the_one_every_loader_reads(self) -> None:
        loaded = [
            rules_loader.DEFAULT_PATH,
            rates_loader.DEFAULT_PATH,
            families_loader.DEFAULT_PATH,
            names_loader.DEFAULT_PATH,
            premises.DEFAULT_PATH,
            profiles_loader.DEFAULT_DIRECTORY,
            review_loader.DEFAULT_PATH,
            gates_loader.DEFAULT_PATH,
        ]

        assert {path.parent.name for path in loaded} <= {"data", "rates", "profiles"}
        assert all(SHIPPED_DATA in path.parents for path in loaded)

    def test_the_hash_takes_the_data_of_the_checks_in_the_order_the_report_gives(self) -> None:
        names = [path.relative_to(SHIPPED_DATA).as_posix() for path in doctrine_files(SHIPPED_DATA)]
        kinds = list(dict.fromkeys(name.split("/")[0] for name in names))

        assert kinds == [
            "rules.json",
            "rates",
            "families.json",
            "names.json",
            "premises.json",
            "producibility.json",
            "profiles",
            "contracts",
        ]
        for kind in kinds:
            in_kind = [name for name in names if name.split("/")[0] == kind]
            assert in_kind == sorted(in_kind)

    def test_every_data_file_is_hashed_or_known_to_be_read_by_no_check(self) -> None:
        hashed = {
            path.relative_to(SHIPPED_DATA).as_posix() for path in doctrine_files(SHIPPED_DATA)
        }
        shipped = {
            path.relative_to(SHIPPED_DATA).as_posix()
            for path in SHIPPED_DATA.rglob("*")
            if path.is_file()
        }

        assert shipped - hashed == NOT_READ_BY_CHECKS

    def test_the_four_profile_files_and_the_three_contracts_are_all_hashed(self) -> None:
        names = {path.name for path in doctrine_files(SHIPPED_DATA)}

        assert {"seedance-2.5.json", "eleven_v3.json", "nano-banana-pro.json"} <= names
        assert "eleven_music_v2.5.json" in names
        assert {
            "assembly-manifest.schema.json",
            "generation-plan.schema.json",
            "production-package.schema.json",
        } <= names


class TestPluginVersion:
    def test_the_version_is_the_one_of_the_plugin_manifest(self) -> None:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))

        assert plugin_version() == manifest["version"]

    def test_a_manifest_elsewhere_can_be_named(self, tmp_path: Path) -> None:
        manifest = tmp_path / "plugin.json"
        manifest.write_text(json.dumps({"version": "2.3.4"}), encoding="utf-8")

        assert plugin_version(manifest) == "2.3.4"

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("{}", "gives no version"),
            ('{"version": ""}', "gives no version"),
            ('{"version": "  "}', "gives no version"),
            ('{"version": 3}', "gives no version"),
            ("[]", "gives no version"),
            ("{", "not valid JSON"),
        ],
    )
    def test_a_manifest_that_gives_no_usable_version_is_refused(
        self, tmp_path: Path, text: str, message: str
    ) -> None:
        manifest = tmp_path / "plugin.json"
        manifest.write_text(text, encoding="utf-8")

        with pytest.raises(DataFileError, match=message):
            plugin_version(manifest)

    def test_a_manifest_that_is_not_there_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(DataFileError, match="plugin manifest not found"):
            plugin_version(tmp_path / "plugin.json")


class TestToolchain:
    def test_the_shipped_toolchain_has_the_plugin_version_and_the_hash_of_the_shipped_data(
        self,
    ) -> None:
        toolchain = shipped_toolchain()

        assert dict(toolchain.versions) == {"dramakit": plugin_version()}
        assert toolchain.doctrine_hash == doctrine_hash(SHIPPED_DATA)
        assert re.fullmatch(r"[0-9a-f]{64}", toolchain.doctrine_hash)

    @pytest.mark.parametrize(
        ("versions", "digest", "message"),
        [
            ({"": "1"}, "ab", "name of a tool"),
            ({"dramakit": " "}, "ab", "version of dramakit"),
            ({"dramakit": "1"}, "", "doctrine hash"),
        ],
    )
    def test_a_toolchain_with_a_blank_part_is_refused(
        self, versions: dict[str, str], digest: str, message: str
    ) -> None:
        with pytest.raises(ValueError, match=message):
            Toolchain(versions, digest)
