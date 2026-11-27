"""Replay builds a changed call without `__init__`; these pin what keeps that equal to replace."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import FrozenInstanceError, fields, replace
from typing import Any

import pytest
from fal_ledger_docs import make_entry
from falkit.file_review import Review
from falkit.flagged import Flagged
from falkit.ledger_entry import Entry, OutputUrl
from falkit.ledger_state import _evolved

FILE_SHA = "c" * 64
# A value for every field of Entry that differs from the one `make_entry` gives.
NEW_VALUES: dict[str, Any] = {
    "tool_use_id": "toolu_2",
    "tool": "run_model",
    "endpoint": "fal-ai/test/other",
    "input_sha256": "b" * 64,
    "usd_reserved": 3.5,
    "started_at": 200.0,
    "state": "refused",
    "ended_at": 260.0,
    "request_id": "req-2",
    "status_url": "https://queue.fal.run/x/requests/req-2/status",
    "response_url": "https://queue.fal.run/x/requests/req-2",
    "cancel_url": "https://queue.fal.run/x/requests/req-2/cancel",
    "marker": "s1-take2",
    "cwd": "/film",
    "session": "sess-2",
    "late": True,
    "asked": True,
    "last_status": "IN_PROGRESS",
    "urls": (OutputUrl("video.url", "https://v3.fal.media/files/x/out.mp4"),),
    "files": ({"path": "/film/s1.mp4", "sha256": FILE_SHA},),
    "reviews": (Review(FILE_SHA, "redo", "the door is on the wrong wall"),),
    "verified_usd": 1.25,
    "settled_usd": 0.0,
    "error_kind": "content_policy",
    "error_phase": "call",
    "error_message": "flagged by the filter",
    "error_flagged": Flagged(("body", "image_urls", 1), ("violence",)),
    "reason": "no reply from the hooks within 1800 s",
    "settle_reason": "looked up on the dashboard",
    "released_unchecked": True,
    "expanded_prompt": "A woman turns her head.",
    "derived": ({"path": "/srv/crop.mp4", "bytes": 1, "sha256": "e" * 64},),
}
# The change sets replay itself makes, from a fact of fal down to the guess of a session end.
REPLAY_CHANGES: dict[str, dict[str, Any]] = {
    "pending": {"state": "pending", "request_id": "req-2", "status_url": "https://q/status"},
    "completed": {"state": "completed", "ended_at": 160.0, "urls": NEW_VALUES["urls"]},
    "released": {
        "state": "released",
        "settled_usd": 0.0,
        "reason": "the session ended",
        "released_unchecked": True,
        "ended_at": 170.0,
    },
    "orphaned again": {
        "state": "orphaned",
        "settled_usd": None,
        "ended_at": None,
        "reason": None,
        "released_unchecked": False,
    },
}

Evolve = Callable[..., Entry]


@pytest.fixture
def entry() -> Entry:
    return make_entry()


def assert_same_entry(built: Entry, expected: Entry) -> None:
    assert type(built) is Entry
    assert built == expected
    # Equality reads the fields only; the instance must hold nothing more and nothing less.
    assert list(vars(built).items()) == list(vars(expected).items())


class TestEntryShape:
    def test_entry_has_no_post_init_to_skip(self) -> None:
        assert not hasattr(Entry, "__post_init__")

    def test_entry_keeps_its_fields_in_an_instance_dict(self, entry: Entry) -> None:
        assert "__slots__" not in vars(Entry)
        assert set(vars(entry)) == {field.name for field in fields(Entry)}

    def test_entry_is_made_by_object_new_and_takes_every_field_in_init(self) -> None:
        assert Entry.__new__ is object.__new__
        # An InitVar or a field left out of __init__ would make replace act differently.
        assert set(Entry.__dataclass_fields__) == {field.name for field in fields(Entry)}
        assert all(field.init for field in fields(Entry))

    def test_every_field_has_a_new_value_to_test_with(self, entry: Entry) -> None:
        assert set(NEW_VALUES) == {field.name for field in fields(Entry)}
        assert [name for name, value in NEW_VALUES.items() if getattr(entry, name) == value] == []


class TestSameAsReplace:
    @pytest.mark.parametrize("name", list(NEW_VALUES))
    def test_one_changed_field(self, entry: Entry, name: str) -> None:
        change = {name: NEW_VALUES[name]}

        assert_same_entry(_evolved(entry, **change), replace(entry, **change))

    def test_every_field_changed_at_once(self, entry: Entry) -> None:
        assert_same_entry(_evolved(entry, **NEW_VALUES), replace(entry, **NEW_VALUES))

    @pytest.mark.parametrize("changes", REPLAY_CHANGES.values(), ids=list(REPLAY_CHANGES))
    def test_the_change_sets_of_replay(self, entry: Entry, changes: dict[str, Any]) -> None:
        assert_same_entry(_evolved(entry, **changes), replace(entry, **changes))

    def test_no_change_gives_an_equal_new_entry(self, entry: Entry) -> None:
        built = _evolved(entry)

        assert_same_entry(built, entry)
        assert built is not entry

    def test_the_source_entry_is_left_as_it_was(self, entry: Entry) -> None:
        _evolved(entry, **NEW_VALUES)

        assert_same_entry(entry, make_entry())

    def test_the_built_entry_stays_frozen(self, entry: Entry) -> None:
        built = _evolved(entry, state="pending")

        with pytest.raises(FrozenInstanceError):
            built.state = "failed"  # type: ignore[misc]
        with pytest.raises(FrozenInstanceError):
            del built.request_id
        assert built.state == "pending"


class TestUnknownField:
    @pytest.mark.parametrize("evolve", [_evolved, replace], ids=["evolved", "replace"])
    def test_an_unknown_field_is_a_type_error_as_with_replace(
        self, entry: Entry, evolve: Evolve
    ) -> None:
        with pytest.raises(TypeError):
            evolve(entry, colour="red")

    def test_only_the_unknown_fields_are_named_in_order(self, entry: Entry) -> None:
        with pytest.raises(TypeError, match=r"^Entry has no field 'colour', 'in_flight'$"):
            _evolved(entry, state="pending", in_flight=True, colour="red")
