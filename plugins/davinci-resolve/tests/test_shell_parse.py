"""Shell parser: words and quoting, expansions, pipelines, redirections, heredocs and nesting."""

from __future__ import annotations

import pytest
from dvrkit.guard_types import ScanError
from dvrkit.shell_parse import (
    MAX_DEPTH,
    MAX_TEXT,
    SimpleCommand,
    is_assignment,
    parse_shell,
    unquote,
)

ENV = {"HOME": "/home/user", "ROOT": "/work/project"}


def commands(text: str, env: dict[str, str] | None = None) -> list[SimpleCommand]:
    return list(parse_shell(text, ENV if env is None else env).commands)


def words(text: str) -> list[str]:
    """Word texts of the single command in `text`."""
    (command,) = commands(text)
    return [word.text for word in command.words]


def all_words(text: str) -> list[list[str]]:
    return [[word.text for word in command.words] for command in commands(text)]


def named(text: str, name: str) -> SimpleCommand:
    """The single command in `text` whose first word is `name`."""
    (match,) = [c for c in commands(text) if c.words and c.words[0].text == name]
    return match


class TestWordsAndQuoting:
    def test_plain_words(self) -> None:
        assert words("python3 script.py --flag") == ["python3", "script.py", "--flag"]

    def test_adjacent_pieces_form_one_word(self) -> None:
        assert words("echo a\"b c\"'d e'f") == ["echo", "ab cd ef"]

    def test_an_empty_quoted_word_is_a_word(self) -> None:
        assert words("python3 -c ''") == ["python3", "-c", ""]

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (r"echo a\ b", ["echo", "a b"]),
            (r"echo \"x\"", ["echo", '"x"']),
            ('echo "a \\" b"', ["echo", 'a " b']),
            ('echo "a \\n b"', ["echo", "a \\n b"]),
            ("echo 'a \\ b'", ["echo", "a \\ b"]),
            ('echo "tab\there"', ["echo", "tab\there"]),
        ],
    )
    def test_escapes(self, text: str, expected: list[str]) -> None:
        assert words(text) == expected

    def test_a_backslash_newline_joins_lines(self) -> None:
        assert words("ls \\\n  -la") == ["ls", "-la"]

    def test_a_comment_runs_to_the_end_of_the_line(self) -> None:
        assert all_words("echo hi # not this\nls") == [["echo", "hi"], ["ls"]]

    def test_a_hash_inside_a_word_is_text(self) -> None:
        assert words("echo a#b '# not a comment'") == ["echo", "a#b", "# not a comment"]

    def test_the_raw_text_keeps_the_quotes(self) -> None:
        (command,) = commands("echo 'a b'")
        assert command.words[1].raw == "'a b'"

    def test_windows_line_endings_are_whitespace(self) -> None:
        assert all_words("echo a\r\necho b\r\n") == [["echo", "a"], ["echo", "b"]]

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (r"echo $'a\tb'", ["echo", "a\tb"]),
            (r"echo $'\x41\101B'", ["echo", "AAB"]),
            (r"echo $'it\'s'", ["echo", "it's"]),
            (r"echo $'bell\a'", ["echo", "bell\a"]),
        ],
    )
    def test_ansi_c_quoting(self, text: str, expected: list[str]) -> None:
        assert words(text) == expected


class TestExpansions:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("python3 $ROOT/run.py", ["python3", "/work/project/run.py"]),
            ('python3 "${ROOT}/run.py"', ["python3", "/work/project/run.py"]),
            ("ls ~/Videos", ["ls", "/home/user/Videos"]),
            ("cd ~", ["cd", "/home/user"]),
        ],
    )
    def test_known_values_are_filled_in(self, text: str, expected: list[str]) -> None:
        (command,) = commands(text)
        assert [w.text for w in command.words] == expected
        assert not any(w.dynamic for w in command.words)

    @pytest.mark.parametrize(
        "text",
        [
            "python3 $UNKNOWN/run.py",
            "python3 ${UNKNOWN:-x}/run.py",
            "python3 $1",
            "python3 $@",
            "python3 $$",
            "python3 *.py",
            "python3 run?.py",
            "python3 [ab].py",
            "python3 ~other/run.py",
            "python3 $((1 + 2))",
            "python3 $(date)",
            "python3 `date`",
            "python3 <(ls)",
        ],
    )
    def test_unknown_values_make_the_word_dynamic(self, text: str) -> None:
        (command, *_) = commands(text)
        assert command.words[1].dynamic

    def test_tilde_without_home_is_dynamic(self) -> None:
        (command,) = commands("ls ~/x", env={})
        assert command.words[1].dynamic

    def test_single_quotes_block_expansion(self) -> None:
        (command,) = commands("echo '$ROOT' \"$ROOT\"")
        assert [w.text for w in command.words] == ["echo", "$ROOT", "/work/project"]
        assert not command.words[1].dynamic

    def test_a_lone_dollar_is_text(self) -> None:
        assert words("echo $ cost$") == ["echo", "$", "cost$"]

    def test_dynamic_substitution_words_keep_their_source(self) -> None:
        (command, *_) = commands("kill $(pidof resolve)")
        assert command.words[1].raw == "$(pidof resolve)"


class TestAssignments:
    def test_a_literal_assignment_feeds_later_words(self) -> None:
        assert all_words("D=/data; python3 $D/a.py") == [["D=/data"], ["python3", "/data/a.py"]]

    def test_export_and_declare_count(self) -> None:
        assert all_words("export D=/data\ndeclare -r E=/e\nls $D $E")[-1] == ["ls", "/data", "/e"]

    def test_append_extends_the_value(self) -> None:
        assert all_words("D=/a; D+=/b; ls $D")[-1] == ["ls", "/a/b"]

    def test_a_prefix_assignment_lasts_for_one_command(self) -> None:
        after = commands("D=/data ls; ls $D")[1]
        assert after.words[1].dynamic

    def test_a_dynamic_assignment_forgets_the_value(self) -> None:
        assert named("D=/a; D=$(pwd); ls $D", "ls").words[1].dynamic

    def test_a_later_assignment_replaces_the_earlier_one(self) -> None:
        assert all_words("D=/a; D=/b; ls $D")[-1] == ["ls", "/b"]

    def test_values_do_not_leak_out_of_a_substitution(self) -> None:
        assert named("echo $(D=/inner); ls $D", "ls").words[1].dynamic

    @pytest.mark.parametrize(
        ("text", "expected"),
        [("A=1", True), ("A_b2+=x", True), ("1A=x", False), ("A", False), ("=x", False)],
    )
    def test_is_assignment(self, text: str, expected: bool) -> None:
        (command,) = commands(text, env={})
        assert is_assignment(command.words[0]) is expected


class TestPipelinesAndSeparators:
    @pytest.mark.parametrize("separator", [";", "&&", "||", "&", "\n"])
    def test_separators_start_a_new_pipeline(self, separator: str) -> None:
        first, second = commands(f"echo a {separator} echo b")
        assert first.pipeline != second.pipeline
        assert (first.stage, second.stage) == (0, 0)

    @pytest.mark.parametrize("pipe", ["|", "|&"])
    def test_a_pipe_adds_a_stage_to_the_same_pipeline(self, pipe: str) -> None:
        first, second, third = commands(f"a {pipe} b {pipe} c")
        assert {first.pipeline, second.pipeline, third.pipeline} == {first.pipeline}
        assert (first.stage, second.stage, third.stage) == (0, 1, 2)

    def test_a_line_break_after_a_pipe_continues_the_pipeline(self) -> None:
        first, second = commands("pgrep resolve |\n  xargs kill")
        assert (first.pipeline, first.stage) == (second.pipeline, 0)
        assert second.stage == 1

    def test_parentheses_group_commands_without_hiding_them(self) -> None:
        assert all_words("(cd /tmp && ls); { echo x; }") == [
            ["cd", "/tmp"],
            ["ls"],
            ["{", "echo", "x"],
            ["}"],
        ]

    def test_case_style_patterns_do_not_break_parsing(self) -> None:
        assert all_words("case $x in a) echo 1;; esac")[1] == ["echo", "1"]

    def test_double_semicolons_and_empty_commands_are_harmless(self) -> None:
        assert all_words(";; ; echo a ;;") == [["echo", "a"]]

    def test_each_command_carries_its_first_line(self) -> None:
        first, second, third = commands("echo a\n\necho b ; echo c")
        assert (first.line, second.line, third.line) == (1, 3, 3)


class TestRedirections:
    @pytest.mark.parametrize(
        ("text", "operator", "target"),
        [
            ("echo > out", ">", "out"),
            ("echo >> out", ">>", "out"),
            ("cat < in", "<", "in"),
            ("echo >| out", ">|", "out"),
            ("echo &> out", "&>", "out"),
            ("echo &>> out", "&>>", "out"),
            ("cat <> file", "<>", "file"),
            ("echo>out", ">", "out"),
        ],
    )
    def test_operators_and_targets(self, text: str, operator: str, target: str) -> None:
        (command,) = commands(text)
        (redirect,) = command.redirects
        assert (redirect.operator, redirect.target.text) == (operator, target)

    def test_redirection_words_are_not_command_words(self) -> None:
        assert words("python3 x.py > out.txt 2>&1") == ["python3", "x.py"]

    def test_a_file_descriptor_prefix_belongs_to_the_redirect(self) -> None:
        (command,) = commands("cmd 2>err 1>out 2>&1")
        assert [(r.fd, r.operator, r.target.text) for r in command.redirects] == [
            ("2", ">", "err"),
            ("1", ">", "out"),
            ("2", ">&", "1"),
        ]

    def test_a_number_before_a_space_is_an_argument(self) -> None:
        assert words("echo 2 > out") == ["echo", "2"]

    def test_redirects_may_come_first(self) -> None:
        (command,) = commands("> out echo hi")
        assert [w.text for w in command.words] == ["echo", "hi"]
        assert command.redirects[0].target.text == "out"

    def test_a_redirect_only_command_is_kept(self) -> None:
        (command,) = commands("> out")
        assert (command.words, command.redirects[0].target.text) == ((), "out")

    @pytest.mark.parametrize("text", ["echo >", "echo > ;", "echo > > x", "cat <<"])
    def test_a_redirect_without_a_target_is_an_error(self, text: str) -> None:
        with pytest.raises(ScanError, match="no target"):
            parse_shell(text)


class TestHeredocs:
    def test_the_body_runs_to_the_delimiter(self) -> None:
        first, second = commands("python3 - <<'PY'\nimport os\nprint(1)\nPY\necho done")
        assert first.redirects[0].body == "import os\nprint(1)\n"
        assert [w.text for w in second.words] == ["echo", "done"]

    @pytest.mark.parametrize("delimiter", ["EOF", "'EOF'", '"EOF"', "\\EOF"])
    def test_delimiter_quoting_is_removed(self, delimiter: str) -> None:
        (command,) = commands(f"cat <<{delimiter}\nbody\nEOF\n")
        assert (command.redirects[0].target.text, command.redirects[0].body) == ("EOF", "body\n")

    def test_the_body_is_literal_text(self) -> None:
        (command,) = commands("cat <<EOF\n$HOME `date` $(id)\nEOF\n")
        assert command.redirects[0].body == "$HOME `date` $(id)\n"

    def test_a_dash_strips_leading_tabs(self) -> None:
        (command,) = commands("cat <<-EOF\n\tindented\n\t\tmore\n\tEOF\n")
        assert command.redirects[0].body == "indented\nmore\n"

    def test_without_a_dash_tabs_stay_and_the_delimiter_must_match_exactly(self) -> None:
        (command,) = commands("cat <<EOF\n\tEOF\n EOF\nEOF\n")
        assert command.redirects[0].body == "\tEOF\n EOF\n"

    def test_the_body_may_follow_a_list_operator_on_the_first_line(self) -> None:
        first, second = commands("cat > x.py <<EOF && python3 x.py\nprint(1)\nEOF\n")
        assert first.redirects[1].body == "print(1)\n"
        assert [w.text for w in second.words] == ["python3", "x.py"]

    def test_two_heredocs_on_one_line_are_read_in_order(self) -> None:
        (command,) = commands("cat <<A <<B\none\nA\ntwo\nB\n")
        assert [r.body for r in command.redirects] == ["one\n", "two\n"]

    def test_an_unterminated_body_runs_to_the_end(self) -> None:
        (command,) = commands("cat <<EOF\nline one\nline two")
        assert command.redirects[0].body == "line one\nline two\n"

    def test_an_empty_body(self) -> None:
        (command,) = commands("cat <<EOF\nEOF\n")
        assert command.redirects[0].body == ""

    def test_carriage_returns_do_not_hide_the_delimiter(self) -> None:
        first, second = commands("cat <<EOF\r\nbody\r\nEOF\r\necho next\r\n")
        assert first.redirects[0].body == "body\n"
        assert second.words[0].text == "echo"

    def test_a_here_string_is_the_word_with_a_newline(self) -> None:
        (command,) = commands("python3 <<< 'print(1)'")
        assert (command.redirects[0].operator, command.redirects[0].body) == ("<<<", "print(1)\n")

    def test_lines_after_a_heredoc_are_counted(self) -> None:
        _, second = commands("cat <<EOF\na\nb\nEOF\necho x")
        assert second.line == 5


class TestNesting:
    def test_substitution_commands_follow_the_main_commands_one_level_deeper(self) -> None:
        main, inner = commands("kill $(pidof resolve)")
        assert (main.depth, inner.depth) == (0, 1)
        assert [w.text for w in inner.words] == ["pidof", "resolve"]

    def test_backticks_nest_too(self) -> None:
        _, inner = commands("echo `pkill resolve`")
        assert (inner.depth, inner.words[0].text) == (1, "pkill")

    def test_substitutions_nest_inside_double_quotes_and_each_other(self) -> None:
        main, one, two = commands('echo "$(echo "x $(date)")"')
        assert (main.depth, one.depth, two.depth) == (0, 1, 2)
        assert two.words[0].text == "date"

    def test_process_substitution_runs_its_commands(self) -> None:
        main, inner = commands("diff <(ls a) >(cat)")[0], commands("diff <(ls a)")[1]
        assert inner.words[0].text == "ls"
        assert main.words[0].text == "diff"

    def test_quotes_and_parentheses_inside_a_substitution_do_not_end_it(self) -> None:
        _, inner = commands("echo $(echo ')' \"(\" 'a)b')")
        assert [w.text for w in inner.words] == ["echo", ")", "(", "a)b"]

    def test_arithmetic_is_not_run_as_a_command(self) -> None:
        assert len(commands("echo $((1 + (2 * 3)))")) == 1

    def test_commands_in_a_substitution_get_their_own_pipelines(self) -> None:
        main, inner = commands("echo $(a | b)")[0], commands("echo $(a | b)")[1]
        assert main.pipeline != inner.pipeline

    def test_lines_inside_and_after_a_multiline_substitution_stay_absolute(self) -> None:
        text = "echo $(\n  date\n)\nls"
        lines = [named(text, name).line for name in ("echo", "date", "ls")]
        assert lines == [1, 2, 4]

    def test_nesting_beyond_the_limit_is_an_error(self) -> None:
        text = "echo " + "$(" * (MAX_DEPTH + 2) + "date" + ")" * (MAX_DEPTH + 2)
        with pytest.raises(ScanError, match="nested too deeply"):
            parse_shell(text)

    def test_nesting_at_the_limit_still_parses(self) -> None:
        text = "echo " + "$(" * MAX_DEPTH + "date" + ")" * MAX_DEPTH
        assert commands(text)[-1].words[0].text == "date"


class TestUnquote:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("plain", "plain"),
            ("'a b'", "a b"),
            ('"a b"', "a b"),
            ('"kill $(pidof resolve)"', "kill $(pidof resolve)"),
            ('"kill ${PID} $OTHER"', "kill ${PID} $OTHER"),
            ('"kill `pidof resolve`"', "kill `pidof resolve`"),
            ("'kill $(pidof resolve)'", "kill $(pidof resolve)"),
            ('"say \\"hi\\""', 'say "hi"'),
            ('"cost \\$5"', "cost $5"),
            (r"a\ b", "a b"),
            ("$'a\\tb'", "a\tb"),
            ("\"a\"'b'c", "abc"),
            ('$"text $X"', "text $X"),
            ('"echo $(echo \\"nested\\") done"', 'echo $(echo \\"nested\\") done'),
            ("$(echo 'a b') tail", "$(echo 'a b') tail"),
            ("$((1 + 2))", "$((1 + 2))"),
            ("price$", "price$"),
            ("$1 $@", "$1 $@"),
        ],
    )
    def test_quotes_go_and_expansions_stay(self, raw: str, expected: str) -> None:
        assert unquote(raw) == expected

    def test_the_result_parses_as_the_inner_shell_would_see_it(self) -> None:
        inner = unquote('"kill -9 $(pidof resolve)"')
        main, nested = parse_shell(inner, ENV).commands
        assert [w.text for w in main.words][:2] == ["kill", "-9"]
        assert [w.text for w in nested.words] == ["pidof", "resolve"]

    @pytest.mark.parametrize("raw", ["'open", '"open', "$(open", "`open", "${open"])
    def test_unterminated_quotes_are_errors(self, raw: str) -> None:
        with pytest.raises(ScanError):
            unquote(raw)

    def test_a_non_string_is_a_type_error(self) -> None:
        with pytest.raises(TypeError, match="must be str"):
            unquote(b"x")  # type: ignore[arg-type]


class TestErrors:
    @pytest.mark.parametrize(
        ("text", "message"),
        [
            ("echo 'open", "unterminated single quote"),
            ('echo "open', "unterminated double quote"),
            ("echo $(open", "unterminated command substitution"),
            ("echo `open", "unterminated backtick"),
            ("echo ${open", r"unterminated \$\{"),
            ("echo $'open", "unterminated"),
            ('echo $(echo "open)', "unterminated"),
        ],
    )
    def test_unterminated_constructs_are_errors(self, text: str, message: str) -> None:
        with pytest.raises(ScanError, match=message):
            parse_shell(text)

    def test_text_over_the_limit_is_an_error(self) -> None:
        with pytest.raises(ScanError, match="longer than"):
            parse_shell("a" * (MAX_TEXT + 1))

    def test_bytes_are_a_type_error(self) -> None:
        with pytest.raises(TypeError, match="must be str"):
            parse_shell(b"ls")  # type: ignore[arg-type]

    def test_empty_and_blank_text_has_no_commands(self) -> None:
        assert [commands(text) for text in ("", "   \n\t\n", "# only a comment")] == [[], [], []]

    def test_pathologically_deep_quoting_fails_closed_instead_of_crashing(self) -> None:
        text = "echo " + '"$(' * 400 + "x" + ')"' * 400
        with pytest.raises(ScanError):
            parse_shell(text)
