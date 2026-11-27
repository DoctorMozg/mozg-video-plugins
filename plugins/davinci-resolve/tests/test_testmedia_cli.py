"""dvr-testmedia: the arguments it takes, what it prints and the exit status it ends with."""

from __future__ import annotations

import io
import json
import logging
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from dvrkit import testmedia_cli
from dvrkit.testmedia_cli import LINE_WIDTH, PROG, build_parser, main
from dvrkit.testmedia_dataset import DatasetRecipe
from dvrkit.testmedia_kinds import (
    KINDS,
    ClipError,
    ClipKind,
    Scale,
    kind_named,
    kind_names,
    plan_clip,
)
from dvrkit.testmedia_maker import ClipMismatchError
from dvrkit.testmedia_registry import DATASETS, dataset_names
from testmedia_cli_docs import CLIP_BYTES, DIGEST, MISMATCH, Fakes, Outcome, refusal

SHORT_DIGEST = DIGEST[:12]
UNKNOWN_KIND = "unknown clip kind 'nope'; the kinds are: " + ", ".join(kind_names())
USAGE_MISTAKES = {
    "nothing": [],
    "a command that does not exist": ["nope"],
    "a clip without a kind": ["clip", "--out", "a.mp4"],
    "a clip without --out": ["clip", "drift"],
    "an --out without a value": ["clip", "drift", "--out"],
    "a scale that does not exist": ["clip", "drift", "--out", "a.mp4", "--scale", "medium"],
    "a length that is no number": ["clip", "drift", "--out", "a.mp4", "--seconds", "abc"],
    "a dataset without a name": ["dataset", "--out", "d"],
    "a dataset without --out": ["dataset", "ai-batch"],
    "a length for a dataset": ["dataset", "ai-batch", "--out", "d", "--seconds", "3"],
    "a sheet without a folder": ["sheet", "--out", "s.png"],
    "a sheet without --out": ["sheet", "d"],
    "an option before the command": ["--json", "list"],
    "an argument the list does not take": ["list", "extra"],
}


@pytest.fixture
def fakes() -> Fakes:
    return Fakes.fresh()


@pytest.fixture
def recorded_logging(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Stands in for the logging set-up, so that a test does not reconfigure the real one."""
    calls: list[bool] = []
    monkeypatch.setattr(testmedia_cli, "configure_logging", calls.append)
    return calls


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return tmp_path / "a.mp4"


def messages(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage() for record in caplog.records if record.name == "dvrkit.testmedia_cli"
    ]


class TestList:
    def test_it_ends_with_status_zero_and_makes_nothing(self, fakes: Fakes) -> None:
        outcome = fakes.run(["list"])

        assert (outcome.code, outcome.err) == (0, "")
        assert fakes.untouched

    @pytest.mark.parametrize("kind", KINDS, ids=lambda kind: kind.name)
    def test_every_kind_is_listed_with_what_it_tests(self, fakes: Fakes, kind: ClipKind) -> None:
        text = " ".join(fakes.run(["list"]).out.split())
        caption = " ".join(plan_clip(kind).caption.split())

        assert f"{kind.name} {caption}" in text

    @pytest.mark.parametrize("recipe", DATASETS, ids=lambda recipe: recipe.name)
    def test_every_dataset_is_listed_with_its_summary(
        self, fakes: Fakes, recipe: DatasetRecipe
    ) -> None:
        text = " ".join(fakes.run(["list"]).out.split())

        assert f"{recipe.name} {' '.join(recipe.summary.split())}" in text

    def test_the_kinds_come_first_and_the_datasets_after_them(self, fakes: Fakes) -> None:
        lines = fakes.run(["list"]).out.splitlines()

        assert lines[0] == "clip kinds (dvr-testmedia clip KIND --out FILE):"
        assert lines.index("datasets (dvr-testmedia dataset NAME --out DIR):") > len(KINDS)

    def test_the_lines_fill_a_hundred_columns_and_no_more(self, fakes: Fakes) -> None:
        widest = max(len(line) for line in fakes.run(["list"]).out.splitlines())

        assert 95 <= widest <= 100

    def test_a_hyphenated_word_is_not_split_between_two_lines(
        self, fakes: Fakes, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Seven columns short of the edge: room for "well-" but not for "well-known".
        filler = LINE_WIDTH - (max(len(name) for name in [*kind_names(), "stub"]) + 4) - 7
        stub = SimpleNamespace(name="stub", summary="w" * filler + " well-known tail")
        monkeypatch.setattr(testmedia_cli, "DATASETS", (stub,))

        lines = fakes.run(["list"]).out.splitlines()

        assert lines[-2].endswith("w" * filler)
        assert lines[-1].strip() == "well-known tail"

    def test_a_dataset_name_longer_than_every_kind_moves_the_column_of_all_the_rows(
        self, fakes: Fakes, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        name = "a-dataset-named-longer-than-any-kind"
        monkeypatch.setattr(
            testmedia_cli, "DATASETS", (SimpleNamespace(name=name, summary="Short."),)
        )
        column = len(name) + 4

        lines = fakes.run(["list"]).out.splitlines()

        rows = [line for line in lines if line.startswith("  ") and line[2] != " "]
        assert len(rows) == len(KINDS) + 1
        assert all(line[column - 1] == " " and line[column] != " " for line in rows)

    def test_the_text_ends_with_one_line_break(self, fakes: Fakes) -> None:
        out = fakes.run(["list"]).out

        assert out.endswith("\n")
        assert not out.endswith("\n\n")

    def test_the_descriptions_start_in_one_column_and_a_long_one_goes_on_under_it(
        self, fakes: Fakes
    ) -> None:
        lines = fakes.run(["list"]).out.splitlines()[1:]
        column = max(len(name) for name in [*kind_names(), *dataset_names()]) + 4
        rows = [line for line in lines if line.startswith("  ") and line[2] != " "]
        continued = [line for line in lines if line.startswith(" " * column)]

        assert len(rows) == len(KINDS) + len(DATASETS)
        assert all(line[column - 1] == " " and line[column] != " " for line in rows)
        assert continued
        assert all(line[column] != " " for line in continued)

    def test_the_json_names_the_kinds_and_the_datasets_in_the_order_of_the_registry(
        self, fakes: Fakes
    ) -> None:
        document = fakes.run(["list", "--json"]).document()

        assert list(document) == ["ok", "kinds", "datasets"]
        assert document["ok"] is True
        assert [row["name"] for row in document["kinds"]] == list(kind_names())
        assert [row["name"] for row in document["datasets"]] == list(dataset_names())

    def test_a_kind_in_the_json_has_a_title_and_what_it_tests(self, fakes: Fakes) -> None:
        rows = fakes.run(["list", "--json"]).document()["kinds"]

        assert rows == [
            {"name": kind.name, "title": kind.title, "tests": plan_clip(kind).caption}
            for kind in KINDS
        ]

    def test_a_dataset_in_the_json_has_its_summary(self, fakes: Fakes) -> None:
        rows = fakes.run(["list", "--json"]).document()["datasets"]

        assert rows == [{"name": recipe.name, "summary": recipe.summary} for recipe in DATASETS]

    def test_the_json_is_one_document_that_ends_with_a_newline(self, fakes: Fakes) -> None:
        out = fakes.run(["list", "--json"]).out

        assert out.endswith("}\n")
        assert out.count("\n}") == 1


class TestClip:
    @pytest.mark.parametrize(
        ("kind", "extra", "expected"),
        [
            ("drift", [], plan_clip(kind_named("drift"), "full")),
            ("drift", ["--scale", "small"], plan_clip(kind_named("drift"), "small")),
            ("hevc-10bit", ["--scale", "full"], plan_clip(kind_named("hevc-10bit"), "full")),
            (
                "silent",
                ["--scale", "small", "--seconds", "2.5"],
                plan_clip(kind_named("silent"), "small", 2.5),
            ),
            ("damaged", ["--seconds", "8"], plan_clip(kind_named("damaged"), "full", 8)),
        ],
        ids=["default", "small", "full by name", "small and 2.5 s", "full and 8 s"],
    )
    def test_the_clip_is_planned_from_the_kind_the_scale_and_the_length(
        self, fakes: Fakes, target: Path, kind: str, extra: list[str], expected: object
    ) -> None:
        fakes.run(["clip", kind, "--out", str(target), *extra])

        assert [plan for plan, _ in fakes.clips.calls] == [expected]

    def test_without_a_scale_it_is_full_size_and_as_long_as_that_scale_says(
        self, fakes: Fakes, target: Path
    ) -> None:
        fakes.run(["clip", "drift", "--out", str(target)])

        plan = fakes.clips.calls[0][0]
        assert (plan.scale, plan.seconds) == (Scale.FULL, Scale.FULL.default_seconds)

    def test_the_target_is_the_path_of_out_made_absolute(
        self, fakes: Fakes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(tmp_path)

        fakes.run(["clip", "drift", "--out", "a.mp4"])

        assert [path for _, path in fakes.clips.calls] == [tmp_path / "a.mp4"]

    def test_it_says_what_it_made_and_where(self, fakes: Fakes, target: Path) -> None:
        outcome = fakes.run(["clip", "drift", "--out", str(target), "--scale", "small"])

        assert outcome == Outcome(
            0,
            f"made drift (small) at {target}: {CLIP_BYTES} bytes, sha256 {SHORT_DIGEST}\n",
            "",
        )

    def test_the_json_has_the_path_the_size_the_hash_and_the_claims(
        self, fakes: Fakes, target: Path
    ) -> None:
        document = fakes.run(["clip", "drift", "--out", str(target), "--json"]).document()

        assert list(document) == ["ok", "kind", "scale", "path", "size", "sha256", "claims"]
        assert [document[key] for key in list(document)[:-1]] == [
            True,
            "drift",
            "full",
            str(target),
            CLIP_BYTES,
            DIGEST,
        ]

    @pytest.mark.parametrize("scale", ["full", "small"])
    def test_the_scale_it_was_made_at_is_named_in_the_text_and_the_json(
        self, fakes: Fakes, target: Path, scale: str
    ) -> None:
        argv = ["clip", "drift", "--out", str(target), "--scale", scale]

        text = fakes.run(argv).out
        document = fakes.run([*argv, "--json"]).document()

        assert text.startswith(f"made drift ({scale}) at ")
        assert document["scale"] == scale

    @pytest.mark.parametrize("kind", KINDS, ids=lambda kind: kind.name)
    def test_the_claims_in_the_json_are_the_ones_the_kind_makes(
        self, fakes: Fakes, target: Path, kind: ClipKind
    ) -> None:
        document = fakes.run(["clip", kind.name, "--out", str(target), "--json"]).document()

        claims = plan_clip(kind).expected().as_mapping()
        assert document["claims"] == json.loads(json.dumps(claims))

    def test_an_unknown_kind_ends_with_status_two_and_lists_the_known_ones(
        self, fakes: Fakes, target: Path
    ) -> None:
        outcome = fakes.run(["clip", "nope", "--out", str(target)])

        assert outcome == refusal(UNKNOWN_KIND)
        assert fakes.untouched

    @pytest.mark.parametrize(
        "name", ["Drift", "drift ", " drift", "../drift", "drift/", "/drift", "dri*", ""]
    )
    def test_a_kind_is_found_by_its_exact_name_only(
        self, fakes: Fakes, target: Path, name: str
    ) -> None:
        outcome = fakes.run(["clip", name, "--out", str(target)])

        assert (outcome.code, outcome.out) == (2, "")
        assert outcome.err.startswith(f"{PROG}: ")
        assert fakes.untouched

    @pytest.mark.parametrize(
        ("seconds", "reason"),
        [
            ("0", "seconds must be a positive number, got 0.0"),
            ("-1", "seconds must be a positive number, got -1.0"),
            ("nan", "seconds must be a positive number, got nan"),
            ("inf", "seconds must be a positive number, got inf"),
            ("0.1", "seconds must be between 0.5 and 120, got 0.1"),
            ("121", "seconds must be between 0.5 and 120, got 121"),
        ],
    )
    def test_a_length_the_maker_cannot_use_is_refused_before_anything_is_made(
        self, fakes: Fakes, target: Path, seconds: str, reason: str
    ) -> None:
        outcome = fakes.run(["clip", "drift", "--out", str(target), "--seconds", seconds])

        assert outcome == refusal(reason)
        assert fakes.untouched

    @pytest.mark.parametrize("flags", [[], ["--json"]], ids=["text", "json"])
    @pytest.mark.parametrize(
        "error",
        [
            ClipError("refusing to overwrite /work/a.mp4"),
            ValueError("the target must be a path"),
            OSError("No space left on device"),
        ],
        ids=["clip error", "value error", "os error"],
    )
    def test_a_clip_that_could_not_be_made_ends_with_status_two_and_says_why(
        self, fakes: Fakes, target: Path, error: Exception, flags: list[str]
    ) -> None:
        fakes.clips.error = error

        outcome = fakes.run(["clip", "drift", "--out", str(target), *flags])

        assert outcome == refusal(str(error))

    def test_a_file_that_breaks_the_claims_of_its_kind_ends_with_status_one(
        self, fakes: Fakes, target: Path
    ) -> None:
        fakes.clips.error = ClipMismatchError(MISMATCH)

        outcome = fakes.run(["clip", "drift", "--out", str(target)])

        assert outcome == Outcome(1, "", f"{PROG}: {MISMATCH}\n")

    def test_with_json_a_mismatch_is_also_a_document_on_standard_output(
        self, fakes: Fakes, target: Path
    ) -> None:
        fakes.clips.error = ClipMismatchError(MISMATCH)

        outcome = fakes.run(["clip", "drift", "--out", str(target), "--json"])

        assert (outcome.code, outcome.document()) == (1, {"ok": False, "error": MISMATCH})
        assert outcome.err == f"{PROG}: {MISMATCH}\n"

    @pytest.mark.parametrize(
        "error",
        [RuntimeError("boom"), TypeError("wrong type"), AttributeError("no such attribute")],
        ids=["runtime", "type", "attribute"],
    )
    def test_a_bug_is_not_hidden_behind_a_refusal(
        self, fakes: Fakes, target: Path, error: Exception
    ) -> None:
        fakes.clips.error = error

        with pytest.raises(type(error), match=re.escape(str(error))):
            fakes.run(["clip", "drift", "--out", str(target)])


class TestArguments:
    @pytest.mark.parametrize("argv", USAGE_MISTAKES.values(), ids=USAGE_MISTAKES.keys())
    def test_a_mistake_in_the_arguments_ends_with_status_two_and_the_usage(
        self, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args(argv)

        shown = capsys.readouterr()
        assert stop.value.code == 2
        assert shown.out == ""
        assert shown.err.startswith(f"usage: {PROG} ")

    def test_the_command_is_required(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args([])

        assert "the following arguments are required: command" in capsys.readouterr().err

    def test_a_scale_that_does_not_exist_is_refused_with_the_known_ones(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["dataset", "ai-batch", "--out", "d", "--scale", "medium"])

        assert "invalid choice: 'medium' (choose from 'full', 'small')" in capsys.readouterr().err

    def test_an_argument_that_is_not_known_is_named(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit):
            build_parser().parse_args(["dataset", "ai-batch", "--out", "d", "--seconds", "3"])

        assert "unrecognized arguments: --seconds 3" in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("command", "options"),
        [
            ("list", ("--json", "-v")),
            ("clip", ("--out", "--scale", "--seconds", "--json", "-v")),
            ("dataset", ("--out", "--scale", "--json", "-v")),
            ("sheet", ("--out", "--json", "-v")),
        ],
    )
    def test_the_help_of_a_command_ends_with_status_zero_and_names_its_options(
        self,
        command: str,
        options: tuple[str, ...],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setenv("COLUMNS", "1000")
        with pytest.raises(SystemExit) as stop:
            build_parser().parse_args([command, "--help"])

        shown = capsys.readouterr()
        text = " ".join(shown.out.split())
        assert (stop.value.code, shown.err) == (0, "")
        assert text.startswith(f"usage: {PROG} {command} ")
        assert all(option in text for option in options)

    def test_the_help_names_the_exit_statuses(self) -> None:
        text = " ".join(build_parser().format_help().split())

        assert (
            "Exit status: 0 done, 1 a made file breaks the claims of its kind, "
            "2 the command could not run." in text
        )

    def test_the_options_may_come_before_or_after_the_name(
        self, fakes: Fakes, target: Path
    ) -> None:
        before = fakes.run(["clip", "--out", str(target), "--scale", "small", "--json", "drift"])
        after = fakes.run(["clip", "drift", "--out", str(target), "--scale", "small", "--json"])

        assert before == after

    @pytest.mark.parametrize(
        ("argv", "verbose"),
        [
            (["list"], False),
            (["-v", "list"], True),
            (["--verbose", "list"], True),
            (["list", "-v"], True),
            (["list", "--verbose"], True),
            (["-v", "list", "-v"], True),
        ],
    )
    def test_verbose_is_read_from_either_side_of_the_command(
        self, argv: list[str], verbose: bool
    ) -> None:
        assert build_parser().parse_args(argv).verbose is verbose


class TestLogging:
    def test_a_run_logs_which_command_it_runs(
        self, fakes: Fakes, target: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        with caplog.at_level(logging.INFO, logger="dvrkit.testmedia_cli"):
            fakes.run(["clip", "drift", "--out", str(target)])

        assert messages(caplog) == ["running clip"]

    def test_a_refusal_is_logged_as_a_warning_with_the_reason(
        self, fakes: Fakes, target: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        fakes.clips.error = ClipError("refusing to overwrite /work/a.mp4")

        with caplog.at_level(logging.INFO, logger="dvrkit.testmedia_cli"):
            fakes.run(["clip", "drift", "--out", str(target)])

        assert messages(caplog) == [
            "running clip",
            "clip could not run: refusing to overwrite /work/a.mp4",
        ]
        assert caplog.records[-1].levelno == logging.WARNING

    def test_a_mismatch_is_logged_as_a_warning_with_the_differences(
        self, fakes: Fakes, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        fakes.datasets.error = ClipMismatchError(MISMATCH)

        with caplog.at_level(logging.INFO, logger="dvrkit.testmedia_cli"):
            fakes.run(["dataset", "ai-batch", "--out", str(tmp_path / "set")])

        assert messages(caplog) == [
            "running dataset",
            f"dataset made a file that breaks its claims: {MISMATCH}",
        ]
        assert caplog.records[-1].levelno == logging.WARNING


class TestMain:
    def test_it_runs_the_command_and_returns_its_exit_status(
        self,
        fakes: Fakes,
        recorded_logging: list[bool],
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(["sheet", str(tmp_path), "--out", str(tmp_path / "s.png")], fakes.workshop)

        shown = capsys.readouterr()
        assert (code, shown.err) == (0, "")
        assert shown.out.startswith(f"drew {tmp_path / 's.png'}: 784x392")

    def test_a_refusal_goes_to_standard_error_and_makes_it_return_two(
        self,
        fakes: Fakes,
        recorded_logging: list[bool],
        target: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(["clip", "nope", "--out", str(target)], fakes.workshop)

        shown = capsys.readouterr()
        assert (code, shown.out) == (2, "")
        assert shown.err == f"{PROG}: {UNKNOWN_KIND}\n"

    def test_a_mismatch_makes_it_return_one(
        self,
        fakes: Fakes,
        recorded_logging: list[bool],
        target: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        fakes.clips.error = ClipMismatchError(MISMATCH)

        assert main(["clip", "drift", "--out", str(target)], fakes.workshop) == 1
        assert capsys.readouterr().err == f"{PROG}: {MISMATCH}\n"

    def test_the_arguments_default_to_the_command_line(
        self,
        fakes: Fakes,
        recorded_logging: list[bool],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr(sys, "argv", [PROG, "list", "--json"])

        assert main(workshop=fakes.workshop) == 0
        assert capsys.readouterr().out.startswith('{\n  "ok": true,')

    @pytest.mark.parametrize(
        ("argv", "verbose"),
        [
            (["list"], False),
            (["-v", "list"], True),
            (["list", "--verbose"], True),
            (["--verbose", "list", "-v"], True),
        ],
    )
    def test_logging_is_chatty_only_when_asked_to_be(
        self,
        fakes: Fakes,
        recorded_logging: list[bool],
        argv: list[str],
        verbose: bool,
    ) -> None:
        main(argv, fakes.workshop)

        assert recorded_logging == [verbose]

    def test_a_usage_mistake_exits_before_anything_is_set_up(
        self, fakes: Fakes, recorded_logging: list[bool]
    ) -> None:
        with pytest.raises(SystemExit) as stop:
            main(["clip"], fakes.workshop)

        assert stop.value.code == 2
        assert recorded_logging == []
        assert fakes.untouched

    def test_a_path_the_stream_cannot_encode_is_shown_escaped_and_the_run_still_ends_well(
        self,
        fakes: Fakes,
        recorded_logging: list[bool],
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="ascii")
        monkeypatch.setattr(sys, "stdout", stream)

        code = main(["clip", "drift", "--out", str(tmp_path / "ü.mp4")], fakes.workshop)

        stream.flush()
        assert code == 0
        assert (
            raw.getvalue().decode("ascii").startswith(f"made drift (full) at {tmp_path}/\\xfc.mp4")
        )

    def test_a_standard_output_that_is_no_text_wrapper_gets_the_text_as_it_is(
        self,
        fakes: Fakes,
        recorded_logging: list[bool],
        target: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        stream = io.StringIO()
        monkeypatch.setattr(sys, "stdout", stream)

        code = main(["clip", "drift", "--out", str(target)], fakes.workshop)

        assert code == 0
        assert stream.getvalue().startswith(f"made drift (full) at {target}")
