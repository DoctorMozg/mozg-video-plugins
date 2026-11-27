"""The estimate command: what it prints for a request and for a plan, and how each run ends."""

from __future__ import annotations

import io
import json
import logging
import math
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

import pytest
from fal_contract_docs import as_list, as_object, example_files, load_example
from fal_fetch_docs import audio_stream, probe_document, probed, video_stream
from fal_live_docs import save_price
from fal_media_check_docs import ProbeByName
from fal_plan_cli_docs import Counting as CountingFactory
from fal_plan_cli_docs import plan_command
from fal_plan_cli_docs import run as run_plan
from fal_plan_schema_docs import MemorySchemas, object_schema, text_field
from fal_upload_records_docs import VIDEO_URL, a_tail, an_upload
from falkit import cli
from falkit.cli import build_parser, execute, main
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_USAGE
from falkit.config import STALE_AFTER_DAYS
from falkit.estimate import Estimate, Estimator
from falkit.estimate_cli import EstimateCommand, load_estimator
from falkit.estimate_core import NoLengths, ReferenceLengths
from falkit.inputs_catalog import SchemaSource
from falkit.ledger import Ledger
from falkit.models import Models
from falkit.price_compare import LivePrices
from falkit.schemas_index import SchemaDataError
from falkit.seen_prices import SavedPrices
from falkit.seen_store import SeenStore
from falkit.upload_records import UploadRecords

Json = dict[str, object]
MakeFile = Callable[[str, bytes | str], Path]

CLIP = "bytedance/seedance-2.5/text-to-video"
H3_TEXT = "minimax/h3-max/text-to-video"
REFERENCE = "bytedance/seedance-2.5/reference-to-video"
VOICE = "fal-ai/elevenlabs/tts/eleven-v3"
TODAY = date(2026, 10, 24)
FOUR_SECONDS = '{"duration": "4"}'
ACCENTED = "caf\N{LATIN SMALL LETTER E WITH ACUTE}"


class Result(NamedTuple):
    status: int
    out: str
    err: str


class Counting:
    """An estimator factory that remembers how often the price data was asked for."""

    def __init__(self, estimator: Estimator) -> None:
        self.estimator = estimator
        self.calls = 0

    def __call__(self) -> Estimator:
        self.calls += 1
        return self.estimator


class Breaking(Estimator):
    """An estimator with a bug: it fails with an error that is not a missing price."""

    def __init__(self) -> None:
        pass

    @property
    def models(self) -> Models:
        return Models.load()

    @property
    def lengths(self) -> ReferenceLengths:
        return NoLengths()

    def with_lengths(self, lengths: ReferenceLengths) -> Estimator:
        return self

    def estimate(self, endpoint: str, payload: Mapping[str, object]) -> Estimate:
        raise ZeroDivisionError("a bug in pricing")


def logged(caplog: pytest.LogCaptureFixture, name: str) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.name == name]


def run(command: EstimateCommand, *argv: str) -> Result:
    args = build_parser([command]).parse_args(["estimate", *argv])
    out, err = io.StringIO(), io.StringIO()
    status = execute(command, args, out, err)
    return Result(status, out.getvalue(), err.getvalue())


@pytest.fixture(scope="module")
def shipped() -> Models:
    return Models.load()


@pytest.fixture
def factory(shipped: Models) -> Counting:
    return Counting(Estimator(shipped, lambda: TODAY))


@pytest.fixture
def command(factory: Counting) -> EstimateCommand:
    return EstimateCommand(factory)


@pytest.fixture
def late_command(shipped: Models) -> EstimateCommand:
    day = TODAY + timedelta(days=STALE_AFTER_DAYS + 1)
    return EstimateCommand(lambda: Estimator(shipped, lambda: day))


def plan_with(*requests: Json, **changes: object) -> Json:
    body: Json = {"contract_version": "0.1.0", "plan_id": "p", "project": "x"}
    return body | {"requests": list(requests)} | changes


def clip_schemas(**fields: object) -> MemorySchemas:
    """The pinned schema of the clip endpoint, which takes a duration, a prompt and `fields`."""
    return MemorySchemas({CLIP: object_schema({"duration": {}, "prompt": text_field(), **fields})})


def damaged_schemas() -> SchemaSource:
    raise SchemaDataError("the schema index is damaged")


def clip(request_id: str = "clip", **payload: object) -> Json:
    return {
        "id": request_id,
        "kind": "video",
        "endpoint": CLIP,
        "input": {"duration": "4"} | payload,
    }


class TestOneRequest:
    def test_it_prints_the_working_and_both_prices(self, command: EstimateCommand) -> None:
        result = run(command, "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert result == Result(
            EXIT_OK,
            "bytedance/seedance-2.5/text-to-video\n"
            "  resolution 720p (not given)\n"
            "  4 s x $0.473 per second (720p) = $1.892\n"
            "  expected $1.892, worst case $1.9866\n"
            "  price: https://fal.ai/models/bytedance/seedance-2.5/text-to-video/llms.txt, "
            "read 2026-10-24\n",
            "",
        )

    def test_no_input_at_all_is_the_request_with_every_default(
        self, command: EstimateCommand
    ) -> None:
        result = run(command, "--endpoint", CLIP)

        assert result.status == EXIT_OK
        assert "30 s x $0.473 per second (720p) = $14.19" in result.out

    def test_the_input_can_come_from_a_file(
        self, command: EstimateCommand, make_file: MakeFile
    ) -> None:
        path = make_file("input.json", FOUR_SECONDS)

        from_file = run(command, "--endpoint", CLIP, "--input-file", str(path))
        inline = run(command, "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert from_file == inline

    def test_speech_is_priced_by_its_characters(self, command: EstimateCommand) -> None:
        result = run(command, "--endpoint", VOICE, "--input", '{"text": "Hello"}')

        assert "5 characters x $0.10 per 1,000 = $0.0005" in result.out

    def test_a_question_of_the_rule_is_printed_after_the_price(
        self, command: EstimateCommand
    ) -> None:
        result = run(command, "--endpoint", CLIP, "--input", '{"duration": "4", "draft": true}')

        assert result.out.splitlines()[-1].startswith("  ask: draft preview:")

    def test_json_gives_one_document_with_the_prices_and_the_rows_read(
        self, command: EstimateCommand
    ) -> None:
        result = run(command, "--endpoint", CLIP, "--input", FOUR_SECONDS, "--json")

        document = json.loads(result.out)
        assert result.out.endswith("}\n")
        assert document["endpoint"] == CLIP
        assert document["expected_usd"] == 1.892
        assert document["worst_case_usd"] == 1.9866
        assert document["facts"] == [
            "seedance-2.5:default_resolution",
            "seedance-2.5:usd_per_second.720p",
        ]
        assert document["stale"] == []

    def test_the_price_data_is_read_once(self, command: EstimateCommand, factory: Counting) -> None:
        run(command, "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert factory.calls == 1


class TestSavedQuotes:
    @pytest.fixture
    def quoting(self, factory: Counting, seen_store: SeenStore) -> EstimateCommand:
        return EstimateCommand(
            factory, prices=lambda models: LivePrices(SavedPrices(seen_store), models)
        )

    def test_no_saved_quote_adds_no_line(self, quoting: EstimateCommand) -> None:
        result = run(quoting, "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert "fal quoted" not in result.out
        assert "MISMATCH" not in result.out

    def test_a_quote_far_below_the_table_is_a_mismatch_and_the_run_still_succeeds(
        self, quoting: EstimateCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, CLIP, 0.2, "seconds")

        result = run(quoting, "--endpoint", CLIP, "--input", FOUR_SECONDS)

        lines = result.out.splitlines()
        assert result.status == EXIT_OK
        assert "  fal quoted: $12.00 per minute on 2026-10-24" in lines
        assert any(line.startswith("  MISMATCH: fal quoted $12.00 per minute") for line in lines)
        assert "expected $1.892, worst case $1.9866" in result.out

    def test_a_quote_above_the_table_is_a_mismatch_too(
        self, quoting: EstimateCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, CLIP, 0.6, "seconds")

        result = run(quoting, "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert "  MISMATCH: " in result.out
        assert "above the bundled" in result.out

    def test_a_quote_within_the_threshold_is_shown_without_a_mismatch(
        self, quoting: EstimateCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, CLIP, 0.48, "seconds")

        result = run(quoting, "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert "  fal quoted: $28.80 per minute on 2026-10-24" in result.out
        assert "MISMATCH" not in result.out

    def test_json_carries_the_sources_and_the_live_quote(
        self, quoting: EstimateCommand, seen_store: SeenStore
    ) -> None:
        save_price(seen_store, CLIP, 0.2, "seconds")

        document = json.loads(
            run(quoting, "--endpoint", CLIP, "--input", FOUR_SECONDS, "--json").out
        )

        assert document["sources"][0]["verified_on"] == "2026-10-24"
        assert document["live"]["unit_price"] == 0.2
        assert document["live"]["mismatch"].startswith("fal quoted $12.00 per minute")

    def test_json_without_a_quote_has_live_null(self, quoting: EstimateCommand) -> None:
        document = json.loads(
            run(quoting, "--endpoint", CLIP, "--input", FOUR_SECONDS, "--json").out
        )

        assert document["live"] is None

    def test_a_damaged_store_does_not_fail_the_estimate(
        self, factory: Counting, caplog: pytest.LogCaptureFixture
    ) -> None:
        class Broken:
            def compare(self, endpoint: str, used: object = ()) -> None:
                raise OSError("store unreadable")

        command = EstimateCommand(factory, prices=lambda models: Broken())  # type: ignore[arg-type,return-value]

        result = run(command, "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert result.status == EXIT_OK
        assert "fal quoted" not in result.out
        assert "could not be read" in caplog.text

    def test_a_plan_names_a_quote_once_for_each_endpoint(
        self, factory: Counting, seen_store: SeenStore, make_file: MakeFile
    ) -> None:
        save_price(seen_store, CLIP, 0.2, "seconds")
        plan = make_file("plan.json", json.dumps(plan_with(clip("a"), clip("b"))))
        command = EstimateCommand(
            factory,
            schemas=lambda: clip_schemas(),
            prices=lambda models: LivePrices(SavedPrices(seen_store), models),
        )

        result = run(command, "--plan", str(plan))

        assert result.out.count("  MISMATCH: ") == 1
        assert result.out.count("  fal quoted: ") == 1


class TestOldPrices:
    def test_old_rows_are_a_warning_on_stderr_and_the_run_still_succeeds(
        self, late_command: EstimateCommand
    ) -> None:
        result = run(late_command, "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert result.status == EXIT_OK
        assert "expected $1.892, worst case $1.9866\n" in result.out
        assert result.err.startswith("falkit: warning: 2 price rows older than 90 days;")
        assert "seedance-2.5:usd_per_second.720p: 91 days old (checked 2026-10-24)" in result.err

    def test_json_names_the_old_rows_too_and_keeps_stdout_clean_of_the_warning(
        self, late_command: EstimateCommand
    ) -> None:
        result = run(late_command, "--endpoint", CLIP, "--input", FOUR_SECONDS, "--json")

        stale = as_list(json.loads(result.out)["stale"], "stale")
        assert [as_object(row, "a row")["age_days"] for row in stale] == [91, 91]
        assert result.err.startswith("falkit: warning:")

    def test_fresh_rows_leave_stderr_empty(self, command: EstimateCommand) -> None:
        assert run(command, "--endpoint", CLIP, "--input", FOUR_SECONDS).err == ""


class TestOneRequestRefusals:
    def test_an_endpoint_without_a_price_rule_ends_the_run_with_the_reason(
        self, command: EstimateCommand
    ) -> None:
        result = run(command, "--endpoint", "someone/else")

        assert result == Result(
            EXIT_FAILED, "", "falkit: no price rule for the endpoint 'someone/else'\n"
        )

    def test_an_input_that_cannot_be_priced_ends_the_run_with_the_reason(
        self, command: EstimateCommand
    ) -> None:
        result = run(command, "--endpoint", CLIP, "--input", '{"resolution": "8K"}')

        assert (result.status, result.out) == (EXIT_FAILED, "")
        assert result.err.startswith("falkit: resolution '8K' has no price")

    def test_a_blank_endpoint_is_a_bad_call(self, command: EstimateCommand) -> None:
        result = run(command, "--endpoint", " ")

        assert result.status == EXIT_USAGE
        assert result.err.startswith("falkit: endpoint must be a non-empty text")

    @pytest.mark.parametrize(
        ("text", "complaint"),
        [
            ("{bad", "--input is not valid JSON: "),
            ("", "--input is not valid JSON: "),
            ('{"a": 1, "a": 2}', "--input is not valid JSON: the key 'a' appears twice"),
            ("[1]", "--input must hold a JSON object, got [1]"),
            ('"text"', "--input must hold a JSON object, got 'text'"),
            ("null", "--input must hold a JSON object, got None"),
        ],
    )
    def test_input_that_is_no_json_object_is_a_bad_call_before_any_data_is_read(
        self, command: EstimateCommand, factory: Counting, text: str, complaint: str
    ) -> None:
        result = run(command, "--endpoint", CLIP, "--input", text)

        assert result.status == EXIT_USAGE
        assert result.err.startswith(f"falkit: {complaint}")
        assert factory.calls == 0

    def test_an_input_file_that_is_not_there_is_a_bad_call(
        self, command: EstimateCommand, tmp_path: Path
    ) -> None:
        result = run(command, "--endpoint", CLIP, "--input-file", str(tmp_path / "none.json"))

        assert result.status == EXIT_USAGE
        assert result.err.startswith("falkit: request input not found:")

    def test_an_input_file_with_a_list_is_a_bad_call(
        self, command: EstimateCommand, make_file: MakeFile
    ) -> None:
        path = make_file("input.json", "[1, 2]")

        result = run(command, "--endpoint", CLIP, "--input-file", str(path))

        assert result.status == EXIT_USAGE
        assert (
            result.err == f"falkit: the request input {path} must hold a JSON object, got [1, 2]\n"
        )


class TestArguments:
    @pytest.mark.parametrize(
        "argv",
        [
            [],
            ["--json"],
            ["--plan", "a.json", "--endpoint", CLIP],
            ["--endpoint", CLIP, "--input", "{}", "--input-file", "a.json"],
            ["--input", "{}"],
        ],
        ids=["nothing", "only a format", "plan and endpoint", "two inputs", "input alone"],
    )
    def test_a_call_that_names_no_target_or_two_is_a_usage_error(
        self, command: EstimateCommand, argv: list[str], capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            build_parser([command]).parse_args(["estimate", *argv])

        assert caught.value.code == EXIT_USAGE
        assert capsys.readouterr().err != ""

    @pytest.mark.parametrize("option", ["--input", "--input-file"])
    def test_the_input_options_belong_to_a_single_request_and_not_to_a_plan(
        self, command: EstimateCommand, make_file: MakeFile, option: str
    ) -> None:
        plan = make_file("plan.json", json.dumps(plan_with(clip())))

        result = run(command, "--plan", str(plan), option, "{}")

        assert result == Result(
            EXIT_USAGE, "", "falkit: --input and --input-file go with --endpoint, not with --plan\n"
        )

    def test_building_the_parser_does_not_read_the_price_data(self, factory: Counting) -> None:
        build_parser([EstimateCommand(factory)])

        assert factory.calls == 0

    def test_the_help_tells_what_the_command_does(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit):
            build_parser([EstimateCommand()]).parse_args(["estimate", "--help"])

        shown = capsys.readouterr().out
        assert "price a request or a whole plan before anything runs" in shown
        assert "--plan FILE" in shown
        assert "--endpoint ID" in shown


class TestPlan:
    @pytest.fixture
    def harbour(self) -> Path:
        return next(
            path for path in example_files("generation-plan") if path.stem == "harbour-morning"
        )

    def test_it_prints_a_block_for_every_request_and_a_total(
        self, command: EstimateCommand, harbour: Path
    ) -> None:
        result = run(command, "--plan", str(harbour))

        assert result.status == EXIT_OK
        assert result.err == ""
        # Eight request blocks and the judge's reserves, each followed by a blank line.
        assert result.out.count("\n\n") == 9
        assert result.out.startswith("harbour-plate  fal-ai/nano-banana-pro\n")
        assert "judge fixes  up to 4 edits of 2 stills: $0.63 in the worst case\n" in result.out
        assert "redraws      up to 12 redraws of 6 requests: $38.494596 in the worst case\n" in (
            result.out
        )
        assert (
            "\ntotal of 8 requests: expected $19.13536, worst case $59.216724"
            " (judge fixes and redraws included)\n"
        ) in result.out
        assert result.out.endswith("already in the prices above\n")

    def test_the_total_is_the_sum_of_the_requests(
        self, command: EstimateCommand, harbour: Path
    ) -> None:
        document = json.loads(run(command, "--plan", str(harbour), "--json").out)

        total = as_object(document["total"], "total")
        assert total["requests"] == total["priced"] == 8
        assert total["unpriced"] == 0
        # Two plates, voice, music, clips of 6, 5 and 6 s, and s03 of 5 s, which continues from a
        # video.
        expected = 2 * 0.15 + 0.0046 + 0.8 + (6 + 5 + 6) * 0.473 + 35.2 * 0.473 * 0.6
        assert total["expected_usd"] == pytest.approx(expected)
        assert total["worst_case_usd"] == pytest.approx(round(expected * 1.05, 6))

    def test_json_keeps_the_money_for_the_judge_apart_from_the_priced_total(
        self, command: EstimateCommand, harbour: Path
    ) -> None:
        document = json.loads(run(command, "--plan", str(harbour), "--json").out)

        total = as_object(document["total"], "total")
        # Two plates at 2K, each may get two edits of $0.15 plus the 5 % of the worst case.
        reserve = 4 * 0.1575
        assert total["judge_fixes_usd"] == pytest.approx(reserve)
        worst = total["worst_case_usd"]
        assert isinstance(worst, float)
        assert total["worst_case_with_judge_fixes_usd"] == pytest.approx(worst + reserve)
        # Two redraws of every picture and take, at the worst case of each request itself.
        redraws = total["redraws_usd"]
        assert isinstance(redraws, float)
        pictures_and_takes = (2 * 0.15 + (6 + 5 + 6) * 0.473 + 35.2 * 0.473 * 0.6) * 1.05
        assert redraws == pytest.approx(2 * pictures_and_takes, abs=1e-5)
        assert total["worst_case_with_reserves_usd"] == pytest.approx(worst + reserve + redraws)

    def test_json_names_the_plan_file(self, command: EstimateCommand, harbour: Path) -> None:
        document = json.loads(run(command, "--plan", str(harbour), "--json").out)

        assert document["plan"] == str(harbour)

    def test_a_request_with_a_part_of_an_earlier_sound_is_priced_for_the_request_alone(
        self, command: EstimateCommand, make_file: MakeFile
    ) -> None:
        take: Json = {
            "id": "take",
            "kind": "video",
            "endpoint": H3_TEXT,
            "input": {"duration": 5, "resolution": "768P", "target_audio_url": "@part:clip:1:4"},
            "depends_on": ["clip"],
        }
        plan = make_file("plan.json", json.dumps(plan_with(clip(), take)))

        document = json.loads(run(command, "--plan", str(plan), "--json").out)

        total = as_object(document["total"], "total")
        assert (total["priced"], total["unpriced"]) == (2, 0)
        assert total["expected_usd"] == pytest.approx(1.892 + 0.40)

    def test_the_default_resolution_of_the_plan_prices_the_clips(
        self, command: EstimateCommand, make_file: MakeFile
    ) -> None:
        plan = make_file(
            "plan.json", json.dumps(plan_with(clip(), defaults={"resolution": "1080p"}))
        )

        result = run(command, "--plan", str(plan))

        assert "4 s x $1.164 per second (1080p) = $4.656" in result.out

    def test_a_request_that_cannot_be_priced_does_not_stop_the_others_but_fails_the_run(
        self, command: EstimateCommand, make_file: MakeFile
    ) -> None:
        unknown = clip("lost") | {"endpoint": "someone/else"}
        plan = make_file("plan.json", json.dumps(plan_with(clip("first"), unknown, clip("last"))))

        result = run(command, "--plan", str(plan))

        assert result.status == EXIT_FAILED
        assert result.out.count("expected $1.892, worst case $1.9866") == 2
        assert (
            "lost  someone/else\n  cannot be priced: no price rule for the endpoint" in result.out
        )
        assert "  note: lost: its redraws cannot be priced (no price rule" in result.out
        # The two clips that can be priced each keep two redraws at $1.9866 in the worst case.
        assert result.out.endswith(
            "total of 2 priced requests (1 cannot be priced): expected $3.784, worst case $11.9196"
            " (redraws included)\n"
        )

    def test_the_problem_of_an_unpriced_request_is_in_the_json_too(
        self, command: EstimateCommand, make_file: MakeFile
    ) -> None:
        bad = clip("bad", resolution="8K")
        plan = make_file("plan.json", json.dumps(plan_with(clip("ok"), bad)))

        result = run(command, "--plan", str(plan), "--json")

        requests = as_list(json.loads(result.out)["requests"], "requests")
        problems = [as_object(row, "a request")["problem"] for row in requests]
        assert result.status == EXIT_FAILED
        assert problems[0] is None
        assert str(problems[1]).startswith("resolution '8K' has no price")

    def test_a_path_outside_ascii_is_escaped_in_the_json_and_reads_back(
        self, command: EstimateCommand, make_file: MakeFile
    ) -> None:
        plan = make_file(f"{ACCENTED}.json", json.dumps(plan_with(clip())))

        result = run(command, "--plan", str(plan), "--json")

        assert result.out.isascii()
        assert json.loads(result.out)["plan"] == str(plan)

    def test_the_failure_is_logged_with_its_count(
        self, command: EstimateCommand, make_file: MakeFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.estimate_cli")
        unknown = clip("lost") | {"endpoint": "someone/else"}
        plan = make_file("plan.json", json.dumps(plan_with(clip(), unknown)))

        run(command, "--plan", str(plan))

        assert logged(caplog, "falkit.estimate_cli") == [
            "the request lost cannot be priced: no price rule for the endpoint 'someone/else'",
            f"1 of the 2 requests in {plan} cannot be priced",
        ]

    def test_the_count_of_failures_is_a_warning_and_the_single_request_is_not(
        self, command: EstimateCommand, make_file: MakeFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO, logger="falkit.estimate_cli")
        unknown = clip("lost") | {"endpoint": "someone/else"}
        plan = make_file("plan.json", json.dumps(plan_with(clip(), unknown)))

        run(command, "--plan", str(plan))

        levels = [r.levelname for r in caplog.records if r.name == "falkit.estimate_cli"]
        assert levels == ["INFO", "WARNING"]

    def test_a_bug_in_pricing_is_not_taken_for_a_request_without_a_price(
        self, make_file: MakeFile
    ) -> None:
        plan = make_file("plan.json", json.dumps(plan_with(clip())))

        with pytest.raises(ZeroDivisionError):
            run(EstimateCommand(lambda: Breaking()), "--plan", str(plan))

    def test_an_old_row_read_by_many_requests_is_named_once(
        self, late_command: EstimateCommand, make_file: MakeFile
    ) -> None:
        plan = make_file("plan.json", json.dumps(plan_with(clip("a"), clip("b"), clip("c"))))

        result = run(late_command, "--plan", str(plan))

        assert result.status == EXIT_OK
        assert result.err.count("usd_per_second.720p") == 1

    def test_a_plan_file_that_is_not_there_is_a_bad_call(
        self, command: EstimateCommand, tmp_path: Path
    ) -> None:
        result = run(command, "--plan", str(tmp_path / "none.json"))

        assert result.status == EXIT_USAGE
        assert result.err.startswith("falkit: plan not found:")

    def test_a_plan_without_what_pricing_needs_is_a_bad_call_that_says_where(
        self, command: EstimateCommand, factory: Counting, make_file: MakeFile
    ) -> None:
        plan = make_file("plan.json", json.dumps(plan_with({"id": "a"})))

        result = run(command, "--plan", str(plan))

        assert result.status == EXIT_USAGE
        assert "requests[0]/kind must be a non-empty text" in result.err
        assert factory.calls == 0


PRICE_720P = "4 s x $0.473 per second (720p) = $1.892"
PRICE_1080P = "4 s x $1.164 per second (1080p) = $4.656"


class TestPlanDefaultsBySchema:
    @pytest.fixture
    def vertical(self, make_file: MakeFile) -> Path:
        document = plan_with(clip(), defaults={"resolution": "1080p"})
        return make_file("plan.json", json.dumps(document))

    @pytest.mark.parametrize(
        ("fields", "priced"),
        [
            ({"resolution": text_field("720p", "1080p")}, PRICE_1080P),
            ({"resolution": text_field("480p", "720p")}, PRICE_720P),
            ({}, PRICE_720P),
        ],
        ids=[
            "the endpoint allows it",
            "the endpoint allows other values",
            "the endpoint has no field",
        ],
    )
    def test_a_plan_default_is_priced_only_where_the_endpoint_takes_it(
        self, factory: Counting, vertical: Path, fields: Json, priced: str
    ) -> None:
        command = EstimateCommand(factory, lambda: clip_schemas(**fields))

        assert priced in run(command, "--plan", str(vertical)).out

    def test_a_request_with_no_pinned_schema_is_priced_as_written(
        self, factory: Counting, vertical: Path
    ) -> None:
        command = EstimateCommand(factory, lambda: MemorySchemas({}))

        assert PRICE_720P in run(command, "--plan", str(vertical)).out

    def test_the_price_is_that_of_the_request_plan_next_offers(
        self, factory: Counting, shipped: Models, vertical: Path, ledger: Ledger
    ) -> None:
        schemas = clip_schemas(resolution=text_field("480p", "720p"))
        priced = json.loads(
            run(EstimateCommand(factory, lambda: schemas), "--plan", str(vertical), "--json").out
        )
        planner = plan_command(lambda: shipped, lambda: ledger, TODAY, lambda: schemas)

        offered = json.loads(run_plan(planner, "next", str(vertical), "--json").out)

        assert offered["request"]["estimate"]["expected_usd"] == 1.892
        assert priced["requests"][0]["estimate"] == offered["request"]["estimate"]

    def test_one_request_is_priced_without_opening_the_schemas(self, factory: Counting) -> None:
        schemas = CountingFactory(clip_schemas)

        run(EstimateCommand(factory, schemas), "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert schemas.calls == 0

    def test_a_plan_that_cannot_be_read_is_refused_without_opening_the_schemas(
        self, factory: Counting, make_file: MakeFile
    ) -> None:
        schemas = CountingFactory(clip_schemas)
        plan = make_file("plan.json", json.dumps(plan_with({"id": "a"})))

        run(EstimateCommand(factory, schemas), "--plan", str(plan))

        assert schemas.calls == 0

    def test_schemas_that_cannot_be_opened_stop_the_estimate_with_the_reason(
        self, factory: Counting, vertical: Path
    ) -> None:
        result = run(EstimateCommand(factory, damaged_schemas), "--plan", str(vertical))

        assert result == Result(EXIT_FAILED, "", "falkit: the schema index is damaged\n")


def guesses(plan: Json, document: Json) -> list[str]:
    """The requests whose own `est_usd` is not what the estimator says at the bundled prices."""
    expected = {
        str(as_object(row, "a request")["id"]): float(
            str(as_object(as_object(row, "a request")["estimate"], "an estimate")["expected_usd"])
        )
        for row in as_list(document["requests"], "requests")
    }
    found = []
    for item in as_list(plan["requests"], "requests"):
        request = as_object(item, "a request")
        if "est_usd" not in request:
            continue
        planned = float(str(request["est_usd"]))
        priced = expected[str(request["id"])]
        if not math.isclose(planned, priced, rel_tol=1e-9):
            found.append(f"{request['id']}: planned {planned} against {priced}")
    return found


class TestContractExamples:
    @pytest.mark.parametrize("path", example_files("generation-plan"), ids=lambda path: path.stem)
    def test_every_example_plan_is_priced_and_the_planner_figures_hold(
        self, command: EstimateCommand, path: Path
    ) -> None:
        result = run(command, "--plan", str(path), "--json")

        document = as_object(json.loads(result.out), "the estimate")
        assert result.status == EXIT_OK
        assert guesses(load_example(path), document) == []

    def test_the_clip_that_extends_another_is_priced_at_the_documented_limit(
        self, command: EstimateCommand
    ) -> None:
        night = next(p for p in example_files("generation-plan") if p.stem == "night-market")

        result = run(command, "--plan", str(night))

        assert "34.2 s x $0.473 per second (720p) x 0.6 = $9.70596" in result.out

    def test_the_ambience_bed_is_priced_by_the_call(self, command: EstimateCommand) -> None:
        night = next(p for p in example_files("generation-plan") if p.stem == "night-market")

        result = run(command, "--plan", str(night))

        assert (
            "alley-bed  fal-ai/stable-audio-25/text-to-audio\n"
            "  one call at $0.20, whatever its length\n"
            "  expected $0.20, worst case $0.21\n"
        ) in result.out


class TestShippedWiring:
    def test_the_main_entry_runs_the_shipped_command(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        monkeypatch.setattr(cli, "configure_logging", lambda verbose: None)

        status = main(["estimate", "--endpoint", CLIP, "--input", FOUR_SECONDS])

        assert status == EXIT_OK
        assert "  expected $1.892, worst case $1.9866\n" in capsys.readouterr().out

    def test_the_default_command_reads_the_shipped_price_data(self) -> None:
        result = run(EstimateCommand(), "--endpoint", CLIP, "--input", FOUR_SECONDS)

        assert result.status == EXIT_OK
        assert "  expected $1.892, worst case $1.9866\n" in result.out

    def test_the_loader_builds_an_estimator_from_the_shipped_file(self) -> None:
        estimate = load_estimator().estimate(CLIP, {"duration": "4"})

        assert estimate.expected_usd == pytest.approx(1.892)

    def test_the_default_command_prices_a_recorded_video_by_its_measured_seconds(
        self, upload_records: UploadRecords
    ) -> None:
        upload_records.add_upload(an_upload(a_tail(), VIDEO_URL, duration_s=3.04))
        payload = json.dumps({"duration": "4", "video_urls": [VIDEO_URL]})

        result = run(EstimateCommand(), "--endpoint", REFERENCE, "--input", payload)

        assert result.status == EXIT_OK
        assert "video inputs: 3.04 s added for them (their length was measured" in result.out

    def test_the_default_command_keeps_the_limit_for_a_video_that_was_not_recorded(self) -> None:
        payload = json.dumps({"duration": "4", "video_urls": [VIDEO_URL]})

        result = run(EstimateCommand(), "--endpoint", REFERENCE, "--input", payload)

        assert result.status == EXIT_OK
        assert "video inputs: 30.2 s added for them (their length is not known" in result.out


MOTION = "fal-ai/kling-video/v3/pro/motion-control"


class TestLocalMotionReference:
    def priced(
        self, make_file: MakeFile, answer: object, tmp_path: Path, *, on_disk: bool = True
    ) -> Result:
        if on_disk:
            make_file("film/dance.mp4", b"video")
        make_file("film/still.png", b"picture")
        body: Json = {
            "id": "dance",
            "kind": "video",
            "endpoint": MOTION,
            "input": {
                "image_url": "@file:still.png",
                "video_url": "@file:dance.mp4",
                "character_orientation": "video",
                "keep_original_sound": False,
            },
        }
        path = tmp_path / "film" / "plan.json"
        path.write_text(json.dumps(plan_with(body)))
        probe = ProbeByName({"dance.mp4": answer})  # type: ignore[dict-item]
        command = EstimateCommand(
            lambda: Estimator(Models.load(), lambda: TODAY), runner=lambda: probe
        )
        return run(command, "--plan", str(path))

    def test_a_local_reference_is_priced_by_its_measured_seconds(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        stream = video_stream(duration="5.000000")
        answer = probed(probe_document([stream, audio_stream()], duration="5.000000"))

        result = self.priced(make_file, answer, tmp_path)

        assert "reference video: 5 s, measured" in result.out
        assert "limit of 30 s" not in result.out

    def test_a_reference_missing_from_disk_counts_at_the_limit_and_says_so(
        self, make_file: MakeFile, tmp_path: Path
    ) -> None:
        result = self.priced(make_file, None, tmp_path, on_disk=False)

        assert "is not known beforehand, so the limit of 30 s" in result.out
