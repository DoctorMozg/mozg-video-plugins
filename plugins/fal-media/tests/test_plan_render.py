"""How a plan is shown: the problem list, the next request, the status table, the JSON documents."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from dataclasses import replace

import pytest
from fal_ledger_docs import NOON
from fal_plan_docs import (
    CLIP,
    FROM_IMAGES,
    LINK,
    PIER,
    PLATE,
    Call,
    clip_from,
    demo_marker,
    plan_of,
    plate,
    request,
    shipped_estimator,
    shot_payload,
    status_for,
    voice,
)
from falkit.estimate import Estimate
from falkit.estimate_render import JsonObject
from falkit.plan_checks import Review
from falkit.plan_next import NextStep, Offer, Standing, Verdict, choose, standings
from falkit.plan_render import (
    MAX_AD_HOC_LINES,
    check_document,
    check_text,
    ledger_notice,
    next_document,
    next_text,
    problems_document,
    problems_notice,
    status_document,
    status_text,
)
from falkit.plan_status import PlanStatus
from falkit.request_hash import input_sha256

SHA = "ab" * 32
FREE = Estimate(
    endpoint=PLATE,
    model="toy",
    expected_usd=0.08,
    worst_case_usd=0.1,
    lines=(),
    asks=(),
    facts=(),
    stale=(),
)
OFFER = Offer(plan_of(plate()).steps[0], None, dict(PIER), SHA, FREE, False)
STATUS_STEPS = (plate(), clip_from("plate"), voice())
STATUS_CALLS = (
    Call("p1", PLATE, PIER, url=LINK, charged_usd=0.08),
    Call("s1", FROM_IMAGES, shot_payload(LINK), "pending", reserved_usd=2.0),
)


@pytest.fixture(autouse=True)
def tokyo(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Times are shown in UTC even when the machine lives in another zone."""
    with monkeypatch.context() as zone:
        zone.setenv("TZ", "JST-9")
        time.tzset()
        yield
    time.tzset()


def rows_of(document: JsonObject, key: str) -> list[JsonObject]:
    rows = document[key]
    assert isinstance(rows, list)
    return rows


def status_of(*calls: Call) -> PlanStatus:
    return status_for(plan_of(*STATUS_STEPS), *calls)


def shown(status: PlanStatus) -> str:
    return status_text(status, standings(status))


def review_of(
    problems: tuple[str, ...] = (), notes: tuple[str, ...] = (), requests: int = 3
) -> Review:
    """The review of a plan with this many requests; none means a file the contract refused."""
    images = [plate(id=f"p{n}", input={"prompt": f"pier {n}"}) for n in range(requests)]
    return Review(plan_of(*images) if requests else None, problems, notes)


class TestCheck:
    def test_a_plan_without_problems_is_ok_with_its_size(self) -> None:
        assert check_text("plan.json", review_of()) == "plan.json: ok, 3 request(s)\n"

    def test_every_problem_is_a_line_under_the_count(self) -> None:
        review = review_of(("a: depends_on names ghost", "b: no price rule"))

        assert check_text("plan.json", review) == (
            "plan.json: 2 problem(s)\n  a: depends_on names ghost\n  b: no price rule\n"
        )

    def test_text_from_the_plan_cannot_steer_the_terminal(self) -> None:
        shown_text = check_text("a\nb.json", review_of(("x: \x1b[31mred",), requests=1))

        assert shown_text == "a b.json: 1 problem(s)\n  x: ?[31mred\n"

    def test_the_path_of_a_clean_plan_cannot_steer_the_terminal_either(self) -> None:
        assert check_text("a\nb.json", review_of(requests=1)) == "a b.json: ok, 1 request(s)\n"

    def test_a_note_is_a_line_after_an_ok_that_counts_it(self) -> None:
        review = review_of(notes=("shot: the plan default aspect_ratio is left out",))

        assert check_text("plan.json", review) == (
            "plan.json: ok, 3 request(s), 1 note(s)\n"
            "  note: shot: the plan default aspect_ratio is left out\n"
        )

    def test_notes_come_after_the_problems_and_both_are_counted(self) -> None:
        review = review_of(("a: no price rule",), ("b: one", "c: two"))

        assert check_text("plan.json", review) == (
            "plan.json: 1 problem(s), 2 note(s)\n"
            "  a: no price rule\n"
            "  note: b: one\n"
            "  note: c: two\n"
        )

    def test_a_note_from_the_plan_cannot_steer_the_terminal(self) -> None:
        review = review_of(notes=("x: \x1b[31mred",), requests=1)

        assert check_text("plan.json", review).endswith("  note: x: ?[31mred\n")

    def test_the_document_of_a_clean_plan(self) -> None:
        assert check_document("plan.json", review_of()) == {
            "plan": "plan.json",
            "plan_id": "demo",
            "requests": 3,
            "ok": True,
            "problems": [],
            "notes": [],
        }

    def test_the_document_of_a_plan_with_problems(self) -> None:
        document = check_document("plan.json", review_of(("x", "y"), requests=0))

        assert (document["ok"], document["problems"], document["plan_id"]) == (
            False,
            ["x", "y"],
            None,
        )

    def test_notes_are_listed_in_the_document_and_do_not_make_a_plan_fail(self) -> None:
        document = check_document("plan.json", review_of(notes=("a: one", "b: two")))

        assert (document["ok"], document["notes"]) == (True, ["a: one", "b: two"])

    def test_the_problems_document_of_next_says_why_nothing_is_offered(self) -> None:
        assert problems_document("plan.json", ("x",)) == {
            "plan": "plan.json",
            "verdict": "problems",
            "request": None,
            "problems": ["x"],
        }


class TestNextRequestText:
    def test_an_image_request_is_shown_without_a_take_number(self) -> None:
        assert next_text("plan.json", NextStep("offer", (), OFFER)) == (
            "next: plate (image)\n"
            f"endpoint: {PLATE}\n"
            f"input_sha256: {SHA}\n"
            "price: expected $0.08, worst case $0.10\n"
            "input:\n"
            "{\n"
            '  "prompt": "a pier at dawn"\n'
            "}\n"
        )

    def test_a_seedance_request_is_shown_with_its_take_number(self) -> None:
        step = plan_of(request()).steps[0]
        offer = replace(
            OFFER,
            step=step,
            attempt=2,
            values={"duration": "4", "end_user_id": demo_marker("clip", 2)},
        )

        first_line = next_text("plan.json", NextStep("offer", (), offer)).splitlines()[0]

        assert first_line == "next: clip (video, take 2)"

    def test_the_estimate_of_the_plan_is_shown_when_the_request_has_one(self) -> None:
        step = plan_of(plate(est_usd=0.5)).steps[0]

        lines = next_text(
            "plan.json", NextStep("offer", (), replace(OFFER, step=step))
        ).splitlines()

        assert lines[4] == "plan est_usd: $0.50"

    def test_what_the_estimate_asks_is_shown_after_the_price(self) -> None:
        estimate = replace(FREE, asks=("a long clip", "a pricey tier"))

        lines = next_text("plan.json", NextStep("offer", (), replace(OFFER, estimate=estimate)))

        assert lines.splitlines()[4:6] == ["ask: a long clip", "ask: a pricey tier"]

    def test_a_repeat_of_an_earlier_input_is_flagged(self) -> None:
        lines = next_text(
            "plan.json", NextStep("offer", (), replace(OFFER, repeats=True))
        ).splitlines()

        assert lines[4] == (
            "repeat: this input was sent before and the endpoint takes no marker, "
            "so the guard asks before it repeats a call that finished"
        )
        assert lines[5] == "input:"

    def test_the_input_is_printed_with_its_text_as_it_is(self) -> None:
        offer = replace(OFFER, values={"prompt": 'Привет, 日本 "quoted"', "n": 2})

        shown_text = next_text("plan.json", NextStep("offer", (), offer))

        assert shown_text.endswith('{\n  "n": 2,\n  "prompt": "Привет, 日本 \\"quoted\\""\n}\n')

    @pytest.mark.parametrize(
        ("char", "escaped"),
        [
            ("\u202e", "\\u202e"),
            ("\x07", "\\u0007"),
            ("\n", "\\n"),
            ("\t", "\\t"),
            ("\U000e0001", "\\udb40\\udc01"),
        ],
        ids=["bidi override", "bell", "newline", "tab", "tag character"],
    )
    def test_marks_that_cannot_be_seen_are_escaped_so_nothing_steers_the_terminal(
        self, char: str, escaped: str
    ) -> None:
        offer = replace(OFFER, values={"prompt": f"a{char}b"})

        shown_text = next_text("plan.json", NextStep("offer", (), offer))

        assert f'"prompt": "a{escaped}b"' in shown_text
        assert json.loads(shown_text.split("input:\n", 1)[1]) == {"prompt": f"a{char}b"}

    def test_the_printed_input_reads_back_as_the_offered_input(self) -> None:
        values = {
            "duration": "4",
            "image_urls": [LINK],
            "end_user_id": demo_marker("shot", 1),
            "n": 1.5,
        }

        shown_text = next_text("plan.json", NextStep("offer", (), replace(OFFER, values=values)))

        assert json.loads(shown_text.split("input:\n", 1)[1]) == values

    def test_the_endpoint_of_the_plan_cannot_steer_the_terminal(self) -> None:
        step = replace(plan_of(plate()).steps[0], endpoint="x/\x07y")

        lines = next_text("plan.json", NextStep("offer", (), replace(OFFER, step=step)))

        assert lines.splitlines()[1] == "endpoint: x/?y"

    def test_text_of_an_ask_cannot_steer_the_terminal(self) -> None:
        estimate = replace(FREE, asks=("tier\x1b[2J",))

        shown_text = next_text(
            "plan.json", NextStep("offer", (), replace(OFFER, estimate=estimate))
        )

        assert "ask: tier?[2J\n" in shown_text


class TestNothingToRunText:
    ROWS = (
        Standing("p1", "done"),
        Standing("p2", "out", "job req-2 is still out"),
        Standing("p3", "awaiting", "its result is not verified yet; run falkit fetch"),
        Standing("p4", "blocked", "waits for p2"),
    )

    def test_a_plan_that_is_finished_says_so_with_its_size(self) -> None:
        result = NextStep("done", (Standing("a", "done"), Standing("b", "done")))

        assert next_text("plan.json", result) == "every request is verified (2 request(s))\n"

    def test_a_plan_that_waits_names_every_request_that_is_not_done(self) -> None:
        shown_text = next_text("plan.json", NextStep("waiting", self.ROWS))

        assert shown_text == (
            "nothing to run now; a job is out, or a result waits for falkit fetch\n"
            "  p2: job req-2 is still out\n"
            "  p3: its result is not verified yet; run falkit fetch\n"
            "  p4: waits for p2\n"
        )

    @pytest.mark.parametrize(
        ("path", "as_typed"),
        [
            ("plan.json", "plan.json"),
            ("my plan.json", "'my plan.json'"),
            ("my\nplan.json", "'my plan.json'"),
            ("it's.json", "'it'\"'\"'s.json'"),
        ],
        ids=["plain", "space", "newline", "quote"],
    )
    def test_a_plan_that_is_stuck_says_how_to_take_a_request_again(
        self, path: str, as_typed: str
    ) -> None:
        rows = (Standing("a", "stuck", "failed (server)"), Standing("b", "blocked", "waits for a"))

        shown_text = next_text(path, NextStep("stuck", rows))

        assert shown_text == (
            "nothing can run until the requests below are decided\n"
            "  a: failed (server)\n"
            "  b: waits for a\n"
            f"to make another take of a request: falkit plan next {as_typed} --step ID\n"
        )

    def test_text_from_the_ledger_cannot_steer_the_terminal(self) -> None:
        result = NextStep("waiting", (Standing("a", "out", "job \x1b[2Jx is still out"),))

        assert "  a: job ?[2Jx is still out\n" in next_text("plan.json", result)


class TestNextRequestDocument:
    def test_an_offer_carries_the_request_the_input_the_hash_and_the_price(self) -> None:
        offer = replace(
            OFFER, step=plan_of(request(est_usd=0.7)).steps[0], attempt=1, values={"a": 1}
        )
        rows = (Standing("clip", "ready"),)

        document = next_document("plan.json", NextStep("offer", rows, offer))

        assert document["plan"] == "plan.json"
        assert document["verdict"] == "offer"
        assert document["standings"] == [{"id": "clip", "kind": "ready", "reason": ""}]
        assert document["request"] == {
            "id": "clip",
            "kind": "video",
            "endpoint": CLIP,
            "take": 1,
            "repeats": False,
            "est_usd": 0.7,
            "input": {"a": 1},
            "input_sha256": SHA,
            "estimate": {
                "endpoint": PLATE,
                "model": "toy",
                "expected_usd": 0.08,
                "worst_case_usd": 0.1,
                "lines": [],
                "asks": [],
                "facts": [],
                "stale": [],
                "sources": [],
                "live": None,
            },
        }

    def test_a_repeat_of_an_earlier_input_is_marked_in_the_document(self) -> None:
        document = next_document("plan.json", NextStep("offer", (), replace(OFFER, repeats=True)))

        request = document["request"]
        assert isinstance(request, dict)
        assert request["repeats"] is True

    @pytest.mark.parametrize("verdict", ["done", "waiting", "stuck"])
    def test_a_verdict_without_an_offer_has_no_request(self, verdict: Verdict) -> None:
        rows = (Standing("a", "out", "job x is still out"),)

        document = next_document("plan.json", NextStep(verdict, rows))

        assert document["verdict"] == verdict
        assert document["request"] is None
        assert document["standings"] == [{"id": "a", "kind": "out", "reason": "job x is still out"}]


class TestStatusText:
    def test_every_request_is_a_row_with_its_state_and_what_it_waits_for(self) -> None:
        assert shown(status_of(*STATUS_CALLS)) == (
            "plan demo (demo): 3 request(s)\n"
            "1 verified, 1 out, 1 ready\n"
            "\n"
            "  plate  image   verified   charged $0.08\n"
            "  shot   video   pending    take 1; held $2.00; job req-s1 is still out\n"
            f"      out: {FROM_IMAGES}, job req-s1; cancel_job stops it\n"
            "  voice  speech  planned    ready\n"
            "\n"
            "money: this plan charged $0.08, held $2.00; other calls nothing\n"
        )

    def test_a_request_that_waits_says_for_whom(self) -> None:
        shown_text = shown(status_of())

        assert "  shot   video   planned    waits for plate\n" in shown_text
        assert shown_text.splitlines()[1] == "1 waiting for others, 2 ready"

    def test_a_request_that_cost_nothing_has_no_trailing_spaces(self) -> None:
        shown_text = shown(status_of(Call("p1", PLATE, PIER, charged_usd=0.0)))

        assert "  plate  image   verified\n" in shown_text

    def test_a_reason_from_the_ledger_cannot_steer_the_terminal(self) -> None:
        rows = [
            Standing("plate", "stuck", "oops\x1b[2J"),
            Standing("shot", "ready"),
            Standing("voice", "ready"),
        ]

        assert "  plate  image   planned    oops?[2J\n" in status_text(status_of(), rows)

    def test_a_job_id_cannot_steer_the_terminal(self) -> None:
        shown_text = shown(status_of(Call("p\x1b1", PLATE, PIER, "pending")))

        assert f"      out: {PLATE}, job req-p?1; cancel_job stops it\n" in shown_text

    def test_the_endpoint_of_a_job_cannot_steer_the_terminal(self) -> None:
        status = status_for(
            plan_of(plate(endpoint="x/\x07y")), Call("p1", "x/\x07y", PIER, "pending")
        )

        assert "      out: x/?y, job req-p1; cancel_job stops it\n" in shown(status)

    def test_the_names_of_the_plan_cannot_steer_the_terminal(self) -> None:
        status = status_of()
        status = replace(status, plan=replace(status.plan, plan_id="d\x1be", project="p\nq"))

        assert shown(status).startswith("plan d?e (p q): 3 request(s)\n")

    def test_a_job_with_no_id_yet_says_so(self) -> None:
        shown_text = shown(status_of(Call("p1", PLATE, PIER, "reserved")))

        assert f"      out: {PLATE}, no job id recorded yet\n" in shown_text

    def test_every_job_that_is_out_gets_its_own_line(self) -> None:
        calls = (
            Call("a", CLIP, {"duration": "4", "end_user_id": demo_marker("clip", 1)}, "pending"),
            Call("b", CLIP, {"duration": "4", "end_user_id": demo_marker("clip", 2)}, "pending"),
        )

        shown_text = status_text(
            status_for(plan_of(request()), *calls),
            [Standing("clip", "out", "job req-a is still out")],
        )

        assert shown_text.count("      out: ") == 2

    def test_a_request_with_several_calls_says_how_many_and_which_take_stands(self) -> None:
        calls = (
            Call("a", CLIP, {"duration": "4", "end_user_id": demo_marker("clip", 1)}, "failed"),
            Call(
                "b", CLIP, {"duration": "4", "end_user_id": demo_marker("clip", 2)}, charged_usd=1.5
            ),
        )
        status = status_for(plan_of(request()), *calls)

        assert "  clip  video   verified   take 2; 2 calls; charged $1.50\n" in shown(status)

    @pytest.mark.parametrize("count", [1, 2])
    def test_calls_sent_with_another_input_are_named_and_the_request_stays_planned(
        self, count: int
    ) -> None:
        sent = {"duration": "9", "image_urls": [LINK], "end_user_id": demo_marker("shot", 1)}
        altered = [Call(f"s{n}", FROM_IMAGES, sent, charged_usd=0.5) for n in range(count)]

        shown_text = shown(status_of(STATUS_CALLS[0], *altered))

        assert (
            f"  shot   video   planned    {count} call(s) sent with another input; "
            f"charged ${0.5 * count:.2f}; ready\n"
        ) in shown_text

    def test_the_count_of_calls_leaves_out_those_sent_with_another_input(self) -> None:
        calls = (
            Call("a", CLIP, {"duration": "4", "end_user_id": demo_marker("clip", 1)}, "failed"),
            Call(
                "b", CLIP, {"duration": "4", "end_user_id": demo_marker("clip", 2)}, charged_usd=1.5
            ),
            Call("c", CLIP, {"duration": "9", "end_user_id": demo_marker("clip", 3)}, "failed"),
        )

        shown_text = shown(status_for(plan_of(request()), *calls))

        assert (
            "  clip  video   verified   take 2; 2 calls; 1 call(s) sent with another input; "
            "charged $1.50\n"
        ) in shown_text

    def test_a_request_that_failed_for_free_shows_why_and_no_money(self) -> None:
        shown_text = shown(status_of(Call("p1", PLATE, PIER, "failed")))

        assert "  plate  image   failed     failed (server)\n" in shown_text

    def test_the_calls_of_other_work_are_listed_newest_first_with_their_cost(self) -> None:
        calls = (
            Call("old", "vendor/x", {"p": 1}, "pending", started=NOON - 3600, reserved_usd=1.0),
            Call("new", "vendor/y", {"p": 2}, charged_usd=0.25, started=NOON),
        )

        shown_text = shown(status_of(*calls))

        assert shown_text.endswith(
            "other calls, not in this plan: 2, newest first\n"
            "  2026-10-24T12:00Z  verified  $0.25  vendor/y  new\n"
            "  2026-10-24T11:00Z  pending  $1.00  vendor/x  old\n"
            "money: this plan nothing; other calls charged $0.25, held $1.00\n"
        )

    def test_a_long_list_of_other_calls_is_cut_and_counted(self) -> None:
        calls = [
            Call(f"c{n}", "vendor/x", {"p": n}, started=NOON + n)
            for n in range(MAX_AD_HOC_LINES + 3)
        ]

        shown_text = shown(status_of(*calls))

        assert shown_text.count("  vendor/x  c") == MAX_AD_HOC_LINES
        assert f"  vendor/x  c{MAX_AD_HOC_LINES + 2}\n" in shown_text
        assert "  vendor/x  c2\n" not in shown_text
        assert "  and 3 more; --json lists all\n" in shown_text
        assert f"{MAX_AD_HOC_LINES + 3}, newest first" in shown_text

    def test_exactly_the_limit_of_other_calls_is_not_cut(self) -> None:
        calls = [Call(f"c{n}", "vendor/x", {"p": n}) for n in range(MAX_AD_HOC_LINES)]

        assert "more; --json" not in shown(status_of(*calls))

    def test_text_of_the_ledger_cannot_steer_the_terminal(self) -> None:
        shown_text = shown(status_of(Call("a\x1bb", "vendor/\x07x", {"p": 1})))

        assert "vendor/?x  a?b" in shown_text

    def test_the_summary_names_each_kind_that_is_there_in_a_fixed_order(self) -> None:
        rows = [
            Standing("a", "ready"),
            Standing("b", "stuck", "failed"),
            Standing("c", "done"),
            Standing("d", "awaiting", "x"),
            Standing("e", "out", "y"),
            Standing("f", "blocked", "z"),
            Standing("g", "done"),
        ]
        status = status_for(
            plan_of(*[plate(id=name, input={"prompt": name}) for name in "abcdefg"])
        )

        summary = status_text(status, rows).splitlines()[1]

        assert summary == (
            "2 verified, 1 out, 1 waiting for a fetch, 1 stuck, 1 waiting for others, 1 ready"
        )


class TestStatusDocument:
    def test_the_document_has_the_plan_its_requests_other_calls_money_and_the_ledger(self) -> None:
        status = status_of(
            *STATUS_CALLS, Call("x1", "vendor/x", {"p": 1}, "pending", reserved_usd=3.0)
        )

        document = status_document("plan.json", status, standings(status))

        assert document["plan"] == "plan.json"
        assert document["plan_id"] == "demo"
        assert document["project"] == "demo"
        assert document["in_flight"] is True
        assert document["ledger"] == {"damaged_lines": 0, "cut_off_row": False}
        assert document["money"] == {
            "plan": {"held_usd": 2.0, "charged_usd": 0.08},
            "ad_hoc": {"held_usd": 3.0, "charged_usd": 0.0},
        }

    def test_a_request_lists_its_calls_with_the_way_each_one_matched(self) -> None:
        sent = {"duration": "9", "end_user_id": demo_marker("clip", 1)}
        calls = (
            Call(
                "a", CLIP, {"duration": "4", "end_user_id": demo_marker("clip", 1)}, charged_usd=1.5
            ),
            Call("b", CLIP, sent, "failed"),
        )
        status = status_for(plan_of(request()), *calls)

        document = status_document("plan.json", status, standings(status))

        first = rows_of(document, "requests")[0]
        assert [
            (call["tool_use_id"], call["match"], call["take"], call["marker"])
            for call in rows_of(first, "calls")
        ] == [
            ("a", "take", 1, demo_marker("clip", 1)),
            ("b", "altered", None, demo_marker("clip", 1)),
        ]
        assert first["state"] == "verified"
        assert first["take"] == 1
        assert first["next_take"] == 2
        assert first["money"] == {"held_usd": 0.0, "charged_usd": 1.5}

    def test_a_call_is_described_by_what_the_ledger_knows_of_it(self) -> None:
        status = status_of(Call("p1", PLATE, PIER, charged_usd=0.08, started=NOON))

        document = status_document("plan.json", status, standings(status))

        call = rows_of(rows_of(document, "requests")[0], "calls")[0]
        assert call == {
            "tool_use_id": "p1",
            "endpoint": PLATE,
            "input_sha256": input_sha256(PIER),
            "state": "verified",
            "match": "take",
            "take": None,
            "marker": None,
            "request_id": "req-p1",
            "started_at": "2026-10-24T12:00Z",
            "usd_reserved": 2.0,
            "usd_charged": 0.08,
            "error_kind": None,
        }

    def test_a_call_that_belongs_to_no_request_is_listed_as_ad_hoc(self) -> None:
        status = status_of(Call("x1", "vendor/x", {"p": 1}, "pending"))

        document = status_document("plan.json", status, standings(status))

        assert [
            (c["tool_use_id"], c["match"], c["usd_charged"]) for c in rows_of(document, "ad_hoc")
        ] == [("x1", "ad_hoc", None)]

    def test_a_call_that_failed_names_the_kind_of_failure_and_costs_nothing(self) -> None:
        status = status_of(Call("p1", PLATE, PIER, "failed"))

        document = status_document("plan.json", status, standings(status))

        call = rows_of(rows_of(document, "requests")[0], "calls")[0]
        assert (call["state"], call["error_kind"], call["usd_charged"]) == ("failed", "server", 0.0)

    def test_a_damaged_ledger_is_part_of_the_document(self) -> None:
        status = replace(status_of(), damaged_lines=3, cut_off_row=True)

        document = status_document("plan.json", status, standings(status))

        assert document["ledger"] == {"damaged_lines": 3, "cut_off_row": True}

    def test_a_request_has_its_standing_what_it_waits_for_and_its_estimate(self) -> None:
        status = status_for(plan_of(plate(), clip_from("plate", est_usd=0.9)))

        document = status_document("plan.json", status, standings(status))

        shot = rows_of(document, "requests")[1]
        assert (shot["id"], shot["kind"], shot["endpoint"]) == ("shot", "video", FROM_IMAGES)
        assert shot["standing"] == {"id": "shot", "kind": "blocked", "reason": "waits for plate"}
        assert shot["waiting_for"] == ["plate"]
        assert shot["est_usd"] == 0.9
        assert shot["state"] == "planned"
        assert shot["take"] is None
        assert shot["next_take"] == 1

    def test_the_document_is_plain_json(self) -> None:
        status = status_of(*STATUS_CALLS)

        text = json.dumps(status_document("plan.json", status, standings(status)))

        assert json.loads(text)["requests"][1]["calls"][0]["state"] == "pending"


class TestProblemsNotice:
    def test_a_plan_without_problems_is_not_warned_about(self) -> None:
        assert problems_notice("plan.json", 0) == ""

    @pytest.mark.parametrize(
        ("path", "as_typed"),
        [
            ("plan.json", "plan.json"),
            ("my plan.json", "'my plan.json'"),
            ("my\nplan.json", "'my plan.json'"),
        ],
        ids=["plain", "space", "newline"],
    )
    def test_a_plan_with_problems_points_to_the_check_that_lists_them(
        self, path: str, as_typed: str
    ) -> None:
        assert problems_notice(path, 2) == (
            f"falkit: warning: the plan has 2 problem(s); falkit plan check {as_typed} lists them\n"
        )


class TestLedgerNotice:
    @pytest.mark.parametrize(
        ("damaged", "cut", "found"),
        [
            (2, False, "2 damaged line(s)"),
            (0, True, "a cut-off last row"),
            (1, True, "1 damaged line(s) and a cut-off last row"),
        ],
        ids=["damaged", "cut off", "both"],
    )
    def test_a_damaged_ledger_is_warned_about(self, damaged: int, cut: bool, found: str) -> None:
        status = replace(status_of(), damaged_lines=damaged, cut_off_row=cut)

        assert ledger_notice(status) == (
            f"falkit: warning: the ledger has {found}; falkit may not know every call\n"
        )

    def test_a_clean_ledger_is_not_warned_about(self) -> None:
        assert ledger_notice(status_of()) == ""


def test_an_offer_chosen_from_a_real_status_prints_its_own_hash() -> None:
    result = choose(status_of(), shipped_estimator())

    assert result.offer is not None
    assert f"input_sha256: {result.offer.sha256}\n" in next_text("plan.json", result)
