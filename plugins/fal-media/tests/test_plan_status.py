"""Where each request of a plan stands, read from the ledger by endpoint and input hash."""

from __future__ import annotations

import logging
from collections.abc import Iterable

import pytest
from fal_adopt_docs import adopted_row
from fal_ledger_docs import PutRaw, event, make_entry, state_of
from fal_plan_docs import (
    CALL_STATES,
    CLIP,
    CLIP_A1,
    CLIP_A2,
    FROM_IMAGES,
    IMAGE_TO_VIDEO,
    LINK,
    OTHER_LINK,
    PIER,
    PLATE,
    VOICE,
    Call,
    Json,
    clip_from,
    demo_marker,
    linked,
    plan_of,
    plate,
    request,
    rows_of,
    shipped_schemas,
    shot_payload,
    status_for,
    voice,
)
from falkit.ledger import Ledger
from falkit.ledger_entry import Entry, OutputUrl
from falkit.ledger_events import Event
from falkit.ledger_money import Totals
from falkit.ledger_pick import PICK_TOPIC, TakePick, pick_fields
from falkit.plan_input import SEED_FIELD, TEXT_SLOT, MarkerSlot, SeedRange, marker_seed
from falkit.plan_model import Defaults, Plan
from falkit.plan_schema import PlanSchemas
from falkit.plan_status import (
    PLANNED,
    PlanStatus,
    StepStatus,
    Take,
    best_take,
    build_status,
    output_url,
    status_as_sent,
)
from falkit.schemas import PinnedSchemas

SHA_A, SHA_B = "a" * 64, "b" * 64
IN_FLIGHT = {"reserved", "pending", "orphaned"}
NOT_VERIFIED = [state for state in CALL_STATES if state != "verified"]
NO_RESULT = [state for state in CALL_STATES if state not in {"completed", "fetched", "verified"}]


def reviewed(sha: str, verdict: str, when: float) -> Event:
    fields = {"reason": "the camera pulls back"} if verdict == "redo" else {}
    return event(
        "reviewed", when, tool_use_id=CALLS_OF[sha], file_sha256=sha, verdict=verdict, **fields
    )


CALLS_OF = {SHA_A: "a", SHA_B: "b"}


def ids_of(entries: Iterable[Entry]) -> list[str]:
    return [entry.tool_use_id for entry in entries]


class TestMatchingByEndpointAndInput:
    def test_an_empty_ledger_leaves_every_request_planned(self) -> None:
        status = status_for(plan_of(plate(), voice()))

        assert [(item.step.id, item.state) for item in status.steps] == [
            ("plate", PLANNED),
            ("voice", PLANNED),
        ]
        assert status.ad_hoc == ()
        assert not status.in_flight

    def test_a_call_with_the_endpoint_and_input_of_a_request_is_a_take_of_it(self) -> None:
        status = status_for(plan_of(plate()), Call("t1", PLATE, PIER))

        assert ids_of(take.entry for take in status.steps[0].takes) == ["t1"]
        assert status.steps[0].state == "verified"
        assert status.ad_hoc == ()

    @pytest.mark.parametrize(
        ("endpoint", "payload"),
        [
            (PLATE, {"prompt": "another pier"}),
            (PLATE, PIER | {"seed": 7}),
            ("fal-ai/nano-banana-2", PIER),
        ],
        ids=["other prompt", "extra field", "other endpoint"],
    )
    def test_a_call_that_differs_is_ad_hoc_and_leaves_the_request_planned(
        self, endpoint: str, payload: Json
    ) -> None:
        status = status_for(plan_of(plate()), Call("t1", endpoint, payload))

        assert status.steps[0].state == PLANNED
        assert ids_of(status.ad_hoc) == ["t1"]

    def test_a_video_call_without_the_marker_is_ad_hoc(self) -> None:
        status = status_for(plan_of(request()), Call("t1", CLIP, {"duration": "4"}))

        assert status.steps[0].state == PLANNED
        assert ids_of(status.ad_hoc) == ["t1"]

    def test_a_video_call_matches_with_the_defaults_of_the_plan_filled_in(self) -> None:
        defaults = {"resolution": "720p", "aspect_ratio": "9:16", "generate_audio": False}
        sent = CLIP_A1 | defaults

        status = status_for(plan_of(request(), defaults=defaults), Call("t1", CLIP, sent))

        assert status.steps[0].state == "verified"

    def test_a_video_call_without_the_defaults_is_not_a_take_of_the_request(self) -> None:
        document = plan_of(request(), defaults={"resolution": "720p"})

        status = status_for(document, Call("t1", CLIP, CLIP_A1))

        assert status.steps[0].state == PLANNED
        assert ids_of(status.steps[0].altered) == ["t1"]

    def test_the_defaults_of_the_plan_do_not_reach_an_image_request(self) -> None:
        document = plan_of(plate(), defaults={"resolution": "720p"})

        assert status_for(document, Call("t1", PLATE, PIER)).steps[0].state == "verified"

    @pytest.mark.parametrize(
        "earlier",
        [[Call("p1", PLATE, PIER)], []],
        ids=["the dependency has its result", "the dependency was never called"],
    )
    def test_a_call_that_sent_the_text_of_a_reference_is_nobodys_take(
        self, earlier: list[Call]
    ) -> None:
        document = plan_of(plate(), linked("view", "plate"))
        sent = Call("v1", PLATE, {"prompt": "view", "image_urls": ["@ref:plate"]})

        status = status_for(document, *earlier, sent)

        assert status.steps[1].state == PLANNED
        assert ids_of(status.ad_hoc) == ["v1"]

    def test_one_input_asked_for_by_two_requests_goes_to_the_first(self) -> None:
        document = plan_of(plate(id="p1"), plate(id="p2"))

        status = status_for(document, Call("t1", PLATE, PIER))

        assert [item.state for item in status.steps] == ["verified", PLANNED]

    def test_every_call_of_an_unmarked_request_is_a_take_of_it_in_ledger_order(self) -> None:
        calls = (Call("t1", PLATE, PIER, "failed"), Call("t2", PLATE, PIER, started=200.0))

        status = status_for(plan_of(plate()), *calls)

        assert [(take.entry.tool_use_id, take.attempt) for take in status.steps[0].takes] == [
            ("t1", None),
            ("t2", None),
        ]

    def test_the_entries_of_a_request_are_its_takes_and_its_altered_calls(self) -> None:
        sent = {"duration": "9", "end_user_id": demo_marker("clip", 1)}

        status = status_for(plan_of(request()), Call("t1", CLIP, CLIP_A1), Call("t2", CLIP, sent))

        assert ids_of(status.steps[0].entries) == ["t1", "t2"]


class TestTakesOfMarkedRequests:
    def test_the_marker_of_a_call_names_its_request_and_its_take_number(self) -> None:
        calls = (Call("t1", CLIP, CLIP_A1, "failed"), Call("t2", CLIP, CLIP_A2))

        status = status_for(plan_of(request()), *calls)

        assert [(take.entry.tool_use_id, take.attempt) for take in status.steps[0].takes] == [
            ("t1", 1),
            ("t2", 2),
        ]

    def test_takes_are_listed_by_take_number_whatever_the_ledger_order(self) -> None:
        calls = (Call("t2", CLIP, CLIP_A2, started=100.0), Call("t1", CLIP, CLIP_A1, started=200.0))

        status = status_for(plan_of(request()), *calls)

        assert [take.attempt for take in status.steps[0].takes] == [1, 2]

    @pytest.mark.parametrize(
        ("seen", "next_take"),
        [((), 1), ((1,), 2), ((2,), 3), ((1, 3), 4), ((1, 2, 3), 4)],
    )
    def test_the_next_take_number_follows_the_highest_one_seen(
        self, seen: tuple[int, ...], next_take: int
    ) -> None:
        calls = [
            Call(f"t{n}", CLIP, {"duration": "4", "end_user_id": f"clip-a{n}"}, "failed")
            for n in seen
        ]

        status = status_for(plan_of(request()), *calls)

        assert status.steps[0].next_attempt == next_take

    def test_a_request_of_an_endpoint_without_a_marker_has_no_take_number(self) -> None:
        assert status_for(plan_of(voice())).steps[0].next_attempt is None

    def test_the_next_take_writes_the_marker_of_its_number(self) -> None:
        item = status_for(plan_of(request()), Call("t1", CLIP, CLIP_A1, "failed")).steps[0]

        assert item.next_marker == demo_marker("clip", 2)

    def test_a_request_with_no_take_number_writes_no_marker(self) -> None:
        assert status_for(plan_of(voice())).steps[0].next_marker is None

    def test_a_call_with_the_marker_of_a_request_but_another_input_is_altered(self) -> None:
        sent = {"duration": "9", "end_user_id": demo_marker("clip", 1)}

        status = status_for(plan_of(request()), Call("t1", CLIP, sent, "pending"))

        item = status.steps[0]
        assert item.state == PLANNED
        assert item.takes == ()
        assert ids_of(item.altered) == ["t1"]
        assert item.next_attempt == 2
        assert status.ad_hoc == ()

    def test_an_altered_call_that_is_still_out_holds_the_request(self) -> None:
        sent = {"duration": "9", "end_user_id": demo_marker("clip", 1)}

        status = status_for(plan_of(request()), Call("t1", CLIP, sent, "pending"))

        assert status.steps[0].in_flight
        assert status.in_flight

    def test_an_altered_call_that_is_over_holds_nothing(self) -> None:
        sent = {"duration": "9", "end_user_id": demo_marker("clip", 1)}

        status = status_for(plan_of(request()), Call("t1", CLIP, sent, "verified"))

        assert not status.steps[0].in_flight
        assert ids_of(status.steps[0].altered) == ["t1"]

    @pytest.mark.parametrize(
        ("endpoint", "marker"),
        [
            (CLIP, demo_marker("ghost", 1)),
            (FROM_IMAGES, demo_marker("clip", 1)),
            (CLIP, "clip"),
            (CLIP, demo_marker("clip", 0)),
            (CLIP, "clip-1"),
            (CLIP, demo_marker("Clip", 1)),
        ],
        ids=["unknown request", "other endpoint", "no take", "take zero", "no a", "other case"],
    )
    def test_a_marker_that_names_no_take_of_the_request_leaves_the_call_ad_hoc(
        self, endpoint: str, marker: str
    ) -> None:
        sent = {"duration": "9", "end_user_id": marker}

        status = status_for(plan_of(request()), Call("t1", endpoint, sent))

        assert ids_of(status.ad_hoc) == ["t1"]
        assert status.steps[0].altered == ()
        assert status.steps[0].next_attempt == 1

    def test_only_a_request_of_a_marked_endpoint_has_takes_and_altered_calls(self) -> None:
        sent = {"prompt": "another pier", "end_user_id": demo_marker("plate", 1)}

        status = status_for(plan_of(plate()), Call("t1", PLATE, sent))

        assert ids_of(status.ad_hoc) == ["t1"]
        assert status.steps[0].altered == ()

    def test_a_marker_the_guard_had_to_cut_names_no_take_and_leaves_the_call_ad_hoc(
        self,
    ) -> None:
        long_id = "x" * 109
        sent = {"duration": "9", "end_user_id": f"{long_id}-a100"}

        status = status_for(plan_of(request(id=long_id)), Call("t1", CLIP, sent))

        item = status.steps[0]
        assert (item.takes, item.altered, item.next_attempt) == ((), (), 1)
        assert ids_of(status.ad_hoc) == ["t1"]


# Plates as an endpoint without `end_user_id` that takes a whole-number seed marks them.
SEEDED_SLOTS = {PLATE: MarkerSlot(SEED_FIELD, SeedRange()), CLIP: TEXT_SLOT}


def seeded_status(document: Plan, *calls: Call) -> PlanStatus:
    return build_status(document, state_of(*rows_of(*calls)), SEEDED_SLOTS)


def seed_of(take: int, step: str = "plate") -> int:
    return marker_seed(step, take, SeedRange())


def taken(item_takes: Iterable[Take]) -> list[tuple[str, int | None]]:
    return [(take.entry.tool_use_id, take.attempt) for take in item_takes]


class TestTakesMarkedByTheSeed:
    @pytest.mark.parametrize("count", [1, 2, 5])
    def test_the_seed_of_a_call_is_recomputed_to_the_take_that_sent_it(self, count: int) -> None:
        calls = [
            Call(f"t{n}", PLATE, PIER | {"seed": seed_of(n)}, "failed") for n in range(count, 0, -1)
        ]

        item = seeded_status(plan_of(plate()), *calls).steps[0]

        assert taken(item.takes) == [(f"t{n}", n) for n in range(1, count + 1)]
        assert item.next_attempt == count + 1
        assert item.next_marker == seed_of(count + 1)

    def test_a_call_from_before_the_seed_marked_takes_still_stands_for_the_request(
        self,
    ) -> None:
        item = seeded_status(plan_of(plate()), Call("t0", PLATE, PIER)).steps[0]

        assert taken(item.takes) == [("t0", None)]
        assert item.state == "verified"
        assert item.next_attempt == 1

    def test_a_seeded_retake_stands_over_the_call_from_before(self) -> None:
        calls = (Call("t0", PLATE, PIER), Call("t1", PLATE, PIER | {"seed": seed_of(1)}))

        item = seeded_status(plan_of(plate()), *calls).steps[0]

        assert taken(item.takes) == [("t0", None), ("t1", 1)]
        assert item.chosen is not None
        assert item.chosen.entry.tool_use_id == "t1"
        assert item.next_attempt == 2

    def test_a_call_with_the_seed_of_a_take_but_another_input_is_altered(self) -> None:
        sent = {"prompt": "another pier", "seed": seed_of(1)}

        status = seeded_status(plan_of(plate()), Call("t1", PLATE, sent, "pending"))

        item = status.steps[0]
        assert (item.takes, ids_of(item.altered), item.next_attempt) == ((), ["t1"], 2)
        assert status.ad_hoc == ()

    @pytest.mark.parametrize(
        "seed", [7, seed_of(1, "other"), seed_of(3)], ids=["own", "other id", "past the count"]
    )
    def test_a_seed_that_is_no_take_found_leaves_the_call_ad_hoc(self, seed: int) -> None:
        status = seeded_status(plan_of(plate()), Call("t1", PLATE, PIER | {"seed": seed}))

        assert ids_of(status.ad_hoc) == ["t1"]
        assert status.steps[0].next_attempt == 1

    def test_two_requests_with_one_input_are_told_apart_by_the_seed(self) -> None:
        sent = Call("t1", PLATE, PIER | {"seed": seed_of(1, "p2")})

        status = seeded_status(plan_of(plate(id="p1"), plate(id="p2")), sent)

        assert [taken(item.takes) for item in status.steps] == [[], [("t1", 1)]]

    def test_an_id_too_long_for_a_marker_matches_only_the_calls_without_one(self) -> None:
        long_id = "x" * 118
        calls = (Call("t0", PLATE, PIER), Call("t1", PLATE, PIER | {"seed": 5}))

        status = seeded_status(plan_of(plate(id=long_id)), *calls)

        assert taken(status.steps[0].takes) == [("t0", None)]
        assert ids_of(status.ad_hoc) == ["t1"]

    def test_the_text_marker_of_another_endpoint_is_read_as_before(self) -> None:
        status = seeded_status(
            plan_of(request()),
            Call("t1", CLIP, {"duration": "4", "end_user_id": "clip-a1"}, legacy=True),
        )

        assert taken(status.steps[0].takes) == [("t1", 1)]

    def test_an_adopted_call_keeps_the_take_its_seed_names(self) -> None:
        reworded: Json = {"prompt": "a pier in the first light"}
        first = Call("p0", PLATE, PIER | {"seed": seed_of(1)}, "failed")
        second = Call("p1", PLATE, PIER | {"seed": seed_of(2)})
        rows = (*rows_of(first, second), adopted_row("p1", "plate", reworded))

        status = build_status(plan_of(plate(input=reworded)), state_of(*rows), SEEDED_SLOTS)

        [take] = status.steps[0].takes
        assert (take.entry.tool_use_id, take.attempt, take.adopted is not None) == ("p1", 2, True)

    def test_a_status_with_no_take_number_writes_no_marker_whatever_the_slot(self) -> None:
        item = StepStatus(plan_of(plate()).steps[0], (), (), (), None, slot=SEEDED_SLOTS[PLATE])

        assert item.next_marker is None


class TestWhichTakeStandsForTheRequest:
    @pytest.mark.parametrize("state", CALL_STATES)
    def test_a_request_with_one_call_is_in_the_state_of_the_ledger(self, state: str) -> None:
        status = status_for(plan_of(plate()), Call("t1", PLATE, PIER, state))

        assert status.steps[0].state == state

    @pytest.mark.parametrize(
        ("better", "worse"),
        [
            ("verified", "fetched"),
            ("fetched", "completed"),
            ("completed", "pending"),
            ("completed", "reserved"),
            ("completed", "orphaned"),
            ("pending", "failed"),
            ("reserved", "refused"),
            ("orphaned", "cancelled"),
            ("pending", "released"),
        ],
    )
    def test_the_better_result_stands_for_the_request_whatever_the_take_numbers(
        self, better: str, worse: str
    ) -> None:
        first = (Call("a", CLIP, CLIP_A1, better), Call("b", CLIP, CLIP_A2, worse))
        second = (Call("a", CLIP, CLIP_A1, worse), Call("b", CLIP, CLIP_A2, better))

        status_first = status_for(plan_of(request()), *first)
        status_second = status_for(plan_of(request()), *second)

        assert status_first.steps[0].state == better
        assert status_second.steps[0].state == better
        assert status_first.steps[0].chosen is not None
        assert status_first.steps[0].chosen.entry.tool_use_id == "a"
        assert status_second.steps[0].chosen is not None
        assert status_second.steps[0].chosen.entry.tool_use_id == "b"

    @pytest.mark.parametrize("state", ["verified", "fetched", "pending", "failed"])
    def test_of_two_takes_in_one_state_the_later_take_number_stands(self, state: str) -> None:
        calls = (Call("a", CLIP, CLIP_A1, state, started=300.0), Call("b", CLIP, CLIP_A2, state))

        chosen = status_for(plan_of(request()), *calls).steps[0].chosen

        assert chosen is not None
        assert chosen.entry.tool_use_id == "b"

    def test_of_two_unmarked_takes_in_one_state_the_later_start_stands(self) -> None:
        early = Call("a", PLATE, PIER, started=100.0)
        late = Call("b", PLATE, PIER, started=200.0)

        first = status_for(plan_of(plate()), early, late).steps[0].chosen
        second = status_for(plan_of(plate()), late, early).steps[0].chosen

        assert first is not None
        assert second is not None
        assert (first.entry.tool_use_id, second.entry.tool_use_id) == ("b", "b")

    def test_a_passed_take_stands_for_the_request_over_a_newer_one_sent_back(self) -> None:
        first = Call("a", CLIP, CLIP_A1, file_sha256=SHA_A)
        second = Call("b", CLIP, CLIP_A2, file_sha256=SHA_B)
        rows = [
            *rows_of(first, second),
            reviewed(SHA_A, "pass", 300.0),
            reviewed(SHA_B, "redo", 200.0),
        ]

        chosen = (
            status_as_sent(plan_of(request()), state_of(*rows), shipped_schemas()).steps[0].chosen
        )

        assert chosen is not None
        assert chosen.entry.tool_use_id == "a"

    def test_the_newer_of_two_passed_takes_stands(self) -> None:
        first = Call("a", CLIP, CLIP_A1, file_sha256=SHA_A)
        second = Call("b", CLIP, CLIP_A2, file_sha256=SHA_B)
        rows = [
            *rows_of(first, second),
            reviewed(SHA_A, "pass", 300.0),
            reviewed(SHA_B, "pass", 200.0),
        ]

        chosen = (
            status_as_sent(plan_of(request()), state_of(*rows), shipped_schemas()).steps[0].chosen
        )

        assert chosen is not None
        assert chosen.entry.tool_use_id == "b"

    def test_with_no_pass_anywhere_the_newer_take_stands(self) -> None:
        first = Call("a", CLIP, CLIP_A1, file_sha256=SHA_A)
        second = Call("b", CLIP, CLIP_A2, file_sha256=SHA_B)
        rows = [*rows_of(first, second), reviewed(SHA_B, "redo", 200.0)]

        assert self.stands(rows) == "b"

    def stands(self, rows: list[Event]) -> str | None:
        status = status_as_sent(plan_of(request()), state_of(*rows), shipped_schemas())
        chosen = status.steps[0].chosen
        return None if chosen is None else chosen.entry.tool_use_id

    def kept_rows(self, **changes: object) -> list[Event]:
        first = Call("a", CLIP, CLIP_A1, file_sha256=SHA_A)
        second = Call("b", CLIP, CLIP_A2, file_sha256=SHA_B)
        pick = TakePick("demo", "clip", ("s1", "s2"), "a", SHA_A, ("b",), True, True, "x", "user")
        return [
            *rows_of(first, second),
            reviewed(SHA_A, "pass", 300.0),
            reviewed(SHA_B, "pass", 200.0),
            event("note", 400.0, topic=PICK_TOPIC, **(pick_fields(pick) | changes)),
        ]

    def test_a_take_the_user_applied_a_pick_for_stands_over_a_newer_passed_one(self) -> None:
        assert self.stands(self.kept_rows()) == "a"

    def test_a_picked_take_stands_over_a_newer_one_that_passed_when_it_has_no_verdict_itself(
        self,
    ) -> None:
        first = Call("a", CLIP, CLIP_A1, file_sha256=SHA_A)
        second = Call("b", CLIP, CLIP_A2, file_sha256=SHA_B)
        pick = TakePick("demo", "clip", ("s1", "s2"), "a", SHA_A, ("b",), True, True, "x", "user")
        rows = [
            *rows_of(first, second),
            reviewed(SHA_B, "pass", 200.0),
            event("note", 400.0, topic=PICK_TOPIC, **pick_fields(pick)),
        ]

        assert self.stands(rows) == "a"

    def test_a_pick_not_yet_applied_chooses_nothing(self) -> None:
        assert self.stands(self.kept_rows(applied=False)) == "b"

    def test_a_pick_of_other_bytes_chooses_nothing(self) -> None:
        assert self.stands(self.kept_rows(sha256=SHA_B)) == "b"

    def test_a_pick_of_another_request_chooses_nothing_here(self) -> None:
        assert self.stands(self.kept_rows(step_id="other")) == "b"

    def test_a_pick_names_the_call_when_two_calls_made_the_same_bytes(self) -> None:
        calls = (
            Call("a", CLIP, CLIP_A1, file_sha256=SHA_A),
            Call("b", CLIP, CLIP_A2, file_sha256=SHA_A),
        )
        rows = [*rows_of(*calls)]
        for call in ("a", "b"):
            rows.append(
                event("reviewed", 300.0, tool_use_id=call, file_sha256=SHA_A, verdict="pass")
            )
        pick = TakePick("demo", "clip", ("s1", "s2"), "a", SHA_A, ("b",), True, True, "x", "user")
        rows.append(event("note", 400.0, topic=PICK_TOPIC, **pick_fields(pick)))

        assert self.stands(rows) == "a"

    def test_a_kept_take_later_sent_back_no_longer_stands(self) -> None:
        rows = [*self.kept_rows(), reviewed(SHA_A, "redo", 500.0)]

        assert self.stands(rows) == "b"

    def test_a_request_without_calls_has_no_chosen_take(self) -> None:
        assert status_for(plan_of(plate())).steps[0].chosen is None

    def test_best_take_of_nothing_is_nothing(self) -> None:
        assert best_take([]) is None

    def test_a_take_ranks_by_state_then_take_number_then_start(self) -> None:
        verified = Take(make_entry(state="verified", started_at=1.0), 1)
        failed_later = Take(make_entry(state="failed", started_at=9.0), 5)

        assert verified.standing[3:] == (4, 1, 1.0)
        assert failed_later.standing[3:] == (0, 5, 9.0)
        assert Take(make_entry(state="pending"), None).standing[3:5] == (1, 0)


class TestOutputsOfFinishedRequests:
    @pytest.mark.parametrize("state", ["completed", "fetched", "verified"])
    def test_a_request_with_a_result_gives_the_link_of_its_output(self, state: str) -> None:
        status = status_for(plan_of(plate()), Call("t1", PLATE, PIER, state, url=LINK))

        assert status.outputs == {"plate": LINK}

    @pytest.mark.parametrize("state", NO_RESULT)
    def test_a_request_without_a_result_gives_no_link(self, state: str) -> None:
        assert status_for(plan_of(plate()), Call("t1", PLATE, PIER, state)).outputs == {}

    def test_the_link_of_the_fetched_file_wins_over_the_link_of_the_job(self) -> None:
        call = Call("t1", PLATE, PIER, url=LINK, file_url=OTHER_LINK)

        assert status_for(plan_of(plate()), call).outputs == {"plate": OTHER_LINK}

    def test_without_a_fetch_the_link_is_the_first_of_the_job(self) -> None:
        status = status_for(plan_of(plate()), Call("t1", PLATE, PIER, "completed", url=LINK))

        assert status.outputs == {"plate": LINK}

    def test_a_call_of_several_pictures_gives_a_link_for_each_from_the_second_on(self) -> None:
        call = Call("t1", PLATE, PIER, url=LINK, more_files=(("two.png", "2" * 64, OTHER_LINK),))

        status = status_for(plan_of(plate()), call)

        assert status.outputs == {"plate": LINK, "plate#2": OTHER_LINK}

    def test_a_job_not_yet_fetched_gives_the_links_of_its_result_in_order(self) -> None:
        call = Call(
            "t1",
            PLATE,
            PIER,
            "completed",
            url=LINK,
            more_files=(("two.png", "2" * 64, OTHER_LINK),),
        )

        assert status_for(plan_of(plate()), call).outputs == {"plate": LINK, "plate#2": OTHER_LINK}

    def test_a_result_that_names_no_file_gives_no_link(self) -> None:
        status = status_for(plan_of(plate()), Call("t1", PLATE, PIER, url=None))

        assert status.outputs == {}

    def test_the_link_comes_from_the_take_that_stands_for_the_request(self) -> None:
        calls = (
            Call("a", CLIP, CLIP_A1, url=LINK),
            Call("b", CLIP, CLIP_A2, "failed", url=OTHER_LINK),
        )

        assert status_for(plan_of(request()), *calls).outputs == {"clip": LINK}

    def test_the_link_of_a_better_take_is_not_taken_from_a_worse_one(self) -> None:
        calls = (
            Call("a", CLIP, CLIP_A1, "fetched", url=LINK),
            Call("b", CLIP, CLIP_A2, "completed", url=OTHER_LINK),
        )

        assert status_for(plan_of(request()), *calls).outputs == {"clip": LINK}


class TestRequestsThatReferToOthers:
    DOCUMENT_STEPS = (plate(), clip_from("plate"))

    def test_a_call_made_with_the_link_of_the_result_is_a_take_of_the_request(self) -> None:
        calls = (
            Call("p1", PLATE, PIER, url=LINK),
            Call("s1", FROM_IMAGES, shot_payload(LINK)),
        )

        status = status_for(plan_of(*self.DOCUMENT_STEPS), *calls)

        assert [item.state for item in status.steps] == ["verified", "verified"]
        assert status.ad_hoc == ()

    def test_the_link_of_the_fetched_file_is_the_one_a_call_is_matched_by(self) -> None:
        plate_call = Call("p1", PLATE, PIER, url=LINK, file_url=OTHER_LINK)

        by_file = status_for(
            plan_of(*self.DOCUMENT_STEPS),
            plate_call,
            Call("s1", FROM_IMAGES, shot_payload(OTHER_LINK)),
        )
        by_job = status_for(
            plan_of(*self.DOCUMENT_STEPS),
            plate_call,
            Call("s1", FROM_IMAGES, shot_payload(LINK)),
        )

        assert by_file.steps[1].state == "verified"
        assert by_job.steps[1].state == PLANNED
        assert ids_of(by_job.steps[1].altered) == ["s1"]

    def test_a_call_made_before_the_result_existed_is_not_a_take(self) -> None:
        calls = (Call("p1", PLATE, PIER, "pending"), Call("s1", FROM_IMAGES, shot_payload(LINK)))

        status = status_for(plan_of(*self.DOCUMENT_STEPS), *calls)

        assert status.steps[1].state == PLANNED
        assert ids_of(status.steps[1].altered) == ["s1"]

    def test_a_new_take_of_the_dependency_frees_the_calls_made_with_the_old_link(self) -> None:
        calls = (
            Call("p1", PLATE, PIER, url=LINK, started=100.0),
            Call("s1", FROM_IMAGES, shot_payload(LINK), started=200.0),
            Call("p2", PLATE, PIER, url=OTHER_LINK, started=300.0),
        )

        status = status_for(plan_of(*self.DOCUMENT_STEPS), *calls)

        assert status.outputs["plate"] == OTHER_LINK
        assert status.steps[1].state == PLANNED
        assert status.steps[1].waiting_for == ()
        assert ids_of(status.steps[1].altered) == ["s1"]

    def test_a_verified_dependency_without_a_link_leaves_its_dependent_planned(self) -> None:
        calls = (Call("p1", PLATE, PIER, url=None), Call("s1", FROM_IMAGES, shot_payload(LINK)))

        status = status_for(plan_of(*self.DOCUMENT_STEPS), *calls)

        assert status.steps[1].state == PLANNED
        assert status.steps[1].waiting_for == ()
        assert "plate" not in status.outputs


class TestWhatARequestWaitsFor:
    DOCUMENT_STEPS = (plate(), clip_from("plate"))

    @pytest.mark.parametrize("state", NOT_VERIFIED)
    def test_a_dependency_that_is_not_verified_is_waited_for(self, state: str) -> None:
        status = status_for(plan_of(*self.DOCUMENT_STEPS), Call("p1", PLATE, PIER, state))

        assert status.steps[1].waiting_for == ("plate",)

    def test_a_verified_dependency_is_not_waited_for(self) -> None:
        status = status_for(plan_of(*self.DOCUMENT_STEPS), Call("p1", PLATE, PIER))

        assert status.steps[1].waiting_for == ()

    def test_a_request_without_dependencies_waits_for_nothing(self) -> None:
        assert status_for(plan_of(*self.DOCUMENT_STEPS)).steps[0].waiting_for == ()

    def test_dependencies_by_depends_on_and_by_reference_are_both_waited_for(self) -> None:
        dependent = linked("c", "a", by="ref") | {"depends_on": ["b"]}
        document = plan_of(plate(id="a"), plate(id="b", input={"prompt": "b"}), dependent)

        waiting = status_for(document).steps[2].waiting_for
        after_b = status_for(document, Call("t1", PLATE, {"prompt": "b"})).steps[2].waiting_for

        assert waiting == ("b", "a")
        assert after_b == ("a",)

    def test_a_dependency_that_is_not_in_the_plan_is_waited_for_and_never_raises(self) -> None:
        status = status_for(plan_of(linked("c", "ghost")))

        assert status.steps[0].waiting_for == ("ghost",)


class TestCallsOutsideThePlan:
    def test_calls_that_match_no_request_are_listed_newest_first(self) -> None:
        calls = (
            Call("a", "vendor/x", {"p": 1}, started=100.0),
            Call("b", "vendor/x", {"p": 2}, started=200.0),
            Call("c", PLATE, PIER, started=300.0),
        )

        status = status_for(plan_of(plate()), *calls)

        assert ids_of(status.ad_hoc) == ["b", "a"]

    def test_a_call_that_matches_a_request_is_not_ad_hoc(self) -> None:
        status = status_for(plan_of(plate()), Call("a", PLATE, PIER))

        assert status.ad_hoc == ()

    def test_the_money_of_the_plan_and_of_the_other_calls_is_counted_apart(self) -> None:
        calls = (
            Call("t1", PLATE, PIER, charged_usd=0.3),
            Call("t2", VOICE, {"text": "Good morning"}, "pending", reserved_usd=2.0),
            Call("t3", "vendor/x", {"p": 1}, "pending", reserved_usd=5.0),
        )

        status = status_for(plan_of(plate(), voice()), *calls)

        assert status.money == Totals(held_usd=2.0, charged_usd=0.3)
        assert status.steps[0].money == Totals(charged_usd=0.3)
        assert status.steps[1].money == Totals(held_usd=2.0)
        assert status.ad_hoc_money == Totals(held_usd=5.0)

    def test_every_take_of_a_request_is_in_its_money(self) -> None:
        calls = (
            Call("a", CLIP, CLIP_A1, charged_usd=1.5),
            Call("b", CLIP, CLIP_A2, "pending", reserved_usd=3.0),
        )

        status = status_for(plan_of(request()), *calls)

        assert status.steps[0].money == Totals(3.0, 1.5)
        assert status.money == Totals(3.0, 1.5)

    def test_an_altered_call_is_in_the_money_of_its_request(self) -> None:
        sent = {"duration": "9", "end_user_id": demo_marker("clip", 1)}

        status = status_for(plan_of(request()), Call("t1", CLIP, sent, "pending", reserved_usd=3.0))

        assert status.steps[0].money == Totals(held_usd=3.0)
        assert status.ad_hoc_money == Totals()


class TestOutputUrl:
    def test_a_call_without_files_or_links_gives_none(self) -> None:
        assert output_url(make_entry()) is None

    def test_the_first_file_with_a_link_gives_it(self) -> None:
        files = ({"path": "a"}, {"path": "b", "url": LINK}, {"path": "c", "url": OTHER_LINK})

        assert output_url(make_entry(files=files)) == LINK

    @pytest.mark.parametrize("url", [None, "", 7])
    def test_a_file_whose_link_is_no_text_is_passed_over(self, url: object) -> None:
        assert output_url(make_entry(files=({"path": "a", "url": url},))) is None

    def test_without_files_the_first_link_of_the_job_gives_it(self) -> None:
        urls = (OutputUrl("a", LINK), OutputUrl("b", OTHER_LINK))

        assert output_url(make_entry(urls=urls)) == LINK

    def test_a_file_wins_over_the_links_of_the_job(self) -> None:
        entry = make_entry(urls=(OutputUrl("a", LINK),), files=({"url": OTHER_LINK},))

        assert output_url(entry) == OTHER_LINK


class TestStatusAsSent:
    @pytest.fixture
    def sent(self) -> Call:
        """The call that `plan next` makes for a request that takes the plan's aspect ratio."""
        payload = {
            "prompt": "a harbour",
            "aspect_ratio": "9:16",
            "end_user_id": demo_marker("wide", 1),
        }
        return Call("t1", CLIP, payload)

    @pytest.fixture
    def written(self) -> Plan:
        return plan_of(
            request(id="wide", input={"prompt": "a harbour"}), defaults={"aspect_ratio": "9:16"}
        )

    def test_a_call_made_with_the_defaults_its_endpoint_takes_belongs_to_the_request(
        self, written: Plan, sent: Call
    ) -> None:
        state = state_of(*rows_of(sent))

        status = status_as_sent(written, state, PlanSchemas(PinnedSchemas()))

        assert status.plan.defaults == Defaults()
        assert [(take.entry.tool_use_id, take.attempt) for take in status.steps[0].takes] == [
            ("t1", 1)
        ]
        assert status.ad_hoc == ()

    def test_a_default_the_endpoint_does_not_take_is_not_in_the_input_that_was_sent(self) -> None:
        given = {"image_url": LINK, "prompt": "waves"}
        shot = request(id="shot", endpoint=IMAGE_TO_VIDEO, input=given)
        sent = Call("t1", IMAGE_TO_VIDEO, {**given, "end_user_id": demo_marker("shot", 1)})
        written = plan_of(shot, defaults={"aspect_ratio": "9:16"})

        status = status_as_sent(written, state_of(*rows_of(sent)), PlanSchemas(PinnedSchemas()))

        assert ids_of(take.entry for take in status.steps[0].takes) == ["t1"]
        assert status.ad_hoc == ()

    def test_a_plan_that_is_already_as_sent_reads_the_same(self, written: Plan, sent: Call) -> None:
        schemas = PlanSchemas(PinnedSchemas())
        state = state_of(*rows_of(sent))
        first = status_as_sent(written, state, schemas)

        assert status_as_sent(first.plan, state, schemas) == first

    def test_a_plan_without_defaults_reads_as_it_is(self) -> None:
        status = status_as_sent(
            plan_of(plate()),
            state_of(*rows_of(Call("t1", PLATE, PIER))),
            PlanSchemas(PinnedSchemas()),
        )

        assert ids_of(take.entry for take in status.steps[0].takes) == ["t1"]

    @pytest.mark.parametrize("plan", [None, "plan.json", {"requests": []}], ids=repr)
    def test_only_a_plan_is_read(self, plan: object) -> None:
        with pytest.raises(ValueError, match="plan must be a Plan"):
            status_as_sent(plan, state_of(), PlanSchemas(PinnedSchemas()))  # type: ignore[arg-type]


class TestHealthOfTheLedger:
    def test_a_clean_ledger_reports_no_damage(self, ledger: Ledger) -> None:
        status = status_as_sent(plan_of(plate()), ledger.snapshot(), shipped_schemas())

        assert (status.damaged_lines, status.cut_off_row) == (0, False)

    def test_bad_lines_are_counted(self, ledger: Ledger, put_raw: PutRaw) -> None:
        put_raw(b"not a row\n{}\n")

        status = status_as_sent(plan_of(plate()), ledger.snapshot(), shipped_schemas())

        assert (status.damaged_lines, status.cut_off_row) == (2, False)

    def test_a_cut_off_last_row_is_reported(self, ledger: Ledger, put_raw: PutRaw) -> None:
        put_raw(b'{"v":1,"kind":"note"')

        status = status_as_sent(plan_of(plate()), ledger.snapshot(), shipped_schemas())

        assert (status.damaged_lines, status.cut_off_row) == (0, True)


class TestStatusOfOneRequest:
    def test_a_request_is_found_by_its_id(self) -> None:
        status = status_for(plan_of(plate(), voice()))

        found = status.status_of("voice")

        assert found is not None
        assert found.step.id == "voice"

    def test_an_id_that_is_not_in_the_plan_is_not_found(self) -> None:
        assert status_for(plan_of(plate())).status_of("ghost") is None


class TestWhatIsOut:
    @pytest.mark.parametrize("state", CALL_STATES)
    def test_a_request_is_out_only_while_its_call_is_reserved_pending_or_orphaned(
        self, state: str
    ) -> None:
        status = status_for(plan_of(plate()), Call("t1", PLATE, PIER, state))

        assert status.steps[0].in_flight is (state in IN_FLIGHT)
        assert status.in_flight is (state in IN_FLIGHT)

    def test_one_request_that_is_out_holds_the_plan(self) -> None:
        status = status_for(plan_of(plate(), voice()), Call("t1", PLATE, PIER, "pending"))

        assert status.in_flight
        assert [item.in_flight for item in status.steps] == [True, False]

    def test_a_call_outside_the_plan_that_is_out_does_not_hold_the_plan(self) -> None:
        status = status_for(plan_of(plate()), Call("t1", "vendor/x", {"p": 1}, "pending"))

        assert not status.in_flight

    def test_one_old_take_that_is_out_holds_the_request_though_a_newer_one_is_verified(
        self,
    ) -> None:
        calls = (Call("a", CLIP, CLIP_A1, "pending"), Call("b", CLIP, CLIP_A2))

        status = status_for(plan_of(request()), *calls)

        assert status.steps[0].state == "verified"
        assert status.steps[0].in_flight


class TestLogging:
    def test_the_reading_is_logged_with_its_numbers(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="falkit.plan_status"):
            status_for(plan_of(plate(), voice()), Call("a", PLATE, PIER), Call("b", "x/y", {}))

        expected = (
            "plan demo against the ledger: 1 of 2 request(s) have calls, 1 call(s) are ad hoc"
        )
        assert expected in caplog.messages
