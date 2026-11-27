"""Method-name classification: rules, hand decisions, stub parsing and the committed table."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from dvrkit import api_classes
from dvrkit.api_classes import (
    API_CLASSES,
    BANNED_NAMES,
    BANNED_REASONS,
    DEFAULT_STUBS,
    DELETE_REASON,
    HAND_DECISIONS,
    NAVIGATE_NAMES,
    ApiClassTable,
    Override,
    UnclassifiedNamesError,
    banned_reason,
    build_table,
    classify,
    classify_by_rule,
    parse_stub,
)

STUB = '''
from typing import TypedDict

class Options(TypedDict, total=False):
    key: str

class Resolve:
    """The application."""
    VERSION: str
    def __init__(self) -> None: ...
    def _hidden(self) -> None: ...
    def GetProjectManager(self) -> None: ...
    def OpenPage(self, name: str) -> bool: ...
    def Quit(self) -> None: ...

class Project:
    def GetName(self) -> str: ...
    async def SetSetting(self, key: str, value: str) -> bool: ...
    def DeleteTimelines(self, timelines: list) -> bool: ...
    def SaveProject(self) -> bool: ...

def module_level_function() -> None: ...
'''
STUB_CLASSES = {
    "GetProjectManager": "read",
    "OpenPage": "navigate",
    "Quit": "banned",
    "GetName": "read",
    "SetSetting": "write",
    "DeleteTimelines": "banned",
    "SaveProject": "navigate",
}


@pytest.fixture
def stub_file(tmp_path: Path) -> Path:
    path = tmp_path / "stubs.pyi"
    path.write_text(STUB, encoding="utf-8")
    return path


@pytest.fixture(scope="session")
def committed() -> ApiClassTable:
    return ApiClassTable.load()


class TestRules:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("GetName", "read"),
            ("IsStudio", "read"),
            ("Is", "read"),
            ("SetSetting", "write"),
            ("AddMarker", "write"),
            ("ImportMedia", "write"),
            ("ExportProject", "write"),
            ("StartRendering", "write"),
            ("StopCloneMedia", "write"),
            ("LoadProject", "write"),
            ("SaveAsNewRenderPreset", "write"),
            ("SetCurrentTimeline", "navigate"),
            ("SaveProject", "navigate"),
            ("StopRendering", "navigate"),
            ("OpenPage", "navigate"),
            ("DeleteTimelines", "banned"),
            ("Delete", "banned"),
            ("Quit", "banned"),
            ("CloseProject", "banned"),
            ("ArchiveProject", "banned"),
            ("RenderWithQuickExport", "banned"),
            ("DisableBackgroundTasksForCurrentResolveSession", "banned"),
            ("Fusion", "banned"),
        ],
    )
    def test_known_names(self, name: str, expected: str) -> None:
        assert classify_by_rule(name) == expected

    @pytest.mark.parametrize(
        "name", ["IsolateVoice", "Getaway", "Setup", "Deleted", "getName", "Frobnicate", "Open"]
    )
    def test_look_alikes_and_unknown_prefixes_need_a_decision(self, name: str) -> None:
        assert classify_by_rule(name) is None

    @pytest.mark.parametrize("name", ["", None, 3])
    def test_rejects_non_names(self, name: object) -> None:
        with pytest.raises(ValueError, match="non-empty string"):
            classify_by_rule(name)  # type: ignore[arg-type]

    def test_a_banned_name_wins_over_a_navigation_or_read_prefix(self) -> None:
        # CloseProject and Quit must stay banned even if a later rule would match a prefix.
        assert BANNED_NAMES.isdisjoint(NAVIGATE_NAMES)
        assert all(classify_by_rule(name) == "banned" for name in BANNED_NAMES)

    def test_navigation_names_are_exactly_the_old_bridge_list(self) -> None:
        assert len(NAVIGATE_NAMES) == 12
        assert all(classify_by_rule(name) == "navigate" for name in NAVIGATE_NAMES)


class TestBannedReasons:
    def test_banned_names_are_exactly_the_ones_with_a_reason(self) -> None:
        assert frozenset(BANNED_REASONS) == BANNED_NAMES

    def test_every_reason_is_one_short_clause(self) -> None:
        assert all(10 <= len(reason) <= 90 for reason in BANNED_REASONS.values())

    @pytest.mark.parametrize(
        ("name", "fragment"),
        [
            ("ArchiveProject", "SIGSEGV"),
            ("RenderWithQuickExport", "SIGABRT"),
            ("Quit", "unsaved work"),
            ("Fusion", "cannot classify"),
        ],
    )
    def test_reason_states_the_measured_cause(self, name: str, fragment: str) -> None:
        assert fragment in banned_reason(name)

    def test_every_delete_name_shares_the_deleting_reason(self) -> None:
        assert {banned_reason("DeleteTimelines"), banned_reason("DeleteClips")} == {DELETE_REASON}

    def test_rejects_an_empty_name(self) -> None:
        with pytest.raises(ValueError, match="non-empty string"):
            banned_reason("")


class TestLookup:
    def test_a_table_entry_wins_over_the_rules(self) -> None:
        table = ApiClassTable("1", "x", {"GetOdd": "write"}, {})
        assert table.lookup("GetOdd") == "write"
        assert classify("GetOdd") == "read"

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("DeleteBrandNewThing", "banned"),
            ("GetBrandNewThing", "read"),
            ("AddBrandNewThing", "write"),
            ("Frobnicate", None),
        ],
    )
    def test_names_a_newer_resolve_added_follow_the_rules(
        self, committed: ApiClassTable, name: str, expected: str | None
    ) -> None:
        assert committed.class_of(name) is None
        assert committed.lookup(name) == expected

    def test_rejects_an_empty_name(self, committed: ApiClassTable) -> None:
        with pytest.raises(ValueError, match="non-empty string"):
            committed.lookup("")


class TestHandDecisions:
    def test_every_hand_decision_covers_a_name_no_rule_classifies(self) -> None:
        assert [name for name in HAND_DECISIONS if classify_by_rule(name) is not None] == []

    @pytest.mark.parametrize("name", sorted(HAND_DECISIONS))
    def test_classify_returns_the_decision(self, name: str) -> None:
        assert classify(name) == HAND_DECISIONS[name].api_class

    def test_every_decision_states_a_valid_class_and_a_reason(self) -> None:
        for name, decision in HAND_DECISIONS.items():
            assert decision.api_class in API_CLASSES, name
            assert 10 <= len(decision.reason) <= 90, name

    def test_nothing_that_deletes_or_quits_is_decided_by_hand(self) -> None:
        assert all(decision.api_class != "banned" for decision in HAND_DECISIONS.values())


class TestParseStub:
    def test_collects_public_methods_of_classes_that_have_any(self) -> None:
        assert parse_stub(STUB) == {
            "Resolve": frozenset({"GetProjectManager", "OpenPage", "Quit"}),
            "Project": frozenset({"GetName", "SetSetting", "DeleteTimelines", "SaveProject"}),
        }

    def test_empty_text_has_no_classes(self) -> None:
        assert parse_stub("") == {}

    def test_invalid_python_is_a_value_error(self) -> None:
        with pytest.raises(ValueError, match="not valid Python"):
            parse_stub("class (:")

    def test_bytes_are_a_type_error(self) -> None:
        with pytest.raises(TypeError, match="must be str"):
            parse_stub(b"class A: ...")  # type: ignore[arg-type]


class TestBuildTable:
    def test_classifies_every_name_once(self) -> None:
        table = build_table(STUB, "21.1.1.10")
        assert dict(table.names) == STUB_CLASSES
        assert table.overrides == {}

    def test_records_the_stub_hash_and_version(self) -> None:
        table = build_table(STUB, "21.1.1.10")
        assert table.stub_sha256 == hashlib.sha256(STUB.encode()).hexdigest()
        assert table.resolve_version == "21.1.1.10"

    def test_hand_decisions_in_the_stub_are_carried_into_the_table(self) -> None:
        table = build_table("class A:\n    def ValidateDCTL(self) -> None: ...\n", "1")
        assert table.overrides == {"ValidateDCTL": HAND_DECISIONS["ValidateDCTL"]}
        assert table.class_of("ValidateDCTL") == "read"

    def test_unclassified_names_fail_and_are_all_listed(self) -> None:
        stub = (
            "class A:\n"
            "    def Zap(self): ...\n"
            "    def Frobnicate(self): ...\n"
            "    def GetX(self): ...\n"
        )
        with pytest.raises(UnclassifiedNamesError) as caught:
            build_table(stub, "1")
        assert caught.value.names == ("Frobnicate", "Zap")
        assert "HAND_DECISIONS" in str(caught.value)

    def test_empty_version_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="resolve_version"):
            build_table(STUB, "")


class TestSerialisation:
    def test_round_trip_keeps_everything(self) -> None:
        table = build_table(STUB, "21.1.1.10")
        assert ApiClassTable.from_json(table.to_json()) == table

    def test_output_is_sorted_indented_and_ends_with_a_newline(self) -> None:
        text = build_table(STUB, "21.1.1.10").to_json()
        assert text.endswith("}\n")
        names = list(json.loads(text)["names"])
        assert names == sorted(names)
        assert '\n  "names": {' in text

    def test_class_of_unknown_name_is_none(self) -> None:
        assert build_table(STUB, "1").class_of("NoSuchCall") is None

    def test_class_of_rejects_an_empty_name(self) -> None:
        with pytest.raises(ValueError, match="non-empty string"):
            build_table(STUB, "1").class_of("")

    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("{not json", "not valid JSON"),
            ("[]", "must be a JSON object"),
            ('{"resolve_version": "1", "stub_sha256": "x"}', "'names' and 'overrides'"),
            (
                '{"resolve_version": "1", "stub_sha256": "x",'
                ' "names": {"A": "dance"}, "overrides": {}}',
                "not one of",
            ),
            (
                '{"resolve_version": "", "stub_sha256": "x", "names": {}, "overrides": {}}',
                "resolve_version",
            ),
            (
                '{"resolve_version": "1", "stub_sha256": "x", "names": {"A": "read"},'
                ' "overrides": {"A": {"class": "write", "reason": "why"}}}',
                "disagrees",
            ),
            (
                '{"resolve_version": "1", "stub_sha256": "x", "names": {"A": "read"},'
                ' "overrides": {"A": {"class": "read"}}}',
                "needs a class and a reason",
            ),
        ],
    )
    def test_malformed_tables_are_rejected(self, text: str, message: str) -> None:
        with pytest.raises(ValueError, match=message):
            ApiClassTable.from_json(text)

    @pytest.mark.parametrize(
        ("text", "reason"),
        [
            (
                '{"names": {"A": "read", "A": "write"}, "overrides": {}}',
                "the key 'A' appears twice in one object",
            ),
            ('{"resolve_version": NaN}', "NaN is not a finite JSON number"),
            ('{"resolve_version": 1e999}', "1e999 is not a finite JSON number"),
            ("[" * 100_000, "the text is nested too deeply to read"),
        ],
        ids=["key-twice", "nan", "1e999", "nesting"],
    )
    def test_loose_json_is_refused_before_the_table_is_read(self, text: str, reason: str) -> None:
        with pytest.raises(ValueError, match=f"^api class table is not valid JSON: {reason}$"):
            ApiClassTable.from_json(text)

    def test_loading_a_missing_file_says_so(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="cannot read api class table"):
            ApiClassTable.load(tmp_path / "absent.json")

    def test_a_table_with_letters_outside_ascii_is_read_as_utf8(self, tmp_path: Path) -> None:
        table = ApiClassTable("1", "x", {"A": "read"}, {"A": Override("read", "días ✓")})
        path = tmp_path / "table.json"
        path.write_text(json.dumps(json.loads(table.to_json()), ensure_ascii=False), "utf-8")
        assert ApiClassTable.load(path) == table


class TestCommittedTable:
    def test_every_name_agrees_with_the_rules(self, committed: ApiClassTable) -> None:
        wrong = {n: c for n, c in committed.names.items() if classify(n) != c}
        assert wrong == {}

    def test_hand_decisions_match_the_code(self, committed: ApiClassTable) -> None:
        assert dict(committed.overrides) == {
            name: Override(o.api_class, o.reason) for name, o in HAND_DECISIONS.items()
        }

    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("GetProjectManager", "read"),
            ("SetCurrentTimeline", "navigate"),
            ("AddRenderJob", "write"),
            ("DeleteTimelines", "banned"),
            ("Quit", "banned"),
        ],
    )
    def test_spot_checks(self, committed: ApiClassTable, name: str, expected: str) -> None:
        assert committed.class_of(name) == expected

    @pytest.mark.skipif(not DEFAULT_STUBS.is_file(), reason="Resolve stubs are not installed")
    def test_installed_stubs_hold_no_unclassified_name(self, committed: ApiClassTable) -> None:
        names = {
            name
            for methods in parse_stub(DEFAULT_STUBS.read_text(encoding="utf-8")).values()
            for name in methods
        }
        assert sorted(names - set(committed.names)) == []


class TestCli:
    def test_writes_the_table_and_reports_the_counts(
        self, stub_file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = tmp_path / "table.json"
        argv = ["--stubs", str(stub_file), "--out", str(out), "--resolve-version", "9.9"]
        assert api_classes.main(argv) == 0
        assert "7 names, 0 hand decisions" in capsys.readouterr().out
        assert ApiClassTable.load(out).resolve_version == "9.9"

    def test_check_passes_on_a_fresh_table_and_reuses_its_version(
        self, stub_file: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "table.json"
        api_classes.main(["--stubs", str(stub_file), "--out", str(out), "--resolve-version", "9.9"])
        assert api_classes.main(["--stubs", str(stub_file), "--out", str(out), "--check"]) == 0

    def test_check_fails_when_the_stubs_changed(
        self, stub_file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = tmp_path / "table.json"
        api_classes.main(["--stubs", str(stub_file), "--out", str(out), "--resolve-version", "9.9"])
        stub_file.write_text(
            STUB + "\nclass Extra:\n    def GetMore(self): ...\n", encoding="utf-8"
        )
        assert api_classes.main(["--stubs", str(stub_file), "--out", str(out), "--check"]) == 1
        assert "api class table drift" in capsys.readouterr().err

    def test_check_never_writes(self, stub_file: Path, tmp_path: Path) -> None:
        out = tmp_path / "table.json"
        argv = ["--stubs", str(stub_file), "--out", str(out), "--resolve-version", "1", "--check"]
        assert api_classes.main(argv) == 1
        assert not out.exists()

    def test_unclassified_name_exits_two_and_writes_nothing(
        self, stub_file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        stub_file.write_text("class A:\n    def Zap(self): ...\n", encoding="utf-8")
        out = tmp_path / "table.json"
        argv = ["--stubs", str(stub_file), "--out", str(out), "--resolve-version", "1"]
        assert api_classes.main(argv) == 2
        assert "Zap" in capsys.readouterr().err
        assert not out.exists()

    def test_missing_stubs_exit_two(self, tmp_path: Path) -> None:
        argv = ["--stubs", str(tmp_path / "none.pyi"), "--out", str(tmp_path / "t.json")]
        assert api_classes.main([*argv, "--resolve-version", "1"]) == 2

    def test_no_version_and_no_table_exit_two(
        self, stub_file: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        argv = ["--stubs", str(stub_file), "--out", str(tmp_path / "t.json")]
        assert api_classes.main(argv) == 2
        assert "--resolve-version" in capsys.readouterr().err
