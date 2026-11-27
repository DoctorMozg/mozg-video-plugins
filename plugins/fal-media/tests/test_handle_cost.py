"""What the handles of a take add to the price of its request, in `estimate` and `plan check`."""

from __future__ import annotations

import io
import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from fal_plan_cli_docs import command as command
from fal_plan_cli_docs import document_of, run
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_docs import (
    CLIP,
    MakeFile,
    plan,
    plan_of,
    plate,
    request,
    shipped_estimator,
    shipped_models,
    write_plan,
)
from falkit.cli import build_parser, execute
from falkit.estimate import Estimate, Estimator
from falkit.estimate_cli import EstimateCommand
from falkit.expect import Expect
from falkit.handle_cost import Handles, handles_document, handles_of, handles_text, requested_s
from falkit.plan_cli import PlanCommand
from falkit.plan_model import Step

ESTIMATOR = shipped_estimator()
WINDOW = {"duration_s": 5, "window": {"in_s": 1, "out_s": 4}}


def step_of(*, expect: dict[str, object] | None = WINDOW, **changes: object) -> Step:
    body = {"input": {"duration": "5", "prompt": "a harbour"}} | changes
    step = plan_of(request(**body)).steps[0]
    return replace(step, expect=Expect.read(expect, "expect") if expect else Expect())


def estimate_of(step: Step) -> Estimate:
    return ESTIMATOR.estimate(step.endpoint, step.input)


class TestTheLengthAsked:
    def test_the_length_the_plan_expects_comes_first(self) -> None:
        assert requested_s(step_of(expect={"duration_s": 6})) == 6

    def test_then_the_duration_of_the_input(self) -> None:
        assert requested_s(step_of(expect=None)) == 5
        assert requested_s(step_of(expect=None, input={"duration": 7})) == 7

    def test_none_where_the_request_names_no_length(self) -> None:
        assert requested_s(step_of(expect=None, input={"prompt": "x"})) is None
        assert requested_s(step_of(expect=None, input={"duration": "auto"})) is None


class TestTheShareOfThePrice:
    def test_one_second_each_side_of_a_5_s_take_is_two_fifths_of_its_price(self) -> None:
        step = step_of()
        estimate = estimate_of(step)

        handles = handles_of(step, estimate)

        assert handles is not None
        assert (handles.head_s, handles.tail_s) == (1, 1)
        assert handles.expected_usd == pytest.approx(estimate.expected_usd * 0.4)
        assert handles.worst_case_usd == pytest.approx(estimate.worst_case_usd * 0.4)

    def test_only_a_head_is_a_head_alone(self) -> None:
        step = step_of(expect={"duration_s": 5, "window": {"in_s": 2, "out_s": 5}})

        handles = handles_of(step, estimate_of(step))

        assert handles is not None
        assert (handles.head_s, handles.tail_s) == (2, 0)

    def test_a_window_that_is_the_whole_file_has_none(self) -> None:
        step = step_of(expect={"duration_s": 5, "window": {"in_s": 0, "out_s": 5}})

        assert handles_of(step, estimate_of(step)) is None

    def test_a_request_with_no_window_has_none(self) -> None:
        step = step_of(expect={"duration_s": 5})

        assert handles_of(step, estimate_of(step)) is None


class TestTheTexts:
    def test_each_request_then_the_total(self) -> None:
        one, two = Handles("a", 1, 1, 0.5, 0.6), Handles("b", 1, 0, 0.25, 0.3)

        text = handles_text([one, two])

        assert text.splitlines()[0].startswith("handles on a: 1 s before and 1 s after")
        assert "handles on b: 1 s before and 0 s after" in text
        assert "handles in all: 2 request(s), 3 s, $0.75 expected, $0.90 worst case" in text
        assert text.endswith("already in the prices above\n")

    def test_none_is_nothing(self) -> None:
        assert handles_text([]) == ""

    def test_the_document_sums_them(self) -> None:
        document = handles_document([Handles("a", 1, 1, 0.5, 0.6), Handles("b", 1, 0, 0.25, 0.3)])

        assert (document["seconds"], document["expected_usd"], document["worst_case_usd"]) == (
            3,
            0.75,
            0.9,
        )
        assert [each["request"] for each in document["requests"]] == ["a", "b"]  # type: ignore[attr-defined]


def with_window(make_file: MakeFile) -> Path:
    shot = request(id="shot", input={"duration": "5", "prompt": "a harbour"}, expect=WINDOW)
    plain = request(id="plain", input={"duration": "4", "prompt": "a harbour"})
    return write_plan(make_file, plan(plate(), shot, plain))


class TestEstimatePlan:
    @pytest.fixture
    def estimate(self) -> EstimateCommand:
        estimator = Estimator(shipped_models(), lambda: date(2026, 10, 24))
        return EstimateCommand(lambda: estimator)

    def ran(self, command: EstimateCommand, path: Path, *more: str) -> str:
        args = build_parser([command]).parse_args(["estimate", "--plan", str(path), *more])
        out = io.StringIO()
        assert execute(command, args, out, io.StringIO()) == 0
        return out.getvalue()

    def test_the_text_says_what_the_handles_add_per_request_and_in_all(
        self, estimate: EstimateCommand, make_file: MakeFile
    ) -> None:
        text = self.ran(estimate, with_window(make_file))

        assert "handles on shot: 1 s before and 1 s after the planned part add $" in text
        assert "handles on plain" not in text
        assert "handles in all: 1 request(s), 2 s" in text

    def test_a_request_that_cannot_be_priced_adds_no_handles(
        self, estimate: EstimateCommand, make_file: MakeFile
    ) -> None:
        odd = request(id="odd", input={"duration": "5", "resolution": "9000p"}, expect=WINDOW)
        path = write_plan(make_file, plan(odd), "odd.json")
        args = build_parser([estimate]).parse_args(["estimate", "--plan", str(path)])
        out = io.StringIO()

        status = execute(estimate, args, out, io.StringIO())

        assert status != 0
        assert "handles" not in out.getvalue()

    def test_the_json_carries_them(self, estimate: EstimateCommand, make_file: MakeFile) -> None:
        document = json.loads(self.ran(estimate, with_window(make_file), "--json"))

        assert [each["request"] for each in document["handles"]["requests"]] == ["shot"]
        assert document["handles"]["seconds"] == 2

    def test_a_plan_without_windows_prints_as_before(
        self, estimate: EstimateCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate(), request()), "plain.json")

        assert "handles" not in self.ran(estimate, path)
        assert "handles" not in json.loads(self.ran(estimate, path, "--json"))


class TestPlanCheck:
    def test_it_prints_the_handles_too(self, command: PlanCommand, make_file: MakeFile) -> None:
        result = run(command, "check", str(with_window(make_file)))

        assert "handles on shot: 1 s before and 1 s after" in result.out
        assert "handles in all: 1 request(s), 2 s" in result.out

    def test_the_json_carries_them(self, command: PlanCommand, make_file: MakeFile) -> None:
        document = document_of(run(command, "check", str(with_window(make_file)), "--json"))

        handles = document["handles"]
        assert isinstance(handles, dict)
        assert handles["seconds"] == 2

    def test_a_request_the_endpoint_cannot_price_adds_no_line(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        shot = request(
            id="shot", endpoint=CLIP, input={"duration": "5", "resolution": "9000p"}, expect=WINDOW
        )
        path = write_plan(make_file, plan(shot), "odd.json")

        assert "handles on" not in run(command, "check", str(path)).out
