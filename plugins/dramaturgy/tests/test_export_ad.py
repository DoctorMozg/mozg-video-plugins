"""The manifest of an ad: end cards and legal supers in the brief's words, and the brand kit."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import cast

from dramakit.export_model import Export
from dramakit.export_refs import Folders
from export_docs import Json, MakeSubject, entry, left_out_paths, manifest_of, problem_lines
from fixtures_export import beside as beside  # the fixture
from fixtures_export import pack as pack  # the fixture

ACTION = {"text": "Book a table tonight", "link": "harbourcafe.example"}
TERMS = {"id": "terms", "text": "Tables subject to availability."}


def card(**more: object) -> Json:
    return {"id": "end", "kind": "end_card", "shot_id": "s04", "rendered_in": "post", **more}


def legal(**more: object) -> Json:
    return {"id": "small", "kind": "legal", "legal_id": "terms", "shot_id": "s04", **more}


def ad(*overlays: Json, **brief: object) -> Json:
    edits: Json = {
        "brief.call_to_action": ACTION,
        "brief.legal": [TERMS],
        "overlays": list(overlays),
    }
    edits.update({f"brief.{key}": value for key, value in brief.items()})
    return edits


def exported(make_subject: MakeSubject, edits: Json, folders: Folders | None = None) -> Export:
    return manifest_of(make_subject, edits, folders=folders)


def project(export: Export) -> Json:
    return cast("Json", export.document["project"])


class TestTheWordsOfTheBrief:
    def test_an_end_card_carries_the_call_to_action_and_its_link(
        self, make_subject: MakeSubject
    ) -> None:
        export = exported(make_subject, ad(card()))

        cue = entry(export, "cues", "cue_id", "end")
        assert (cue["kind"], cue["text"], cue["link"]) == ("end_card", *ACTION.values())
        assert export.problems == ()

    def test_an_action_without_a_link_writes_none(self, make_subject: MakeSubject) -> None:
        edits = ad(card(), call_to_action={"text": "Book a table tonight"})

        assert "link" not in entry(exported(make_subject, edits), "cues", "cue_id", "end")

    def test_a_legal_super_carries_its_line(self, make_subject: MakeSubject) -> None:
        cue = entry(exported(make_subject, ad(legal())), "cues", "cue_id", "small")

        assert (cue["kind"], cue["text"]) == ("legal", TERMS["text"])

    def test_an_end_card_without_an_action_in_the_brief_is_a_problem(
        self, make_subject: MakeSubject
    ) -> None:
        export = exported(make_subject, {"overlays": [card()]})

        assert problem_lines(export) == [
            "overlays[0]: an end card shows the brief's call to action, and the brief gives none"
        ]

    def test_a_legal_super_of_a_line_the_brief_lacks_is_a_problem(
        self, make_subject: MakeSubject
    ) -> None:
        export = exported(make_subject, ad(legal(legal_id="privacy")))

        assert problem_lines(export) == [
            "overlays[0].legal_id: names privacy, which is no line of brief.legal"
        ]

    def test_an_overlay_of_a_version_is_left_to_the_version(
        self, make_subject: MakeSubject
    ) -> None:
        edits = ad(card(), card(id="end-v6", version="v6"))
        edits["brief.versions"] = [{"id": "v6", "runtime_s": 6}]

        cues = cast("list[Json]", exported(make_subject, edits).document["cues"])

        assert [cue["cue_id"] for cue in cues] == ["end"]


class TestTheBrandKit:
    def test_the_brand_carries_its_hashed_files_and_colours(
        self, make_subject: MakeSubject, pack: Path, beside: Folders
    ) -> None:
        (pack / "brand").mkdir()
        (pack / "brand" / "logo.png").write_bytes(b"logo")
        (pack / "brand" / "sign.ttf").write_bytes(b"font")
        brand = {
            "name": "Harbour Cafe",
            "logo": "brand/logo.png",
            "colours": ["#0B3D5C", "#F2C14E"],
            "font": "brand/sign.ttf",
        }

        export = exported(make_subject, ad(card(), brand=brand), beside)

        assert project(export)["brand"] == {
            "name": "Harbour Cafe",
            "logo": {"file": "brand/logo.png", "sha256": hashlib.sha256(b"logo").hexdigest()},
            "font": {"file": "brand/sign.ttf", "sha256": hashlib.sha256(b"font").hexdigest()},
            "colours": ["#0B3D5C", "#F2C14E"],
        }
        assert export.problems == ()

    def test_without_a_package_folder_the_files_are_left_out_and_the_name_stays(
        self, make_subject: MakeSubject
    ) -> None:
        brand = {"name": "Harbour Cafe", "logo": "brand/logo.png", "font": "brand/sign.ttf"}

        export = exported(make_subject, ad(brand=brand))

        assert project(export)["brand"] == {"name": "Harbour Cafe"}
        assert left_out_paths(export) == ["brief.brand.logo", "brief.brand.font"]

    def test_the_clear_zone_reaches_the_manifest(self, make_subject: MakeSubject) -> None:
        export = exported(make_subject, ad(brand={"name": "Harbour Cafe", "clear_zone": 0.25}))

        assert project(export)["brand"] == {"name": "Harbour Cafe", "clear_zone": 0.25}
        assert export.problems == ()

    def test_a_brief_without_a_brand_writes_none(self, make_subject: MakeSubject) -> None:
        assert "brand" not in project(exported(make_subject, ad()))


class TestWhatACropKeeps:
    def kept(self, make_subject: MakeSubject, edits: Json) -> list[object]:
        shots = cast("list[Json]", exported(make_subject, edits).document["shots"])
        return [shot.get("keep_in_frame") for shot in shots]

    def test_a_reframed_ad_keeps_the_faces_and_the_product_of_each_shot(
        self, make_subject: MakeSubject
    ) -> None:
        edits = {**ad(aspects=["9:16"]), "props[0].product": True}

        assert self.kept(make_subject, edits) == [
            None,
            ["faces"],
            ["faces", "product"],
            ["product"],
        ]

    def test_a_piece_with_no_other_aspect_writes_none(self, make_subject: MakeSubject) -> None:
        edits = {**ad(), "props[0].product": True}

        assert self.kept(make_subject, edits) == [None, None, None, None]
