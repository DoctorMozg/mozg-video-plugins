"""The tags the records beside the takes of a chain keep, as the earlier judgements of it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_judge_docs import toy_plan
from fal_ledger_docs import event, state_of
from fal_plan_docs import (
    PLATE,
    Call,
    Json,
    parsed,
    plate,
    rows_of,
    shipped_schemas,
    status_for,
)
from falkit.judge_history import earlier_faults, earlier_tags
from falkit.judge_record import record_path
from falkit.ledger_cli_write import Refusal
from falkit.plan_model import Step
from falkit.plan_status import PlanStatus, status_as_sent


def draws(*ids: str) -> list[Json]:
    """The root `scene` and a redraw of it for each other id, each with a prompt of its own."""
    return [
        plate(
            id=name,
            input={"prompt": f"words of {name}"},
            **({} if name == "scene" else {"redraws": "scene"}),
        )
        for name in ids
    ]


class Chain:
    """A plan of drawn requests with a fetched file for each, and records beside them."""

    def __init__(self, folder: Path, *ids: str) -> None:
        self.folder = folder
        self.plan = parsed(toy_plan(*draws(*ids)))
        self.files = {name: folder / f"{name}.png" for name in ids}
        for file in self.files.values():
            file.write_bytes(b"picture")

    def keep(self, name: str, tags: list[str], decision: str = "redraw") -> None:
        body = {"decision": decision, "tags": tags}
        record_path(self.files[name]).write_text(json.dumps(body), encoding="utf-8")

    def calls(self, *names: str) -> list[Call]:
        return [
            Call(
                f"c-{name}",
                PLATE,
                {"prompt": f"words of {name}"},
                file_path=str(self.files[name]),
                started=100.0 + index,
            )
            for index, name in enumerate(names)
        ]

    def status(self, *names: str) -> PlanStatus:
        return status_for(self.plan, *self.calls(*names))

    def step(self, name: str) -> Step:
        found = self.plan.step(name)
        assert found is not None
        return found


@pytest.fixture
def chain(tmp_path: Path) -> Chain:
    return Chain(tmp_path, "scene", "scene-redraw1", "scene-redraw2")


class TestEarlierTags:
    def test_the_root_has_no_history(self, chain: Chain) -> None:
        chain.keep("scene", ["scale"])

        status = chain.status("scene")

        assert earlier_tags(status, chain.step("scene")) == frozenset()

    def test_a_redraw_reads_the_record_of_the_request_before_it(self, chain: Chain) -> None:
        chain.keep("scene", ["scale", "light"])

        status = chain.status("scene", "scene-redraw1")

        assert earlier_tags(status, chain.step("scene-redraw1")) == {"scale", "light"}

    def test_its_own_record_is_no_history(self, chain: Chain) -> None:
        chain.keep("scene", ["scale"])
        chain.keep("scene-redraw1", ["framing"])

        status = chain.status("scene", "scene-redraw1")

        assert earlier_tags(status, chain.step("scene-redraw1")) == {"scale"}

    def test_a_request_after_it_is_no_history(self, chain: Chain) -> None:
        chain.keep("scene", ["scale"])
        chain.keep("scene-redraw2", ["framing"])

        status = chain.status("scene", "scene-redraw1", "scene-redraw2")

        assert earlier_tags(status, chain.step("scene-redraw1")) == {"scale"}

    def test_every_earlier_request_is_read(self, chain: Chain) -> None:
        chain.keep("scene", ["scale"])
        chain.keep("scene-redraw1", ["framing"])

        status = chain.status("scene", "scene-redraw1", "scene-redraw2")

        assert earlier_tags(status, chain.step("scene-redraw2")) == {"scale", "framing"}

    def test_a_take_that_was_never_recorded_adds_nothing(self, chain: Chain) -> None:
        status = chain.status("scene", "scene-redraw1")

        assert earlier_tags(status, chain.step("scene-redraw1")) == frozenset()

    def test_a_pass_has_no_tags(self, chain: Chain) -> None:
        chain.keep("scene", [], decision="pass")

        status = chain.status("scene", "scene-redraw1")

        assert earlier_tags(status, chain.step("scene-redraw1")) == frozenset()

    def test_a_record_with_no_list_of_tags_adds_nothing(self, chain: Chain) -> None:
        record_path(chain.files["scene"]).write_text(json.dumps({"tags": "scale"}))

        status = chain.status("scene", "scene-redraw1")

        assert earlier_tags(status, chain.step("scene-redraw1")) == frozenset()

    def test_a_record_that_cannot_be_read_is_refused_by_name(self, chain: Chain) -> None:
        record_path(chain.files["scene"]).write_text("{")

        status = chain.status("scene", "scene-redraw1")

        with pytest.raises(Refusal, match=r"scene\.png\.judge\.json cannot be read"):
            earlier_tags(status, chain.step("scene-redraw1"))


def test_every_take_of_an_earlier_request_is_read(chain: Chain, tmp_path: Path) -> None:
    second = tmp_path / "scene-again.png"
    second.write_bytes(b"another picture")
    record_path(second).write_text(json.dumps({"tags": ["anatomy"]}), encoding="utf-8")
    prompt = {"prompt": "words of scene"}
    again = Call("c-again", PLATE, prompt, file_path=str(second), started=90.0)

    status = status_for(chain.plan, *chain.calls("scene", "scene-redraw1"), again)

    assert earlier_tags(status, chain.step("scene-redraw1")) == {"anatomy"}


SHA = "a" * 64


class TestEarlierFaults:
    def keep(self, chain: Chain, name: str, failures: list[str], decision: str = "redraw") -> None:
        body = {"decision": decision, "prior": {"failures": failures}}
        record_path(chain.files[name]).write_text(json.dumps(body), encoding="utf-8")

    def test_a_redraw_reads_the_failures_its_prior_listed(self, chain: Chain) -> None:
        self.keep(chain, "scene", ["the smile becomes a shouting open mouth", "an extra hand"])

        status = chain.status("scene", "scene-redraw1")

        assert earlier_faults(status, chain.step("scene-redraw1")) == (
            "the smile becomes a shouting open mouth",
            "an extra hand",
        )

    def test_the_nearest_request_comes_first_and_a_text_once(self, chain: Chain) -> None:
        self.keep(chain, "scene", ["an extra hand", "the cup floats"])
        self.keep(chain, "scene-redraw1", ["the mouth opens", "an extra hand"])

        status = chain.status("scene", "scene-redraw1", "scene-redraw2")

        assert earlier_faults(status, chain.step("scene-redraw2")) == (
            "the mouth opens",
            "an extra hand",
            "the cup floats",
        )

    def test_the_root_and_a_request_with_no_record_have_none(self, chain: Chain) -> None:
        self.keep(chain, "scene", ["an extra hand"])

        assert earlier_faults(chain.status("scene"), chain.step("scene")) == ()
        status = chain.status("scene", "scene-redraw1", "scene-redraw2")
        assert earlier_faults(status, chain.step("scene-redraw1")) == ("an extra hand",)
        assert earlier_faults(status, chain.step("scene-redraw2")) == ("an extra hand",)

    def test_a_pass_listed_failures_that_did_not_show(self, chain: Chain) -> None:
        self.keep(chain, "scene", ["an extra hand"], decision="pass")

        status = chain.status("scene", "scene-redraw1")

        assert earlier_faults(status, chain.step("scene-redraw1")) == ()

    def test_the_reason_of_a_redo_comes_before_the_failures(self, chain: Chain) -> None:
        self.keep(chain, "scene", ["an extra hand"])
        file = chain.calls("scene")[0]
        call = Call(
            file.tool_use_id, PLATE, file.payload, file_path=file.file_path, file_sha256=SHA
        )
        redo = event(
            "reviewed",
            500.0,
            tool_use_id="c-scene",
            file_sha256=SHA,
            verdict="redo",
            reason="he shouts with a wide-open mouth",
        )
        state = state_of(*rows_of(call), redo)
        status = status_as_sent(chain.plan, state, shipped_schemas(), None)

        found = earlier_faults(status, chain.step("scene-redraw1"))

        assert found == ("he shouts with a wide-open mouth", "an extra hand")
