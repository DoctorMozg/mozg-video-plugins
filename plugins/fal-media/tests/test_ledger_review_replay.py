"""The verdict on a file as the replay holds it: kept apart from the files, latest one standing."""

from __future__ import annotations

import pytest
from fal_ledger_docs import entry_of, event, reserved, state_of
from fal_ledger_export_docs import HASH, START, fetched, file_record, reviewed, row
from falkit.file_review import Review
from falkit.ledger_events import Event
from falkit.ledger_money import known_charge
from falkit.ledger_state import LedgerState

OTHER_HASH = "d" * 64
SIX_FINGERS = "the left hand has six fingers"
TWO_FILES = [file_record(), file_record(sha256=OTHER_HASH, path="/srv/out/b.png", name="b.png")]


def verified(files: list[dict[str, object]] | None = None) -> list[Event]:
    """A call that was fetched and checked, with these files, as `fetch` leaves it."""
    held = [file_record()] if files is None else files
    return [reserved("c1", START), fetched(*held), row("verified", 2, usd_charged=1.0)]


def state_after(*rows: Event, files: list[dict[str, object]] | None = None) -> LedgerState:
    return state_of(*verified(files), *rows)


class TestWhatTheReplayKeeps:
    def test_a_verdict_on_a_fetched_file_is_kept_with_its_reason(self) -> None:
        state = state_after(reviewed(HASH, "redo", reason=SIX_FINGERS))

        assert entry_of(state, "c1").reviews == (Review(HASH, "redo", SIX_FINGERS),)

    def test_a_pass_needs_no_reason(self) -> None:
        state = state_after(reviewed(HASH))

        assert entry_of(state, "c1").reviews == (Review(HASH, "pass"),)

    def test_a_pass_may_carry_a_reason_too(self) -> None:
        state = state_after(reviewed(HASH, reason="hands out of frame"))

        assert entry_of(state, "c1").reviews == (Review(HASH, "pass", "hands out of frame"),)

    def test_the_verdict_of_a_file_is_found_by_its_hash(self) -> None:
        entry = entry_of(state_after(reviewed(HASH, "redo", reason=SIX_FINGERS)), "c1")

        assert entry.review_of(HASH) == Review(HASH, "redo", SIX_FINGERS)
        assert entry.review_of(OTHER_HASH) is None

    def test_a_call_nobody_judged_has_no_verdict(self) -> None:
        assert entry_of(state_after(), "c1").reviews == ()

    def test_each_file_of_a_call_has_its_own_verdict(self) -> None:
        state = state_after(
            reviewed(HASH, "pass"),
            reviewed(OTHER_HASH, "redo", 4, reason="a wheel floats"),
            files=TWO_FILES,
        )

        entry = entry_of(state, "c1")

        assert entry.review_of(HASH) == Review(HASH, "pass")
        assert entry.review_of(OTHER_HASH) == Review(OTHER_HASH, "redo", "a wheel floats")

    def test_two_files_with_the_same_bytes_share_the_verdict(self) -> None:
        twins = [file_record(), file_record(path="/srv/out/copy.png", name="copy.png")]

        entry = entry_of(state_after(reviewed(HASH), files=twins), "c1")

        assert entry.review_of(HASH) == Review(HASH, "pass")
        assert len(entry.reviews) == 1

    def test_a_verdict_on_one_call_leaves_the_others_alone(self) -> None:
        second = [
            reserved("c2", START + 5),
            event("fetched", START + 6, tool_use_id="c2", files=[file_record()]),
        ]

        state = state_of(*verified(), *second, reviewed(HASH, "redo", reason=SIX_FINGERS))

        assert entry_of(state, "c1").reviews != ()
        assert entry_of(state, "c2").reviews == ()


class TestTheLatestVerdictStands:
    @pytest.mark.parametrize(
        ("first", "second"),
        [
            (("pass", None), ("redo", "a door without a frame")),
            (("redo", SIX_FINGERS), ("pass", None)),
            (("redo", SIX_FINGERS), ("redo", "now the nose is doubled")),
            (("pass", None), ("pass", "looked again")),
        ],
        ids=["pass then redo", "redo then pass", "redo twice", "pass twice"],
    )
    def test_a_later_verdict_replaces_the_earlier_one_for_the_same_file(
        self, first: tuple[str, str | None], second: tuple[str, str | None]
    ) -> None:
        state = state_after(
            reviewed(HASH, first[0], 3, reason=first[1]),
            reviewed(HASH, second[0], 4, reason=second[1]),
        )

        assert entry_of(state, "c1").reviews == (Review(HASH, second[0], second[1]),)

    def test_a_new_verdict_on_one_file_keeps_the_verdict_on_the_other(self) -> None:
        state = state_after(
            reviewed(HASH, "pass"),
            reviewed(OTHER_HASH, "pass", 4),
            reviewed(HASH, "redo", 5, reason=SIX_FINGERS),
            files=TWO_FILES,
        )

        entry = entry_of(state, "c1")

        assert entry.review_of(HASH) == Review(HASH, "redo", SIX_FINGERS)
        assert entry.review_of(OTHER_HASH) == Review(OTHER_HASH, "pass")
        assert [review.sha256 for review in entry.reviews] == [OTHER_HASH, HASH]


class TestWhatAVerdictDoesNotChange:
    def test_the_state_the_files_and_the_charge_stay_as_they_were(self) -> None:
        before = entry_of(state_after(), "c1")

        after = entry_of(state_after(reviewed(HASH, "redo", reason=SIX_FINGERS)), "c1")

        assert (after.state, after.files, known_charge(after)) == (
            before.state,
            before.files,
            known_charge(before),
        )

    def test_the_verdict_outlives_a_later_row_that_lists_the_files_again(self) -> None:
        again = fetched(*TWO_FILES, after=5)
        state = state_after(reviewed(HASH, "redo", reason=SIX_FINGERS), again)

        assert entry_of(state, "c1").review_of(HASH) == Review(HASH, "redo", SIX_FINGERS)

    def test_a_verdict_moves_no_money_and_opens_no_anomaly(self) -> None:
        state = state_after(reviewed(HASH))

        assert state.anomalies == []
        assert state.damaged == []


class TestRowsTheReplayDoesNotTake:
    def test_a_verdict_on_an_unknown_call_is_noted_and_changes_nothing(self) -> None:
        state = state_after(event("reviewed", START + 3, tool_use_id="c9", file_sha256=HASH))

        assert state.anomalies == ["a reviewed row names the unknown call c9"]
        assert entry_of(state, "c1").reviews == ()

    def test_a_verdict_on_a_file_the_call_does_not_hold_is_noted_and_dropped(self) -> None:
        state = state_after(reviewed(OTHER_HASH, "redo", reason=SIX_FINGERS))

        assert state.anomalies == [
            "a reviewed row names a file that c1 does not hold (sha256 dddddddddddd)"
        ]
        assert entry_of(state, "c1").reviews == ()

    def test_a_verdict_on_a_call_with_no_files_is_noted_and_dropped(self) -> None:
        state = state_of(reserved("c1", START), reviewed(HASH))

        assert len(state.anomalies) == 1
        assert entry_of(state, "c1").reviews == ()

    def test_a_file_record_without_a_hash_matches_no_verdict(self) -> None:
        bare: list[dict[str, object]] = [{"path": "/srv/out/a.png"}]

        state = state_after(reviewed(HASH), files=bare)

        assert len(state.anomalies) == 1
        assert entry_of(state, "c1").reviews == ()

    def test_a_redo_without_a_reason_is_noted_and_dropped(self) -> None:
        state = state_after(reviewed(HASH, "redo"))

        assert state.anomalies == [
            "a reviewed row for c1 cannot be used: a redo needs a reason: "
            "say what is wrong with the picture"
        ]
        assert entry_of(state, "c1").reviews == ()

    def test_a_row_that_is_dropped_leaves_the_earlier_verdict_standing(self) -> None:
        state = state_after(reviewed(HASH, "pass"), reviewed(HASH, "redo", 4))

        assert entry_of(state, "c1").reviews == (Review(HASH, "pass"),)
        assert len(state.anomalies) == 1
