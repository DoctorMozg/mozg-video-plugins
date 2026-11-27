"""The manifest of a cut-down or an aspect version: the master's takes, trimmed and reordered."""

from __future__ import annotations

from typing import cast

import pytest
from dramakit.errors import DramaError
from dramakit.export_manifest import version_manifest
from dramakit.export_model import Export
from dramakit.export_version import VersionExport
from export_docs import NOW, Json, MakeSubject, entry

# The harbour example: four generated shots of 4 s at 9:16, s01 to s04, a music bed from 0 to 16 s
# and one narration line on s01.
SIX = {"id": "v6", "runtime_s": 6}


def cut(*shots: Json, **brief: object) -> Json:
    edits: Json = {"brief.versions": [SIX], "versions": [{"id": "v6", "shots": list(shots)}]}
    edits.update({f"brief.{key}": value for key, value in brief.items()})
    return edits


def exported(
    make_subject: MakeSubject, edits: Json, version: str | None = "v6", aspect: str | None = None
) -> Export:
    subject = make_subject(edits)
    return version_manifest(
        subject, NOW, True, VersionExport(subject.package, version, aspect), None
    )


def shots(export: Export) -> list[Json]:
    return cast("list[Json]", export.document["shots"])


class TestTheCut:
    def test_the_kept_shots_play_in_the_cut_s_order_and_length(
        self, make_subject: MakeSubject
    ) -> None:
        export = exported(make_subject, cut({"shot_id": "s04", "out_s": 2}, {"shot_id": "s01"}))

        assert [(s["shot_id"], s["order"], s["planned_s"]) for s in shots(export)] == [
            ("s04", 1, 2),
            ("s01", 2, 4),
        ]
        assert export.problems == ()

    def test_a_trimmed_shot_shows_the_kept_stretch_of_the_master_s_take(
        self, make_subject: MakeSubject
    ) -> None:
        export = exported(
            make_subject, cut({"shot_id": "s01"}, {"shot_id": "s03", "in_s": 1, "out_s": 3})
        )

        # The master shows 1 to 5 s of the s01 take and 0 to 4 s of the s03 take.
        s01 = entry(export, "shots", "shot_id", "s01")
        s03 = entry(export, "shots", "shot_id", "s03")
        assert (s03["in_s"], s03["out_s"], s03["planned_s"]) == (1, 3, 2)
        assert (s01["in_s"], s01["out_s"]) == (1, 5)

    def test_the_manifest_names_its_version_and_master(self, make_subject: MakeSubject) -> None:
        document = exported(make_subject, cut({"shot_id": "s01"})).document

        assert document["manifest_id"] == "harbour-morning-v6-9x16-skeleton"
        assert document["version"] == {
            "id": "v6",
            "master_manifest_id": "harbour-morning-skeleton",
            "reframe": False,
        }


class TestTheTimedParts:
    def test_the_music_bed_is_cut_to_the_version(self, make_subject: MakeSubject) -> None:
        export = exported(make_subject, cut({"shot_id": "s01"}, {"shot_id": "s04", "out_s": 2}))

        bed = [s for s in cast("list[Json]", export.document["stems"]) if s["kind"] == "music"]
        assert [(s.get("offset_s", 0), s.get("duration_s")) for s in bed] == [(0, 6)]

    def test_an_overlay_of_a_dropped_shot_is_left_out_and_the_version_s_own_is_kept(
        self, make_subject: MakeSubject
    ) -> None:
        overlays = [
            {
                "id": "said",
                "kind": "on_screen_text",
                "text": "Dawn",
                "shot_id": "s02",
                "rendered_in": "post",
            },
            {
                "id": "end6",
                "kind": "end_card",
                "shot_id": "s04",
                "rendered_in": "post",
                "version": "v6",
            },
        ]
        edits = {
            **cut({"shot_id": "s01"}, {"shot_id": "s04", "out_s": 2}),
            "brief.call_to_action": {"text": "Book a table tonight"},
            "overlays": overlays,
        }

        cues = cast("list[Json]", exported(make_subject, edits).document["cues"])

        assert [c["cue_id"] for c in cues if c["kind"] in ("on_screen_text", "end_card")] == [
            "end6"
        ]

    def test_a_range_on_the_master_s_timeline_lands_on_the_version_s(
        self, make_subject: MakeSubject
    ) -> None:
        overlay = {
            "id": "late",
            "kind": "on_screen_text",
            "text": "Open till noon",
            "range_s": {"start_s": 12, "end_s": 14},
            "rendered_in": "post",
        }
        edits = {**cut({"shot_id": "s01"}, {"shot_id": "s04", "out_s": 2}), "overlays": [overlay]}

        cue = entry(exported(make_subject, edits), "cues", "cue_id", "late")

        assert (cue.get("shot_id"), cue["start_s"], cue["end_s"]) == ("s04", 0, 2)


class TestAnAspect:
    def test_the_master_at_another_aspect_is_framed_anew_and_reframed(
        self, make_subject: MakeSubject
    ) -> None:
        export = exported(make_subject, {"brief.aspects": ["16:9"]}, version=None, aspect="16:9")

        project = cast("Json", export.document["project"])
        assert export.document["manifest_id"] == "harbour-morning-master-16x9-skeleton"
        assert cast("Json", export.document["version"])["reframe"] is True
        assert project["width"] > project["height"]
        assert len(shots(export)) == 4


class TestRefused:
    @pytest.mark.parametrize(
        ("edits", "version", "aspect", "message"),
        [
            (cut({"shot_id": "s01"}), "v9", None, "no version v9; its versions are v6"),
            (cut({"shot_id": "s01"}), "v6", "1:1", "no aspect 1:1; it asks for 9:16"),
            (cut({"shot_id": "s07"}), "v6", None, "names s07, which is no shot of the master"),
        ],
    )
    def test_a_version_the_package_cannot_make(
        self,
        make_subject: MakeSubject,
        edits: Json,
        version: str,
        aspect: str | None,
        message: str,
    ) -> None:
        subject = make_subject(edits)

        with pytest.raises(DramaError, match=message):
            VersionExport(subject.package, version, aspect)
