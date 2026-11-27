"""dvr-manifest bind, several ledgers read as one: time, repeats, the count of attempts, ids."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from dvrkit.manifest_bind_folder import Ignored
from dvrkit.manifest_bind_ledger import REPEAT, Ledger, LedgerEntry, join_ledgers, read_ledger
from ledger_docs import ENDPOINT, ledger_document, ledger_entry

BROKEN = Ignored("ledger", "entry 3", "lacks a tool_use_id or an endpoint")
NOON = datetime(2026, 10, 19, 12, tzinfo=UTC)


def at(minutes: int) -> datetime:
    return NOON + timedelta(minutes=minutes)


def entry(
    tool_use_id: str,
    attempt: int = 1,
    shot_id: str | None = "s1",
    *,
    narration_id: str | None = None,
    cue_id: str | None = None,
    started_at: datetime | None = None,
    state: str = "verified",
) -> LedgerEntry:
    return LedgerEntry(
        index=0,
        tool_use_id=tool_use_id,
        endpoint=ENDPOINT,
        state=state,
        attempt=attempt,
        request_id=None,
        shot_id=shot_id,
        files=(),
        error_kind=None,
        narration_id=narration_id,
        cue_id=cue_id,
        started_at=started_at,
    )


def ledger(
    *entries: LedgerEntry, ids: tuple[str, ...] = ("L1",), made: datetime | None = None
) -> Ledger:
    return Ledger(ids, entries, (), made)


def attempts(joined: Ledger) -> list[tuple[str, int]]:
    return [(item.tool_use_id, item.attempt) for item in joined.entries]


class TestOneLedger:
    def test_one_ledger_joins_to_itself(self) -> None:
        only = Ledger(("L1",), (entry("a", 2), entry("a", 2), entry("b", 1, None)), (BROKEN,))

        assert join_ledgers([only]) == only

    def test_its_own_order_stands_even_where_its_times_do_not_rise(self) -> None:
        only = ledger(entry("a", 1, started_at=at(5)), entry("b", 2, started_at=at(1)))

        assert join_ledgers([only]) == only


class TestTime:
    @pytest.mark.parametrize("newer_first", [False, True], ids=["older given first", "newer first"])
    def test_the_order_the_ledgers_are_given_in_does_not_matter(self, newer_first: bool) -> None:
        older = ledger(entry("a", 1, started_at=at(0)), made=at(1))
        newer = ledger(entry("b", 1, started_at=at(10)), ids=("L2",), made=at(11))
        given = [newer, older] if newer_first else [older, newer]

        joined = join_ledgers(given)

        assert (attempts(joined), joined.ledger_ids) == ([("a", 1), ("b", 2)], ("L1", "L2"))

    def test_calls_of_two_ledgers_interleave_by_when_they_started(self) -> None:
        first = ledger(entry("a", 1, started_at=at(0)), entry("c", 2, started_at=at(20)))
        second = ledger(entry("b", 1, started_at=at(10)), entry("d", 2, started_at=at(30)))

        assert attempts(join_ledgers([first, second])) == [("a", 1), ("b", 2), ("c", 3), ("d", 4)]

    def test_times_in_other_zones_are_compared_as_instants(self) -> None:
        eleven_utc = entry(
            "a", 1, started_at=datetime(2026, 10, 19, 14, tzinfo=timezone(timedelta(hours=3)))
        )
        half_past_eleven_utc = entry("b", 1, started_at=NOON - timedelta(minutes=30))

        joined = join_ledgers([ledger(half_past_eleven_utc), ledger(eleven_utc)])

        assert attempts(joined) == [("a", 1), ("b", 2)]

    def test_an_entry_without_a_time_stays_behind_the_one_before_it_in_its_ledger(self) -> None:
        first = ledger(entry("a", 1, started_at=at(0)), entry("c", 2))
        second = ledger(entry("b", 3, started_at=at(10)))

        assert [item.tool_use_id for item in join_ledgers([second, first]).entries] == [
            "a",
            "c",
            "b",
        ]

    def test_the_newest_export_time_is_kept(self) -> None:
        joined = join_ledgers([ledger(made=at(5)), ledger(), ledger(made=at(2))])

        assert joined.created_at == at(5)


class TestTheCountOfAttempts:
    def test_a_later_ledger_counts_its_attempts_after_the_earlier_ones(self) -> None:
        first = ledger(entry("a", 1), entry("b", 2))
        second = ledger(entry("c", 1), entry("d", 2), ids=("L2",))

        assert attempts(join_ledgers([first, second])) == [("a", 1), ("b", 2), ("c", 3), ("d", 4)]

    def test_attempts_that_already_come_later_keep_their_numbers(self) -> None:
        first = ledger(entry("a", 1), entry("b", 2))
        newer_export = ledger(entry("c", 3))

        assert attempts(join_ledgers([first, newer_export])) == [("a", 1), ("b", 2), ("c", 3)]

    def test_a_later_attempt_that_falls_between_moves_only_as_far_as_it_must(self) -> None:
        first = ledger(entry("a", 1), entry("b", 3))
        second = ledger(entry("c", 2), entry("d", 5))

        assert attempts(join_ledgers([first, second])) == [("a", 1), ("b", 3), ("c", 4), ("d", 5)]

    def test_attempts_numbered_alike_in_one_ledger_stay_alike(self) -> None:
        first = ledger(entry("a", 1), entry("b", 1, state="failed"))
        second = ledger(entry("c", 1))

        assert attempts(join_ledgers([first, second])) == [("a", 1), ("b", 1), ("c", 2)]

    def test_only_the_takes_the_ledgers_share_move(self) -> None:
        first = ledger(entry("a", 1, "s1"))
        second = ledger(entry("b", 1, "s2"), entry("c", 1, "s1"))

        assert attempts(join_ledgers([first, second])) == [("a", 1), ("b", 1), ("c", 2)]

    def test_a_third_ledger_counts_after_both_before_it(self) -> None:
        joined = join_ledgers([ledger(entry("a", 1)), ledger(entry("b", 1)), ledger(entry("c", 1))])

        assert attempts(joined) == [("a", 1), ("b", 2), ("c", 3)]

    @pytest.mark.parametrize(
        ("first", "second", "expected"),
        [
            pytest.param(
                entry("a", narration_id="n1"),
                entry("b", narration_id="n1"),
                2,
                id="a narration line",
            ),
            pytest.param(entry("a", cue_id="c1"), entry("b", cue_id="c1"), 2, id="a cue"),
            pytest.param(
                entry("a", shot_id="s1"),
                entry("b", shot_id="s1", narration_id="n1"),
                1,
                id="sound linked to a shot is no take of its picture",
            ),
            pytest.param(entry("a", shot_id=None), entry("b", shot_id=None), 1, id="no links"),
        ],
    )
    def test_sound_counts_by_its_own_links(
        self, first: LedgerEntry, second: LedgerEntry, expected: int
    ) -> None:
        joined = join_ledgers([ledger(first), ledger(second)])

        assert joined.entries[1].attempt == expected

    def test_the_move_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.INFO, logger="dvrkit.manifest_bind_ledger"):
            join_ledgers([ledger(entry("a", 1), entry("b", 2)), ledger(entry("c", 1))])

        message = (
            "the attempts at shot 's1' collide across the ledgers "
            "and count in the order they started"
        )
        assert message in [record.getMessage() for record in caplog.records]


class TestRepeats:
    def test_a_call_two_ledgers_hold_is_read_from_the_first_given_when_neither_is_newer(
        self,
    ) -> None:
        first = ledger(entry("a", 1))
        second = ledger(entry("a", 1), entry("b", 1), ids=("L2",))

        joined = join_ledgers([first, second])

        assert attempts(joined) == [("a", 1), ("b", 2)]
        assert joined.unreadable == (Ignored("ledger", f"a ({ENDPOINT})", REPEAT),)

    @pytest.mark.parametrize("newer_first", [False, True], ids=["older given first", "newer first"])
    def test_a_call_two_exports_hold_is_read_from_the_newer_one(self, newer_first: bool) -> None:
        older = ledger(entry("a", 1, state="pending", started_at=at(0)), made=at(1))
        newer = ledger(entry("a", 1, started_at=at(0)), made=at(9))

        joined = join_ledgers([newer, older] if newer_first else [older, newer])

        assert [item.state for item in joined.entries] == ["verified"]

    def test_the_same_ledger_twice_reads_once(self) -> None:
        only = ledger(entry("a", 1), entry("b", 2))

        joined = join_ledgers([only, only])

        assert (attempts(joined), joined.ledger_ids) == ([("a", 1), ("b", 2)], ("L1",))
        assert len(joined.unreadable) == 2

    def test_what_each_ledger_could_not_read_is_kept_in_order(self) -> None:
        other = Ignored("ledger", "entry 0", "is 5 and not an object")
        first = Ledger(("L1",), (), (BROKEN,))
        second = Ledger(("L2",), (), (other,))

        assert join_ledgers([first, second]).unreadable == (BROKEN, other)


class TestIds:
    @pytest.mark.parametrize(
        ("ids", "expected"),
        [
            pytest.param([("L2",), ("L1",)], ("L2", "L1"), id="in the order given without a time"),
            pytest.param([("L1",), ("L1",)], ("L1",), id="two exports of one ledger"),
            pytest.param([(), ("L2",)], ("L2",), id="a ledger without an id"),
            pytest.param([(), ()], (), id="none has an id"),
        ],
    )
    def test_the_ids_are_listed_once_each(
        self, ids: list[tuple[str, ...]], expected: tuple[str, ...]
    ) -> None:
        joined = join_ledgers([ledger(ids=ids[0]), ledger(ids=ids[1])])

        assert joined.ledger_ids == expected

    def test_the_ids_follow_when_the_exports_were_made(self) -> None:
        joined = join_ledgers([ledger(ids=("L2",), made=at(9)), ledger(ids=("L1",), made=at(1))])

        assert joined.ledger_ids == ("L1", "L2")


def read(tmp_path: Path, started_at: object, created_at: object) -> Ledger:
    document = ledger_document([ledger_entry(started_at=started_at)], created_at=created_at)
    path = tmp_path / "ledger.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return read_ledger(path)


class TestReadingTheTimes:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            pytest.param("2026-10-19T12:00:00Z", NOON, id="utc"),
            pytest.param("2026-10-19T15:00:00.25+03:00", NOON + timedelta(seconds=0.25), id="zone"),
            pytest.param("2026-10-19T12:00:00", None, id="no zone"),
            pytest.param("noon", None, id="no timestamp"),
            pytest.param(5, None, id="a number"),
        ],
    )
    def test_a_time_is_read_as_an_instant_or_not_at_all(
        self, tmp_path: Path, raw: object, expected: datetime | None
    ) -> None:
        ledger_read = read(tmp_path, raw, raw)

        assert (ledger_read.entries[0].started_at, ledger_read.created_at) == (expected, expected)


class TestRefusals:
    @pytest.mark.parametrize(
        "ledgers",
        [
            pytest.param([], id="none"),
            pytest.param(["ledger.json"], id="a path"),
            pytest.param([ledger(), None], id="a gap"),
        ],
    )
    def test_anything_but_ledgers_is_refused(self, ledgers: list[object]) -> None:
        with pytest.raises(ValueError, match="ledgers must be one Ledger or more"):
            join_ledgers(ledgers)  # type: ignore[arg-type]
