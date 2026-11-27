"""Both exports of a package, made together."""

from __future__ import annotations

from pathlib import Path

import pytest
from dramakit.export_model import ExportKind
from dramakit.export_pair import build_exports
from dramakit.export_refs import Folders
from export_docs import NOW, SUPPLIED_PLATE, Json, MakeSubject, block, ids

NOTHING: Json = {"narration": []}


class TestBuildExports:
    def test_a_package_makes_a_plan_and_a_manifest(self, make_subject: MakeSubject) -> None:
        made = build_exports(make_subject(), NOW)
        assert made.plan.kind is ExportKind.GENERATION_PLAN
        assert made.manifest.kind is ExportKind.ASSEMBLY_MANIFEST
        assert made.plan.ok
        assert made.manifest.ok

    @pytest.mark.parametrize("kind", list(ExportKind))
    def test_each_kind_is_asked_for_by_name(
        self, make_subject: MakeSubject, kind: ExportKind
    ) -> None:
        assert build_exports(make_subject(), NOW).of(kind).kind is kind

    def test_the_time_is_the_one_given(self, make_subject: MakeSubject) -> None:
        manifest = build_exports(make_subject(), "2031-01-02T03:04:05Z").manifest
        assert manifest.document["created_at"] == "2031-01-02T03:04:05Z"

    def test_the_manifest_points_back_to_a_plan_that_has_requests(
        self, make_subject: MakeSubject
    ) -> None:
        manifest = build_exports(make_subject(), NOW).manifest
        assert block(manifest, "sources")["plan_id"] == "harbour-morning-plan"

    def test_the_manifest_points_to_no_plan_when_the_package_generates_nothing(
        self, make_subject: MakeSubject
    ) -> None:
        made = build_exports(make_subject(NOTHING, base="kitchen"), NOW)
        assert made.plan.is_empty
        assert block(made.manifest, "sources") == {"package_id": "kitchen-recap"}

    def test_the_folders_reach_the_plan(self, make_subject: MakeSubject) -> None:
        folders = Folders(package=Path("/work/pack"), output=Path("/work/out"))
        made = build_exports(make_subject(SUPPLIED_PLATE), NOW, folders)
        assert '"@file:../pack/plates/harbour.jpg"' in repr(made.plan.document).replace("'", '"')

    def test_a_fault_in_one_export_leaves_the_other_whole(self, make_subject: MakeSubject) -> None:
        made = build_exports(make_subject({"brief.music_profile": None}), NOW)
        assert not made.plan.ok
        assert made.manifest.ok
        assert "cue_bed" not in ids(made.plan)
