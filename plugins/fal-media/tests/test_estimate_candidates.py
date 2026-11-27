"""`falkit estimate --plan` prices the candidate takes of key requests: N - 1 more of each."""

from __future__ import annotations

import hashlib
import io
import json
from datetime import date
from pathlib import Path

import pytest
from fal_ledger_docs import PutRows, event
from fal_plan_cli_docs import Counting
from fal_plan_docs import MakeFile, shipped_models
from falkit.cli import build_parser, execute
from falkit.estimate import Estimator
from falkit.estimate_cli import EstimateCommand
from falkit.estimate_core import PRECISION, usd
from falkit.ledger import Ledger
from falkit.ledger_state import CANDIDATES_TOPIC

Json = dict[str, object]
CLIP = "bytedance/seedance-2.5/text-to-video"
PLATE = "google/nano-banana-2.1"
SKIP = "  note: `falkit plan candidates PLAN --n 1` makes one take of each key request and no pick"


def clip(step_id: str, seconds: int, key: str | None = None) -> Json:
    body: Json = {
        "id": step_id,
        "kind": "video",
        "endpoint": CLIP,
        "input": {"duration": str(seconds), "prompt": "a harbour at dawn"},
    }
    return body if key is None else body | {"key": key}


def plan_of(*requests: Json) -> Json:
    plate = {"id": "plate", "kind": "image", "endpoint": PLATE, "input": {"prompt": "a pier"}}
    return {
        "contract_version": "0.9.0",
        "plan_id": "demo",
        "project": "demo",
        "requests": [plate, *requests],
    }


KEYED = plan_of(clip("open", 4, "opening"), clip("middle", 4), clip("close", 8, "ending"))


def candidates_row(path: Path, n: int) -> object:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    fields = {"plan_id": "demo", "plan_sha256": digest, "keys": ["open", "close"], "n": n}
    return event("note", 1000.0, topic=CANDIDATES_TOPIC, **fields)


def estimated(command: EstimateCommand, path: Path, *more: str) -> tuple[int, str]:
    args = build_parser([command]).parse_args(["estimate", "--plan", str(path), *more])
    out, err = io.StringIO(), io.StringIO()
    return execute(command, args, out, err), out.getvalue()


def document_of(command: EstimateCommand, path: Path) -> Json:
    found = json.loads(estimated(command, path, "--json")[1])
    assert isinstance(found, dict)
    return found


def worst_of(document: Json, request: str) -> float:
    requests = document["requests"]
    assert isinstance(requests, list)
    found = next(each for each in requests if each["id"] == request)
    return float(found["estimate"]["worst_case_usd"])


def expected_of(document: Json, request: str) -> float:
    requests = document["requests"]
    assert isinstance(requests, list)
    found = next(each for each in requests if each["id"] == request)
    return float(found["estimate"]["expected_usd"])


def total_of(document: Json) -> dict[str, float]:
    total = document["total"]
    assert isinstance(total, dict)
    return {key: float(value) for key, value in total.items()}


def candidates_of(document: Json) -> Json:
    found = document["candidates"]
    assert isinstance(found, dict)
    return found


@pytest.fixture
def ledgers(ledger: Ledger) -> Counting[Ledger]:
    return Counting(lambda: ledger)


@pytest.fixture
def command(ledgers: Counting[Ledger]) -> EstimateCommand:
    estimator = Estimator(shipped_models(), lambda: date(2026, 10, 24))
    return EstimateCommand(lambda: estimator, ledger=ledgers)


@pytest.fixture
def keyed(make_file: MakeFile) -> Path:
    return make_file("plan.json", json.dumps(KEYED))


class TestTheDefault:
    def test_each_key_request_gets_one_more_take_at_its_own_price(
        self, command: EstimateCommand, keyed: Path
    ) -> None:
        document = document_of(command, keyed)

        more = round(worst_of(document, "open") + worst_of(document, "close"), PRECISION)
        assert candidates_of(document)["usd"] == more
        assert candidates_of(document)["takes"] == 2
        assert (candidates_of(document)["n"], candidates_of(document)["by_default"]) == (2, True)

    def test_the_text_has_a_line_of_its_own_and_says_how_to_skip_them(
        self, command: EstimateCommand, keyed: Path
    ) -> None:
        document = document_of(command, keyed)
        expected = expected_of(document, "open") + expected_of(document, "close")
        worst = worst_of(document, "open") + worst_of(document, "close")

        lines = estimated(command, keyed)[1].splitlines()

        start = lines.index(
            "candidates   1 more take of each of 2 key requests (2 each, by default): "
            f"expected {usd(expected)}, worst case {usd(worst)}"
        )
        assert lines[start + 1] == SKIP

    def test_a_plan_with_no_key_request_prices_as_before_and_reads_no_ledger(
        self, command: EstimateCommand, ledgers: Counting[Ledger], make_file: MakeFile
    ) -> None:
        unkeyed = make_file("plain.json", json.dumps(plan_of(clip("open", 4), clip("close", 8))))

        status, text = estimated(command, unkeyed)
        document = document_of(command, unkeyed)

        assert status == 0
        assert "candidates" not in text
        assert "candidates" not in document
        assert not [key for key in total_of(document) if "candidates" in key]
        assert ledgers.calls == 0


class TestTheUsersCount:
    def test_three_on_two_key_requests_adds_four_takes_at_each_worst_case(
        self, command: EstimateCommand, keyed: Path, put_rows: PutRows
    ) -> None:
        put_rows(candidates_row(keyed, 3))

        document = document_of(command, keyed)

        more = round(2 * worst_of(document, "open") + 2 * worst_of(document, "close"), PRECISION)
        assert candidates_of(document)["usd"] == more
        assert candidates_of(document)["takes"] == 4
        assert candidates_of(document)["requests"] == [
            {
                "request": "open",
                "more": 2,
                "take_expected_usd": expected_of(document, "open"),
                "take_worst_case_usd": worst_of(document, "open"),
            },
            {
                "request": "close",
                "more": 2,
                "take_expected_usd": expected_of(document, "close"),
                "take_worst_case_usd": worst_of(document, "close"),
            },
        ]

    def test_estimate_plan_totals_them_in_the_expected_and_the_worst_case(
        self, command: EstimateCommand, keyed: Path, put_rows: PutRows
    ) -> None:
        put_rows(candidates_row(keyed, 3))

        document = document_of(command, keyed)
        total = total_of(document)
        more_expected = 2 * expected_of(document, "open") + 2 * expected_of(document, "close")
        more_worst = 2 * worst_of(document, "open") + 2 * worst_of(document, "close")

        assert total["candidates_usd"] == round(more_worst, PRECISION)
        assert total["expected_with_candidates_usd"] == round(
            float(total["expected_usd"]) + more_expected, PRECISION
        )
        assert total["worst_case_with_candidates_usd"] == round(
            float(total["worst_case_usd"]) + more_worst, PRECISION
        )
        reserves = float(total["judge_fixes_usd"]) + float(total["redraws_usd"])
        assert total["worst_case_with_reserves_usd"] == round(
            float(total["worst_case_usd"]) + more_worst + reserves + float(total["relips_usd"]),
            PRECISION,
        )

    def test_the_total_line_counts_them_and_says_so(
        self, command: EstimateCommand, keyed: Path, put_rows: PutRows
    ) -> None:
        put_rows(candidates_row(keyed, 3))
        total = total_of(document_of(command, keyed))
        worst = float(total["worst_case_with_reserves_usd"])
        expected = float(total["expected_with_candidates_usd"])

        last = estimated(command, keyed)[1].splitlines()[-1]

        assert last.startswith(
            f"total of 4 requests: expected {usd(expected)}, worst case {usd(worst)} (candidates"
        )

    def test_one_take_prices_none_and_the_line_says_the_user_set_it(
        self, command: EstimateCommand, keyed: Path, put_rows: PutRows
    ) -> None:
        put_rows(candidates_row(keyed, 1))

        document = document_of(command, keyed)
        text = estimated(command, keyed)[1]

        assert (candidates_of(document)["usd"], candidates_of(document)["takes"]) == (0.0, 0)
        assert (
            total_of(document)["worst_case_with_candidates_usd"]
            == (total_of(document)["worst_case_usd"])
        )
        assert "candidates   none: one take of each of 2 key requests, as the user set" in text
        assert SKIP not in text
        assert "(candidates" not in text.splitlines()[-1]

    def test_a_row_of_another_version_of_the_plan_leaves_the_default(
        self, command: EstimateCommand, keyed: Path, put_rows: PutRows
    ) -> None:
        put_rows(candidates_row(keyed, 3))
        keyed.write_text(json.dumps(KEYED, indent=2))

        found = candidates_of(document_of(command, keyed))

        assert (found["n"], found["by_default"], found["takes"]) == (2, True, 2)


class TestAKeyRequestWithNoPrice:
    def test_it_is_named_in_a_note_and_the_others_are_still_priced(
        self, command: EstimateCommand, make_file: MakeFile
    ) -> None:
        unpriced = clip("close", 8, "ending") | {"endpoint": "fal-ai/unknown/video"}
        path = make_file("plan.json", json.dumps(plan_of(clip("open", 4, "opening"), unpriced)))

        document = document_of(command, path)

        found = candidates_of(document)
        assert (found["usd"], found["takes"]) == (worst_of(document, "open"), 1)
        notes = found["notes"]
        assert isinstance(notes, list)
        assert notes[0].startswith("close: its candidates cannot be priced (")
