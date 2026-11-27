"""The dramakit commands fenced in the skills, run as written on a contract example."""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import TextIO

import pytest
from skill_docs import SKILLS_DIR
from skill_replay_docs import (
    EXAMPLE_VALUES,
    FILM,
    PACKAGE,
    ROUND,
    Command,
    Fence,
    MakeDir,
    Outcome,
    Step,
    commands_of,
    fences,
    invocation_of,
    placeholders_of,
    replay_all,
    replay_fence,
    run_dramakit,
    substituted,
    unaccounted,
)
from skill_replay_skips import SKIPPED

SKILLS = sorted(path.name for path in SKILLS_DIR.iterdir() if path.is_dir())


@pytest.fixture(scope="module")
def replayed(tmp_path_factory: pytest.TempPathFactory) -> list[Outcome]:
    """Every fenced dramakit command of the skills, run once, each fence in a folder of its own."""
    return replay_all(tmp_path_factory.mktemp("replay"))


def fence_of(tmp_path: Path, body: str, language: str = "bash") -> Fence:
    path = tmp_path / "doc.md"
    path.write_text(f"```{language}\n{body}\n```\n", encoding="utf-8")
    return next(fences(path, "drama-x/doc.md"))


def written(fence: Fence) -> list[str]:
    return [step.written for step in commands_of(fence) if isinstance(step, Command)]


def command(text: str, where: str = "drama-x/doc.md:2") -> Command:
    return Command(where, text)


class TestTheSkills:
    @pytest.mark.parametrize("skill", SKILLS)
    def test_each_skill_has_fenced_commands(self, replayed: list[Outcome], skill: str) -> None:
        assert [each for each in replayed if each.command.skill == skill] != []

    @pytest.mark.parametrize("skill", SKILLS)
    def test_each_command_ran_or_is_skipped_with_a_reason(
        self, replayed: list[Outcome], skill: str
    ) -> None:
        mine = [each for each in replayed if each.command.skill == skill]

        assert unaccounted(mine, SKIPPED) == []

    def test_no_command_crashed_even_one_that_is_skipped(self, replayed: list[Outcome]) -> None:
        assert [each.command.written for each in replayed if each.crashed] == []

    def test_each_placeholder_of_a_command_has_an_example_value(
        self, replayed: list[Outcome]
    ) -> None:
        named = {name for each in replayed for name in placeholders_of(each.command.written)}

        assert named - set(EXAMPLE_VALUES) == set()

    def test_each_example_value_is_used_by_a_command(self, replayed: list[Outcome]) -> None:
        named = {name for each in replayed for name in placeholders_of(each.command.written)}

        assert set(EXAMPLE_VALUES) - named == set()


class TestTheSkipTable:
    def test_each_entry_is_a_command_the_skills_still_have(self, replayed: list[Outcome]) -> None:
        found = {each.command.written for each in replayed}

        assert sorted(set(SKIPPED) - found) == []

    def test_each_skipped_command_still_cannot_run(self, replayed: list[Outcome]) -> None:
        runs = {each.command.written for each in replayed if each.ran}
        failed = {each.command.written for each in replayed if not each.ran}

        assert sorted(key for key in SKIPPED if key in runs and key not in failed) == []

    def test_each_reason_says_something(self) -> None:
        assert [key for key, reason in SKIPPED.items() if len(reason.split()) < 4] == []

    def test_a_command_in_neither_group_is_reported_with_what_happened(self) -> None:
        stray = Outcome(command("dramakit nope"), 2, "dramakit: error: invalid choice")
        skipped = Outcome(command("dramakit gone"), 2)
        fine = Outcome(command("dramakit health"), 1)

        assert unaccounted([stray, skipped, fine], {"dramakit gone": "needs a file"}) == [
            "drama-x/doc.md:2: dramakit nope -> exit 2: dramakit: error: invalid choice"
        ]

    @pytest.mark.parametrize(
        ("status", "crashed", "ran"),
        [
            (0, False, True),
            (1, False, True),
            (2, False, False),
            (3, False, False),
            (1, True, False),
        ],
    )
    def test_a_command_ran_when_it_ended_without_crashing_and_could_start(
        self, status: int, crashed: bool, ran: bool
    ) -> None:
        assert Outcome(command("dramakit x"), status, crashed=crashed).ran is ran


class TestFindingTheCommands:
    def test_a_shell_fence_gives_a_command_for_each_line_that_starts_with_dramakit(
        self, tmp_path: Path
    ) -> None:
        body = "dramakit rates show tempo.eleven_v3\n    dramakit gates <package>\ngrep -n x y"

        assert written(fence_of(tmp_path, body)) == [
            "dramakit rates show tempo.eleven_v3",
            "dramakit gates <package>",
        ]

    def test_a_pipe_ends_the_command(self, tmp_path: Path) -> None:
        body = "dramakit view <package> brief | grep -E '^- (style_line|tone):'"

        assert written(fence_of(tmp_path, body)) == ["dramakit view <package> brief"]

    def test_a_semicolon_ends_the_command_and_what_follows_is_not_replayed(
        self, tmp_path: Path
    ) -> None:
        body = 'dramakit check <package> > <round>/check.txt; echo "exit $?" >> <round>/check.txt'

        assert written(fence_of(tmp_path, body)) == ["dramakit check <package> > <round>/check.txt"]

    def test_an_operator_between_quotes_does_not_end_the_command(self, tmp_path: Path) -> None:
        body = 'dramakit queue add q.md --check "read a | b; c" --affects SND-005'

        assert written(fence_of(tmp_path, body)) == [body]

    def test_a_second_dramakit_command_after_a_semicolon_is_found(self, tmp_path: Path) -> None:
        body = "dramakit health; dramakit gates <package>"

        assert written(fence_of(tmp_path, body)) == ["dramakit health", "dramakit gates <package>"]

    @pytest.mark.parametrize(
        "line",
        [
            "falkit plan check plan.json",
            "dvr-doctor status",
            "dvr-manifest check manifest.json --strict",
            'python3 -I -c "import json"',
            "ffprobe -v error -show_entries format=duration x.mp4",
            "echo dramakit check <package>",
            "grep -n dramakit notes.md",
            "# dramakit check <package>",
        ],
    )
    def test_a_program_other_than_dramakit_is_never_a_command(
        self, tmp_path: Path, line: str
    ) -> None:
        assert written(fence_of(tmp_path, line)) == []

    def test_a_command_fed_by_a_pipe_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match=r"doc.md:2: a dramakit command fed by a pipe"):
            commands_of(fence_of(tmp_path, "cat notes.md | dramakit check <package>"))

    def test_a_command_remembers_the_line_it_stands_on(self, tmp_path: Path) -> None:
        steps = commands_of(fence_of(tmp_path, "dramakit health\ndramakit gates <package>"))

        assert [step.where for step in steps] == ["drama-x/doc.md:2", "drama-x/doc.md:3"]

    def test_a_mkdir_is_kept_for_the_commands_after_it(self, tmp_path: Path) -> None:
        steps = commands_of(fence_of(tmp_path, "mkdir -p a/<task> b\ndramakit health"))

        assert steps[0] == MakeDir("drama-x/doc.md:2", ("a/<task>", "b"))


class TestFindingCommandsInOtherFences:
    def test_a_line_after_a_prompt_is_a_command(self, tmp_path: Path) -> None:
        fence = fence_of(tmp_path, "$ dramakit health | tail -1\nok", language="text")

        assert written(fence) == ["dramakit health"]

    def test_a_bare_line_that_starts_with_dramakit_and_reads_as_a_command_is_one(
        self, tmp_path: Path
    ) -> None:
        fence = fence_of(tmp_path, "dramakit ledger <package>\nnight-bakery: 6 shots", "text")

        assert written(fence) == ["dramakit ledger <package>"]

    @pytest.mark.parametrize(
        "line",
        [
            "dramakit: NightBakery/drama/package.json: characters is missing: the stage writes it",
            "dramakit health: 12 ok, 0 warn, 0 fail   exit 0",
            "dramakit package export: plan.json exists, and an export never replaces a file",
            "dramakit check --stage audio -> exit 0   (the earlier stages hold)",
        ],
    )
    def test_what_the_program_prints_and_a_flow_with_an_arrow_are_not_commands(
        self, tmp_path: Path, line: str
    ) -> None:
        assert written(fence_of(tmp_path, line, "text")) == []

    @pytest.mark.parametrize("line", ["$ falkit plan check plan.json", "falkit estimate", "42 ok"])
    def test_a_line_of_another_program_or_of_no_program_is_not_a_command(
        self, tmp_path: Path, line: str
    ) -> None:
        assert written(fence_of(tmp_path, line, "text")) == []

    def test_a_prompted_mkdir_is_kept(self, tmp_path: Path) -> None:
        steps = commands_of(fence_of(tmp_path, "$ mkdir -p .mz/task/x\n$ dramakit health", "text"))

        assert [type(step) for step in steps] == [MakeDir, Command]


class TestFences:
    def test_the_language_and_the_lines_of_each_fence_are_given(self, tmp_path: Path) -> None:
        path = tmp_path / "doc.md"
        path.write_text("Text\n\n```json\n{}\n```\n\n~~~text\nplain\n~~~\n", encoding="utf-8")

        found = [(each.language, each.line, each.body) for each in fences(path, "doc.md")]

        assert found == [("json", 3, ((4, "{}"),)), ("text", 7, ((8, "plain"),))]

    def test_a_longer_fence_holds_a_shorter_one(self, tmp_path: Path) -> None:
        path = tmp_path / "doc.md"
        path.write_text("````markdown\n```bash\ndramakit health\n```\n````\n", encoding="utf-8")

        found = list(fences(path, "doc.md"))

        assert [len(each.body) for each in found] == [3]

    def test_a_fence_that_is_never_closed_is_refused(self, tmp_path: Path) -> None:
        path = tmp_path / "doc.md"
        path.write_text("Text\n```bash\ndramakit health\n", encoding="utf-8")

        with pytest.raises(
            ValueError, match=r"doc\.md: the fence opened at line 2 is never closed"
        ):
            list(fences(path, "doc.md"))

    def test_a_file_without_a_fence_gives_none(self, tmp_path: Path) -> None:
        path = tmp_path / "doc.md"
        path.write_text("Just `dramakit health` in a line.\n", encoding="utf-8")

        assert list(fences(path, "doc.md")) == []


class TestMakingACommandRunnable:
    def test_a_placeholder_is_replaced_by_its_example_value(self) -> None:
        assert substituted("dramakit gates <package>") == f"dramakit gates {PACKAGE}"

    def test_the_film_folder_is_replaced_by_its_example_value(self) -> None:
        assert substituted("dramakit view <film>/drama/package.json brief") == (
            f"dramakit view {FILM}/drama/package.json brief"
        )

    def test_a_placeholder_with_a_space_in_its_name_is_replaced(self) -> None:
        text = substituted("dramakit review rules <rule ids> <round>/x.md")

        assert text == f"dramakit review rules {EXAMPLE_VALUES['rule ids']} {ROUND}/x.md"

    def test_a_placeholder_without_an_example_value_is_refused_by_name(self) -> None:
        with pytest.raises(ValueError, match="no example value for the placeholder <colour>"):
            substituted("dramakit gates <colour>")

    def test_quotes_are_taken_off_and_a_list_of_ids_stays_one_argument(
        self, tmp_path: Path
    ) -> None:
        text = 'dramakit queue add q.md --check "read it aloud" --affects SND-005,SND-009'

        assert invocation_of(text, tmp_path).arguments == (
            "queue", "add", "q.md", "--check", "read it aloud", "--affects", "SND-005,SND-009",
        )  # fmt: skip

    def test_a_glob_is_expanded_in_the_folder_in_order(self, tmp_path: Path) -> None:
        (tmp_path / "b.accepted.json").write_text("{}", encoding="utf-8")
        (tmp_path / "a.accepted.json").write_text("{}", encoding="utf-8")

        arguments = invocation_of("dramakit review record p.json X *.accepted.json", tmp_path)

        assert arguments.arguments[-2:] == ("a.accepted.json", "b.accepted.json")

    def test_a_glob_that_matches_nothing_stays_as_it_is(self, tmp_path: Path) -> None:
        arguments = invocation_of("dramakit review record p.json X *.accepted.json", tmp_path)

        assert arguments.arguments[-1] == "*.accepted.json"

    @pytest.mark.parametrize(("operator", "append"), [(">", False), (">>", True)])
    def test_an_output_redirect_is_told_apart_from_the_arguments(
        self, tmp_path: Path, operator: str, append: bool
    ) -> None:
        text = f"dramakit check <package> --json {operator} <round>/live.json"

        invocation = invocation_of(text, tmp_path)

        assert (invocation.arguments, invocation.redirect) == (
            ("check", PACKAGE, "--json"),
            (f"{ROUND}/live.json", append),
        )

    @pytest.mark.parametrize("operator", [">", ">>"])
    def test_a_redirect_that_names_no_file_is_refused(self, tmp_path: Path, operator: str) -> None:
        with pytest.raises(ValueError, match="names no file"):
            invocation_of(f"dramakit check <package> {operator}", tmp_path)

    @pytest.mark.parametrize("operator", ["<", "<<"])
    def test_an_input_redirect_is_refused(self, tmp_path: Path, operator: str) -> None:
        with pytest.raises(ValueError, match="an input redirect cannot be replayed"):
            invocation_of(f"dramakit script fill {operator} notes.txt", tmp_path)


class TestReplayingACommand:
    def test_the_program_runs_from_the_folder_and_the_working_folder_is_given_back(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        seen: list[tuple[list[str], Path]] = []

        def record(argv: list[str], out: TextIO, err: TextIO) -> int:
            seen.append((list(argv), Path.cwd()))
            return 0

        monkeypatch.setattr("skill_replay_docs.run_shipped", record)
        before = Path.cwd()

        run_dramakit(["rates", "show", "tempo.eleven_v3"], tmp_path)

        assert seen == [(["rates", "show", "tempo.eleven_v3"], tmp_path.resolve())]
        assert Path.cwd() == before

    def test_a_command_is_given_no_input_to_wait_for(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        read: list[str] = []

        def record(argv: list[str], out: TextIO, err: TextIO) -> int:
            read.append(sys.stdin.read())
            return 0

        monkeypatch.setattr("skill_replay_docs.run_shipped", record)

        run_dramakit(["health"], tmp_path)

        assert read == [""]

    def test_a_command_that_never_ends_is_an_outcome_and_not_an_error(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        def hang(argv: list[str], out: TextIO, err: TextIO) -> int:
            time.sleep(30)
            return 0

        monkeypatch.setattr("skill_replay_docs.run_shipped", hang)
        monkeypatch.setattr("skill_replay_docs.TIMEOUT_S", 0.05)
        before = Path.cwd()

        (outcome,) = replay_fence([command("dramakit health")], tmp_path)

        assert (outcome.ran, outcome.said) == (False, "did not end within 0.05 s")
        assert Path.cwd() == before

    def test_an_error_that_escapes_the_program_is_a_crash_with_exit_one(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        def fail(argv: list[str], out: TextIO, err: TextIO) -> int:
            raise KeyError("lost")

        monkeypatch.setattr("skill_replay_docs.run_shipped", fail)

        (outcome,) = replay_fence([command("dramakit health")], tmp_path)

        assert (outcome.status, outcome.crashed, outcome.said) == (1, True, "KeyError: 'lost'")

    def test_the_help_goes_where_the_output_is_redirected(self, tmp_path: Path) -> None:
        (outcome,) = replay_fence([command("dramakit health --help > help.txt")], tmp_path)

        assert outcome.ran
        assert (tmp_path / "help.txt").read_text(encoding="utf-8").startswith("usage: dramakit")

    def test_a_command_runs_on_the_example_where_the_skills_keep_a_package(
        self, tmp_path: Path
    ) -> None:
        steps = [command("dramakit check <package> --stage story")]

        outcomes = replay_fence(steps, tmp_path)

        assert [(each.status, each.ran) for each in outcomes] == [(0, True)]

    def test_a_package_named_in_a_command_is_there_too(self, tmp_path: Path) -> None:
        steps = [command("dramakit check NightBakery/drama/package.json --stage story")]

        assert [each.ran for each in replay_fence(steps, tmp_path)] == [True]

    def test_the_commands_of_a_fence_run_in_order_and_see_what_the_earlier_ones_wrote(
        self, tmp_path: Path
    ) -> None:
        steps = [
            command("dramakit data show family speech_band > <round>/inputs.md"),
            command("dramakit data show family hook_deadline >> <round>/inputs.md"),
        ]

        replay_fence(steps, tmp_path)

        inputs = (tmp_path / ROUND / "inputs.md").read_text(encoding="utf-8")
        assert inputs.index("speech_band") < inputs.index("hook_deadline")

    def test_a_mkdir_makes_the_folder_a_later_redirect_writes_into(self, tmp_path: Path) -> None:
        steps: list[Step] = [
            MakeDir("drama-x/doc.md:2", ("out/<task>",)),
            command("dramakit data show family speech_band > out/<task>/a.md"),
        ]

        outcomes = replay_fence(steps, tmp_path)

        assert [each.ran for each in outcomes] == [True]

    def test_a_redirect_into_a_folder_that_is_not_there_stops_the_command_as_in_a_shell(
        self, tmp_path: Path
    ) -> None:
        steps = [command("dramakit data show family speech_band > nowhere/a.md")]

        (outcome,) = replay_fence(steps, tmp_path)

        assert (outcome.ran, outcome.status, "nowhere" in outcome.said) == (False, 2, True)

    def test_a_mkdir_with_a_placeholder_that_has_no_value_is_refused_with_its_line(
        self, tmp_path: Path
    ) -> None:
        steps: list[Step] = [MakeDir("drama-x/doc.md:7", ("out/<colour>",))]

        with pytest.raises(ValueError, match=r"drama-x/doc\.md:7: no example value"):
            replay_fence(steps, tmp_path)

    def test_a_command_with_a_wrong_option_does_not_run(self, tmp_path: Path) -> None:
        (outcome,) = replay_fence([command("dramakit check <package> --no-such-option")], tmp_path)

        assert (outcome.ran, outcome.status) == (False, 2)
        assert outcome.said == "dramakit: error: unrecognized arguments: --no-such-option"

    def test_a_command_with_a_placeholder_that_has_no_value_does_not_run(
        self, tmp_path: Path
    ) -> None:
        (outcome,) = replay_fence([command("dramakit gates <colour>")], tmp_path)

        assert (outcome.ran, outcome.said) == (
            False,
            "no example value for the placeholder <colour>",
        )
