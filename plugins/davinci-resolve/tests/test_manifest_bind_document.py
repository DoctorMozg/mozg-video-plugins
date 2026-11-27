"""dvr-manifest bind, the document: sections in schema order, a skeleton's stems and the sources."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import cast

import pytest
from dvrkit.manifest import SCHEMA_PATH, ManifestChecker
from dvrkit.manifest_bind_document import (
    DOCUMENT_KEYS,
    SOURCE_KEYS,
    DocumentParts,
    assemble,
    contract_version,
    render,
)
from dvrkit.manifest_bind_inputs import Skeleton
from dvrkit.manifest_bind_io import ID_RULE
from dvrkit.manifest_bind_project import ProjectOptions, ProjectSettler, Settled
from dvrkit.manifest_bind_shot import BuiltShot
from dvrkit.manifest_bind_stems import BuiltStem
from ledger_docs import Doc
from manifest_docs import bundled_version, cue, manifest, shot, stem

NOON = datetime(2026, 10, 21, 12, 0, 0, tzinfo=UTC)


def exactly(message: str) -> str:
    return f"^{re.escape(message)}$"


@pytest.fixture
def home(tmp_path: Path) -> Path:
    folder = tmp_path / "out"
    folder.mkdir()
    return folder


def built(shot_id: str = "s1", order: int = 1) -> BuiltShot:
    return BuiltShot(shot(shot_id, order), "planned")


def settled_in(home: Path) -> Settled:
    return ProjectSettler(None, ProjectOptions(size=(1080, 1920), fps=24), home).settle([])


def skeleton_in(folder: Path, media_root: str | None = None, **sections: object) -> Skeleton:
    document = manifest([shot()])
    if media_root is not None:
        cast("Doc", document["project"])["media_root"] = media_root
    document.update(sections)
    return Skeleton(folder / "skeleton.json", document)


def stems_of(document: Doc) -> list[Doc]:
    return cast("list[Doc]", document["stems"])


def parts_for(
    home: Path,
    skeleton: Skeleton | None = None,
    ledger_ids: tuple[str, ...] = (),
    stems: Sequence[BuiltStem] = (),
) -> DocumentParts:
    settled = (
        settled_in(home)
        if skeleton is None
        else ProjectSettler(skeleton, ProjectOptions(), home).settle([])
    )
    return DocumentParts(settled, [built()], skeleton, ledger_ids, "bind-1", stems)


class TestSmallPieces:
    def test_the_contract_is_the_one_the_schema_pins(self) -> None:
        assert contract_version() == bundled_version()

    def test_the_sections_come_in_the_order_the_schema_lists_them(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

        assert list(DOCUMENT_KEYS) == list(schema["properties"])
        assert list(SOURCE_KEYS) == list(schema["properties"]["sources"]["properties"])

    def test_the_text_keeps_names_readable_and_ends_with_a_line_end(self) -> None:
        text = render({"name": "Кадр", "n": [1, 2]})

        assert text == '{\n  "name": "Кадр",\n  "n": [\n    1,\n    2\n  ]\n}\n'
        assert json.loads(text) == {"name": "Кадр", "n": [1, 2]}


class TestTheParts:
    def test_the_parts_are_checked(self, home: Path) -> None:
        settled = settled_in(home)
        good = [built()]

        no_shots = exactly("shots must hold at least one BuiltShot")
        with pytest.raises(ValueError, match=exactly("settled must be a Settled, got 'x'")):
            DocumentParts("x", good, None, (), "m1")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=no_shots):
            DocumentParts(settled, [], None, (), "m1")
        with pytest.raises(ValueError, match=no_shots):
            DocumentParts(settled, [{"shot_id": "s1"}], None, (), "m1")  # type: ignore[list-item]
        with pytest.raises(
            ValueError, match=exactly("skeleton must be a Skeleton or None, got 'sk'")
        ):
            DocumentParts(settled, good, "sk", (), "m1")  # type: ignore[arg-type]
        with pytest.raises(ValueError, match=exactly(f"manifest_id must be {ID_RULE}, got 'a b'")):
            DocumentParts(settled, good, None, (), "a b")
        with pytest.raises(ValueError, match="stems must hold BuiltStem values only"):
            DocumentParts(settled, good, None, (), "m1", ["v1"])  # type: ignore[list-item]
        with pytest.raises(
            ValueError, match=exactly("ledger_ids must be a tuple of text, got a list")
        ):
            DocumentParts(settled, good, None, ["L1"], "m1")  # type: ignore[arg-type]

    def test_assemble_wants_parts_and_a_zoned_time(self, home: Path) -> None:
        with pytest.raises(ValueError, match=exactly("parts must be DocumentParts, got 'x'")):
            assemble("x", NOON)  # type: ignore[arg-type]
        message = "when must be a timezone-aware datetime, got a datetime"
        with pytest.raises(ValueError, match=exactly(message)):
            assemble(parts_for(home), datetime(2026, 10, 21))


class TestAssembling:
    def test_a_manifest_of_files_has_the_four_core_sections_in_order(self, home: Path) -> None:
        document = assemble(parts_for(home), NOON)

        assert list(document) == [
            "contract_version",
            "manifest_id",
            "created_at",
            "project",
            "shots",
        ]
        assert document["contract_version"] == bundled_version()
        assert document["manifest_id"] == "bind-1"
        assert document["created_at"] == "2026-10-21T12:00:00Z"
        assert document["project"]["width"] == 1080  # type: ignore[index]

    def test_the_creation_time_is_written_in_utc_whatever_the_zone_it_was_given_in(
        self, home: Path
    ) -> None:
        late_in_the_east = datetime(2026, 10, 21, 1, 0, tzinfo=timezone(timedelta(hours=3)))

        assert assemble(parts_for(home), late_in_the_east)["created_at"] == "2026-10-20T22:00:00Z"

    def test_the_shots_are_copies_in_the_order_given(self, home: Path) -> None:
        first, second = built("s2", 1), built("s1", 2)
        parts = DocumentParts(settled_in(home), [first, second], None, (), "bind-1")

        document = assemble(parts, NOON)

        assert [item["shot_id"] for item in document["shots"]] == ["s2", "s1"]  # type: ignore[attr-defined]
        assert document["shots"][0] is not first.document  # type: ignore[index]

    def test_the_manifest_passes_the_checker(self, home: Path) -> None:
        document = assemble(parts_for(home, ledger_ids=("ledger-1",)), NOON)

        assert not ManifestChecker.bundled().check_document(document).failed

    def test_a_ledger_makes_the_sources(self, home: Path) -> None:
        document = assemble(parts_for(home, ledger_ids=("ledger-1",)), NOON)

        assert document["sources"] == {"ledger_ids": ["ledger-1"]}
        assert list(document)[3] == "sources"

    def test_several_ledgers_are_listed_in_the_order_read_each_once(self, home: Path) -> None:
        document = assemble(parts_for(home, ledger_ids=("L2", "L1", "L2")), NOON)

        assert document["sources"] == {"ledger_ids": ["L2", "L1"]}
        assert not ManifestChecker.bundled().check_document(document).failed

    def test_a_ledger_id_that_is_no_manifest_id_is_left_out_with_a_warning(
        self, home: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.WARNING, logger="dvrkit.manifest_bind_document"):
            document = assemble(parts_for(home, ledger_ids=("has space",)), NOON)

        assert "sources" not in document
        assert "the ledger id 'has space' is no manifest id" in caplog.text

    def test_a_ledger_id_that_is_no_manifest_id_leaves_the_others(self, home: Path) -> None:
        document = assemble(parts_for(home, ledger_ids=("L1", "has space")), NOON)

        assert document["sources"] == {"ledger_ids": ["L1"]}

    def test_the_sources_of_a_skeleton_stay_and_the_ledger_joins_them_in_schema_order(
        self, home: Path
    ) -> None:
        old = {"ledger_ids": ["old"], "plan_id": "plan-1", "package_id": "pkg-1"}
        skeleton = skeleton_in(home, sources=old)

        document = assemble(parts_for(home, skeleton, ("ledger-2",)), NOON)

        assert list(cast("Doc", document["sources"]).items()) == [
            ("package_id", "pkg-1"),
            ("plan_id", "plan-1"),
            ("ledger_ids", ["ledger-2"]),
        ]

    def test_a_skeleton_without_stems_or_cues_adds_neither(self, home: Path) -> None:
        document = assemble(parts_for(home, skeleton_in(home)), NOON)

        assert "stems" not in document
        assert "cues" not in document

    def test_cues_and_stems_come_after_the_shots(self, home: Path) -> None:
        skeleton = skeleton_in(home, stems=[stem("v1")], cues=[cue("c1")])

        document = assemble(parts_for(home, skeleton), NOON)

        assert list(document)[-3:] == ["shots", "stems", "cues"]
        assert document["cues"] == [cue("c1")]
        assert not ManifestChecker.bundled().check_document(document).failed


VERSION: Doc = {"id": "v15", "master_manifest_id": "ad-master-skeleton", "reframe": True}


class TestTheVersion:
    def test_the_version_of_a_skeleton_is_kept_before_the_project(self, home: Path) -> None:
        document = assemble(parts_for(home, skeleton_in(home, version=dict(VERSION))), NOON)

        assert document["version"] == VERSION
        assert list(document).index("version") == list(document).index("project") - 1
        assert not ManifestChecker.bundled().check_document(document).failed

    def test_a_skeleton_of_no_version_writes_none(self, home: Path) -> None:
        assert "version" not in assemble(parts_for(home, skeleton_in(home)), NOON)


class TestFilmFolder:
    @pytest.fixture
    def drama(self, tmp_path: Path) -> Path:
        folder = tmp_path / "film" / "drama" / "export" / "r1"
        folder.mkdir(parents=True)
        return folder

    def film_folder_of(self, home: Path, skeleton: Skeleton) -> object:
        return assemble(parts_for(home, skeleton), NOON).get("film_folder")

    def test_it_is_restated_for_the_folder_the_manifest_is_written_to(
        self, tmp_path: Path, drama: Path
    ) -> None:
        resolve = tmp_path / "film" / "resolve"
        resolve.mkdir()
        skeleton = skeleton_in(drama, film_folder="../../..")

        assert self.film_folder_of(resolve, skeleton) == ".."

    def test_it_keeps_its_place_between_the_sources_and_the_project(
        self, home: Path, drama: Path
    ) -> None:
        skeleton = skeleton_in(drama, film_folder="../../..", sources={"plan_id": "plan-1"})

        document = assemble(parts_for(home, skeleton), NOON)

        assert list(document)[3:6] == ["sources", "film_folder", "project"]
        assert not ManifestChecker.bundled().check_document(document).failed

    def test_a_manifest_in_the_film_folder_itself_names_it_as_dot(self, tmp_path: Path) -> None:
        film = tmp_path / "film"
        (film / "drama").mkdir(parents=True)

        assert self.film_folder_of(film, skeleton_in(film / "drama", film_folder="..")) == "."

    def test_a_folder_beside_the_manifest_is_reached_by_going_up_and_down(
        self, home: Path, drama: Path
    ) -> None:
        skeleton = skeleton_in(drama, film_folder="../../..")

        assert self.film_folder_of(home, skeleton) == "../film"

    def test_an_absolute_folder_stays_as_it_is(self, home: Path, drama: Path) -> None:
        assert self.film_folder_of(home, skeleton_in(drama, film_folder="/films/MyFilm")) == (
            "/films/MyFilm"
        )

    def test_a_skeleton_without_a_folder_writes_none(self, home: Path, drama: Path) -> None:
        assert "film_folder" not in assemble(parts_for(home, skeleton_in(drama)), NOON)

    def test_files_alone_write_none(self, home: Path) -> None:
        assert "film_folder" not in assemble(parts_for(home), NOON)


class TestBoundStems:
    def stems(self) -> list[Doc]:
        return [
            stem("v1", shot_id="s1", duration_s=3.2, voice={"text": "Hi."}),
            stem("v2", voice={"alignment_file": "audio/v2.json", "text": "Yo."}),
            stem("v3"),
        ]

    def found(self) -> Doc:
        return {"status": "ok", "file": "audio/v1.wav", "sha256": "a" * 64, "duration_s": 3.9}

    def test_what_bind_found_for_a_stem_is_laid_over_its_entry_in_the_skeleton(
        self, home: Path
    ) -> None:
        skeleton = skeleton_in(home, stems=self.stems())
        bound = [BuiltStem("v1", "ok", self.found())]

        document = assemble(parts_for(home, skeleton, stems=bound), NOON)

        assert stems_of(document)[0] == {
            "stem_id": "v1",
            "kind": "voice",
            "status": "ok",
            "file": "audio/v1.wav",
            "sha256": "a" * 64,
            "shot_id": "s1",
            "duration_s": 3.9,
            "voice": {"text": "Hi."},
        }
        assert not ManifestChecker.bundled().check_document(document).failed

    def test_a_stem_that_nothing_was_found_for_is_copied(self, home: Path) -> None:
        skeleton = skeleton_in(home, stems=self.stems())
        bound = [BuiltStem("v1", "planned"), BuiltStem("v3", "ok", self.found())]

        document = assemble(parts_for(home, skeleton, stems=bound), NOON)

        first, second, third = stems_of(document)
        assert (first, second) == (self.stems()[0], self.stems()[1])
        assert third["status"] == "ok"

    def test_a_stem_the_skeleton_lacks_is_not_added(self, home: Path) -> None:
        skeleton = skeleton_in(home, stems=self.stems())

        document = assemble(parts_for(home, skeleton, stems=[BuiltStem("ghost", "ok", {})]), NOON)

        assert [item["stem_id"] for item in stems_of(document)] == ["v1", "v2", "v3"]

    def test_the_alignment_file_of_a_found_stem_still_moves_with_the_manifest(
        self, home: Path, tmp_path: Path
    ) -> None:
        plans = tmp_path / "plans"
        plans.mkdir()
        skeleton = skeleton_in(plans, stems=self.stems())
        bound = [BuiltStem("v2", "ok", {"status": "ok", "file": "x.wav", "sha256": "b" * 64})]

        document = assemble(parts_for(home, skeleton, stems=bound), NOON)

        voice = cast("Doc", stems_of(document)[1]["voice"])
        assert voice["alignment_file"] == str(plans.resolve() / "audio" / "v2.json")

    def test_the_skeleton_is_not_changed_by_what_was_found(self, home: Path) -> None:
        skeleton = skeleton_in(home, stems=self.stems())

        assemble(parts_for(home, skeleton, stems=[BuiltStem("v1", "ok", self.found())]), NOON)

        assert skeleton.stems[0] == self.stems()[0]


class TestStemPaths:
    def stems(self) -> list[Doc]:
        return [
            stem("v1", status="ok", file="audio/v1.wav", sha256="a" * 64),
            stem(
                "v2",
                voice={"alignment_file": "audio/v2.json", "text": "Hi."},
                file="/abs/v2.wav",
            ),
            stem("v3"),
            stem("v4", voice={"text": "No file."}),
        ]

    def test_a_skeleton_beside_the_manifest_keeps_the_text_of_its_paths(self, home: Path) -> None:
        skeleton = skeleton_in(home, stems=self.stems())

        document = assemble(parts_for(home, skeleton), NOON)

        assert document["stems"] == self.stems()

    def test_a_skeleton_in_another_folder_gets_paths_that_still_lead_to_the_same_files(
        self, home: Path, tmp_path: Path
    ) -> None:
        plans = tmp_path / "plans"
        plans.mkdir()
        skeleton = skeleton_in(plans, stems=self.stems())

        document = assemble(parts_for(home, skeleton), NOON)

        first, second, third, fourth = stems_of(document)
        assert first["file"] == str(plans.resolve() / "audio" / "v1.wav")
        assert second["file"] == "/abs/v2.wav"
        assert second["voice"] == {
            "alignment_file": str(plans.resolve() / "audio" / "v2.json"),
            "text": "Hi.",
        }
        assert third == stem("v3")
        assert fourth == stem("v4", voice={"text": "No file."})

    def test_a_media_root_that_moves_with_the_manifest_keeps_the_text(
        self, home: Path, tmp_path: Path
    ) -> None:
        plans = tmp_path / "plans"
        (plans / "media").mkdir(parents=True)
        skeleton = skeleton_in(plans, media_root="media", stems=self.stems())

        document = assemble(parts_for(home, skeleton), NOON)

        assert document["project"]["media_root"] == str((plans / "media").resolve())  # type: ignore[index]
        assert document["stems"][0]["file"] == "audio/v1.wav"  # type: ignore[index]

    def test_the_original_skeleton_is_not_changed(self, home: Path, tmp_path: Path) -> None:
        plans = tmp_path / "plans"
        plans.mkdir()
        skeleton = skeleton_in(plans, stems=self.stems())

        assemble(parts_for(home, skeleton), NOON)

        assert skeleton.stems[0]["file"] == "audio/v1.wav"
