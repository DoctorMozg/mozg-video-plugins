"""Episodes of one series repeat their request ids in one ledger; each counts its own takes."""

from __future__ import annotations

import pytest
from fal_fetch_plan_docs import FILM_PLAN, film_of
from fal_ledger_docs import PutRows, state_of
from fal_plan_docs import (
    CLIP,
    Call,
    Json,
    MakeFile,
    demo_marker,
    parsed,
    plan,
    plan_of,
    request,
    rows_of,
    shipped_schemas,
    write_plan,
)
from falkit.fetch_step import StepFinder
from falkit.ledger import Ledger
from falkit.plan_input import SEED_FIELD, MarkerSlot, SeedRange
from falkit.plan_model import Plan
from falkit.plan_status import PlanStatus, build_status, status_as_sent
from falkit.schemas import PinnedSchemas

TIDE = {"series_id": "tide", "bible": "../series/bible.json"}


def episode_document(plan_id: str) -> Json:
    return plan(
        request(out="media/takes/clip"),
        plan_id=plan_id,
        series=TIDE,
        contract_version="0.2.0",
        film_folder="../../..",
    )


def episode_plan(plan_id: str) -> Plan:
    return parsed(episode_document(plan_id))


def sent_by(document: Plan, call_id: str, started: float, state: str = "completed") -> Call:
    """The call a plan's next offer for its first request would make."""
    item = status_as_sent(document, state_of(), shipped_schemas()).steps[0]
    assert item.next_marker is not None
    payload = {"duration": "4", "end_user_id": item.next_marker}
    return Call(call_id, CLIP, payload, state, started=started)


def status_of(document: Plan, *calls: Call) -> PlanStatus:
    return status_as_sent(document, state_of(*rows_of(*calls)), shipped_schemas())


class TestTheMarkerOfAnEpisode:
    def test_two_episodes_mark_the_same_request_differently(self) -> None:
        first, second = (episode_plan(name) for name in ("e01", "e02"))

        markers = [status_of(each).steps[0].next_marker for each in (first, second)]

        assert markers[0] != markers[1]
        assert all(str(each).startswith("clip") and str(each).endswith("-a1") for each in markers)

    def test_a_plan_outside_a_series_is_scoped_too(self) -> None:
        marker = status_of(plan_of(request())).steps[0].next_marker

        assert marker == demo_marker("clip", 1)

    def test_the_seed_of_a_request_differs_between_episodes_too(self) -> None:
        slot = MarkerSlot(SEED_FIELD, SeedRange())

        assert slot.scoped("aaaaaa").value("shot", 1) != slot.scoped("bbbbbb").value("shot", 1)
        assert slot.scoped("aaaaaa").value("shot", 1) != slot.value("shot", 1)

    def test_a_marker_is_read_back_by_the_episode_that_wrote_it(self) -> None:
        slot = MarkerSlot("end_user_id").scoped("aaaaaa")
        marker = str(slot.value("clip", 3))

        assert slot.named(marker) == ("clip", 3)
        assert MarkerSlot("end_user_id").scoped("bbbbbb").named(marker) is None
        assert MarkerSlot("end_user_id").named("clip-a3") == ("clip", 3)
        assert slot.named("clip-a3") is None


class TestEpisodesInOneLedger:
    def test_the_first_take_of_a_later_episode_is_the_first_take_of_its_request(self) -> None:
        one = episode_plan("e01")
        two = episode_plan("e02")
        made = sent_by(one, "e01-call", 100.0)

        item = status_of(two, made).steps[0]

        assert (item.takes, item.altered, item.next_attempt) == ((), (), 1)

    def test_each_episode_finds_only_its_own_calls(self) -> None:
        one = episode_plan("e01")
        two = episode_plan("e02")
        calls = (sent_by(one, "e01-call", 100.0), sent_by(two, "e02-call", 200.0))

        found = {
            name: status_of(document, *calls).steps[0]
            for name, document in (("e01", one), ("e02", two))
        }

        assert [take.entry.tool_use_id for take in found["e01"].takes] == ["e01-call"]
        assert [take.entry.tool_use_id for take in found["e02"].takes] == ["e02-call"]
        assert [take.attempt for take in found["e02"].takes] == [1]

    def test_a_retake_in_one_episode_is_the_next_try_there_only(self) -> None:
        one = episode_plan("e01")
        two = episode_plan("e02")
        first = sent_by(one, "e01-first", 100.0)
        slot = shipped_marker_slot(one)
        retake = Call(
            "e01-retake",
            CLIP,
            {"duration": "4", "end_user_id": slot.value("clip", 2)},
            started=150.0,
        )

        assert status_of(one, first, retake).steps[0].next_attempt == 3
        assert status_of(two, first, retake).steps[0].next_attempt == 1

    def test_a_call_with_a_plain_marker_is_no_take_of_an_episode(self) -> None:
        document = episode_plan("e01")
        plain = Call("plain", CLIP, {"duration": "4", "end_user_id": "clip-a1"}, legacy=True)

        item = status_of(document, plain).steps[0]

        assert (item.takes, item.altered) == ((), ())

    def test_slots_without_a_scope_still_read_plain_markers(self) -> None:
        document = episode_plan("e01")
        plain = Call("plain", CLIP, {"duration": "4", "end_user_id": "clip-a1"}, legacy=True)
        slots = {CLIP: MarkerSlot("end_user_id")}

        item = build_status(document, state_of(*plain.rows()), slots).steps[0]

        assert [take.entry.tool_use_id for take in item.takes] == ["plain"]


def shipped_marker_slot(document: Plan) -> MarkerSlot:
    slot = shipped_schemas().marked(document)[CLIP]
    return slot


class TestTheNameOfAFile:
    @pytest.fixture
    def finder(self, ledger: Ledger) -> StepFinder:
        return StepFinder(lambda: ledger, PinnedSchemas)

    def test_the_first_take_of_a_later_episode_is_named_t1(
        self, finder: StepFinder, put_rows: PutRows, make_file: MakeFile
    ) -> None:
        one = episode_plan("e01")
        two_file = write_plan(make_file, episode_document("e02"), FILM_PLAN)
        two = episode_plan("e02")
        put_rows(*sent_by(one, "e01-call", 100.0).rows())
        put_rows(*sent_by(two, "e02-call", 200.0).rows())

        found = finder.find(two_file, "clip").chosen

        assert (found.tool_use_id, found.rank) == ("e02-call", 1)
        assert found.stem_in(film_of(two_file) / "media" / "takes" / "clip") == "clip-t1"
