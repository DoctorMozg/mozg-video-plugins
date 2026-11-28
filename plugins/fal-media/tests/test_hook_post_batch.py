"""The Post hook files each item of a submit_jobs reply under the hold of its own index."""

from __future__ import annotations

import pytest
from fal_batch_docs import (
    accepted_item,
    batch_call,
    batch_reply,
    batch_table,
    rejected_item,
    uncertain_item,
    video_item,
)
from fal_hook_docs import TODAY, VIDEO, tool_call, toy_models, video_call
from fal_ledger_docs import PutRows, budget_row
from fal_post_docs import (
    OTHER_REQUEST_ID,
    REQUEST_ID,
    after,
    answered,
    as_string,
    entry_at,
    failed,
    rows_like,
    waited_job,
    waited_reply,
)
from falkit.estimate import Estimator
from falkit.hook_post import PostRecorder
from falkit.hook_pre import PreGuard
from falkit.ledger import Ledger

THIRD_REQUEST_ID = "5e5e5e5e-1111-4222-8333-444455556666"
CALL = batch_call([video_item(0), video_item(1)])
KEYS = ("toolu_b:0", "toolu_b:1")


@pytest.fixture
def pre(ledger: Ledger) -> PreGuard:
    return PreGuard(batch_table(), Estimator(toy_models(), today=lambda: TODAY), ledger)


@pytest.fixture
def post(ledger: Ledger) -> PostRecorder:
    return PostRecorder(batch_table(), Estimator(toy_models(), today=lambda: TODAY), ledger)


@pytest.fixture
def held_batch(pre: PreGuard, put_rows: PutRows) -> None:
    """A batch of two clips that the Pre hook held at $2.10 each."""
    put_rows(budget_row(50.0, confirm_above_usd=50.0))
    assert pre.judge(CALL).rule == "reserved"


def held_usd(ledger: Ledger) -> float:
    with ledger.locked() as session:
        return session.spend().window.held_usd


def states(ledger: Ledger) -> list[str]:
    return [entry_at(ledger.path, key).state for key in KEYS]


@pytest.mark.usefixtures("held_batch")
class TestAcceptedItems:
    def test_each_accepted_item_binds_its_request_id_to_its_own_hold(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(accepted_item(1, OTHER_REQUEST_ID), accepted_item(0, REQUEST_ID))

        post.record_result(answered(CALL, reply))

        first, second = (entry_at(ledger.path, key) for key in KEYS)
        assert (first.request_id, first.state) == (REQUEST_ID, "pending")
        assert (second.request_id, second.state) == (OTHER_REQUEST_ID, "pending")
        assert REQUEST_ID in (first.status_url or "")
        assert first.tool == second.tool == "submit_job"

    def test_the_reply_is_read_as_a_json_string_too(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(accepted_item(0, REQUEST_ID), accepted_item(1, OTHER_REQUEST_ID))

        post.record_result(after(CALL, as_string(reply)))

        assert states(ledger) == ["pending", "pending"]

    def test_a_bare_list_of_items_is_read_like_one_under_a_key(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        items = [accepted_item(0, REQUEST_ID), accepted_item(1, OTHER_REQUEST_ID)]

        post.record_result(answered(CALL, items))

        assert states(ledger) == ["pending", "pending"]

    def test_the_same_reply_twice_adds_nothing_the_second_time(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(accepted_item(0, REQUEST_ID), accepted_item(1, OTHER_REQUEST_ID))
        post.record_result(answered(CALL, reply))
        before = ledger.path.read_bytes()

        post.record_result(answered(CALL, reply))

        assert ledger.path.read_bytes() == before

    def test_the_hold_of_an_accepted_item_stays_counted(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(accepted_item(0, REQUEST_ID), accepted_item(1, OTHER_REQUEST_ID))

        post.record_result(answered(CALL, reply))

        assert held_usd(ledger) == pytest.approx(4.2)


@pytest.mark.usefixtures("held_batch")
class TestRejectedItems:
    def test_a_definite_rejection_releases_only_its_own_hold(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(accepted_item(0, REQUEST_ID), rejected_item(1))

        post.record_result(answered(CALL, reply))

        assert states(ledger) == ["pending", "released"]
        assert held_usd(ledger) == pytest.approx(2.1)
        [row] = rows_like(ledger.path, "released")
        assert row.text("tool_use_id") == "toolu_b:1"
        assert "the input is not valid" in row.text("reason")

    def test_an_error_without_the_word_rejected_releases_nothing(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        odd = {"index": 1, "endpoint_id": VIDEO, "error": "boom"}

        post.record_result(answered(CALL, batch_reply(accepted_item(0, REQUEST_ID), odd)))

        assert states(ledger) == ["pending", "reserved"]
        assert held_usd(ledger) == pytest.approx(4.2)

    def test_a_rejection_that_also_names_a_job_is_not_trusted(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        odd = {**rejected_item(1), "request_id": OTHER_REQUEST_ID}

        post.record_result(answered(CALL, batch_reply(accepted_item(0, REQUEST_ID), odd)))

        assert states(ledger)[1] != "released"


@pytest.mark.usefixtures("held_batch")
class TestUnmatchedItems:
    def test_an_item_missing_from_the_reply_stays_held_and_is_noted(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        post.record_result(answered(CALL, batch_reply(accepted_item(0, REQUEST_ID))))

        assert states(ledger) == ["pending", "reserved"]
        assert held_usd(ledger) == pytest.approx(4.2)
        [note] = rows_like(ledger.path, "note")
        assert note.text("topic") == "batch_unmatched"
        assert note.text("entry") == "toolu_b:1"
        assert "stays counted as spent" in note.text("text")

    def test_an_uncertain_item_stays_held(self, post: PostRecorder, ledger: Ledger) -> None:
        reply = batch_reply(accepted_item(0, REQUEST_ID), uncertain_item(1))

        post.record_result(answered(CALL, reply))

        assert states(ledger) == ["pending", "reserved"]

    @pytest.mark.parametrize(
        "body",
        ["not json at all", {"results": "none"}, {}, [], [{"no": "index"}], None],
        ids=range(6),
    )
    def test_a_reply_that_cannot_be_read_keeps_every_hold(
        self, post: PostRecorder, ledger: Ledger, body: object
    ) -> None:
        post.record_result(answered(CALL, body))

        assert states(ledger) == ["reserved", "reserved"]
        assert held_usd(ledger) == pytest.approx(4.2)

    def test_two_items_that_name_the_same_job_are_both_kept_unbound(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(accepted_item(0, REQUEST_ID), accepted_item(1, REQUEST_ID))

        post.record_result(answered(CALL, reply))

        assert states(ledger) == ["reserved", "reserved"]
        assert [entry_at(ledger.path, key).request_id for key in KEYS] == [None, None]

    def test_an_index_that_the_reply_gives_twice_binds_neither_copy(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(
            accepted_item(0, REQUEST_ID),
            accepted_item(1, OTHER_REQUEST_ID),
            accepted_item(1, THIRD_REQUEST_ID),
        )

        post.record_result(answered(CALL, reply))

        assert states(ledger) == ["pending", "reserved"]

    def test_an_item_for_another_endpoint_is_not_bound(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(
            accepted_item(0, REQUEST_ID), accepted_item(1, OTHER_REQUEST_ID, "toy/speech")
        )

        post.record_result(answered(CALL, reply))

        assert states(ledger) == ["pending", "reserved"]

    def test_an_item_of_an_index_nobody_asked_for_is_ignored(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(
            accepted_item(0, REQUEST_ID),
            accepted_item(1, OTHER_REQUEST_ID),
            accepted_item(5, THIRD_REQUEST_ID),
        )

        post.record_result(answered(CALL, reply))

        assert states(ledger) == ["pending", "pending"]
        assert not rows_like(ledger.path, "note")


@pytest.mark.usefixtures("held_batch")
class TestWholeCallFailure:
    @pytest.mark.parametrize("error", ["Input validation failed", "request timed out", "401"])
    def test_an_error_on_the_whole_batch_releases_nothing(
        self, post: PostRecorder, ledger: Ledger, error: str
    ) -> None:
        post.record_failure(failed(CALL, error))

        assert states(ledger) == ["reserved", "reserved"]
        assert held_usd(ledger) == pytest.approx(4.2)
        [note] = rows_like(ledger.path, "note")
        assert note.text("topic") == "batch_error"


class TestWithoutAReservation:
    def test_a_batch_that_ran_unjudged_is_reserved_late_for_each_item(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(accepted_item(0, REQUEST_ID), accepted_item(1, OTHER_REQUEST_ID))

        post.record_result(answered(CALL, reply))

        first = entry_at(ledger.path, "toolu_b:0")
        assert (first.late, first.usd_reserved, first.request_id) == (True, 2.1, REQUEST_ID)
        assert entry_at(ledger.path, "toolu_b:1").state == "pending"


@pytest.mark.usefixtures("held_batch")
class TestAfterwards:
    def test_wait_for_jobs_settles_each_job_of_the_batch_by_its_request_id(
        self, post: PostRecorder, ledger: Ledger
    ) -> None:
        reply = batch_reply(accepted_item(0, REQUEST_ID), accepted_item(1, OTHER_REQUEST_ID))
        post.record_result(answered(CALL, reply))
        jobs = [waited_job(request_id=REQUEST_ID), waited_job(request_id=OTHER_REQUEST_ID)]
        waiting = tool_call("wait_for_jobs", {"jobs": [{"request_id": REQUEST_ID}]}, "toolu_w")

        post.record_result(answered(waiting, waited_reply(*jobs)))

        assert states(ledger) == ["completed", "completed"]
        assert {row.fields["via"] for row in rows_like(ledger.path, "completed")} == {"toolu_w"}


class TestSingleSubmitIsUnchanged:
    def test_a_single_submit_job_still_binds_under_its_plain_call_id(
        self, pre: PreGuard, post: PostRecorder, ledger: Ledger, put_rows: PutRows
    ) -> None:
        put_rows(budget_row(50.0, confirm_above_usd=50.0))
        single = video_call()
        pre.judge(single)

        post.record_result(answered(single, accepted_item(0, REQUEST_ID)))

        entry = entry_at(ledger.path, "toolu_1")
        assert (entry.request_id, entry.state) == (REQUEST_ID, "pending")
