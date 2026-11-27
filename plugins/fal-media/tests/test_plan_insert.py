"""The insert of a request: where the take plays over another shot, read as the contract says."""

from __future__ import annotations

import pytest
from fal_plan_docs import Json, parsed, plan, request
from falkit.plan_loader import parse_plan
from falkit.plan_model import Insert

AT = "requests[0]/insert"
SHOT = {"insert": {"over": "s02", "at_s": 1.5, "seconds": 2}}


class TestReadingAnInsert:
    def test_a_request_that_carries_none_is_no_insert(self) -> None:
        assert parsed(plan(request())).steps[0].insert is None

    def test_where_it_plays_is_read_with_the_request(self) -> None:
        step = parsed(plan(request(**SHOT))).steps[0]

        assert step.insert == Insert(over="s02", at_s=1.5, seconds=2)

    def test_an_insert_at_the_start_of_its_anchor_is_read(self) -> None:
        found = parsed(plan(request(insert={"over": "s02", "at_s": 0, "seconds": 1})))

        assert found.steps[0].insert == Insert(over="s02", at_s=0, seconds=1)

    @pytest.mark.parametrize(
        ("changes", "problems"),
        [
            pytest.param({"insert": "s02"}, [f"{AT} must be an object, got 's02'"], id="no object"),
            pytest.param(
                {"insert": {"over": "s02", "at_s": 1, "seconds": 2, "sound": "own"}},
                [f"{AT} has fields the contract does not know: sound"],
                id="an unknown field",
            ),
            pytest.param(
                {"insert": {"at_s": 1, "seconds": 2}},
                [f"{AT}/over must name the shot the insert covers"],
                id="no anchor",
            ),
            pytest.param(
                {"insert": {"over": "", "at_s": 1, "seconds": 2}},
                [f"{AT}/over must name the shot the insert covers"],
                id="a blank anchor",
            ),
            pytest.param(
                {"insert": {"over": "s02", "seconds": 2}},
                [f"{AT}/at_s must be a number, 0 or more, got None"],
                id="no start",
            ),
            pytest.param(
                {"insert": {"over": "s02", "at_s": -0.5, "seconds": 2}},
                [f"{AT}/at_s must be a number, 0 or more, got -0.5"],
                id="a start before the anchor",
            ),
            pytest.param(
                {"insert": {"over": "s02", "at_s": 1, "seconds": 0}},
                [f"{AT}/seconds must be a number above 0, got 0"],
                id="no length",
            ),
            pytest.param(
                {"insert": {"over": "s02", "at_s": 1, "seconds": "2"}},
                [f"{AT}/seconds must be a number above 0, got '2'"],
                id="a length in text",
            ),
            pytest.param(
                {"kind": "image", **SHOT},
                [f"{AT} is on a request of kind image; only a video request is laid over a shot"],
                id="on a picture",
            ),
        ],
    )
    def test_an_insert_the_contract_does_not_allow_is_named_with_its_place(
        self, changes: Json, problems: list[str]
    ) -> None:
        result = parse_plan(plan(request(**changes)))

        assert list(result.problems) == problems
        assert result.plan is None
