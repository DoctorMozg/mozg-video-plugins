"""The pin script as a program: helpers, report, command line, and the launcher."""

from __future__ import annotations

import io
import json
import os
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

import pytest
from fal_model_docs import document, model_entry
from fal_schema_docs import (
    BODY_ONE,
    FIRST,
    SECOND,
    VALID_BODY_ONE,
    VALID_BODY_TWO,
    FakeTransport,
    index_of,
)
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_SETUP, EXIT_USAGE
from falkit.config import MODELS_PATH, PLUGIN_ROOT, SCHEMAS_DIR
from falkit.models import Models
from falkit.schemas_http import FetchError, HttpsTransport
from falkit.schemas_index import INDEX_NAME
from falkit.schemas_pin import (
    PinOutcome,
    SchemaPinner,
    build_parser,
    main,
    replace_file,
    report_text,
    selected_endpoints,
    write_new,
)

WriteFile = Callable[[str, bytes | str], Path]


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "data" / "schemas"


@pytest.fixture
def transport() -> FakeTransport:
    return FakeTransport({FIRST: VALID_BODY_ONE, SECOND: VALID_BODY_TWO})


class TestFileHelpers:
    def test_a_new_file_is_created(self, tmp_path: Path) -> None:
        write_new(tmp_path / "a.json", b"data")

        assert (tmp_path / "a.json").read_bytes() == b"data"

    def test_a_name_that_is_taken_is_refused_and_the_content_kept(self, tmp_path: Path) -> None:
        (tmp_path / "a.json").write_bytes(b"old")

        with pytest.raises(FileExistsError):
            write_new(tmp_path / "a.json", b"new")

        assert (tmp_path / "a.json").read_bytes() == b"old"

    def test_a_dangling_link_counts_as_taken(self, tmp_path: Path) -> None:
        (tmp_path / "a.json").symlink_to(tmp_path / "nowhere")

        with pytest.raises(FileExistsError):
            write_new(tmp_path / "a.json", b"new")

        assert not (tmp_path / "nowhere").exists()

    def test_a_replacement_swaps_the_content_and_leaves_no_part_file(self, tmp_path: Path) -> None:
        (tmp_path / "a.json").write_bytes(b"old")

        replace_file(tmp_path / "a.json", b"new")

        assert (tmp_path / "a.json").read_bytes() == b"new"
        assert sorted(path.name for path in tmp_path.iterdir()) == ["a.json"]

    def test_a_replacement_creates_a_file_that_is_not_there(self, tmp_path: Path) -> None:
        replace_file(tmp_path / "a.json", b"new")

        assert (tmp_path / "a.json").read_bytes() == b"new"

    def test_an_earlier_part_file_is_overwritten(self, tmp_path: Path) -> None:
        (tmp_path / "a.json.part").write_bytes(b"half of a crashed write")

        replace_file(tmp_path / "a.json", b"new")

        assert sorted(path.name for path in tmp_path.iterdir()) == ["a.json"]

    def test_a_failed_replacement_removes_its_part_file_and_keeps_the_target(
        self, tmp_path: Path
    ) -> None:
        target = tmp_path / "a.json"
        target.mkdir()

        with pytest.raises(IsADirectoryError):
            replace_file(target, b"new")

        assert sorted(path.name for path in tmp_path.iterdir()) == ["a.json"]
        assert target.is_dir()


class TestReport:
    def outcomes(self) -> list[PinOutcome]:
        return [
            PinOutcome("a/new", "new", "10 bytes, sha256 abc"),
            PinOutcome("b/kept", "kept", "pinned on 2026-10-24"),
            PinOutcome("c/failed", "failed", "HTTP 404"),
        ]

    def test_each_endpoint_has_a_line_with_its_status_and_detail(self) -> None:
        lines = report_text(self.outcomes()).splitlines()

        assert lines[:3] == [
            "new       a/new  10 bytes, sha256 abc",
            "kept      b/kept  pinned on 2026-10-24",
            "failed    c/failed  HTTP 404",
        ]

    def test_the_last_line_counts_every_status_in_a_fixed_order(self) -> None:
        last = report_text(self.outcomes()).splitlines()[-1]

        assert last == "3 endpoints: 1 new, 1 kept, 0 unchanged, 0 changed, 1 failed"

    def test_one_endpoint_is_not_plural(self) -> None:
        assert report_text(self.outcomes()[:1]).splitlines()[-1].startswith("1 endpoint: 1 new")

    def test_the_text_ends_with_a_newline(self) -> None:
        assert report_text(self.outcomes()).endswith("\n")

    def test_an_endpoint_is_folded_to_one_printable_line(self) -> None:
        text = report_text([PinOutcome("a/b\nINJECT\x1b[31m", "new", "x")])

        assert text.splitlines()[0] == "new       a/b INJECT?[31m  x"

    def test_the_statuses_come_in_the_order_the_summary_uses(self) -> None:
        from falkit.schemas_pin import STATUSES

        assert STATUSES == ("new", "kept", "unchanged", "changed", "failed")


class TestSelectedEndpoints:
    KNOWN = ("a/one", "b/two", "c/three")

    def test_none_asked_for_means_all_in_the_known_order(self) -> None:
        assert selected_endpoints([], self.KNOWN) == self.KNOWN

    def test_the_ones_asked_for_keep_the_order_asked(self) -> None:
        assert selected_endpoints(["c/three", "a/one"], self.KNOWN) == ("c/three", "a/one")

    def test_a_repeat_counts_once(self) -> None:
        assert selected_endpoints(["a/one", "a/one", "b/two"], self.KNOWN) == ("a/one", "b/two")

    def test_an_endpoint_the_price_data_lacks_is_refused_by_name(self) -> None:
        with pytest.raises(ValueError, match="not an endpoint of the price data: 'x/y', 'z/w'"):
            selected_endpoints(["a/one", "x/y", "z/w"], self.KNOWN)

    def test_an_empty_known_list_gives_an_empty_choice(self) -> None:
        assert selected_endpoints([], ()) == ()


def models_file(tmp_path: Path, endpoints: dict[str, bool] | None = None) -> Path:
    table = (
        {FIRST: {"sync_ok": True}, SECOND: {"sync_ok": False}}
        if endpoints is None
        else {endpoint: {"sync_ok": flag} for endpoint, flag in endpoints.items()}
    )
    path = tmp_path / "models.json"
    path.write_text(json.dumps(document(models={"toy": model_entry(endpoints=table)})))
    return path


class Run:
    def __init__(self, code: int, out: str, err: str) -> None:
        self.code, self.out, self.err = code, out, err


@pytest.fixture
def run(tmp_path: Path, folder: Path) -> Callable[..., Run]:
    def go(*argv: str, transport: FakeTransport | None = None, models: Path | None = None) -> Run:
        out, err = io.StringIO(), io.StringIO()
        chosen = models if models is not None else models_file(tmp_path)
        code = main(
            ["--models", str(chosen), "--dir", str(folder), *argv],
            transport=transport if transport is not None else FakeTransport({}),
            out=out,
            err=err,
        )
        return Run(code, out.getvalue(), err.getvalue())

    return go


class TestMain:
    def test_every_endpoint_of_the_price_data_is_pinned_and_reported(
        self, run: Callable[..., Run], transport: FakeTransport, folder: Path
    ) -> None:
        result = run(transport=transport)

        assert result.code == EXIT_OK
        assert result.err == ""
        assert (
            result.out.splitlines()[-1]
            == "2 endpoints: 2 new, 0 kept, 0 unchanged, 0 changed, 0 failed"
        )
        assert list(index_of(folder)) == [FIRST, SECOND]

    def test_the_second_run_keeps_everything(
        self, run: Callable[..., Run], transport: FakeTransport
    ) -> None:
        run(transport=transport)
        transport.requested.clear()

        result = run(transport=transport)

        assert result.code == EXIT_OK
        assert result.out.splitlines()[-1].startswith("2 endpoints: 0 new, 2 kept")
        assert transport.requested == []

    def test_refresh_fetches_again(self, run: Callable[..., Run], transport: FakeTransport) -> None:
        run(transport=transport)
        transport.requested.clear()

        result = run("--refresh", transport=transport)

        assert result.out.splitlines()[-1].startswith("2 endpoints: 0 new, 0 kept, 2 unchanged")
        assert len(transport.requested) == 2

    def test_only_limits_the_run_to_the_endpoints_named(
        self, run: Callable[..., Run], transport: FakeTransport, folder: Path
    ) -> None:
        result = run("--only", SECOND, transport=transport)

        assert result.out.splitlines()[-1].startswith("1 endpoint: 1 new")
        assert list(index_of(folder)) == [SECOND]

    def test_an_endpoint_the_price_data_lacks_is_a_usage_error_before_any_fetch(
        self, run: Callable[..., Run], transport: FakeTransport, folder: Path
    ) -> None:
        result = run("--only", "no/such", transport=transport)

        assert result.code == EXIT_USAGE
        assert result.err == "pin_schemas: not an endpoint of the price data: 'no/such'\n"
        assert result.out == ""
        assert transport.requested == []
        assert not folder.exists()

    def test_an_endpoint_id_the_pin_cannot_spell_stops_the_run_at_the_price_data(
        self, run: Callable[..., Run], transport: FakeTransport, tmp_path: Path, folder: Path
    ) -> None:
        models = models_file(tmp_path, {"vendor/model_x": True})

        result = run(transport=transport, models=models)

        assert result.code == EXIT_SETUP
        assert "vendor/model_x: is not a usable endpoint id" in result.err
        assert transport.requested == []
        assert not folder.exists()

    def test_a_refusal_of_the_pin_itself_is_a_usage_error_and_no_traceback(
        self, run: Callable[..., Run], transport: FakeTransport, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(*args: object, **kwargs: object) -> NoReturn:
            raise ValueError("endpoint must be an id like vendor/model/name, got 'a_b'")

        monkeypatch.setattr(SchemaPinner, "pin", refuse)

        result = run(transport=transport)

        assert result.code == EXIT_USAGE
        assert result.err == (
            "pin_schemas: endpoint must be an id like vendor/model/name, got 'a_b'\n"
        )
        assert result.out == ""

    def test_a_failed_endpoint_makes_exit_one_and_is_counted_on_stderr(
        self, run: Callable[..., Run], folder: Path
    ) -> None:
        transport = FakeTransport({FIRST: VALID_BODY_ONE, SECOND: FetchError("HTTP 500")})

        result = run(transport=transport)

        assert result.code == EXIT_FAILED
        assert result.err == "pin_schemas: 1 of 2 endpoints were not pinned\n"
        assert "failed    vendor/model/edit  HTTP 500" in result.out
        assert list(index_of(folder)) == [FIRST]

    def test_the_document_of_another_endpoint_is_not_pinned(
        self, run: Callable[..., Run], folder: Path
    ) -> None:
        transport = FakeTransport({FIRST: VALID_BODY_ONE, SECOND: VALID_BODY_ONE})

        result = run(transport=transport)

        assert result.code == EXIT_FAILED
        assert (
            "failed    vendor/model/edit  the document is for 'vendor/model', "
            "not for 'vendor/model/edit'"
        ) in result.out
        assert list(index_of(folder)) == [FIRST]

    def test_an_answer_that_is_no_queue_document_is_not_pinned(
        self, run: Callable[..., Run], folder: Path
    ) -> None:
        transport = FakeTransport({FIRST: BODY_ONE, SECOND: VALID_BODY_TWO})

        result = run(transport=transport)

        assert result.code == EXIT_FAILED
        assert "failed    vendor/model  the document has no info > x-fal-metadata" in result.out
        assert list(index_of(folder)) == [SECOND]

    def test_a_missing_price_data_file_is_a_setup_problem(
        self, run: Callable[..., Run], tmp_path: Path
    ) -> None:
        result = run(models=tmp_path / "absent.json")

        assert result.code == EXIT_SETUP
        assert "price data not found" in result.err

    def test_a_damaged_price_data_file_is_a_setup_problem(
        self, run: Callable[..., Run], make_file: WriteFile
    ) -> None:
        result = run(models=make_file("bad.json", "{"))

        assert result.code == EXIT_SETUP
        assert "price data" in result.err

    def test_a_damaged_index_is_a_setup_problem(
        self, run: Callable[..., Run], transport: FakeTransport, folder: Path
    ) -> None:
        folder.mkdir(parents=True)
        (folder / INDEX_NAME).write_text("{")

        result = run(transport=transport)

        assert result.code == EXIT_SETUP
        assert "schema index" in result.err
        assert transport.requested == []

    def test_a_folder_that_cannot_be_made_is_a_setup_problem(
        self, run: Callable[..., Run], transport: FakeTransport, tmp_path: Path
    ) -> None:
        blocker = tmp_path / "blocker"
        blocker.write_text("a file in the way")

        result = main(
            ["--models", str(models_file(tmp_path)), "--dir", str(blocker / "schemas")],
            transport=transport,
            out=io.StringIO(),
            err=io.StringIO(),
        )

        assert result == EXIT_SETUP

    def test_an_unknown_option_is_a_usage_error(
        self, transport: FakeTransport, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            main(["--nope"], transport=transport)

        assert caught.value.code == EXIT_USAGE
        assert "unrecognized arguments: --nope" in capsys.readouterr().err

    def test_the_real_transport_is_used_when_none_is_given(
        self, tmp_path: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        made: list[FakeTransport] = []

        def build() -> FakeTransport:
            made.append(FakeTransport({FIRST: VALID_BODY_ONE, SECOND: VALID_BODY_TWO}))
            return made[0]

        monkeypatch.setattr("falkit.schemas_pin.HttpsTransport", build)

        code = main(
            ["--models", str(models_file(tmp_path)), "--dir", str(folder)],
            out=io.StringIO(),
            err=io.StringIO(),
        )

        assert code == EXIT_OK
        assert len(made) == 1
        assert len(made[0].requested) == 2

    def test_the_transport_that_is_built_by_default_is_the_https_one(self) -> None:
        assert HttpsTransport.__module__ == "falkit.schemas_http"

    def test_the_streams_default_to_the_process_streams(
        self,
        tmp_path: Path,
        folder: Path,
        transport: FakeTransport,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        code = main(
            ["--models", str(models_file(tmp_path)), "--dir", str(folder)], transport=transport
        )

        assert code == EXIT_OK
        assert "2 endpoints: 2 new" in capsys.readouterr().out

    def test_the_arguments_default_to_the_command_line_of_the_process(
        self, tmp_path: Path, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sys, "argv", ["pin_schemas", "--models", str(tmp_path / "absent.json")])

        assert main(transport=FakeTransport({}), out=io.StringIO(), err=io.StringIO()) == EXIT_SETUP

    @pytest.mark.parametrize(("flags", "verbose"), [(["-v"], True), ([], False)])
    def test_verbose_switches_on_the_detailed_log(
        self,
        run: Callable[..., Run],
        transport: FakeTransport,
        monkeypatch: pytest.MonkeyPatch,
        flags: list[str],
        verbose: bool,
    ) -> None:
        asked: list[bool] = []
        monkeypatch.setattr("falkit.schemas_pin.configure_logging", asked.append)

        result = run(*flags, transport=transport)

        assert (result.code, asked) == (EXIT_OK, [verbose])


class TestParser:
    def test_the_defaults_are_the_shipped_places(self) -> None:
        args = build_parser().parse_args([])

        assert (args.dir, args.models) == (SCHEMAS_DIR, MODELS_PATH)
        assert (args.refresh, args.only, args.verbose) == (False, [], False)

    def test_only_can_be_given_more_than_once(self) -> None:
        args = build_parser().parse_args(["--only", "a/b", "--only", "c/d", "--refresh"])

        assert (args.only, args.refresh) == (["a/b", "c/d"], True)

    def test_the_program_name_is_the_script_name(self) -> None:
        assert build_parser().prog == "pin_schemas"

    def test_the_shipped_price_data_names_the_endpoints_the_script_would_pin(self) -> None:
        assert len(Models.load().endpoints()) == 59


SCRIPT = PLUGIN_ROOT / "scripts" / "pin_schemas.py"


def launch(*argv: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    """Runs the script as a person does, isolated from the environment, in a folder of its own."""
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *argv],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=tmp_path,
        env={"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)},
        check=False,
    )


class TestLauncher:
    def test_the_script_is_executable_and_starts_with_a_shebang(self) -> None:
        assert SCRIPT.stat().st_mode & stat.S_IXUSR
        assert SCRIPT.read_text().startswith("#!/usr/bin/env python3\n")

    def test_help_works_without_the_network(self, tmp_path: Path) -> None:
        result = launch("--help", tmp_path=tmp_path)

        assert result.returncode == EXIT_OK
        assert "--refresh" in result.stdout
        assert "usage: pin_schemas" in result.stdout

    def test_an_endpoint_the_price_data_lacks_ends_with_a_usage_error_and_no_fetch(
        self, tmp_path: Path
    ) -> None:
        result = launch(
            "--only", "no/such-endpoint", "--dir", str(tmp_path / "out"), tmp_path=tmp_path
        )

        assert result.returncode == EXIT_USAGE
        assert "not an endpoint of the price data: 'no/such-endpoint'" in result.stderr
        assert not (tmp_path / "out").exists()

    def test_an_unknown_option_ends_with_a_usage_error(self, tmp_path: Path) -> None:
        assert launch("--nope", tmp_path=tmp_path).returncode == EXIT_USAGE
