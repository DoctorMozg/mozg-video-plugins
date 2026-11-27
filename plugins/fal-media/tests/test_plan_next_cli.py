"""The plan next command: the offer, the waiting verdicts, another take of a request."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from fal_journal_docs import JournalRig
from fal_plan_cli_docs import (
    PLATE_DONE,
    SHOT_DONE,
    TODAY,
    Counting,
    PutRaw,
    PutRows,
    Result,
    document_of,
    plan_command,
    run,
)
from fal_plan_cli_docs import chain_plan as chain_plan  # the fixtures
from fal_plan_cli_docs import command as command
from fal_plan_cli_docs import full_plan as full_plan
from fal_plan_cli_docs import ledgers as ledgers
from fal_plan_cli_docs import models as models
from fal_plan_cli_docs import pinned as pinned
from fal_plan_docs import (
    FROM_IMAGES,
    LINK,
    NO_PROMPT,
    NO_PROMPT_STANDING,
    PIER,
    PLATE,
    Call,
    Json,
    MakeFile,
    clip_from,
    demo_marker,
    demo_seed,
    plan,
    plate,
    request,
    rows_of,
    shot_payload,
    vertical_plan,
    write_plan,
)
from fal_qc_docs import Fault, lay, record_of
from fal_review_docs import PICTURE, digest
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_PENDING, EXIT_USAGE
from falkit.config import STALE_AFTER_DAYS
from falkit.journal_store import Journal
from falkit.ledger import Ledger
from falkit.models import Models
from falkit.plan_cli import PlanCommand
from falkit.request_hash import input_sha256


@pytest.fixture
def bad_first(make_file: MakeFile) -> Path:
    """A request without its prompt comes first, then a good plate and a clip that waits for it."""
    return write_plan(make_file, plan(plate(id="bad", input={}), plate(), clip_from("plate")))


@pytest.fixture
def bad_chain(make_file: MakeFile) -> Path:
    """A request without its prompt, and a clip that waits for it."""
    return write_plan(make_file, plan(plate(id="bad", input={}), clip_from("bad")))


# A plate sent with other words and no seed: only the journal ties it to its request.
SOFTER = Call("r1", PLATE, {"prompt": "a pier at dawn, softer"}, "refused")
REFUSED_TWICE = (
    "refused 2 times, the input as it stands among them; no take is offered until its content "
    "or references change"
)


def problems_warning(path: Path, problems: int = 1) -> str:
    return (
        f"falkit: warning: the plan has {problems} problem(s); "
        f"falkit plan check {path} lists them\n"
    )


class TestNext:
    def test_the_first_ready_request_is_offered_with_its_exact_input(
        self, command: PlanCommand, full_plan: Path
    ) -> None:
        result = run(command, "next", str(full_plan))

        assert result.status == EXIT_OK
        assert result.err == ""
        assert result.out.startswith("next: plate (image)\n")
        assert f"input_sha256: {input_sha256(PIER)}\n" in result.out
        assert result.out.endswith('input:\n{\n  "prompt": "a pier at dawn"\n}\n')

    def test_the_offer_as_a_document(self, command: PlanCommand, full_plan: Path) -> None:
        result = run(command, "next", str(full_plan), "--json")

        document = document_of(result)
        request = document["request"]
        assert isinstance(request, dict)
        assert result.status == EXIT_OK
        assert document["verdict"] == "offer"
        assert (request["id"], request["take"], request["repeats"]) == ("plate", None, False)
        assert request["input_sha256"] == input_sha256(request["input"])
        assert isinstance(document["standings"], list)
        assert len(document["standings"]) == 3

    def test_a_request_gets_the_link_of_what_it_waited_for(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))

        result = run(command, "next", str(chain_plan), "--json")

        request = document_of(result)["request"]
        assert isinstance(request, dict)
        assert request["id"] == "shot"
        assert request["input"] == shot_payload(LINK)
        assert request["input_sha256"] == input_sha256(shot_payload(LINK))

    def test_a_plan_that_is_finished_says_so(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE, SHOT_DONE))

        assert run(command, "next", str(chain_plan)) == Result(
            EXIT_OK, "every request is verified (2 request(s))\n", ""
        )

    def test_a_job_that_is_out_means_wait(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(Call("p1", PLATE, PIER, "pending")))

        result = run(command, "next", str(chain_plan))

        assert result.status == EXIT_PENDING
        assert result.out.startswith("nothing to run now; a job is out")
        assert "  plate: job req-p1 is still out\n" in result.out
        assert "  shot: waits for plate\n" in result.out
        assert result.err == ""

    def test_a_result_that_waits_for_its_fetch_means_wait(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(Call("p1", PLATE, PIER, "completed")))

        result = run(command, "next", str(chain_plan))

        assert result.status == EXIT_PENDING
        assert "  plate: its result is not verified yet; run falkit fetch\n" in result.out

    def test_a_request_that_failed_means_a_decision_is_needed(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(Call("p1", PLATE, PIER, "failed")))

        result = run(command, "next", str(chain_plan))

        assert result.status == EXIT_FAILED
        assert "  plate: failed (server)\n" in result.out
        assert f"falkit plan next {chain_plan} --step ID\n" in result.out

    @pytest.mark.parametrize(
        ("verdict", "status"),
        [("done", EXIT_OK), ("waiting", EXIT_PENDING), ("stuck", EXIT_FAILED)],
    )
    def test_the_verdict_is_in_the_document_too(
        self,
        command: PlanCommand,
        chain_plan: Path,
        put_rows: PutRows,
        verdict: str,
        status: int,
    ) -> None:
        calls = {
            "done": (PLATE_DONE, SHOT_DONE),
            "waiting": (Call("p1", PLATE, PIER, "pending"),),
            "stuck": (Call("p1", PLATE, PIER, "failed"),),
        }
        put_rows(*rows_of(*calls[verdict]))

        result = run(command, "next", str(chain_plan), "--json")

        assert (result.status, document_of(result)["verdict"]) == (status, verdict)
        assert document_of(result)["request"] is None

    def test_a_plan_with_problems_offers_nothing(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate(endpoint="vendor/unknown")))

        result = run(command, "next", str(path))

        assert result.status == EXIT_FAILED
        assert result.out == ""
        assert result.err.startswith(f"{path}: 1 problem(s)\n  plate: ")

    def test_the_document_of_a_plan_with_problems(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate(endpoint="vendor/unknown")))

        result = run(command, "next", str(path), "--json")

        document = document_of(result)
        assert result.status == EXIT_FAILED
        assert result.err == ""
        assert (document["verdict"], document["plan"]) == ("problems", str(path))
        assert isinstance(document["problems"], list)
        assert len(document["problems"]) == 1

    def test_a_file_that_holds_no_json_offers_nothing(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = make_file("plan.json", "{not json")

        result = run(command, "next", str(path))

        assert (result.status, result.out) == (EXIT_FAILED, "")
        assert "is not valid JSON" in result.err

    def test_the_ledger_is_read_once(
        self, command: PlanCommand, full_plan: Path, ledgers: Counting[Ledger]
    ) -> None:
        run(command, "next", str(full_plan))

        assert ledgers.calls == 1

    def test_prices_older_than_the_limit_are_warned_about(
        self, models: Counting[Models], ledgers: Counting[Ledger], full_plan: Path
    ) -> None:
        late = TODAY + timedelta(days=STALE_AFTER_DAYS + 1)

        result = run(plan_command(models, ledgers, late), "next", str(full_plan))

        assert result.status == EXIT_OK
        assert result.err.startswith("falkit: warning: ")
        assert f"older than {STALE_AFTER_DAYS} days" in result.err

    def test_a_ledger_with_a_damaged_line_is_warned_about(
        self, command: PlanCommand, full_plan: Path, put_raw: PutRaw
    ) -> None:
        put_raw(b"this is not a row\n")

        result = run(command, "next", str(full_plan))

        assert result.status == EXIT_OK
        assert result.err == (
            "falkit: warning: the ledger has 1 damaged line(s); falkit may not know every call\n"
        )


class TestAnotherTake:
    def test_a_request_that_is_done_can_be_taken_again_on_purpose(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE, SHOT_DONE))

        result = run(command, "next", str(chain_plan), "--step", "shot")

        assert result.status == EXIT_OK
        assert result.out.startswith("next: shot (video, take 2)\n")
        assert f'"end_user_id": "{demo_marker("shot", 2)}"' in result.out

    def test_a_request_without_a_marker_says_that_it_repeats_its_input(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))

        result = run(command, "next", str(chain_plan), "--step", "plate")

        assert result.status == EXIT_OK
        assert result.out.startswith("next: plate (image)\n")
        assert "\nrepeat: this input was sent before" in result.out

    def test_the_offer_for_a_step_as_a_document(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE, SHOT_DONE))

        document = document_of(run(command, "next", str(chain_plan), "--step", "shot", "--json"))

        request = document["request"]
        assert isinstance(request, dict)
        assert (document["verdict"], request["id"], request["take"]) == ("offer", "shot", 2)

    def test_a_request_with_a_job_out_cannot_be_taken_again(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(Call("p1", PLATE, PIER, "pending")))

        result = run(command, "next", str(chain_plan), "--step", "plate")

        assert result == Result(
            EXIT_FAILED,
            "",
            "falkit: plate: job req-p1 is still out; wait for it, "
            "and do not submit the request again\n",
        )

    def test_a_request_refused_twice_as_it_stands_cannot_be_taken_again(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows
    ) -> None:
        refused = [
            Call(f"s{take}", FROM_IMAGES, shot_payload(LINK, take=take), "refused")
            for take in (1, 2)
        ]
        put_rows(*rows_of(PLATE_DONE, *refused))

        result = run(command, "next", str(chain_plan), "--step", "shot")

        assert result == Result(EXIT_FAILED, "", f"falkit: shot: {REFUSED_TWICE}\n")

    def test_a_reworded_refusal_the_journal_ties_to_the_request_counts(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows, journal_rig: JournalRig
    ) -> None:
        put_rows(*rows_of(SOFTER, Call("p1", PLATE, PIER, "refused")))
        journal_rig.outcome("r1", "filtered", endpoint=PLATE, plan_id="demo", step_id="plate")

        result = run(command, "next", str(chain_plan), "--step", "plate")

        assert result == Result(EXIT_FAILED, "", f"falkit: plate: {REFUSED_TWICE}\n")

    def test_the_status_of_the_plan_gives_the_same_reason(
        self, command: PlanCommand, chain_plan: Path, put_rows: PutRows, journal_rig: JournalRig
    ) -> None:
        put_rows(*rows_of(SOFTER, Call("p1", PLATE, PIER, "refused")))
        journal_rig.outcome("r1", "filtered", endpoint=PLATE, plan_id="demo", step_id="plate")

        result = run(command, "status", str(chain_plan), "--json")

        requests = document_of(result)["requests"]
        assert isinstance(requests, list)
        assert requests[0]["standing"] == {
            "id": "plate",
            "kind": "stuck",
            "reason": f"refused (content_policy); {REFUSED_TWICE}",
        }

    def test_a_request_that_waits_for_another_cannot_be_taken(
        self, command: PlanCommand, chain_plan: Path
    ) -> None:
        result = run(command, "next", str(chain_plan), "--step", "shot")

        assert result == Result(EXIT_FAILED, "", "falkit: shot: waits for plate\n")

    def test_a_request_that_is_not_in_the_plan_is_a_usage_error(
        self, command: PlanCommand, chain_plan: Path
    ) -> None:
        result = run(command, "next", str(chain_plan), "--step", "ghost")

        assert result == Result(EXIT_USAGE, "", "falkit: the plan has no request 'ghost'\n")

    def test_a_plan_with_problems_cannot_be_taken_again_either(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate(endpoint="vendor/unknown")))

        result = run(command, "next", str(path), "--step", "plate")

        assert (result.status, result.out) == (EXIT_FAILED, "")


HELD = "held by plate.png: support"


@pytest.fixture
def held_plate(make_file: MakeFile, put_rows: PutRows, journal_rig: JournalRig) -> Path:
    """The plate is verified, and the judge found a blocker on its fetched file."""
    picture = make_file("generated/plate.png", PICTURE)
    fetched = Call("p1", PLATE, PIER, url=LINK, file_path=str(picture), file_sha256=digest(PICTURE))
    put_rows(*rows_of(fetched))
    lay(picture, record_of("flag", Fault("support"), sha256=digest(PICTURE)))
    journal_rig.verdict(verdict="redo", by="judge", sha=digest(PICTURE))
    return picture


@pytest.mark.usefixtures("held_plate")
class TestAHeldRequest:
    def test_it_is_not_offered_and_the_listing_says_what_holds_it(
        self, command: PlanCommand, chain_plan: Path
    ) -> None:
        result = run(command, "next", str(chain_plan))

        assert result.status == EXIT_FAILED
        assert result.out.splitlines()[:3] == [
            "nothing can run until the requests below are decided",
            f"  shot: {HELD}",
            "to release a held request: decide the finding with falkit review (a blocker only by "
            "the user's word), or fix or redraw the picture",
        ]

    def test_the_document_gives_its_standing(self, command: PlanCommand, chain_plan: Path) -> None:
        document = document_of(run(command, "next", str(chain_plan), "--json"))

        assert document["verdict"] == "stuck"
        assert document["standings"] == [
            {"id": "plate", "kind": "done", "reason": ""},
            {"id": "shot", "kind": "held", "reason": HELD},
        ]

    def test_another_take_of_it_is_refused_with_the_reason(
        self, command: PlanCommand, chain_plan: Path
    ) -> None:
        result = run(command, "next", str(chain_plan), "--step", "shot")

        assert result == Result(EXIT_FAILED, "", f"falkit: shot: {HELD}\n")

    def test_the_picture_itself_can_still_be_taken_again(
        self, command: PlanCommand, chain_plan: Path
    ) -> None:
        result = run(command, "next", str(chain_plan), "--step", "plate")

        assert (result.status, result.out.splitlines()[0]) == (EXIT_OK, "next: plate (image)")

    def test_the_users_pass_of_the_finding_releases_it(
        self, command: PlanCommand, chain_plan: Path, journal_rig: JournalRig
    ) -> None:
        journal_rig.verdict(by="user", sha=digest(PICTURE))

        result = run(command, "next", str(chain_plan))

        assert (result.status, result.out.splitlines()[0]) == (
            EXIT_OK,
            "next: shot (video, take 1)",
        )

    def test_a_journal_that_cannot_be_read_is_warned_about_and_the_hold_stands(
        self, command: PlanCommand, chain_plan: Path, journal: Journal
    ) -> None:
        journal.path.unlink()
        journal.path.mkdir()

        result = run(command, "next", str(chain_plan))

        assert result.status == EXIT_FAILED
        assert f"  shot: {HELD}" in result.out.splitlines()
        assert result.err.startswith(
            "falkit: warning: the journal cannot be read, so no decision on a finding counts: "
        )


class TestABrokenRequest:
    def test_the_next_good_request_is_offered_though_a_broken_one_comes_first(
        self, pinned: PlanCommand, bad_first: Path
    ) -> None:
        result = run(pinned, "next", str(bad_first))

        assert result.status == EXIT_OK
        assert result.out.startswith("next: plate (image, take 1)\n")
        assert result.err == problems_warning(bad_first)

    def test_the_document_offers_the_good_request_and_shows_the_broken_one_stuck(
        self, pinned: PlanCommand, bad_first: Path
    ) -> None:
        document = document_of(run(pinned, "next", str(bad_first), "--json"))

        request = document["request"]
        assert isinstance(request, dict)
        assert (document["verdict"], request["id"]) == ("offer", "plate")
        assert document["standings"] == [
            {"id": "bad", "kind": "stuck", "reason": NO_PROMPT_STANDING},
            {"id": "plate", "kind": "ready", "reason": ""},
            {"id": "shot", "kind": "blocked", "reason": "waits for plate"},
        ]

    def test_a_clip_that_waits_for_the_broken_request_is_not_offered(
        self, pinned: PlanCommand, bad_chain: Path
    ) -> None:
        result = run(pinned, "next", str(bad_chain))

        assert result == Result(EXIT_FAILED, "", f"{bad_chain}: 1 problem(s)\n  bad: {NO_PROMPT}\n")

    def test_the_refusal_as_a_document(self, pinned: PlanCommand, bad_chain: Path) -> None:
        result = run(pinned, "next", str(bad_chain), "--json")

        assert result.status == EXIT_FAILED
        assert result.err == ""
        assert document_of(result) == {
            "plan": str(bad_chain),
            "verdict": "problems",
            "request": None,
            "problems": [f"bad: {NO_PROMPT}"],
        }

    def test_every_problem_of_the_broken_requests_is_listed_with_its_request(
        self, pinned: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(
            make_file, plan(plate(id="a", input={}), plate(id="b", input={"prompt": 5}))
        )

        result = run(pinned, "next", str(path))

        assert result.err == (
            f"{path}: 2 problem(s)\n  a: {NO_PROMPT}\n  b: input/prompt must be a string, got 5\n"
        )

    def test_the_request_is_offered_in_its_turn_once_the_input_is_mended(
        self, pinned: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(
            make_file, plan(plate(id="bad", input={"prompt": "a pier"}), clip_from("bad"))
        )

        result = run(pinned, "next", str(path))

        assert (result.status, result.err) == (EXIT_OK, "")
        assert result.out.startswith("next: bad (image, take 1)\n")

    def test_another_take_of_the_broken_request_is_refused(
        self, pinned: PlanCommand, bad_first: Path
    ) -> None:
        result = run(pinned, "next", str(bad_first), "--step", "bad")

        assert result == Result(EXIT_FAILED, "", f"falkit: bad: {NO_PROMPT_STANDING}\n")

    def test_another_take_of_a_good_request_is_offered_beside_a_broken_one(
        self, pinned: PlanCommand, bad_first: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))

        result = run(pinned, "next", str(bad_first), "--step", "plate")

        assert result.status == EXIT_OK
        assert result.out.startswith("next: plate (image, take 1)\n")
        assert result.err == problems_warning(bad_first)

    def test_a_job_that_is_out_still_means_wait_beside_a_broken_request(
        self, pinned: PlanCommand, bad_first: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(Call("p1", PLATE, PIER, "pending")))

        result = run(pinned, "next", str(bad_first))

        assert result.status == EXIT_PENDING
        assert result.out.startswith("nothing to run now; a job is out")
        assert f"  bad: {NO_PROMPT_STANDING}\n" in result.out
        assert result.err == problems_warning(bad_first)

    def test_a_plan_that_is_finished_says_so_though_a_verified_request_has_a_wrong_input(
        self, pinned: PlanCommand, make_file: MakeFile, put_rows: PutRows
    ) -> None:
        sent = {"prompt": "a pier at dawn", "style": 1}
        path = write_plan(make_file, plan(plate(input=sent)))
        put_rows(*rows_of(Call("p1", PLATE, sent, url=LINK)))

        result = run(pinned, "next", str(path))

        assert result.status == EXIT_OK
        assert result.out == "every request is verified (1 request(s))\n"
        assert result.err == problems_warning(path)

    def test_a_problem_of_the_plan_as_a_whole_stops_every_request(
        self, pinned: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(
            make_file,
            plan(
                plate(id="bad", input={}),
                plate(id="odd", endpoint="vendor/unknown"),
                plate(id="fine", input={"prompt": "a fine pier"}),
            ),
        )

        result = run(pinned, "next", str(path))

        assert (result.status, result.out) == (EXIT_FAILED, "")
        assert result.err.startswith(f"{path}: 2 problem(s)\n")


def offered_request(result: Result) -> dict[str, object]:
    request = document_of(result)["request"]
    assert isinstance(request, dict)
    return request


def call_of(offered: dict[str, object]) -> Call:
    """The call that sends exactly what was offered, as the guard would have let it through."""
    endpoint, sent = offered["endpoint"], offered["input"]
    assert isinstance(endpoint, str)
    assert isinstance(sent, dict)
    return Call("c1", endpoint, sent, "pending")


class TestTheInputOfAVerticalPlan:
    @pytest.fixture
    def vertical(self, make_file: MakeFile) -> Path:
        return write_plan(make_file, vertical_plan())

    def test_a_clip_made_from_an_image_is_offered_without_the_ratio_its_endpoint_refuses(
        self, pinned: PlanCommand, vertical: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))

        offered = offered_request(run(pinned, "next", str(vertical), "--json"))

        assert offered["id"] == "shot"
        assert offered["input"] == {
            "image_url": LINK,
            "prompt": "waves",
            "end_user_id": demo_marker("shot", 1),
        }

    def test_a_clip_made_from_text_gets_the_ratio_of_the_plan(
        self, pinned: PlanCommand, vertical: Path
    ) -> None:
        result = run(pinned, "next", str(vertical), "--step", "wide", "--json")

        assert offered_request(result)["input"] == {
            "prompt": "a harbour",
            "aspect_ratio": "9:16",
            "end_user_id": demo_marker("wide", 1),
        }

    @pytest.mark.parametrize("step", ["shot", "wide"])
    def test_status_takes_a_call_made_with_the_offered_input_for_that_request(
        self, pinned: PlanCommand, vertical: Path, put_rows: PutRows, step: str
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))
        offered = offered_request(run(pinned, "next", str(vertical), "--step", step, "--json"))
        put_rows(*rows_of(call_of(offered)))

        document = document_of(run(pinned, "status", str(vertical), "--json"))

        requests = document["requests"]
        assert isinstance(requests, list)
        assert {row["id"]: row["state"] for row in requests}[step] == "pending"
        assert document["ad_hoc"] == []


H3_CLIP = "minimax/h3-max/image-to-video"
H3_INPUT = {
    "image_url": LINK,
    "prompt": "waves",
    "prompt_expansion_mode": "balanced",
    "duration": 5,
}


def h3_take(take: int) -> Json:
    return H3_INPUT | {"seed": demo_seed("shot", take)}


class TestAnH3Request:
    """H3 Max takes no end_user_id, so a seed recomputed from the id and the take marks it."""

    @pytest.fixture
    def h3_plan(self, make_file: MakeFile) -> Path:
        shot = request(
            id="shot",
            endpoint=H3_CLIP,
            input={
                "image_url": "@ref:plate",
                "prompt": "waves",
                "prompt_expansion_mode": "balanced",
                "duration": 5,
            },
            depends_on=["plate"],
        )
        return write_plan(make_file, plan(plate(), shot))

    def test_the_offered_input_carries_the_seed_of_its_take(
        self, pinned: PlanCommand, h3_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))

        offered = offered_request(run(pinned, "next", str(h3_plan), "--json"))

        assert offered["id"] == "shot"
        assert offered["input"] == h3_take(1)

    def test_status_takes_a_call_made_with_the_offered_input_for_that_request(
        self, pinned: PlanCommand, h3_plan: Path, put_rows: PutRows
    ) -> None:
        put_rows(*rows_of(PLATE_DONE))
        offered = offered_request(run(pinned, "next", str(h3_plan), "--json"))
        put_rows(*rows_of(call_of(offered)))

        document = document_of(run(pinned, "status", str(h3_plan), "--json"))

        requests = document["requests"]
        assert isinstance(requests, list)
        assert {row["id"]: row["state"] for row in requests}["shot"] == "pending"
        assert document["ad_hoc"] == []

    @pytest.mark.parametrize(
        ("sent", "take"),
        [(H3_INPUT, 1), (h3_take(1), 2)],
        ids=["after a call from before seeds", "after take 1"],
    )
    def test_another_take_gets_a_seed_of_its_own_and_is_no_repeat(
        self, pinned: PlanCommand, h3_plan: Path, put_rows: PutRows, sent: Json, take: int
    ) -> None:
        put_rows(*rows_of(PLATE_DONE, Call("h3_done", H3_CLIP, sent, "completed")))

        result = run(pinned, "next", str(h3_plan), "--step", "shot")

        assert result.status == EXIT_OK
        assert result.out.startswith(f"next: shot (video, take {take})\n")
        assert f'"seed": {h3_take(take)["seed"]}' in result.out
        assert "repeat:" not in result.out
        assert "end_user_id" not in result.out

    def test_a_marker_written_in_the_plan_is_refused_as_an_unknown_field(
        self, pinned: PlanCommand, make_file: MakeFile
    ) -> None:
        shot = request(
            id="shot",
            endpoint=H3_CLIP,
            input={"image_url": LINK, "prompt": "waves", "prompt_expansion_mode": "balanced"}
            | {"end_user_id": demo_marker("shot", 1)},
        )
        path = write_plan(make_file, plan(shot))

        result = run(pinned, "check", str(path))

        assert result.status == EXIT_FAILED
        assert (
            "shot: input/end_user_id is not a field of minimax/h3-max/image-to-video" in result.out
        )


@pytest.fixture
def key_plan(make_file: MakeFile) -> Path:
    return write_plan(make_file, plan(plate(), clip_from("plate", key="opening")))


# Take 2 of the shot is the only take of its input: the first call was sent with other words.
LONE_TAKE = Call(
    "s2", FROM_IMAGES, shot_payload(LINK, 2), url="https://v3.fal.media/files/shot.mp4"
)


class TestAKeyRequestTheUserPassed:
    @pytest.fixture
    def made(self, put_rows: PutRows, journal_rig: JournalRig) -> JournalRig:
        put_rows(*rows_of(PLATE_DONE, LONE_TAKE))
        journal_rig.outcome("s2", endpoint=FROM_IMAGES, plan_id="demo", step_id="shot")
        return journal_rig

    def test_a_take_the_agent_passed_still_gets_its_second_candidate(
        self, command: PlanCommand, key_plan: Path, made: JournalRig
    ) -> None:
        made.verdict("s2", by="agent", endpoint=FROM_IMAGES)

        result = run(command, "next", str(key_plan), "--json")

        assert document_of(result)["verdict"] == "offer"

    def test_a_take_the_user_passed_is_not_offered_again(
        self, command: PlanCommand, key_plan: Path, made: JournalRig
    ) -> None:
        made.verdict("s2", by="user", endpoint=FROM_IMAGES)

        result = run(command, "next", str(key_plan), "--json")

        document = document_of(result)
        assert document["verdict"] == "done"
        assert document["request"] is None

    def test_the_status_says_done_for_it_too(
        self, command: PlanCommand, key_plan: Path, made: JournalRig
    ) -> None:
        made.verdict("s2", by="user", endpoint=FROM_IMAGES)

        requests = document_of(run(command, "status", str(key_plan), "--json"))["requests"]

        assert isinstance(requests, list)
        assert requests[1]["standing"]["kind"] == "done"

    def test_a_retake_on_purpose_is_still_offered_beside_the_done_standing(
        self, command: PlanCommand, key_plan: Path, made: JournalRig
    ) -> None:
        made.verdict("s2", by="user", endpoint=FROM_IMAGES)

        document = document_of(run(command, "next", str(key_plan), "--step", "shot", "--json"))

        assert document["verdict"] == "offer"
        standings = document["standings"]
        assert isinstance(standings, list)
        kinds = {item["id"]: item["kind"] for item in standings}
        assert kinds["shot"] == "done"


@pytest.fixture
def redraw_decided(make_file: MakeFile, put_rows: PutRows) -> Path:
    """The plate is verified, and the judge's record on its file decided a redraw."""
    picture = make_file("generated/plate.png", PICTURE)
    fetched = Call("p1", PLATE, PIER, url=LINK, file_path=str(picture), file_sha256=digest(PICTURE))
    put_rows(*rows_of(fetched))
    lay(picture, record_of("redraw", Fault("support"), sha256=digest(PICTURE)))
    return picture


@pytest.mark.usefixtures("redraw_decided")
class TestADecidedRedraw:
    def test_the_plan_is_not_done_until_the_redraw_is_made(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate()))

        result = run(command, "next", str(path))

        assert result.status == EXIT_PENDING
        assert "every request is verified" not in result.out
        assert "plate: its judge decided a redraw; run falkit judge redraw" in result.out

    def test_the_document_gives_its_standing(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(make_file, plan(plate()))

        document = document_of(run(command, "next", str(path), "--json"))

        assert document["verdict"] == "waiting"
        standing = document["standings"][0]  # type: ignore[index]
        assert (standing["id"], standing["kind"]) == ("plate", "redraw")

    def test_the_redraw_request_releases_it(
        self, command: PlanCommand, make_file: MakeFile
    ) -> None:
        path = write_plan(
            make_file,
            plan(
                plate(),
                plate(id="plate-redraw1", input={"prompt": "a pier at dusk"})
                | {"redraws": "plate"},
            ),
        )

        document = document_of(run(command, "next", str(path), "--json"))

        assert document["verdict"] == "offer"

    @pytest.mark.parametrize(("later", "waits"), [(False, True), (True, False)])
    def test_a_redraw_judged_redo_is_released_by_the_next_redraw_of_its_chain(
        self, command: PlanCommand, make_file: MakeFile, later: bool, waits: bool
    ) -> None:
        # Every redraw names the chain's root, so redraw2 names the root and not redraw1.
        root = plate(id="root", input={"prompt": "a pier at noon"})
        first = plate() | {"redraws": "root"}
        second = plate(id="root-redraw2", input={"prompt": "a pier at dusk"}) | {"redraws": "root"}
        path = write_plan(make_file, plan(root, first, *([second] if later else [])))

        document = document_of(run(command, "next", str(path), "--json"))

        standings = document["standings"]
        assert isinstance(standings, list)
        kinds = {item["id"]: item["kind"] for item in standings}
        assert (kinds.get("plate") == "redraw") is waits
