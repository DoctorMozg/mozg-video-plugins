"""`dramakit check --stage`: what it reads, what it refuses and what the report says of it."""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from check_docs import breaks, finds, finds_nothing
from document_edits import Json
from dramakit import fountain_cli, package_loader
from dramakit.app import main
from dramakit.cli import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from dramakit.findings import Issue
from dramakit.rules import Rule, RuleRegistry
from dramakit.stages import REVIEW_SKILL
from dramakit.subject import Evaluator, Subject
from stage_docs import (
    CAST_PARTS,
    NEVER_NEEDED,
    SKILLS,
    STAGE_NAMES,
    WRITES,
    WriteCut,
    check_at,
    drop_part,
    run_command,
)
from stage_docs import write_cut as stage_write_cut  # noqa: F401  (the fixture, wrapped below)

MakeRule = Callable[..., Rule]
MakeRegistry = Callable[..., RuleRegistry]
MakeIssue = Callable[..., Issue]
Run = Callable[..., tuple[int, str, str]]
RunSmall = Callable[..., tuple[int, str, str]]

REPORT_KEYS = [
    "source",
    "package_id",
    "findings",
    "summary",
    "waived",
    "ran",
    "not_built",
    "skipped",
    "notes",
]

# One rule for each skill of the stages and one for the review, each with a check of its own.
SMALL_RULES = {
    "drama-brief": ("TIM-001", "budget.of_brief"),
    "drama-story": ("TIM-002", "budget.of_story"),
    "drama-bible": ("TIM-003", "budget.of_bible"),
    "drama-script": ("TIM-004", "budget.of_script"),
    # The example records a waiver for this one, which a registry without it would note.
    "drama-shots": ("SHT-011", "budget.of_shots"),
    "drama-audio": ("TIM-006", "budget.of_audio"),
    "drama-package": ("TIM-007", "budget.of_package"),
    REVIEW_SKILL: ("TIM-008", "budget.of_review"),
}

# Parts no package needs: the word count is optional, and a mode leaves out some of the others.
LEFT_OUT = {"harbour": {"footage"}, "kitchen": set(CAST_PARTS)}
EXAMPLES = ["harbour", "kitchen"]

RECORDED = {
    "rule": "PKG-009",
    "message": "The idea needs more time than the 16 seconds there are.",
    "quote": 'brief.idea reads "a fisherman coils his rope, steps into his blue boat"',
    "path": "brief.idea",
}
NOT_IN_THE_PACKAGE = 'brief.idea reads "a trawler leaves the quay at noon"'


def recorded(**changes: object) -> dict[str, object]:
    """The edit that records one more finding of a reviewer beside the one the example holds."""
    return {"tail.findings": lambda old: [*old, {**RECORDED, **changes}]}


def parts_of(base: str) -> list[tuple[str, str]]:
    """The (stage, part) pairs of which a package of the example cannot do without the part."""
    return [
        (stage, part)
        for stage in STAGE_NAMES
        for part in WRITES[stage]
        if part not in NEVER_NEEDED | LEFT_OUT[base]
    ]


def rules_of(*skills: str) -> list[str]:
    """The ids of the small registry's rules of these skills, in the order the report lists them."""
    return sorted(SMALL_RULES[skill][0] for skill in skills)


def refusal_of(part: str, stage: str) -> str:
    return f"{part} is missing: the stage {stage} (skill {SKILLS[stage]}) writes it"


def reads_shots(subject: Subject) -> list[Issue]:
    subject.package.shots  # noqa: B018
    return []


def reads_the_script(subject: Subject) -> list[Issue]:
    subject.script  # noqa: B018
    return []


def watch_reads(monkeypatch: pytest.MonkeyPatch, module: ModuleType, reader: str) -> list[str]:
    """Wraps a reader of files in the module, and gives the names of the files it will read."""
    read: Callable[..., object] = getattr(module, reader)
    names: list[str] = []

    def watching(path: Path, *rest: object) -> object:
        names.append(path.name)
        return read(path, *rest)

    monkeypatch.setattr(module, reader, watching)
    return names


@pytest.fixture
def write_cut(stage_write_cut: WriteCut) -> WriteCut:  # noqa: F811
    """The example cut without its waiver for the uncut rule, which the small registries lack."""

    def write(*args: object, base: str = "plain", **more: object) -> Path:
        return stage_write_cut(*args, base=base, **more)

    return write


@pytest.fixture
def run_small(
    run_dramakit: Run, make_registry: MakeRegistry, make_check_rule: MakeRule
) -> RunSmall:
    """Runs `dramakit check` on a file with one rule for each skill. Every check finds nothing
    unless the test gives one of its own, by the name of the skill it belongs to (`story`).
    """
    rules = [
        make_check_rule(rule_id, check, skill=skill)
        for skill, (rule_id, check) in SMALL_RULES.items()
    ]
    registry = make_registry(
        rules=tuple(sorted(rules, key=lambda rule: rule.id)), skills=tuple(SMALL_RULES)
    )

    def run(path: Path, *argv: str, **instead: Evaluator) -> tuple[int, str, str]:
        evaluators: dict[str, Evaluator] = {
            check: finds_nothing for _, check in SMALL_RULES.values()
        }
        evaluators.update({f"budget.of_{name}": each for name, each in instead.items()})
        return run_dramakit("check", str(path), *argv, load=lambda: registry, evaluators=evaluators)

    return run


class TestTheStageArgument:
    @pytest.mark.parametrize("stage", ["", "Brief", "review", "whole", "shot"])
    def test_a_stage_that_is_none_is_a_usage_error_that_lists_the_stages(
        self, write_cut: WriteCut, capsys: pytest.CaptureFixture[str], stage: str
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["check", str(write_cut()), "--stage", stage], io.StringIO(), io.StringIO())

        refusal = capsys.readouterr().err
        assert stop.value.code == EXIT_USAGE
        assert all(name in refusal for name in STAGE_NAMES)

    def test_a_stage_with_no_name_is_a_usage_error(
        self, write_cut: WriteCut, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["check", str(write_cut()), "--stage"], io.StringIO(), io.StringIO())

        assert stop.value.code == EXIT_USAGE
        assert "--stage: expected one argument" in capsys.readouterr().err

    def test_the_stage_may_come_before_the_package(self, write_cut: WriteCut) -> None:
        path = write_cut("story")

        status, out, _ = run_command("check", "--stage", "story", "--json", str(path))

        assert (status, json.loads(out)["stage"]) == (EXIT_OK, "story")

    def test_the_help_names_the_stages(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["check", "--help"], io.StringIO(), io.StringIO())

        shown = capsys.readouterr().out
        assert (stop.value.code, "--stage" in shown) == (EXIT_OK, True)
        assert all(name in shown for name in STAGE_NAMES)


class TestWhatTheStageRefuses:
    @pytest.mark.parametrize(
        ("base", "stage", "part"),
        [(base, stage, part) for base in EXAMPLES for stage, part in parts_of(base)],
    )
    def test_a_package_without_a_part_of_its_stage_is_refused_naming_the_part_and_the_stage(
        self, write_cut: WriteCut, base: str, stage: str, part: str
    ) -> None:
        path = drop_part(write_cut(stage, base=base), part)

        status, out, err = run_command("check", str(path), "--stage", stage)

        assert (status, out) == (EXIT_USAGE, "")
        assert refusal_of(part, stage) in err

    @pytest.mark.parametrize(
        ("base", "asked", "part", "writer"),
        [
            ("harbour", "package", "scenes", "shots"),
            ("harbour", "audio", "props", "bible"),
            ("harbour", "story", "brief", "brief"),
            ("kitchen", "script", "footage", "brief"),
        ],
    )
    def test_a_part_is_named_with_the_stage_that_writes_it_whichever_stage_asks(
        self, write_cut: WriteCut, base: str, asked: str, part: str, writer: str
    ) -> None:
        path = drop_part(write_cut(asked, base=base), part)

        status, _, err = run_command("check", str(path), "--stage", asked)

        assert (status, refusal_of(part, writer) in err) == (EXIT_USAGE, True)

    @pytest.mark.parametrize(
        "empty",
        [{}, {"input_hashes": {}, "tool_versions": {}}],
        ids=["an empty object", "members with nothing"],
    )
    def test_the_package_stage_refuses_an_empty_provenance_naming_the_seal(
        self, write_cut: WriteCut, empty: Json
    ) -> None:
        path = write_cut("package", edits={"tail.provenance": empty})

        status, out, err = run_command("check", str(path), "--stage", "package")

        assert (status, out) == (EXIT_USAGE, "")
        assert refusal_of("tail.provenance", "package") in err
        assert "`dramakit package seal`" in err

    @pytest.mark.parametrize("stage", STAGE_NAMES[:-1])
    def test_a_stage_before_the_package_reads_an_empty_provenance_as_not_written_yet(
        self, write_cut: WriteCut, stage: str
    ) -> None:
        path = write_cut(
            stage, base="harbour", keep=("tail.provenance",), edits={"tail.provenance": {}}
        )

        status, _, err = run_command("check", str(path), "--stage", stage)

        assert (status, err) == (EXIT_OK, "")

    def test_a_run_without_a_stage_lets_an_empty_provenance_by_and_skips_what_needs_it(
        self, write_cut: WriteCut
    ) -> None:
        path = write_cut(base="harbour", edits={"tail.provenance": {}})

        status, report, err = check_at(path)

        skipped = [each["rule"] for each in report["skipped"]]
        assert (status, err, "PKG-005" in skipped) == (EXIT_OK, "", True)

    def test_a_part_that_is_null_in_the_file_is_missing(self, write_cut: WriteCut) -> None:
        path = write_cut("shots", edits={"scenes": None})

        status, _, err = run_command("check", str(path), "--stage", "shots")

        assert (status, refusal_of("scenes", "shots") in err) == (EXIT_USAGE, True)

    def test_a_mixed_package_needs_its_clips_where_a_generated_one_does_not(
        self, write_cut: WriteCut
    ) -> None:
        generated = write_cut("brief")
        mixed = write_cut("brief", edits={"brief.mode": "mixed"})

        generated_status, _, _ = run_command("check", str(generated), "--stage", "brief")
        mixed_status, _, mixed_err = run_command("check", str(mixed), "--stage", "brief")

        assert (generated_status, mixed_status) == (EXIT_OK, EXIT_USAGE)
        assert refusal_of("footage", "brief") in mixed_err

    def test_without_a_stage_a_missing_part_is_a_finding_of_the_schema_as_before(
        self, write_cut: WriteCut
    ) -> None:
        path = drop_part(write_cut(), "scenes")

        status, report, err = check_at(path)

        schema = [each for each in report["findings"] if each["rule"] == "PKG-001"]
        assert (status, err, [each["path"] for each in schema]) == (EXIT_FAILED, "", ["scenes"])

    def test_a_package_file_that_is_no_json_is_refused_whatever_the_stage(
        self, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief")
        path.write_text("{ not json", encoding="utf-8")

        status, out, err = run_command("check", str(path), "--stage", "brief")

        assert (status, out, "the package file" in err) == (EXIT_USAGE, "", True)


class TestAPartOfALaterStage:
    @pytest.mark.parametrize(
        ("part", "malformed"),
        [
            ("shots", "not a list"),
            ("narration", 5),
            ("tail.provenance", "x"),
            ("script.file", 7),
        ],
    )
    def test_one_that_is_there_and_malformed_fails_as_it_does_for_the_whole_package(
        self, write_cut: WriteCut, part: str, malformed: object
    ) -> None:
        broken = {part: malformed}
        staged = write_cut("brief", keep=(part,), edits=broken)
        whole = write_cut(edits=broken)

        staged_status, _, staged_err = run_command("check", str(staged), "--stage", "brief")
        whole_status, _, whole_err = run_command("check", str(whole))

        assert (staged_status, whole_status) == (EXIT_USAGE, EXIT_USAGE)
        assert staged_err.replace(str(staged.parent), "") == whole_err.replace(
            str(whole.parent), ""
        )

    def test_one_that_is_there_and_sound_is_read_and_the_rules_of_its_stage_wait(
        self, run_small: RunSmall, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", keep=("shots",))

        status, out, _ = run_small(
            path, "--stage", "brief", "--json", brief=reads_shots, shots=breaks
        )

        report = json.loads(out)
        assert (status, report["skipped"]) == (EXIT_OK, [])
        assert report["later"] == rules_of(
            "drama-story",
            "drama-bible",
            "drama-script",
            "drama-shots",
            "drama-audio",
            "drama-package",
        )


class TestTheScriptFile:
    @pytest.mark.parametrize("stage", ["brief", "story", "bible"])
    def test_a_stage_before_the_script_does_not_open_it(
        self, run_small: RunSmall, write_cut: WriteCut, stage: str
    ) -> None:
        path = write_cut(stage)
        (path.parent / "harbour-morning.fountain").unlink()

        status, _, err = run_small(path, "--stage", stage)

        assert (status, err) == (EXIT_OK, "")

    @pytest.mark.parametrize("stage", ["script", "shots", "audio", "package"])
    def test_a_stage_from_the_script_on_refuses_a_script_that_is_not_there(
        self, run_small: RunSmall, write_cut: WriteCut, stage: str
    ) -> None:
        path = write_cut(stage)
        (path.parent / "harbour-morning.fountain").unlink()

        status, out, err = run_small(path, "--stage", stage)

        assert (status, out) == (EXIT_USAGE, "")
        assert "cannot read the script of harbour-morning" in err

    def test_a_check_that_reads_the_script_before_it_is_read_is_skipped_with_the_reason(
        self, run_small: RunSmall, write_cut: WriteCut
    ) -> None:
        status, out, _ = run_small(write_cut("story"), "--stage", "story", story=reads_the_script)

        assert status == EXIT_OK
        assert out.splitlines()[-1] == (
            "skipped TIM-002 budget.of_story: the Fountain script is not read yet: "
            "the stage script (skill drama-script) writes it"
        )

    def test_a_stage_from_the_script_on_hands_the_script_to_the_checks(
        self, run_small: RunSmall, write_cut: WriteCut
    ) -> None:
        status, out, _ = run_small(
            write_cut("script"), "--stage", "script", "--json", script=reads_the_script
        )

        assert (status, json.loads(out)["skipped"]) == (EXIT_OK, [])

    @pytest.mark.parametrize("stage", [None, "package"])
    def test_the_package_and_the_script_are_each_read_once(
        self,
        run_small: RunSmall,
        write_cut: WriteCut,
        monkeypatch: pytest.MonkeyPatch,
        stage: str | None,
    ) -> None:
        packages = watch_reads(monkeypatch, package_loader, "read_json_file")
        scripts = watch_reads(monkeypatch, fountain_cli, "read_capped")
        argv = [] if stage is None else ["--stage", stage]

        status, _, _ = run_small(write_cut(stage), *argv)

        assert (status, packages, scripts) == (
            EXIT_OK,
            ["harbour-morning.json"],
            ["harbour-morning.fountain"],
        )

    def test_the_script_is_not_read_at_all_before_its_stage(
        self, run_small: RunSmall, write_cut: WriteCut, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        scripts = watch_reads(monkeypatch, fountain_cli, "read_capped")

        run_small(write_cut("bible"), "--stage", "bible")

        assert scripts == []


class TestTheReport:
    def test_the_checks_line_counts_the_rules_left_for_later_stages(
        self, run_small: RunSmall, write_cut: WriteCut
    ) -> None:
        status, out, _ = run_small(write_cut("story"), "--stage", "story")

        assert (status, out.splitlines()) == (
            EXIT_OK,
            ["no findings", "checks: 3 ran, 5 left for later stages; --json lists them"],
        )

    def test_the_last_stage_leaves_nothing_and_says_nothing_of_it(
        self, run_small: RunSmall, write_cut: WriteCut
    ) -> None:
        _, out, _ = run_small(write_cut("package"), "--stage", "package")

        assert out.splitlines()[-1] == "checks: 8 ran"

    def test_the_counts_come_in_the_order_ran_skipped_not_built_later(
        self,
        run_dramakit: Run,
        make_registry: MakeRegistry,
        make_check_rule: MakeRule,
        write_cut: WriteCut,
    ) -> None:
        rules = (
            make_check_rule("TIM-001", "budget.a", skill="drama-brief"),
            make_check_rule("TIM-002", "budget.b", skill="drama-brief"),
            make_check_rule("TIM-003", "plan.c", skill="drama-brief"),
            make_check_rule("SHT-011", "plan.d", skill="drama-shots"),
        )
        registry = make_registry(
            rules=tuple(sorted(rules, key=lambda rule: rule.id)),
            skills=("drama-brief", "drama-shots"),
        )
        built = {"budget.a": finds_nothing, "budget.b": reads_shots}

        _, out, _ = run_dramakit(
            "check", str(write_cut("brief")), "--stage", "brief",
            load=lambda: registry, evaluators=built,
        )  # fmt: skip

        assert out.splitlines()[-2:] == [
            "checks: 1 ran, 1 skipped, 1 not built yet (plan 1), 1 left for later stages; "
            "--json lists them",
            "skipped TIM-002 budget.b: shots is not written yet: "
            "the stage shots (skill drama-shots) writes it",
        ]

    def test_the_json_names_the_stage_and_lists_the_rules_left_for_later(
        self, run_small: RunSmall, write_cut: WriteCut
    ) -> None:
        status, out, _ = run_small(write_cut("script"), "--stage", "script", "--json")

        report = json.loads(out)
        assert status == EXIT_OK
        assert list(report) == [*REPORT_KEYS, "stage", "later"]
        assert (report["stage"], report["later"]) == (
            "script",
            rules_of("drama-shots", "drama-audio", "drama-package"),
        )
        assert [ref["rule"] for ref in report["ran"]] == rules_of(
            "drama-brief", "drama-story", "drama-bible", "drama-script", REVIEW_SKILL
        )

    def test_a_run_without_a_stage_reports_neither_a_stage_nor_rules_left_for_later(
        self, run_small: RunSmall, write_cut: WriteCut
    ) -> None:
        path = write_cut()

        _, out, _ = run_small(path, "--json")
        _, text, _ = run_small(path)

        assert list(json.loads(out)) == REPORT_KEYS
        assert "later" not in text

    @pytest.mark.parametrize("base", EXAMPLES)
    def test_the_last_stage_reports_what_the_run_without_a_stage_reports(
        self, write_cut: WriteCut, base: str
    ) -> None:
        path = write_cut(base=base)

        whole_status, whole, _ = check_at(path)
        staged_status, staged, _ = check_at(path, "--stage", "package")

        assert whole_status == staged_status
        assert staged == {**whole, "stage": "package", "later": []}

    @pytest.mark.parametrize("base", EXAMPLES)
    def test_the_text_of_the_last_stage_is_the_text_of_the_run_without_a_stage(
        self, write_cut: WriteCut, base: str
    ) -> None:
        path = write_cut(base=base)

        assert run_command("check", str(path), "--stage", "package") == run_command(
            "check", str(path)
        )

    def test_the_file_checked_is_left_as_it_was(self, write_cut: WriteCut) -> None:
        path = write_cut("shots")
        before = (path.read_bytes(), sorted(path.parent.iterdir()))

        run_command("check", str(path), "--stage", "shots")

        assert (path.read_bytes(), sorted(path.parent.iterdir())) == before


class TestWithTheOtherArguments:
    def test_the_findings_of_a_rule_left_for_later_never_fail_the_run(
        self, run_small: RunSmall, write_cut: WriteCut, make_issue: MakeIssue
    ) -> None:
        warns = finds(make_issue())

        early, _, _ = run_small(write_cut("story"), "--stage", "story", "--strict", package=warns)
        last, _, _ = run_small(
            write_cut("package"), "--stage", "package", "--strict", package=warns
        )

        assert (early, last) == (EXIT_OK, EXIT_FAILED)

    def test_strict_fails_a_warning_of_a_rule_that_ran(
        self, run_small: RunSmall, write_cut: WriteCut, make_issue: MakeIssue
    ) -> None:
        path = write_cut("script")
        warns = finds(make_issue())

        loose, _, _ = run_small(path, "--stage", "script", script=warns)
        strict, _, _ = run_small(path, "--stage", "script", "--strict", script=warns)

        assert (loose, strict) == (EXIT_OK, EXIT_FAILED)

    def test_a_group_narrows_the_rules_left_for_later_as_well(
        self,
        run_dramakit: Run,
        make_registry: MakeRegistry,
        make_check_rule: MakeRule,
        write_cut: WriteCut,
    ) -> None:
        rules = (
            make_check_rule("TIM-001", "budget.a", skill="drama-brief"),
            make_check_rule("TIM-002", "plan.b", skill="drama-brief"),
            make_check_rule("TIM-003", "budget.c", skill="drama-shots"),
            make_check_rule("TIM-004", "plan.d", skill="drama-shots"),
        )
        registry = make_registry(rules=rules, skills=("drama-brief", "drama-shots"))
        built = {check: finds_nothing for check in ("budget.a", "plan.b", "budget.c", "plan.d")}

        status, out, _ = run_dramakit(
            "check", str(write_cut("brief")), "--stage", "brief", "--group", "budget", "--json",
            load=lambda: registry, evaluators=built,
        )  # fmt: skip

        report = json.loads(out)
        assert status == EXIT_OK
        assert ([ref["rule"] for ref in report["ran"]], report["later"]) == (
            ["TIM-001"],
            ["TIM-003"],
        )

    def test_the_files_of_the_package_may_be_asked_for_at_a_stage(
        self, run_small: RunSmall, write_cut: WriteCut
    ) -> None:
        status, _, err = run_small(write_cut("story"), "--stage", "story", "--files")

        assert (status, err) == (EXIT_OK, "")


class TestAPackageThatHoldsEveryPart:
    def test_an_early_stage_runs_its_rules_and_counts_the_rest(
        self, run_small: RunSmall, write_cut: WriteCut
    ) -> None:
        status, out, _ = run_small(write_cut(), "--stage", "brief", "--json", shots=breaks)

        report = json.loads(out)
        assert status == EXIT_OK
        assert [ref["rule"] for ref in report["ran"]] == ["TIM-001", "TIM-008"]
        assert len(report["later"]) == len(SMALL_RULES) - 2

    @pytest.mark.parametrize("base", EXAMPLES)
    def test_the_shipped_rules_of_the_later_stages_are_counted_and_not_run(
        self, write_cut: WriteCut, shipped_registry: RuleRegistry, base: str
    ) -> None:
        skills = {rule.id: rule.skill for rule in shipped_registry.rules}

        status, report, _ = check_at(write_cut(base=base), "--stage", "brief")

        reached = [
            *(ref["rule"] for ref in report["ran"]),
            *(skip["rule"] for skip in report["skipped"]),
        ]
        assert status == EXIT_OK
        assert {skills[rule] for rule in reached} <= {"drama-brief", REVIEW_SKILL}
        assert report["later"]
        assert {skills[rule] for rule in report["later"]}.isdisjoint({"drama-brief", REVIEW_SKILL})


class TestFootageMode:
    def test_the_bible_stage_of_a_footage_package_passes_with_no_cast(
        self, write_cut: WriteCut
    ) -> None:
        path = drop_part(write_cut("bible", base="kitchen"), *CAST_PARTS)

        status, report, _ = check_at(path, "--stage", "bible")

        assert not set(CAST_PARTS) & set(json.loads(path.read_text()))
        assert (status, report["stage"]) == (EXIT_OK, "bible")

    def test_a_generated_package_needs_its_cast_at_the_bible_stage(
        self, write_cut: WriteCut
    ) -> None:
        path = drop_part(write_cut("bible"), *CAST_PARTS)

        status, _, err = run_command("check", str(path), "--stage", "bible")

        assert (status, refusal_of("characters", "bible") in err) == (EXIT_USAGE, True)

    def test_the_clips_are_checked_at_the_brief_stage(self, write_cut: WriteCut) -> None:
        status, report, _ = check_at(write_cut("brief", base="kitchen"), "--stage", "brief")

        assert status == EXIT_OK
        assert "PKG-008" in [skip["rule"] for skip in report["skipped"]]


def reasons_skipped(report: Json, rule: str) -> list[str]:
    return [skip["reason"] for skip in report["skipped"] if skip["rule"] == rule]


class TestAReviewersFinding:
    def test_one_that_quotes_nothing_is_found_at_the_first_stage(self, write_cut: WriteCut) -> None:
        path = write_cut("brief", edits=recorded(quote=None))

        _, report, _ = check_at(path, "--stage", "brief")

        found = [each for each in report["findings"] if each["rule"] == "PKG-011"]
        assert [each["path"] for each in found] == ["tail.findings[1].quote"]

    def test_it_is_found_as_the_whole_package_finds_it(self, write_cut: WriteCut) -> None:
        edits = recorded(quote=None)

        _, early, _ = check_at(write_cut("brief", edits=edits), "--stage", "brief")
        _, whole, _ = check_at(write_cut(edits=edits))

        def of_the_rule(report: Json) -> list[Json]:
            return [each for each in report["findings"] if each["rule"] == "PKG-011"]

        assert of_the_rule(early) == of_the_rule(whole) != []

    def test_one_that_quotes_text_the_brief_holds_is_judged_at_the_first_stage(
        self, write_cut: WriteCut
    ) -> None:
        status, report, _ = check_at(write_cut("brief", edits=recorded()), "--stage", "brief")

        ran = [each["rule"] for each in report["ran"]]
        assert (status, "PKG-011" in ran, reasons_skipped(report, "PKG-011")) == (
            EXIT_OK,
            True,
            [],
        )

    def test_one_that_quotes_text_the_brief_lacks_waits_for_the_script(
        self, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits=recorded(quote=NOT_IN_THE_PACKAGE))

        status, report, _ = check_at(path, "--stage", "brief")

        assert status == EXIT_OK
        assert reasons_skipped(report, "PKG-011") == [
            "the Fountain script is not read yet: the stage script (skill drama-script) writes it"
        ]

    def test_one_that_quotes_text_nothing_holds_is_found_once_the_script_is_read(
        self, write_cut: WriteCut
    ) -> None:
        status, report, _ = check_at(write_cut(edits=recorded(quote=NOT_IN_THE_PACKAGE)))

        found = [each for each in report["findings"] if each["rule"] == "PKG-011"]
        assert (status, [each["path"] for each in found]) == (
            EXIT_FAILED,
            ["tail.findings[1].quote"],
        )

    def test_one_that_points_into_a_part_not_written_is_skipped_with_the_reason(
        self, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits=recorded(path="shots[0].action"))

        status, report, _ = check_at(path, "--stage", "brief")

        assert status == EXIT_OK
        assert reasons_skipped(report, "PKG-011") == [
            "shots is not written yet: the stage shots (skill drama-shots) writes it"
        ]

    def test_one_that_points_into_the_script_is_skipped_until_the_script_is_read(
        self, write_cut: WriteCut
    ) -> None:
        path = write_cut("brief", edits=recorded(path="harbour-morning.fountain:7"))

        _, report, _ = check_at(path, "--stage", "brief")

        assert reasons_skipped(report, "PKG-011") == [
            "the Fountain script is not read yet: the stage script (skill drama-script) writes it"
        ]
