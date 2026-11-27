"""Bash guard scanner: G10 to G12, the programs a command runs, and files it writes first."""

from __future__ import annotations

import os

import pytest
from dvrkit.guard_types import ScanError
from dvrkit.scan_bash import (
    MAX_SHELL_DEPTH,
    BashScan,
    BashScanner,
    ScriptRef,
    is_resolve_command_line,
    matches_process,
    mentions_resolve,
    proc_command_line,
)

PROCESSES = {
    4242: "/opt/resolve/bin/resolve",
    4243: "/opt/resolve/libs/Fusion/fuscript -s",
    5000: "python3 /work/resolve_tool.py",
    5001: "/opt/resolve/bin/ResolveMCP",
}


@pytest.fixture
def scanner() -> BashScanner:
    return BashScanner(env={"HOME": "/home/user"}, process_command=PROCESSES.get)


@pytest.fixture
def zsh_scanner() -> BashScanner:
    return BashScanner(env={"HOME": "/home/user"}, shell="/usr/bin/zsh")


def rules(result: BashScan) -> list[str]:
    return [finding.rule for finding in result.findings]


def texts(result: BashScan) -> list[str]:
    return [ref.text for ref in result.scripts if ref.text is not None]


def paths(result: BashScan) -> list[str]:
    return [ref.path for ref in result.scripts if ref.path is not None]


class TestHelpers:
    @pytest.mark.parametrize(
        "text",
        [
            "resolve",
            "pidof resolve",
            "/opt/resolve/bin/resolve",
            "Resolve",
            "'resolve'",
            "[r]esolve",
            "res'ol've",
            r"res\olve",
            "fuscript",
            "DaVinci Resolve",
            "resolve.pid",
            "com.blackmagicdesign.resolve.desktop",
        ],
    )
    def test_text_that_names_resolve(self, text: str) -> None:
        assert mentions_resolve(text)

    @pytest.mark.parametrize(
        "text", ["resolve_tool", "myresolve", "resolver", "ResolveMCP", "ffmpeg", "", "solve"]
    )
    def test_text_that_only_looks_similar(self, text: str) -> None:
        assert not mentions_resolve(text)

    @pytest.mark.parametrize(
        "pattern",
        ["resolve", "res", "^resolve$", "[r]esolve", "res.lve", "resolve/bin", "RESOLVE", "."],
    )
    def test_patterns_that_hit_resolve(self, pattern: str) -> None:
        assert matches_process(pattern)

    @pytest.mark.parametrize(
        "pattern", ["ffmpeg", "python.*resolve_tool", "myresolve", "^chrome$", "node"]
    )
    def test_patterns_that_miss_resolve(self, pattern: str) -> None:
        assert not matches_process(pattern)

    def test_an_invalid_regex_falls_back_to_the_literal_name(self) -> None:
        assert matches_process("(resolve")
        assert not matches_process("(ffmpeg")

    @pytest.mark.parametrize(
        ("command_line", "expected"),
        [
            ("/opt/resolve/bin/resolve", True),
            ("/opt/resolve/bin/resolve --nogui", True),
            ("/opt/resolve/libs/Fusion/fuscript -s", True),
            ("resolve", True),
            ("/opt/resolve/bin/ResolveMCP", False),
            ("python3 /x/resolve.py", False),
            ("/opt/resolve/bin/ResolvePython x.py", False),
            ("", False),
        ],
    )
    def test_process_command_lines(self, command_line: str, expected: bool) -> None:
        assert is_resolve_command_line(command_line) is expected

    def test_the_real_process_lookup_reads_this_process(self) -> None:
        own = proc_command_line(os.getpid())
        assert own is not None
        assert "python" in own.lower() or "pytest" in own.lower()

    def test_the_real_process_lookup_returns_none_for_a_missing_process(self) -> None:
        assert proc_command_line(2**22 + 12345) is None


class TestKillRule:
    @pytest.mark.parametrize(
        "command",
        [
            "pkill resolve",
            "pkill -f resolve",
            "pkill -9 -f /opt/resolve/bin/resolve",
            "pkill -u me -f resolve",
            "pkill res",
            "pkill -f '[r]esolve'",
            "pkill fuscript",
            "killall resolve",
            "killall -q Resolve",
            "killall -s KILL resolve",
            "skill -KILL resolve",
            "kill $(pidof resolve)",
            "kill -9 `pidof resolve`",
            "kill -9 $(pgrep -f '[r]esolve')",
            "kill $(cat ~/resolve.pid)",
            "kill 4242",
            "kill -9 4242",
            "kill -s KILL 4242",
            "kill 5000 4242",
            "kill 4243",
            "pgrep -f resolve | xargs kill -9",
            "pgrep resolve | xargs -r kill",
            "ps aux | grep '[r]esolve' | awk '{print $2}' | xargs kill",
            "pgrep -f resolve | xargs -I{} sh -c 'kill {}'",
            "PID=$(pidof resolve); kill -9 $PID",
            "export PID=$(pidof resolve)\nkill $PID",
            "for p in $(pgrep resolve); do kill $p; done",
            "pgrep resolve | while read p; do kill $p; done",
            "pgrep resolve | while read -r p; do kill -9 $p; done",
            'read p <<< "$(pgrep resolve)"; kill $p',
            "read -r p < /tmp/resolve.pid; kill $p",
            "sudo pkill resolve",
            "sudo -u root timeout 5 pkill -9 -f '[r]esolve'",
            "nohup pkill resolve &",
            "bash -c 'pkill resolve'",
            'sh -c "kill $(pidof resolve)"',
            "eval 'pkill resolve'",
            "echo $(pkill resolve)",
            "echo `killall resolve`",
            "bash -s <<'EOF'\npkill resolve\nEOF",
            "if pkill resolve; then echo gone; fi",
        ],
    )
    def test_kills_aimed_at_resolve_are_denied(self, scanner: BashScanner, command: str) -> None:
        result = scanner.scan(command)
        assert rules(result) == ["G10"]
        assert result.findings[0].decision == "deny"

    @pytest.mark.parametrize(
        "command",
        [
            "pkill -f ffmpeg",
            "pkill ffmpeg",
            "killall node",
            "pkill -f 'python.*resolve_tool'",
            "pkill -f 'python3 .*resolve'",
            "pkill -f 'my resolve script'",
            "pkill -f myresolve",
            "kill 99999",
            "kill 5000",
            "kill 5001",
            "kill -9 $PID",
            "kill $(pgrep -f myscript)",
            "pgrep -f ffmpeg | xargs kill",
            "PID=$(pidof resolve); PID=$(pidof ffmpeg); kill $PID",
            "pgrep -f resolve",
            "pgrep resolve | xargs echo",
            "pidof resolve",
            "ps aux | grep resolve",
            "echo 'pkill resolve'",
            'grep -r "killall resolve" docs/',
            "git commit -m 'kill resolve less often'",
            "man pkill",
            "kill -l",
            "command -v pkill",
        ],
    )
    def test_other_kills_and_mentions_pass(self, scanner: BashScanner, command: str) -> None:
        assert scanner.scan(command).findings == ()

    def test_the_finding_names_the_program_and_the_way_out(self, scanner: BashScanner) -> None:
        (finding,) = scanner.scan("killall resolve").findings
        assert "killall" in finding.message
        assert "ask the user" in finding.message

    def test_the_finding_carries_the_line_of_the_command(self, scanner: BashScanner) -> None:
        (finding,) = scanner.scan("echo one\n\npkill resolve\n").findings
        assert finding.line == 3

    def test_a_kill_in_nested_text_reports_the_line_of_the_outer_command(
        self, scanner: BashScanner
    ) -> None:
        (finding,) = scanner.scan("echo a\nbash -c 'echo b\npkill resolve'").findings
        assert finding.line == 2

    def test_a_pid_is_checked_when_the_command_runs(self) -> None:
        looked_up: list[int] = []

        def lookup(pid: int) -> str | None:
            looked_up.append(pid)
            return None

        BashScanner(process_command=lookup).scan("kill 7 8; kill -9 9 $X")
        assert looked_up == [7, 8, 9]

    def test_a_reassigned_variable_loses_its_taint(self, scanner: BashScanner) -> None:
        assert scanner.scan("P=$(pidof resolve)\nP=1234\nkill $P").findings == ()

    def test_taint_flows_from_variable_to_variable(self, scanner: BashScanner) -> None:
        assert rules(scanner.scan("A=$(pidof resolve); B=$A; kill $B")) == ["G10"]

    def test_a_loop_over_other_processes_is_fine(self, scanner: BashScanner) -> None:
        assert scanner.scan("for p in $(pgrep ffmpeg); do kill $p; done").findings == ()

    def test_two_kills_give_two_findings(self, scanner: BashScanner) -> None:
        assert rules(scanner.scan("pkill resolve; killall fuscript")) == ["G10", "G10"]


class TestLaunchRules:
    @pytest.mark.parametrize(
        "command",
        [
            "/opt/resolve/bin/resolve",
            "resolve",
            "cd /opt/resolve && setsid -f /opt/resolve/bin/resolve >/dev/null 2>&1 </dev/null",
            "(cd /opt/resolve && setsid -f ./bin/resolve &)",
            "nohup /opt/resolve/bin/resolve > /dev/null 2>&1 &",
            "env DISPLAY=:0 /opt/resolve/bin/resolve",
            "sudo -u me /opt/resolve/bin/resolve",
            "bash -c '/opt/resolve/bin/resolve &'",
            "gtk-launch com.blackmagicdesign.resolve",
            "xdg-open /usr/share/applications/com.blackmagicdesign.resolve.desktop",
        ],
    )
    def test_starting_resolve_asks(self, scanner: BashScanner, command: str) -> None:
        result = scanner.scan(command)
        assert rules(result) == ["G11"]
        assert result.findings[0].decision == "ask"
        assert "dvr-doctor recover" in result.findings[0].message or "launcher" in (
            result.findings[0].message
        )

    @pytest.mark.parametrize(
        "command",
        [
            "ls /opt/resolve/bin/resolve",
            "file /opt/resolve/bin/resolve",
            "cat /opt/resolve/bin/resolve",
            "which resolve",
            "command -v resolve",
            "/usr/bin/resolvectl status",
            "resolvectl status",
            "systemd-resolve --status",
            "/opt/resolve/bin/ResolveMCP --help",
            "xdg-open https://example.org",
            "gtk-launch firefox",
            "tail -f ~/.local/share/DaVinciResolve/logs/ResolveDebug.txt",
            "dvr-doctor recover",
            "dvr-doctor recover --project real",
            "dvr-doctor recover --project 'DaVinci Resolve test'",
            "plugins/davinci-resolve/bin/dvr-doctor recover --project real",
        ],
    )
    def test_other_programs_and_mentions_pass(self, scanner: BashScanner, command: str) -> None:
        assert scanner.scan(command).findings == ()

    @pytest.mark.parametrize(
        "flag", ["-activate", "--activate", "-deactivate", "-fastmode", "-FastMode"]
    )
    @pytest.mark.parametrize("program", ["resolve", "/opt/resolve/bin/resolve", "fuscript"])
    def test_license_flags_are_denied(self, scanner: BashScanner, program: str, flag: str) -> None:
        result = scanner.scan(f"{program} {flag}")
        assert "G12" in rules(result)
        assert result.findings[-1].decision == "deny" or any(
            f.rule == "G12" and f.decision == "deny" for f in result.findings
        )

    def test_the_flag_with_a_value_is_denied(self, scanner: BashScanner) -> None:
        assert "G12" in rules(scanner.scan("fuscript -activate=ABCD"))

    def test_resolve_with_a_license_flag_is_both_a_launch_and_a_denial(
        self, scanner: BashScanner
    ) -> None:
        assert rules(scanner.scan("/opt/resolve/bin/resolve -activate")) == ["G11", "G12"]

    def test_fuscript_alone_is_not_a_launch(self, scanner: BashScanner) -> None:
        assert scanner.scan("fuscript -l lua x.lua").findings == ()

    def test_the_flag_as_an_argument_to_another_program_is_text(self, scanner: BashScanner) -> None:
        assert scanner.scan("echo resolve -activate").findings == ()
        assert scanner.scan("grep -e -activate notes.txt").findings == ()


class TestProgramsRun:
    def test_inline_python(self, scanner: BashScanner) -> None:
        result = scanner.scan('python3 -c "print(1)"')
        assert result.scripts == (ScriptRef("python", 1, text="print(1)"),)

    def test_inline_code_remembers_the_folder_it_runs_in(self, scanner: BashScanner) -> None:
        result = scanner.scan("cd sub && python3 -c 'import x'", cwd="/work")
        assert result.scripts == (ScriptRef("python", 1, text="import x", base="/work/sub"),)

    def test_a_file_path_carries_no_base(self, scanner: BashScanner) -> None:
        (ref,) = scanner.scan("python3 run.py", cwd="/work").scripts
        assert (ref.path, ref.base) == ("/work/run.py", None)

    def test_a_here_document(self, scanner: BashScanner) -> None:
        result = scanner.scan("python3 - <<'PY'\nimport DaVinciResolveScript\nprint(1)\nPY\n")
        assert texts(result) == ["import DaVinciResolveScript\nprint(1)\n"]

    def test_a_here_string(self, scanner: BashScanner) -> None:
        assert texts(scanner.scan("python3 <<< 'print(1)'")) == ["print(1)\n"]

    @pytest.mark.parametrize(
        "command",
        [
            "echo 'print(1)' | python3",
            "echo 'print(1)' | python3 -",
            "echo 'print(1)' | tee /dev/null | python3",
            "printf 'print(1)\\n' | python3",
            "cat <<'EOF' | python3\nprint(1)\nEOF",
            "cat <<< 'print(1)' | python3",
        ],
    )
    def test_text_piped_into_python(self, scanner: BashScanner, command: str) -> None:
        assert [t.strip() for t in texts(scanner.scan(command))] == ["print(1)"]

    def test_files_piped_into_python(self, scanner: BashScanner) -> None:
        result = scanner.scan("cat a.py b.py | python3", cwd="/work")
        assert paths(result) == ["/work/a.py", "/work/b.py"]

    def test_a_redirected_script(self, scanner: BashScanner) -> None:
        assert paths(scanner.scan("python3 < run.py", cwd="/work")) == ["/work/run.py"]

    def test_unknown_pipe_sources_give_nothing_to_scan(self, scanner: BashScanner) -> None:
        assert scanner.scan("curl -s https://example.org/x.py | python3").scripts == ()

    def test_a_script_file_is_resolved_against_the_working_directory(
        self, scanner: BashScanner
    ) -> None:
        assert paths(scanner.scan("python3 run.py", cwd="/work/proj")) == ["/work/proj/run.py"]
        assert paths(scanner.scan("python3 /abs/run.py", cwd="/work/proj")) == ["/abs/run.py"]
        assert paths(scanner.scan("python3 ~/run.py", cwd="/work/proj")) == ["/home/user/run.py"]

    def test_without_a_working_directory_the_path_stays_relative(
        self, scanner: BashScanner
    ) -> None:
        assert paths(scanner.scan("python3 sub/../run.py")) == ["run.py"]

    def test_cd_moves_later_paths(self, scanner: BashScanner) -> None:
        result = scanner.scan("cd sub && python3 run.py; cd /abs; python3 x.py", cwd="/work")
        assert paths(result) == ["/work/sub/run.py", "/abs/x.py"]

    def test_cd_without_a_target_goes_home(self, scanner: BashScanner) -> None:
        assert paths(scanner.scan("cd; python3 run.py", cwd="/work")) == ["/home/user/run.py"]

    def test_cd_to_an_unknown_place_forgets_the_directory(self, scanner: BashScanner) -> None:
        assert paths(scanner.scan("cd $SOMEWHERE; python3 run.py", cwd="/work")) == ["run.py"]
        assert paths(scanner.scan("cd -; python3 run.py", cwd="/work")) == ["run.py"]

    def test_cd_options_are_not_directories(self, scanner: BashScanner) -> None:
        assert paths(scanner.scan("cd -P -- sub; python3 run.py", cwd="/work")) == [
            "/work/sub/run.py"
        ]

    @pytest.mark.parametrize(
        "command",
        [
            "sudo python3 run.py",
            "timeout 60 python3 run.py",
            "PYTHONPATH=/x python3 run.py",
            "uv run python3 run.py",
            "uv run run.py",
            "uv run --with requests run.py",
            "./run.py",
            "ResolvePython run.py",
            "python3 -u -B run.py arg",
            "nohup python3 run.py &",
            "if python3 run.py; then echo ok; fi",
        ],
    )
    def test_a_script_file_is_found_through_wrappers(
        self, scanner: BashScanner, command: str
    ) -> None:
        assert paths(scanner.scan(command, cwd="/work")) == ["/work/run.py"]

    def test_a_module_is_looked_up_from_the_working_directory(self, scanner: BashScanner) -> None:
        result = scanner.scan("cd reel && python3 -m build.final", cwd="/work")
        assert result.scripts == (ScriptRef("python", 1, module="build.final", base="/work/reel"),)

    @pytest.mark.parametrize(
        "command",
        [
            "ls run.py",
            "cat run.py",
            "grep -n Delete run.py",
            "ruff check run.py",
            "pytest tests/test_x.py",
            "mypy run.py",
            "git add run.py",
            "python3 --version",
            "which python3",
            "echo python3 run.py",
        ],
    )
    def test_programs_that_only_mention_a_script_are_ignored(
        self, scanner: BashScanner, command: str
    ) -> None:
        assert scanner.scan(command).scripts == ()

    def test_a_dynamic_inline_program_cannot_be_read(self, scanner: BashScanner) -> None:
        assert scanner.scan('python3 -c "$CODE"').scripts == ()

    def test_fuscript_files_follow_their_language(self, scanner: BashScanner) -> None:
        result = scanner.scan("fuscript -l lua tests/bridge_test.lua", cwd="/work")
        assert result.scripts == (ScriptRef("lua", 1, path="/work/tests/bridge_test.lua"),)
        result = scanner.scan("fuscript -l py3 x.py", cwd="/work")
        assert result.scripts == (ScriptRef("python", 1, path="/work/x.py"),)

    def test_the_suffix_beats_the_default_language(self, scanner: BashScanner) -> None:
        refs = scanner.scan("fuscript a.py b.lua c.txt").scripts
        assert [(r.language, r.path) for r in refs] == [("python", "a.py"), ("lua", "b.lua")]

    def test_the_first_file_without_a_known_suffix_takes_the_default_language(
        self, scanner: BashScanner
    ) -> None:
        assert [r.language for r in scanner.scan("fuscript -l py3 job").scripts] == ["python"]
        assert [r.language for r in scanner.scan("fuscript job").scripts] == ["lua"]

    def test_fuscript_inline_and_stdin(self, scanner: BashScanner) -> None:
        assert scanner.scan("fuscript -x 'print(1)'").scripts == (
            ScriptRef("lua", 1, text="print(1)"),
        )
        stdin = scanner.scan("fuscript -l lua <<'LUA'\nprint(2)\nLUA\n")
        assert stdin.scripts == (ScriptRef("lua", 1, text="print(2)\n"),)

    def test_a_fuscript_launch_also_yields_its_script(self, scanner: BashScanner) -> None:
        result = scanner.scan("fuscript -fastmode x.lua", cwd="/work")
        assert rules(result) == ["G12"]
        assert paths(result) == ["/work/x.lua"]


class TestFilesWrittenByTheCommand:
    def test_a_script_written_and_run_in_one_command(self, scanner: BashScanner) -> None:
        command = "cat > /tmp/x.py <<'EOF'\nimport DaVinciResolveScript\nEOF\npython3 /tmp/x.py"
        result = scanner.scan(command)
        assert texts(result) == ["import DaVinciResolveScript\n"]
        assert result.scripts[0].line == 4
        assert paths(result) == []

    def test_the_run_may_follow_on_the_same_line(self, scanner: BashScanner) -> None:
        command = "cat > x.py <<EOF && python3 x.py\nimport scriptapp\nEOF\n"
        assert texts(scanner.scan(command, cwd="/work")) == ["import scriptapp\n"]

    @pytest.mark.parametrize(
        ("command", "expected"),
        [
            ("echo 'import scriptapp' > /tmp/x.py && python3 /tmp/x.py", "import scriptapp\n"),
            ("printf 'a = 1\\nb = 2\\n' > /tmp/x.py && python3 /tmp/x.py", "a = 1\nb = 2\n"),
            ("cat > /tmp/x.py <<< 'a = 1' && python3 /tmp/x.py", "a = 1\n"),
            ("echo 'a = 1' | tee /tmp/x.py >/dev/null && python3 /tmp/x.py", "a = 1\n"),
            ("cat <<EOF | tee /tmp/x.py\nb = 2\nEOF\npython3 /tmp/x.py", "b = 2\n"),
            ("echo -n 'a = 1' >| /tmp/x.py; python3 /tmp/x.py", "a = 1"),
            ("echo 'a = 1' &> /tmp/x.py; python3 /tmp/x.py", "a = 1\n"),
        ],
    )
    def test_other_ways_to_write_a_file(
        self, scanner: BashScanner, command: str, expected: str
    ) -> None:
        result = scanner.scan(command)
        assert texts(result) == [expected]
        assert paths(result) == []

    def test_the_shell_decides_whether_echo_reads_escapes(
        self, scanner: BashScanner, zsh_scanner: BashScanner
    ) -> None:
        command = r"echo 'a = 1\nb = 2' > /tmp/x.py; python3 /tmp/x.py"
        assert texts(scanner.scan(command)) == ["a = 1\\nb = 2\n"]
        assert texts(zsh_scanner.scan(command)) == ["a = 1\nb = 2\n"]

    def test_appending_keeps_what_the_command_wrote_before(self, scanner: BashScanner) -> None:
        command = "echo 'a = 1' > /tmp/x.py; echo 'b = 2' >> /tmp/x.py; python3 /tmp/x.py"
        result = scanner.scan(command)
        assert texts(result) == ["a = 1\nb = 2\n"]
        assert paths(result) == []

    def test_appending_to_an_unknown_file_adds_the_file_itself(self, scanner: BashScanner) -> None:
        result = scanner.scan("echo 'b = 2' >> /tmp/x.py; python3 /tmp/x.py")
        assert texts(result) == ["b = 2\n"]
        assert paths(result) == ["/tmp/x.py"]

    def test_tee_append(self, scanner: BashScanner) -> None:
        result = scanner.scan("echo 'b = 2' | tee -a /tmp/x.py; python3 /tmp/x.py")
        assert (texts(result), paths(result)) == (["b = 2\n"], ["/tmp/x.py"])

    def test_a_later_write_replaces_an_earlier_one(self, scanner: BashScanner) -> None:
        command = "echo 'old' > /tmp/x.py; echo 'new' > /tmp/x.py; python3 /tmp/x.py"
        assert texts(scanner.scan(command)) == ["new\n"]

    def test_a_run_before_the_write_sees_only_the_file_on_disk(self, scanner: BashScanner) -> None:
        result = scanner.scan("python3 /tmp/x.py; echo 'a = 1' > /tmp/x.py")
        assert (texts(result), paths(result)) == ([], ["/tmp/x.py"])

    def test_relative_names_follow_cd(self, scanner: BashScanner) -> None:
        command = "cd /tmp && echo 'a = 1' > x.py && python3 /tmp/x.py"
        assert texts(scanner.scan(command, cwd="/work")) == ["a = 1\n"]

    def test_the_same_file_name_in_another_folder_is_scanned_too(
        self, scanner: BashScanner
    ) -> None:
        command = "echo 'a = 1' > /tmp/x.py; cd /work && python3 x.py"
        result = scanner.scan(command, cwd="/home")
        assert texts(result) == ["a = 1\n"]
        assert paths(result) == ["/work/x.py"]

    def test_a_script_with_an_unknown_path_may_be_any_written_text(
        self, scanner: BashScanner
    ) -> None:
        command = "f=$(mktemp)\ncat > $f <<EOF\nimport scriptapp\nEOF\npython3 $f"
        assert texts(scanner.scan(command)) == ["import scriptapp\n"]

    def test_unknown_script_paths_collect_every_known_written_text(
        self, scanner: BashScanner
    ) -> None:
        command = "echo 'a = 1' > /tmp/a.py; echo 'b = 2' > /tmp/b.py; python3 $WHICH"
        assert sorted(texts(scanner.scan(command))) == ["a = 1\n", "b = 2\n"]

    def test_writes_to_devices_are_not_files_to_run(self, scanner: BashScanner) -> None:
        assert scanner.scan("echo hi > /dev/null; python3 /dev/null").scripts == (
            ScriptRef("python", 1, path="/dev/null"),
        )

    def test_output_of_other_programs_is_unknown(self, scanner: BashScanner) -> None:
        command = "curl -s example.org > /tmp/x.py; python3 /tmp/x.py"
        assert (texts(scanner.scan(command)), paths(scanner.scan(command))) == ([], ["/tmp/x.py"])

    def test_cat_of_files_is_not_a_known_text(self, scanner: BashScanner) -> None:
        result = scanner.scan("cat a.py > /tmp/x.py; python3 /tmp/x.py")
        assert texts(result) == []
        assert paths(result) == ["/tmp/x.py"]

    def test_stderr_redirects_are_not_writes_of_the_text(self, scanner: BashScanner) -> None:
        result = scanner.scan("echo 'a = 1' 2> /tmp/x.py; python3 /tmp/x.py")
        assert texts(result) == []


class TestNestedShells:
    def test_programs_inside_a_command_string(self, scanner: BashScanner) -> None:
        result = scanner.scan("echo hi\nbash -c \"python3 -c 'print(1)'\"")
        assert result.scripts == (ScriptRef("python", 2, text="print(1)"),)

    def test_a_here_document_run_by_a_shell(self, scanner: BashScanner) -> None:
        result = scanner.scan("bash <<'EOF'\npython3 -c 'print(1)'\nEOF")
        assert texts(result) == ["print(1)"]

    def test_a_piped_script_run_by_a_shell(self, scanner: BashScanner) -> None:
        assert rules(scanner.scan("echo 'pkill resolve' | sh")) == ["G10"]

    def test_a_shell_script_written_and_run(self, scanner: BashScanner) -> None:
        command = "echo 'pkill resolve' > /tmp/stop.sh && bash /tmp/stop.sh"
        assert rules(scanner.scan(command)) == ["G10"]

    def test_source_of_a_written_file(self, scanner: BashScanner) -> None:
        for source in ("source", "."):
            command = f"echo 'killall resolve' > /tmp/s.sh; {source} /tmp/s.sh"
            assert rules(scanner.scan(command)) == ["G10"]

    def test_eval_of_literal_text(self, scanner: BashScanner) -> None:
        assert rules(scanner.scan("eval pkill resolve")) == ["G10"]

    def test_eval_of_unknown_text_is_not_read(self, scanner: BashScanner) -> None:
        assert scanner.scan('eval "$CMD"').findings == ()

    def test_a_command_string_that_is_unknown_is_not_read(self, scanner: BashScanner) -> None:
        assert scanner.scan('bash -c "$CMD"').findings == ()

    def test_sh_scripts_on_disk_are_not_followed(self, scanner: BashScanner) -> None:
        assert scanner.scan("bash stop.sh").findings == ()

    def test_the_nesting_limit_fails_closed(self, scanner: BashScanner) -> None:
        command = "echo done"
        for _ in range(MAX_SHELL_DEPTH + 1):
            command = "bash -c " + "'" + command.replace("'", "'\\''") + "'"
        with pytest.raises(ScanError, match="nested too deeply"):
            scanner.scan(command)

    def test_nesting_just_inside_the_limit_is_read(self, scanner: BashScanner) -> None:
        command = "pkill resolve"
        for _ in range(MAX_SHELL_DEPTH):
            command = "bash -c '" + command.replace("'", "'\\''") + "'"
        assert rules(scanner.scan(command)) == ["G10"]


class TestFailures:
    @pytest.mark.parametrize(
        "command", ["echo 'open", 'pkill "resolve', "pkill $(resolve", "cat <<", "pkill resolve >"]
    )
    def test_commands_that_cannot_be_read_fail_closed(
        self, scanner: BashScanner, command: str
    ) -> None:
        with pytest.raises(ScanError):
            scanner.scan(command)

    def test_a_non_string_is_a_type_error(self, scanner: BashScanner) -> None:
        with pytest.raises(TypeError, match="must be str"):
            scanner.scan(None)  # type: ignore[arg-type]

    def test_an_empty_command_has_nothing_to_report(self, scanner: BashScanner) -> None:
        result = scanner.scan("")
        assert (result.findings, result.scripts, result.relevant) == ((), (), False)


class TestResultShape:
    def test_relevance_follows_findings_and_scripts(self, scanner: BashScanner) -> None:
        assert scanner.scan("pkill resolve").relevant
        assert scanner.scan("python3 run.py").relevant
        assert not scanner.scan("ls -la").relevant

    def test_findings_are_in_source_order(self, scanner: BashScanner) -> None:
        result = scanner.scan("/opt/resolve/bin/resolve -activate\npkill resolve")
        assert [(f.line, f.rule) for f in result.findings] == [(1, "G11"), (1, "G12"), (2, "G10")]

    def test_a_repeated_finding_is_reported_once(self, scanner: BashScanner) -> None:
        assert rules(scanner.scan("bash -c 'pkill resolve; pkill resolve'")) == ["G10"]

    def test_the_same_program_twice_is_listed_once(self, scanner: BashScanner) -> None:
        assert len(scanner.scan("python3 run.py; python3 run.py").scripts) == 1

    def test_the_decision_of_a_result_comes_from_its_findings(self, scanner: BashScanner) -> None:
        # ScanResult.decision is shared logic: deny beats ask.
        from dvrkit.guard_types import ScanResult

        mixed = scanner.scan("/opt/resolve/bin/resolve -activate")
        assert ScanResult(findings=mixed.findings).decision == "deny"
        launch = scanner.scan("/opt/resolve/bin/resolve")
        assert ScanResult(findings=launch.findings).decision == "ask"
