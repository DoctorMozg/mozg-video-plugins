"""Command model: wrappers are peeled off and interpreter arguments are split apart."""

from __future__ import annotations

import pytest
from dvrkit.shell_commands import (
    MAX_WRAPPERS,
    Interpreter,
    Invocation,
    fuscript_run,
    invocation,
    python_run,
    shell_run,
)
from dvrkit.shell_parse import parse_shell

ENV = {"HOME": "/home/user"}


def inv(text: str) -> Invocation:
    """The invocation of the first command in `text`; fails the test if nothing runs."""
    result = invocation(parse_shell(text, ENV).commands[0])
    assert result is not None, f"nothing is executed by {text!r}"
    return result


def texts(invocation_: Invocation) -> list[str]:
    return [word.text for word in invocation_.args]


class TestPeelingWrappers:
    def test_a_plain_command(self) -> None:
        result = inv("python3 script.py --flag")
        assert (result.program, texts(result), result.wrappers) == (
            "python3",
            ["script.py", "--flag"],
            (),
        )

    def test_the_program_is_the_basename_of_the_path(self) -> None:
        assert inv("/opt/resolve/bin/resolve --help").program == "resolve"

    def test_prefix_assignments_are_dropped(self) -> None:
        result = inv("PYTHONPATH=/x LANG=C python3 script.py")
        assert (result.program, texts(result)) == ("python3", ["script.py"])

    @pytest.mark.parametrize(
        ("text", "wrappers"),
        [
            ("sudo python3 x.py", ("sudo",)),
            ("sudo -u root -E python3 x.py", ("sudo",)),
            ("sudo -- python3 x.py", ("sudo",)),
            ("doas -u root python3 x.py", ("doas",)),
            ("env -i A=1 B=2 python3 x.py", ("env",)),
            ("/usr/bin/env python3 x.py", ("env",)),
            ("env -u HOME -- python3 x.py", ("env",)),
            ("timeout 60 python3 x.py", ("timeout",)),
            ("timeout -k 5 --signal KILL 60 python3 x.py", ("timeout",)),
            ("nohup python3 x.py", ("nohup",)),
            ("nohup setsid -f python3 x.py", ("nohup", "setsid")),
            ("nice -n 10 python3 x.py", ("nice",)),
            ("nice -10 python3 x.py", ("nice",)),
            ("ionice -c 3 python3 x.py", ("ionice",)),
            ("time -p python3 x.py", ("time",)),
            ("stdbuf -oL python3 x.py", ("stdbuf",)),
            ("stdbuf -o L -e 0 python3 x.py", ("stdbuf",)),
            ("flock -w 5 /tmp/lock python3 x.py", ("flock",)),
            ("exec -a name python3 x.py", ("exec",)),
            ("builtin command python3 x.py", ("builtin", "command")),
            ("unbuffer python3 x.py", ("unbuffer",)),
            ("sudo env A=1 timeout 5 nice -n 1 python3 x.py", ("sudo", "env", "timeout", "nice")),
        ],
    )
    def test_wrappers_are_skipped_with_their_options(
        self, text: str, wrappers: tuple[str, ...]
    ) -> None:
        result = inv(text)
        assert (result.program, texts(result), result.wrappers) == ("python3", ["x.py"], wrappers)

    @pytest.mark.parametrize(
        ("text", "program", "args"),
        [
            ("uv run python3 x.py", "python3", ["x.py"]),
            ("uv run --with requests --python 3.12 python3 x.py", "python3", ["x.py"]),
            ("uv run -- python3 x.py", "python3", ["x.py"]),
            ("uv run x.py", "x.py", []),
            ("poetry run python3 x.py", "python3", ["x.py"]),
            ("pipenv run python3 x.py", "python3", ["x.py"]),
            ("pyenv exec python3 x.py", "python3", ["x.py"]),
            ("conda run -n env python3 x.py", "python3", ["x.py"]),
            ("micromamba run --prefix /e python3 x.py", "python3", ["x.py"]),
        ],
    )
    def test_environment_runners_start_the_command_after_their_subcommand(
        self, text: str, program: str, args: list[str]
    ) -> None:
        result = inv(text)
        assert (result.program, texts(result)) == (program, args)

    def test_a_runner_name_without_its_subcommand_is_the_program(self) -> None:
        assert inv("uv pip install x").program == "uv"

    def test_xargs_marks_that_more_arguments_arrive_on_stdin(self) -> None:
        result = inv("xargs -0 -n 1 -P 4 kill -9")
        assert (result.program, texts(result), result.wrappers) == ("kill", ["-9"], ("xargs",))
        assert result.piped_args

    def test_other_wrappers_do_not_mark_stdin_arguments(self) -> None:
        assert not inv("sudo kill 1").piped_args

    @pytest.mark.parametrize(
        ("text", "program"),
        [
            ("if pkill resolve", "pkill"),
            ("then kill 1", "kill"),
            ("do kill 1", "kill"),
            ("! grep x", "grep"),
            ("{ pkill resolve", "pkill"),
            ("while sudo kill 1", "kill"),
        ],
    )
    def test_shell_keywords_in_front_are_skipped(self, text: str, program: str) -> None:
        assert inv(text).program == program

    @pytest.mark.parametrize(
        "text", ["FOO=bar", "sudo", "env A=1", "xargs", "command -v resolve", "command -V x"]
    )
    def test_commands_that_run_nothing_have_no_invocation(self, text: str) -> None:
        assert invocation(parse_shell(text, ENV).commands[0]) is None

    def test_command_without_a_lookup_flag_runs_the_program(self) -> None:
        assert inv("command -p ls").program == "ls"

    def test_a_dynamic_program_is_unknown(self) -> None:
        result = inv("$TOOL --flag")
        assert (result.program, result.executable.dynamic) == ("", True)

    def test_wrapper_chains_stop_at_the_limit(self) -> None:
        deep = inv("nohup " * (MAX_WRAPPERS + 1) + "python3 x.py")
        assert deep.program == "nohup"
        assert len(deep.wrappers) == MAX_WRAPPERS

    def test_each_invocation_keeps_its_command_and_redirects(self) -> None:
        result = inv("sudo python3 - <<'PY'\nprint(1)\nPY\n")
        assert result.command.redirects[0].body == "print(1)\n"


class TestInterpreterFamily:
    @pytest.mark.parametrize(
        ("program", "family"),
        [
            ("python", "python"),
            ("python3", "python"),
            ("python3.11", "python"),
            ("pypy3", "python"),
            ("ipython", "python"),
            ("/opt/resolve/bin/ResolvePython", "python"),
            ("./run.py", "python"),
            ("bash", "shell"),
            ("/bin/zsh", "shell"),
            ("sh", "shell"),
            ("fuscript", "fuscript"),
            ("/opt/resolve/libs/Fusion/fuscript", "fuscript"),
            ("pytest", None),
            ("python-config", None),
            ("pythonic", None),
            ("ruff", None),
            ("resolve", None),
        ],
    )
    def test_families(self, program: str, family: Interpreter | None) -> None:
        assert inv(f"{program} arg").interpreter == family

    def test_a_dynamic_program_has_no_family(self) -> None:
        assert inv("$PY x.py").interpreter is None


class TestPythonRun:
    @pytest.mark.parametrize(
        "text",
        [
            "python3 x.py a b",
            "python3 -u -B x.py",
            "python3 -I x.py",
            "python3 -W ignore x.py",
            "python3 -Wignore x.py",
            "python3 -X dev x.py",
            "python3 -uW ignore x.py",
            "python3 --check-hash-based-pycs always x.py",
            "python3 -- x.py",
            "ResolvePython x.py",
        ],
    )
    def test_the_script_follows_the_options(self, text: str) -> None:
        run = python_run(inv(text))
        assert run.script is not None
        assert (run.script.text, run.code, run.module, run.stdin) == ("x.py", None, None, False)

    @pytest.mark.parametrize(
        "text", ["python3 -c 'print(1)'", "python3 -uc 'print(1)'", "python3 -cprint\\(1\\)"]
    )
    def test_inline_code(self, text: str) -> None:
        run = python_run(inv(text))
        assert run.code is not None
        assert (run.code.text, run.script, run.module) == ("print(1)", None, None)

    def test_inline_code_stops_the_option_scan(self) -> None:
        run = python_run(inv("python3 -c 'print(1)' x.py"))
        assert run.code is not None
        assert run.script is None

    @pytest.mark.parametrize(
        "text", ["python3 -m pytest -q", "python3 -mpytest", "python3 -B -m pytest"]
    )
    def test_modules(self, text: str) -> None:
        run = python_run(inv(text))
        assert run.module is not None
        assert (run.module.text, run.code, run.script) == ("pytest", None, None)

    @pytest.mark.parametrize("text", ["python3", "python3 -", "python3 -u -", "python3 -I"])
    def test_stdin_programs(self, text: str) -> None:
        run = python_run(inv(text))
        assert (run.stdin, run.code, run.module, run.script) == (True, None, None, None)

    def test_a_missing_inline_program_is_none(self) -> None:
        assert python_run(inv("python3 -c")).code is None

    def test_a_script_run_directly(self) -> None:
        run = python_run(inv("./reel/build.py --fast"))
        assert run.script is not None
        assert run.script.text == "./reel/build.py"

    def test_a_script_run_through_a_runner(self) -> None:
        run = python_run(inv("uv run reel/build.py"))
        assert run.script is not None
        assert run.script.text == "reel/build.py"

    def test_a_dynamic_script_is_kept_as_dynamic(self) -> None:
        run = python_run(inv("python3 $SCRIPT"))
        assert run.script is not None
        assert run.script.dynamic


class TestShellRun:
    @pytest.mark.parametrize(
        "text",
        [
            "bash -c 'echo hi'",
            "bash -lc 'echo hi'",
            "bash -e -c 'echo hi'",
            "sh -ec 'echo hi'",
            "bash -o pipefail -c 'echo hi'",
            "zsh --norc -c 'echo hi'",
            "bash --rcfile /tmp/rc -c 'echo hi'",
        ],
    )
    def test_command_strings(self, text: str) -> None:
        run = shell_run(inv(text))
        assert run.command is not None
        assert (run.command.text, run.script, run.stdin) == ("echo hi", None, False)

    def test_the_arguments_after_the_command_string_are_not_the_script(self) -> None:
        run = shell_run(inv("bash -c 'echo $0' name"))
        assert run.script is None

    def test_script_files(self) -> None:
        run = shell_run(inv("bash -x run.sh arg"))
        assert run.script is not None
        assert (run.script.text, run.command, run.stdin) == ("run.sh", None, False)

    @pytest.mark.parametrize("text", ["bash", "bash -s", "bash -s arg", "sh -e"])
    def test_stdin(self, text: str) -> None:
        run = shell_run(inv(text))
        assert (run.stdin, run.command, run.script) == (True, None, None)

    def test_a_missing_command_string_is_none(self) -> None:
        assert shell_run(inv("bash -c")).command is None


class TestFuscriptRun:
    def test_a_lua_file(self) -> None:
        run = fuscript_run(inv("fuscript -l lua tests/bridge_test.lua"))
        assert (run.language, [w.text for w in run.files], run.code, run.stdin) == (
            "lua",
            ["tests/bridge_test.lua"],
            (),
            False,
        )

    def test_the_language_option_is_read_and_lowercased(self) -> None:
        run = fuscript_run(inv("fuscript -l PY3 x.py"))
        assert run.language == "py3"

    def test_the_default_language_is_lua(self) -> None:
        assert fuscript_run(inv("fuscript x.lua")).language == "lua"

    def test_inline_code(self) -> None:
        run = fuscript_run(inv("fuscript -x 'print(1)'"))
        assert [w.text for w in run.code] == ["print(1)"]
        assert not run.stdin

    def test_later_words_count_only_if_they_look_like_scripts(self) -> None:
        run = fuscript_run(inv("fuscript x.lua data.csv helper.lua helper.py"))
        assert [w.text for w in run.files] == ["x.lua", "helper.lua", "helper.py"]

    def test_options_are_not_files(self) -> None:
        run = fuscript_run(inv("fuscript -q -s x.lua"))
        assert [w.text for w in run.files] == ["x.lua"]

    @pytest.mark.parametrize("text", ["fuscript", "fuscript -s", "fuscript -l lua"])
    def test_stdin_when_nothing_is_named(self, text: str) -> None:
        assert fuscript_run(inv(text)).stdin
