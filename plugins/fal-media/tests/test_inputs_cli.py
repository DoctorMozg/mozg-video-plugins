"""The `falkit schema` command run through the real parser: output, notices and exit codes."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

import pytest
from fal_inputs_docs import (
    DAY,
    PRICED,
    MemorySource,
    shipped_catalog,
    shipped_schema,
    toy_for,
)
from falkit.cli import default_commands, main
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from falkit.config import STALE_AFTER_DAYS
from falkit.inputs_catalog import SchemaCatalog
from falkit.inputs_cli import SchemaCommand
from falkit.inputs_table import schema_table, stale_notice
from falkit.inputs_template import request_template, template_text
from falkit.models import ModelDataError, ModelKind, Models
from falkit.schemas_index import SchemaDataError

ENDPOINT = "fal-ai/nano-banana-pro"
MODELS = Models.load()
KIND = MODELS.model_for(ENDPOINT).kind


@dataclass(frozen=True)
class Ran:
    code: int
    out: str
    err: str


def run(
    capsys: pytest.CaptureFixture[str],
    *argv: str,
    catalog: Callable[[], SchemaCatalog] = shipped_catalog,
) -> Ran:
    code = main(["schema", *argv], commands=(SchemaCommand(catalog),))
    captured = capsys.readouterr()
    return Ran(code, captured.out, captured.err)


def at_age(days: int) -> Callable[[], SchemaCatalog]:
    """A catalog of the shipped data counted as if the pins were that many days old."""
    return lambda: shipped_catalog(lambda: DAY + timedelta(days=days))


def never() -> SchemaCatalog:
    raise AssertionError("the data files must not be read for this run")


def broken(error: Exception) -> Callable[[], SchemaCatalog]:
    def factory() -> SchemaCatalog:
        raise error

    return factory


def synthetic(*, priced: dict[str, ModelKind], pinned: list[str]) -> Callable[[], SchemaCatalog]:
    return lambda: SchemaCatalog(priced, MemorySource([toy_for(endpoint) for endpoint in pinned]))


class TestTable:
    def test_the_fields_of_the_endpoint_are_printed_as_a_table(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ran = run(capsys, ENDPOINT)

        assert ran == Ran(EXIT_OK, schema_table(shipped_schema(ENDPOINT), KIND), "")

    def test_the_heading_comes_first_and_names_the_kind_of_request(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        first = run(capsys, ENDPOINT).out.splitlines()[0]

        assert first == f"{ENDPOINT}  (image; schema pinned {DAY.isoformat()}, 0 days old)"

    @pytest.mark.parametrize("endpoint", PRICED)
    def test_every_priced_endpoint_can_be_shown(
        self, capsys: pytest.CaptureFixture[str], endpoint: str
    ) -> None:
        ran = run(capsys, endpoint)

        assert (ran.code, ran.err) == (EXIT_OK, "")
        assert ran.out.startswith(f"{endpoint}  ({MODELS.model_for(endpoint).kind}; schema pinned ")


class TestTemplate:
    def test_a_request_of_the_contract_is_printed_as_json_and_nothing_else(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ran = run(capsys, ENDPOINT, "--template")
        expected = template_text(request_template(shipped_schema(ENDPOINT), KIND))

        assert ran == Ran(EXIT_OK, expected, "")
        assert json.loads(ran.out)["endpoint"] == ENDPOINT

    def test_the_option_may_come_before_the_endpoint(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        before = run(capsys, "--template", ENDPOINT)
        after = run(capsys, ENDPOINT, "--template")

        assert before == after

    @pytest.mark.parametrize("endpoint", [e for e in PRICED if MODELS.model_for(e).kind != "mesh"])
    def test_every_priced_endpoint_has_a_template_of_the_kind_its_price_rule_gives(
        self, capsys: pytest.CaptureFixture[str], endpoint: str
    ) -> None:
        ran = run(capsys, endpoint, "--template")
        request = json.loads(ran.out)

        assert (ran.code, ran.err) == (EXIT_OK, "")
        assert (request["endpoint"], request["kind"]) == (endpoint, MODELS.model_for(endpoint).kind)

    def test_a_mesh_endpoint_has_no_template_because_a_plan_cannot_request_it(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ran = run(capsys, "tripo3d/p2/image-to-3d", "--template")

        assert (ran.code, ran.out) == (EXIT_USAGE, "")
        assert "tripo3d/p2/image-to-3d makes mesh, which a plan cannot request" in ran.err


class TestOldSchema:
    def test_a_schema_past_the_limit_is_warned_about_on_stderr_and_still_shown(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ran = run(capsys, ENDPOINT, catalog=at_age(STALE_AFTER_DAYS + 1))

        assert ran.code == EXIT_OK
        assert ran.err.startswith(f"falkit: warning: the schema of {ENDPOINT} was pinned on ")
        assert ran.out.startswith(f"{ENDPOINT}  (image; schema pinned")

    def test_the_warning_is_the_one_the_table_module_words(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        age = STALE_AFTER_DAYS + 5
        ran = run(capsys, ENDPOINT, catalog=at_age(age))
        old = shipped_catalog(lambda: DAY + timedelta(days=age)).describe(ENDPOINT).schema

        assert ran.err == stale_notice(old)

    def test_a_template_of_an_old_schema_keeps_stdout_pure_json(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ran = run(capsys, ENDPOINT, "--template", catalog=at_age(STALE_AFTER_DAYS + 1))

        assert json.loads(ran.out)["endpoint"] == ENDPOINT
        assert "falkit: warning" in ran.err

    @pytest.mark.parametrize("days", [0, 1, STALE_AFTER_DAYS])
    def test_a_schema_up_to_the_limit_is_not_warned_about(
        self, capsys: pytest.CaptureFixture[str], days: int
    ) -> None:
        assert run(capsys, ENDPOINT, catalog=at_age(days)).err == ""


class TestRefusals:
    def test_an_unknown_endpoint_ends_with_1_and_names_the_endpoints_that_have_both(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ran = run(capsys, "vendor/ghost")

        assert (ran.code, ran.out) == (EXIT_FAILED, "")
        assert ran.err.startswith("falkit: 'vendor/ghost' has no pinned schema and no price rule;")
        assert all(endpoint in ran.err for endpoint in PRICED)
        assert ran.err.count("\n") == 1

    def test_a_priced_endpoint_without_a_schema_is_told_apart(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        factory = synthetic(priced={"vendor/a": "image", "vendor/b": "image"}, pinned=["vendor/a"])
        ran = run(capsys, "vendor/b", catalog=factory)

        assert ran.code == EXIT_FAILED
        assert ran.err == (
            "falkit: 'vendor/b' has no pinned schema; the endpoints that have both are vendor/a\n"
        )

    def test_a_pinned_endpoint_without_a_price_rule_is_told_apart(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        factory = synthetic(priced={"vendor/a": "image"}, pinned=["vendor/a", "vendor/b"])
        ran = run(capsys, "vendor/b", catalog=factory)

        assert ran.code == EXIT_FAILED
        assert ran.err == (
            "falkit: 'vendor/b' has no price rule; the endpoints that have both are vendor/a\n"
        )

    @pytest.mark.parametrize("endpoint", ["", "bad id", "/x", "vendor/", "a b/c"])
    def test_something_that_is_no_endpoint_id_is_a_usage_error_and_reads_no_file(
        self, capsys: pytest.CaptureFixture[str], endpoint: str
    ) -> None:
        ran = run(capsys, endpoint, catalog=never)

        assert (ran.code, ran.out) == (EXIT_USAGE, "")
        assert ran.err.startswith("falkit: endpoint must be an id like vendor/model/name, got ")

    def test_a_broken_data_file_ends_with_1_and_says_which(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        failure = SchemaDataError("the pinned file x.json cannot be read")
        ran = run(capsys, ENDPOINT, catalog=broken(failure))

        assert ran == Ran(EXIT_FAILED, "", "falkit: the pinned file x.json cannot be read\n")

    def test_broken_price_data_ends_with_1_and_says_which(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        ran = run(capsys, ENDPOINT, catalog=broken(ModelDataError("the file has no models")))

        assert ran == Ran(EXIT_FAILED, "", "falkit: the file has no models\n")


class TestArguments:
    def test_the_endpoint_is_required(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as exit_info:
            run(capsys)

        assert exit_info.value.code == EXIT_USAGE
        assert "ENDPOINT" in capsys.readouterr().err

    def test_an_option_the_command_does_not_have_is_refused(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as exit_info:
            run(capsys, ENDPOINT, "--json")

        assert exit_info.value.code == EXIT_USAGE

    def test_the_command_is_named_schema_and_says_what_it_does(self) -> None:
        command = SchemaCommand(never)

        assert command.name == "schema"
        assert "input fields" in command.summary

    def test_help_describes_the_endpoint_and_the_template_option(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as exit_info:
            run(capsys, "--help")

        shown = capsys.readouterr().out
        assert exit_info.value.code == EXIT_OK
        assert "ENDPOINT" in shown
        assert "--template" in shown


class TestBesideOtherCommands:
    def test_it_runs_among_the_commands_falkit_ships(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main(["schema", ENDPOINT, "--template"], commands=default_commands())

        assert code == EXIT_OK
        assert json.loads(capsys.readouterr().out)["endpoint"] == ENDPOINT


class TestDefaultData:
    def test_without_an_injected_catalog_it_reads_the_data_the_plugin_ships(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main(["schema", ENDPOINT], commands=(SchemaCommand(),))

        assert code == EXIT_OK
        assert capsys.readouterr().out.startswith(f"{ENDPOINT}  (image; schema pinned ")
