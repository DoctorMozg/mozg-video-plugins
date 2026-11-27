"""Older manifests lifted to the pinned version, and the fields that 1.0.0 removed refused."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
from dvrkit.manifest import SCHEMA_PATH, CheckReport, ManifestChecker
from dvrkit.manifest_bind_inputs import load_skeleton
from dvrkit.manifest_bind_io import BindRefused
from dvrkit.manifest_lift import (
    REMOVED_FROM_CUES,
    REMOVED_FROM_SHOTS,
    RemovedField,
    lift_manifest,
    lifts_to,
    probe_record,
    read_minors,
    removed_fields,
    version_parts,
    without_removed,
)
from dvrkit.strict_json import loads_strict
from manifest_docs import cue, manifest, shot

Doc = dict[str, Any]
ONE_OH = "1.0.0"
ONE_ONE = "1.1.0"
ZERO_MINORS = [(0, 1), (0, 2), (0, 3), (0, 4)]
WARN = {"level": "warn", "code": "frame_rate_drift", "message": "average 23.9 fps"}
FAIL = {"level": "fail", "code": "no_video", "message": "the file has no picture"}
WARN_RECORD = {
    "code": "frame_rate_drift",
    "category": "technical",
    "severity": "issue",
    "disposition": "open",
    "evidence": "average 23.9 fps",
    "source": "check",
    "decided_by": "none",
}
FAIL_RECORD = {
    **WARN_RECORD,
    "code": "no_video",
    "severity": "blocker",
    "evidence": FAIL["message"],
}
SHOT_REMOVALS = [(name, "shot") for name in REMOVED_FROM_SHOTS]
CUE_REMOVALS = [(name, "cue") for name in REMOVED_FROM_CUES]


def older(version: str = "0.4.0", **sections: object) -> Doc:
    """A manifest that claims an older version, with the sections given laid over it."""
    document = manifest()
    document.update(contract_version=version, **sections)
    return document


def checker_for(version: str) -> ManifestChecker:
    """The bundled schema with its pin moved to `version`, so the same tests hold after a bump."""
    schema = loads_strict(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert isinstance(schema, dict)
    schema["properties"]["contract_version"]["const"] = version
    return ManifestChecker(schema)


def places(report: CheckReport) -> list[tuple[str, str, str]]:
    return [(finding.level, finding.code, finding.path) for finding in report.findings]


@pytest.fixture(scope="module")
def checker() -> ManifestChecker:
    return checker_for(ONE_OH)


class TestVersionParts:
    @pytest.mark.parametrize(
        ("version", "expected"),
        [
            ("0.4.0", (0, 4)),
            ("1.0.0", (1, 0)),
            ("0.4.12", (0, 4)),
            ("10.20.30", (10, 20)),
            ("1.0", None),
            ("v1.0.0", None),
            ("1.0.0 ", None),
            ("1.0.0-rc1", None),
            ("\u0661.\u0660.\u0660", None),
            ("", None),
            (None, None),
            (1.0, None),
            (["1.0.0"], None),
        ],
    )
    def test_only_three_plain_numbers_make_a_version(
        self, version: object, expected: tuple[int, int] | None
    ) -> None:
        assert version_parts(version) == expected

    @pytest.mark.parametrize(
        ("version", "expected"),
        [("1.0.0", True), ("1.2.3", True), ("2.0.0", True), ("0.4.0", False), ("later", False)],
    )
    def test_documents_are_lifted_to_one_oh_and_later_only(
        self, version: str, expected: bool
    ) -> None:
        assert lifts_to(version) is expected

    @pytest.mark.parametrize(
        ("target", "own"),
        [
            ("1.0.0", [(1, 0)]),
            ("1.1.0", [(1, 0), (1, 1)]),
            ("1.3.2", [(1, 0), (1, 1), (1, 2), (1, 3)]),
            ("2.0.0", [(2, 0)]),
            ("0.4.0", []),
            ("0.2.0", []),
            ("later", []),
        ],
    )
    def test_a_reader_reads_0_1_to_0_4_and_its_major_up_to_its_own_minor(
        self, target: str, own: list[tuple[int, int]]
    ) -> None:
        assert list(read_minors(target)) == ZERO_MINORS + own


class TestProbeRecord:
    @pytest.mark.parametrize(
        ("finding", "record"), [(WARN, WARN_RECORD), (FAIL, FAIL_RECORD)], ids=["warn", "fail"]
    )
    def test_a_finding_of_a_file_check_becomes_an_open_technical_record(
        self, finding: Doc, record: Doc
    ) -> None:
        made = probe_record(finding["level"], finding["code"], finding["message"])

        assert made == record
        assert list(made) == list(record)

    @pytest.mark.parametrize(
        ("level", "code", "message"),
        [
            ("info", "x", "m"),
            ("", "x", "m"),
            ("WARN", "x", "m"),
            ("warn", "", "m"),
            ("warn", "x", ""),
            ("warn", 3, "m"),
            ("warn", "x", None),
        ],
    )
    def test_a_finding_with_no_level_code_or_message_is_refused(
        self, level: str, code: object, message: object
    ) -> None:
        with pytest.raises(ValueError, match=r"level|code|message"):
            probe_record(level, code, message)  # type: ignore[arg-type]


class TestLiftManifest:
    def test_a_manifest_of_0_4_gets_the_new_version_ledger_ids_and_records(self) -> None:
        document = older(
            sources={"package_id": "pkg", "ledger_id": "L1"},
            shots=[shot("s1", qc=[WARN, FAIL]), shot("s2", 2)],
        )

        lifted = lift_manifest(document, ONE_OH)

        assert lifted == {
            **document,
            "contract_version": ONE_OH,
            "sources": {"package_id": "pkg", "ledger_ids": ["L1"]},
            "shots": [shot("s1", qc=[WARN_RECORD, FAIL_RECORD]), shot("s2", 2)],
        }

    def test_the_manifest_it_was_given_is_not_changed(self) -> None:
        document = older(sources={"ledger_id": "L1"}, shots=[shot("s1", qc=[WARN])])
        before = copy.deepcopy(document)

        lift_manifest(document, ONE_OH)

        assert document == before

    def test_the_sections_it_keeps_stay_in_their_places(self) -> None:
        document = older(sources={"package_id": "pkg", "ledger_id": "L1", "plan_id": "plan"})

        lifted = lift_manifest(document, ONE_OH)

        assert isinstance(lifted, dict)
        assert list(lifted) == list(document)
        assert list(lifted["sources"]) == ["package_id", "ledger_ids", "plan_id"]

    @pytest.mark.parametrize("version", ["0.1.0", "0.2.5", "0.3.0", "0.4.0", "0.4.9"])
    def test_every_older_minor_that_is_read_is_lifted(self, version: str) -> None:
        lifted = lift_manifest(older(version), ONE_OH)

        assert isinstance(lifted, dict)
        assert lifted["contract_version"] == ONE_OH

    @pytest.mark.parametrize(
        "document",
        [
            pytest.param(older("1.0.0", sources={"ledger_id": "L1"}), id="already 1.0.0"),
            pytest.param(older("0.5.0"), id="a minor nobody lifts"),
            pytest.param(older("0.0.9"), id="before 0.1"),
            pytest.param(older("2.0.0"), id="a later major"),
            pytest.param(older("four"), id="not a version"),
            pytest.param({"shots": []}, id="no version"),
            pytest.param({"contract_version": 4}, id="a number"),
            pytest.param([], id="a list"),
            pytest.param("manifest", id="a text"),
            pytest.param(None, id="nothing"),
        ],
    )
    def test_anything_that_is_not_an_older_manifest_comes_back_as_it_is(
        self, document: object
    ) -> None:
        assert lift_manifest(document, ONE_OH) is document

    @pytest.mark.parametrize("version", ["1.0.0", "1.0.7"])
    def test_an_earlier_minor_of_the_target_major_changes_its_version_only(
        self, version: str
    ) -> None:
        document = older(version, sources={"ledger_id": "L1"}, shots=[shot("s1", qc=[WARN])])
        before = copy.deepcopy(document)

        lifted = lift_manifest(document, ONE_ONE)

        assert lifted == {**before, "contract_version": ONE_ONE}
        assert document == before

    def test_a_manifest_of_0_4_is_lifted_to_a_later_minor_too(self) -> None:
        document = older(sources={"ledger_id": "L1"}, shots=[shot("s1", qc=[WARN])])

        lifted = lift_manifest(document, ONE_ONE)

        assert isinstance(lifted, dict)
        assert lifted["contract_version"] == ONE_ONE
        assert lifted["sources"] == {"ledger_ids": ["L1"]}
        assert lifted["shots"][0]["qc"] == [WARN_RECORD]

    @pytest.mark.parametrize(
        ("version", "target"),
        [
            pytest.param("1.1.0", ONE_ONE, id="the same minor"),
            pytest.param("1.1.3", ONE_ONE, id="a patch of the same minor"),
            pytest.param("1.2.0", ONE_ONE, id="a later minor"),
            pytest.param("1.0.0", "2.0.0", id="another major"),
        ],
    )
    def test_nothing_else_of_a_major_from_one_oh_is_lifted(self, version: str, target: str) -> None:
        document = older(version)

        assert lift_manifest(document, target) is document

    def test_a_target_before_one_oh_lifts_nothing(self) -> None:
        document = older(sources={"ledger_id": "L1"})

        assert lift_manifest(document, "0.4.0") is document

    @pytest.mark.parametrize("target", [None, 1, ["1.0.0"]])
    def test_a_target_that_is_no_text_is_refused(self, target: object) -> None:
        with pytest.raises(ValueError, match="target must be a version text"):
            lift_manifest(older(), target)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "sources",
        [
            pytest.param({"ledger_id": "L1", "ledger_ids": ["L2"]}, id="both are there"),
            pytest.param({"ledger_id": 5}, id="a number"),
            pytest.param({"ledger_id": ""}, id="empty"),
            pytest.param({"ledger_id": ["L1"]}, id="a list"),
            pytest.param({"plan_id": "plan"}, id="no ledger"),
            pytest.param("sources", id="no object"),
        ],
    )
    def test_sources_that_cannot_be_lifted_stay_as_they_are(self, sources: object) -> None:
        lifted = lift_manifest(older(sources=sources), ONE_OH)

        assert isinstance(lifted, dict)
        assert lifted["sources"] == sources

    @pytest.mark.parametrize(
        "entry",
        [
            pytest.param({**WARN, "extra": 1}, id="an extra key"),
            pytest.param({"level": "warn", "code": "x"}, id="no message"),
            pytest.param({**WARN, "level": "info"}, id="a level of its own"),
            pytest.param({**WARN, "level": ["warn"]}, id="a level that is a list"),
            pytest.param({**WARN, "code": ""}, id="empty code"),
            pytest.param({**WARN, "code": 3}, id="a code that is a number"),
            pytest.param({**WARN, "message": None}, id="no text for the message"),
            pytest.param("warn", id="a text"),
            pytest.param(5, id="a number"),
            pytest.param(WARN_RECORD, id="a record already"),
        ],
    )
    def test_a_finding_that_cannot_be_lifted_is_left_for_the_schema(self, entry: object) -> None:
        lifted = lift_manifest(older(shots=[shot(qc=[entry])]), ONE_OH)

        assert isinstance(lifted, dict)
        assert lifted["shots"][0]["qc"] == [entry]

    @pytest.mark.parametrize(
        "shots",
        [
            pytest.param([shot(qc="warn")], id="qc is no list"),
            pytest.param(["s1", 3, None], id="shots that are no objects"),
            pytest.param("s1", id="shots that are no list"),
            pytest.param([], id="no shots"),
        ],
    )
    def test_shots_with_nothing_to_lift_stay_as_they_are(self, shots: object) -> None:
        lifted = lift_manifest(older(shots=shots), ONE_OH)

        assert isinstance(lifted, dict)
        assert lifted["shots"] == shots


class TestRemovedFields:
    @pytest.mark.parametrize(("name", "holder"), SHOT_REMOVALS)
    def test_a_removed_field_of_a_shot_is_found_with_its_pointer(
        self, name: str, holder: str
    ) -> None:
        document = manifest(shots=[shot("a", 1), shot("b", 2, **{name: 1})])

        assert removed_fields(document) == (RemovedField(f"/shots/1/{name}", name, holder),)

    @pytest.mark.parametrize(("name", "holder"), CUE_REMOVALS)
    def test_a_removed_field_of_a_cue_is_found_with_its_pointer(
        self, name: str, holder: str
    ) -> None:
        document = manifest(cues=[cue("a"), cue("b", **{name: "x"})])

        assert removed_fields(document) == (RemovedField(f"/cues/1/{name}", name, holder),)

    def test_every_one_is_listed_shots_first_in_the_order_of_the_document(self) -> None:
        document = manifest(
            shots=[shot("a", 1, marks={}), shot("b", 2, handles_out=1, handles_in=0)],
            cues=[cue("c", dir="ltr", words=[])],
        )

        assert [field.pointer for field in removed_fields(document)] == [
            "/shots/0/marks",
            "/shots/1/handles_in",
            "/shots/1/handles_out",
            "/cues/0/words",
            "/cues/0/dir",
        ]

    @pytest.mark.parametrize(
        "document",
        [
            pytest.param(manifest(), id="a clean manifest"),
            pytest.param({"shots": "s1", "cues": {"words": 1}}, id="sections that are no lists"),
            pytest.param({"shots": ["marks", 3], "cues": [None]}, id="entries that are no objects"),
            pytest.param([], id="a list"),
            pytest.param(None, id="nothing"),
        ],
    )
    def test_nothing_is_found_where_there_is_nothing_to_find(self, document: object) -> None:
        assert removed_fields(document) == ()

    def test_the_removed_fields_are_dropped_and_nothing_else(self) -> None:
        document = manifest(
            shots=[shot("a", 1, marks={}, handles_in=0, note="kept")],
            cues=[cue("c", words=[], position="top", text="kept")],
        )
        before = copy.deepcopy(document)

        cleaned = without_removed(document)

        assert cleaned == manifest(shots=[shot("a", 1, note="kept")], cues=[cue("c", text="kept")])
        assert document == before

    @pytest.mark.parametrize("document", [[], "manifest", None, 5])
    def test_a_document_that_is_no_object_is_returned_as_it_is(self, document: object) -> None:
        assert without_removed(document) is document


class TestManifestCheckerOfOneOh:
    @pytest.mark.parametrize("version", ["0.1.0", "0.2.0", "0.3.0", "0.4.0", "0.4.2"])
    def test_an_older_manifest_that_is_read_is_clean_with_its_ledger_id(
        self, checker: ManifestChecker, version: str
    ) -> None:
        document = older(version, sources={"package_id": "pkg", "ledger_id": "L1"})

        assert checker.check_document(document).findings == ()

    def test_a_manifest_of_the_checked_version_is_clean(self, checker: ManifestChecker) -> None:
        assert checker.check_document(older(ONE_OH)).findings == ()

    def test_findings_of_a_file_check_are_read_as_records(self, checker: ManifestChecker) -> None:
        document = older(shots=[shot("s1", qc=[WARN, FAIL])])

        assert checker.check_document(document).findings == ()

    @pytest.mark.parametrize("version", ["0.5.0", "0.0.1", "2.0.0", "1.1.0"])
    def test_a_version_outside_the_lifted_range_is_the_only_finding(
        self, checker: ManifestChecker, version: str
    ) -> None:
        report = checker.check_document(older(version))

        assert [finding.message for finding in report.findings] == [
            f"manifest says '{version}', this checker reads 0.1.x, 0.2.x, 0.3.x, 0.4.x and 1.0.x"
        ]

    @pytest.mark.parametrize("version", ["0.4.0", "1.0.0"])
    @pytest.mark.parametrize("name", REMOVED_FROM_SHOTS)
    def test_a_removed_field_of_a_shot_is_refused_in_words_naming_one_oh(
        self, checker: ManifestChecker, version: str, name: str
    ) -> None:
        report = checker.check_document(older(version, shots=[shot("s1", **{name: 1})]))

        assert places(report) == [("fail", "removed_field", f"/shots/0/{name}")]
        assert report.findings[0].message == (
            f"{name} was removed from the shot in assembly-manifest 1.0.0, "
            "and nothing read it; delete it"
        )

    @pytest.mark.parametrize("version", ["0.4.0", "1.0.0"])
    @pytest.mark.parametrize("name", REMOVED_FROM_CUES)
    def test_a_removed_field_of_a_cue_is_refused_in_words_naming_one_oh(
        self, checker: ManifestChecker, version: str, name: str
    ) -> None:
        report = checker.check_document(older(version, cues=[cue("c1", **{name: "x"})]))

        assert places(report) == [("fail", "removed_field", f"/cues/0/{name}")]
        assert f"{name} was removed from the cue in assembly-manifest 1.0.0" in (
            report.findings[0].message
        )

    def test_a_removed_field_is_named_once_and_the_other_faults_still_are(
        self, checker: ManifestChecker
    ) -> None:
        document = older(shots=[shot("s1", marks={"c2pa": True}, planned_s=0)])

        report = checker.check_document(document)

        assert places(report) == [
            ("fail", "removed_field", "/shots/0/marks"),
            ("fail", "schema.exclusiveMinimum", "/shots/0/planned_s"),
        ]

    def test_a_finding_that_cannot_be_lifted_is_named_by_the_schema_where_it_stands(
        self, checker: ManifestChecker
    ) -> None:
        report = checker.check_document(older(shots=[shot("s1", qc=[{**WARN, "level": "info"}])]))

        assert {finding.path for finding in report.findings} == {"/shots/0/qc/0"}

    def test_a_checker_of_an_earlier_pin_neither_lifts_nor_names_a_removal(self) -> None:
        document = older("0.4.0", shots=[shot("s1", marks={})])

        report = checker_for("0.4.0").check_document(document)

        assert "removed_field" not in {finding.code for finding in report.findings}


class TestManifestCheckerOfALaterMinor:
    @pytest.fixture(scope="class")
    def later(self) -> ManifestChecker:
        return checker_for(ONE_ONE)

    @pytest.mark.parametrize("version", ["0.4.0", "1.0.0", "1.0.3", "1.1.0", "1.1.2"])
    def test_a_manifest_of_0_4_and_of_1_0_is_clean(
        self, later: ManifestChecker, version: str
    ) -> None:
        assert later.check_document(older(version)).findings == ()

    @pytest.mark.parametrize("version", ["1.2.0", "2.0.0", "0.5.0", "0.0.9"])
    def test_a_later_minor_or_another_major_is_the_only_finding(
        self, later: ManifestChecker, version: str
    ) -> None:
        report = later.check_document(older(version))

        assert [finding.message for finding in report.findings] == [
            f"manifest says '{version}', this checker reads "
            "0.1.x, 0.2.x, 0.3.x, 0.4.x, 1.0.x and 1.1.x"
        ]

    @pytest.mark.parametrize("name", REMOVED_FROM_SHOTS)
    def test_a_removed_field_in_a_1_0_manifest_is_still_refused(
        self, later: ManifestChecker, name: str
    ) -> None:
        report = later.check_document(older(ONE_OH, shots=[shot("s1", **{name: 1})]))

        assert places(report) == [("fail", "removed_field", f"/shots/0/{name}")]

    def test_a_1_0_skeleton_is_read_in_the_later_version_and_nothing_else_moves(
        self, later: ManifestChecker, tmp_path: Path
    ) -> None:
        document = older(ONE_OH, shots=[shot("s1"), shot("s2", 2)])
        path = tmp_path / "skeleton.json"
        path.write_text(json.dumps(document), encoding="utf-8")

        skeleton = load_skeleton(path, later)

        assert skeleton.document == {**document, "contract_version": ONE_ONE}


class TestLiftedByTheChecker:
    def test_a_document_comes_back_in_the_checked_version_and_the_input_stays(
        self, checker: ManifestChecker
    ) -> None:
        document = older("0.4.0", sources={"ledger_id": "L1"}, shots=[shot("s1", qc=[WARN])])

        lifted = checker.lifted(document)

        assert isinstance(lifted, dict)
        assert lifted["contract_version"] == ONE_OH
        assert lifted["sources"] == {"ledger_ids": ["L1"]}
        assert lifted["shots"][0]["qc"] == [WARN_RECORD]
        assert document["contract_version"] == "0.4.0"
        assert document["sources"] == {"ledger_id": "L1"}

    def test_a_checker_of_an_earlier_pin_gives_the_document_back_as_it_is(self) -> None:
        document = older("0.4.0", sources={"ledger_id": "L1"})

        assert checker_for("0.4.0").lifted(document) is document


class TestASkeletonOfAnEarlierVersion:
    def write(self, folder: Path, document: Doc) -> Path:
        path = folder / "skeleton.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_it_is_read_in_the_shape_of_1_0_0(
        self, checker: ManifestChecker, tmp_path: Path
    ) -> None:
        document = older(
            "0.4.0",
            sources={"plan_id": "plan-1", "ledger_id": "L1"},
            shots=[shot("s1", qc=[WARN])],
        )

        skeleton = load_skeleton(self.write(tmp_path, document), checker)

        assert skeleton.document["contract_version"] == ONE_OH
        assert skeleton.sources == {"plan_id": "plan-1", "ledger_ids": ["L1"]}
        assert skeleton.shots[0]["qc"] == [WARN_RECORD]

    def test_one_with_a_removed_field_is_refused_in_words_naming_1_0_0(
        self, checker: ManifestChecker, tmp_path: Path
    ) -> None:
        path = self.write(tmp_path, older("0.4.0", shots=[shot("s1", handles_in=1)]))
        reason = (
            "removed_field at /shots/0/handles_in: handles_in was removed from the shot "
            "in assembly-manifest 1.0.0"
        )

        with pytest.raises(BindRefused, match=re.escape(reason)):
            load_skeleton(path, checker)
