from __future__ import annotations

import json
from pathlib import Path

import pytest
from builders import document, shot, stem
from ffkit.errors import ManifestError
from ffkit.manifest import Stem, load_manifest


def write(tmp_path: Path, doc: dict[str, object]) -> Path:
    path = tmp_path / "m.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    return path


class TestLoadManifest:
    def test_defaults_follow_the_contract(self, tmp_path: Path) -> None:
        manifest = load_manifest(write(tmp_path, document([shot("a", 1)])))
        project = manifest.project
        assert (project.audio_rate, project.take_sound, project.gap_policy) == (
            48000,
            "by_content",
            "black",
        )
        assert project.fit == "fill"
        assert manifest.shots[0].insert_sound == "under"

    def test_footage_alone_keeps_the_whole_picture_by_default(self, tmp_path: Path) -> None:
        manifest = load_manifest(write(tmp_path, document([shot("a", 1, origin="footage")])))
        assert manifest.project.fit == "fit"

    def test_relative_files_start_at_media_root_else_the_manifest_folder(
        self, tmp_path: Path
    ) -> None:
        plain = load_manifest(write(tmp_path, document([shot("a", 1, file="takes/a.mp4")])))
        assert plain.shots[0].file == tmp_path / "takes/a.mp4"
        rooted = load_manifest(
            write(tmp_path, document([shot("a", 1, file="a.mp4")], media_root="media"))
        )
        assert rooted.shots[0].file == (tmp_path / "media").resolve() / "a.mp4"

    def test_main_line_and_inserts_come_in_order(self, tmp_path: Path) -> None:
        doc = document(
            [shot("b", 2), shot("a", 1), shot("i", 3, insert_over="a", at_s=0.5)],
        )
        manifest = load_manifest(write(tmp_path, doc))
        assert [s.shot_id for s in manifest.main_line] == ["a", "b"]
        assert [s.shot_id for s in manifest.inserts] == ["i"]

    @pytest.mark.parametrize(
        ("change", "words"),
        [
            ({"contract_version": "2.0.0"}, "contract_version"),
            ({"shots": []}, "no film to render"),
            ({"manifest_id": None}, "manifest_id"),
        ],
    )
    def test_a_manifest_that_cannot_be_rendered_is_refused(
        self, tmp_path: Path, change: dict[str, object], words: str
    ) -> None:
        doc = {**document([shot("a", 1)]), **change}
        with pytest.raises(ManifestError, match=words):
            load_manifest(write(tmp_path, doc))

    def test_a_missing_file_names_the_path(self, tmp_path: Path) -> None:
        with pytest.raises(ManifestError, match="not found"):
            load_manifest(tmp_path / "nope.json")

    def test_a_wrong_type_names_the_field_and_the_value(self, tmp_path: Path) -> None:
        doc = document([shot("a", 1, planned_s="long")])
        with pytest.raises(ManifestError, match=r"shots\[0\].*planned_s.*'long'"):
            load_manifest(write(tmp_path, doc))

    def test_title_cues_are_kept_by_shot(self, tmp_path: Path) -> None:
        doc = document([shot("t", 1, origin="title", status="planned")])
        doc["cues"] = [
            {
                "cue_id": "c1",
                "kind": "title",
                "text": "Hello",
                "shot_id": "t",
                "start_s": 0,
                "end_s": 1,
            },
            {"cue_id": "c2", "kind": "caption", "text": "x", "start_s": 0, "end_s": 1},
        ]
        manifest = load_manifest(write(tmp_path, doc))
        assert [(t.shot_id, t.text) for t in manifest.titles] == [("t", "Hello")]

    def test_an_end_card_and_a_legal_super_are_read_to_draw_and_not_counted_undrawn(
        self, tmp_path: Path
    ) -> None:
        doc = document([shot("a", 1)])
        doc["cues"] = [
            {"cue_id": kind, "kind": kind, "text": "x", "start_s": 0, "end_s": 1}
            for kind in ("end_card", "legal", "caption")
        ]
        manifest = load_manifest(write(tmp_path, doc))
        assert manifest.text_cues == 0
        assert [(cue.kind, cue.cue_id) for cue in manifest.ad_cues] == [
            ("end_card", "end_card"),
            ("legal", "legal"),
        ]


class TestStemProcessing:
    def read(self, tmp_path: Path, **fields: object) -> Stem:
        doc = document([shot("a", 1)], [stem("v", **fields)])
        return load_manifest(write(tmp_path, doc)).stems[0]

    def test_a_stem_without_the_fields_is_left_as_it_is(self, tmp_path: Path) -> None:
        found = self.read(tmp_path)
        assert (found.target_lufs, found.filter, found.loop) == (None, None, False)
        assert (found.trim_from_s, found.fade_in_s, found.fade_out_s) == (0.0, 0.0, 0.0)

    def test_every_field_is_read(self, tmp_path: Path) -> None:
        found = self.read(
            tmp_path,
            target_lufs=-23,
            filter="phone",
            trim_from_s=1.5,
            fade_in_s=0.25,
            fade_out_s=2,
            loop=True,
        )
        assert (found.target_lufs, found.filter, found.loop) == (-23.0, "phone", True)
        assert (found.trim_from_s, found.fade_in_s, found.fade_out_s) == (1.5, 0.25, 2.0)

    @pytest.mark.parametrize(
        ("fields", "words"),
        [
            ({"trim_from_s": -1}, r"stems\[0\].*trim_from_s cannot be negative, got -1.0"),
            ({"fade_in_s": -0.5}, r"fade_in_s cannot be negative"),
            ({"fade_out_s": "long"}, r"fade_out_s must be a number, got 'long'"),
            ({"target_lufs": 3}, r"target_lufs is a loudness of 0 LUFS or below, got 3.0"),
            ({"filter": "radio"}, r"filter must be one of phone, got 'radio'"),
            ({"loop": "yes"}, r"loop must be true or false, got 'yes'"),
        ],
    )
    def test_a_bad_field_names_the_stem_and_the_value(
        self, tmp_path: Path, fields: dict[str, object], words: str
    ) -> None:
        with pytest.raises(ManifestError, match=words):
            self.read(tmp_path, **fields)
