"""The count of saved answers that `doctor` shows, and the files among them that cannot be read."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_drift_docs import save_schema
from fal_ledger_docs import FakeClock
from fal_seen_docs import CLIP, MUSIC, PRICING, SCHEMA, clip_body, music_body
from falkit.config import SEEN_MAX_BODY_BYTES
from falkit.seen_store import SeenAudit, SeenStore, folder_name

# Sorts after any real name, so a test can tell it from the files the store wrote.
DAMAGED = "9999-12-31.000000Z-aaaa.json"


def place_of(seen_store: SeenStore, tool: str = PRICING, endpoint: str = MUSIC) -> Path:
    return seen_store.folder / tool / folder_name(endpoint)


def write_beside(seen_store: SeenStore, name: str, text: str) -> None:
    """Puts a file of the given text into the folder of the music pricing answers."""
    (place_of(seen_store) / name).write_text(text, encoding="utf-8")


class TestCounting:
    def test_an_empty_store_has_nothing_to_count(self, seen_store: SeenStore) -> None:
        assert seen_store.audit(PRICING) == SeenAudit(0, 0, ())

    def test_the_answers_of_a_tool_are_counted_with_their_endpoints(
        self, seen_store: SeenStore, clock: FakeClock
    ) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        clock.now += 1
        seen_store.save(PRICING, MUSIC, music_body(0.7))
        seen_store.save(PRICING, CLIP, clip_body())
        save_schema(seen_store, CLIP)

        assert seen_store.audit(PRICING) == SeenAudit(2, 3, ())
        assert seen_store.audit(SCHEMA) == SeenAudit(1, 1, ())

    def test_an_answer_kept_as_text_is_readable_and_counts(self, seen_store: SeenStore) -> None:
        seen_store.save(
            PRICING, MUSIC, None, "an apology", "the answer holds no JSON object or list"
        )

        assert seen_store.audit(PRICING) == SeenAudit(1, 1, ())

    def test_leftovers_and_other_files_are_neither_counted_nor_named(
        self, seen_store: SeenStore
    ) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        write_beside(seen_store, "2026-10-24.120000Z-bbbbbb.json.part", "half")
        write_beside(seen_store, "notes.txt", "hello")
        (seen_store.folder / PRICING / "not an endpoint").mkdir()

        assert seen_store.audit(PRICING) == SeenAudit(1, 1, ())


class TestWhatCannotBeRead:
    @pytest.mark.parametrize("damage", ["this is not json", "[1, 2]", "{}", '{"format": 2}'])
    def test_a_file_that_is_no_envelope_is_named_and_not_counted(
        self, seen_store: SeenStore, damage: str
    ) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        write_beside(seen_store, DAMAGED, damage)

        found = seen_store.audit(PRICING)

        assert (found.endpoints, found.answers) == (1, 1)
        (named,) = found.unreadable
        assert named.startswith(f"{MUSIC}/{DAMAGED}: ")

    def test_a_file_far_over_the_cap_is_named_with_that_reason(self, seen_store: SeenStore) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        write_beside(seen_store, DAMAGED, " " * (2 * SEEN_MAX_BODY_BYTES + 1))

        found = seen_store.audit(PRICING)

        assert found.unreadable == (f"{MUSIC}/{DAMAGED}: the file is far over the cap",)

    def test_a_reason_longer_than_the_room_for_it_is_cut(self, seen_store: SeenStore) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        of_another_endpoint = {
            "format": 1,
            "tool": PRICING,
            "endpoint": "x" * 100,
            "day": "2026-10-24",
            "saved_at": "2026-10-24T12:00:00+00:00",
            "note": "",
            "body": {},
        }
        write_beside(seen_store, DAMAGED, json.dumps(of_another_endpoint))

        (named,) = seen_store.audit(PRICING).unreadable

        reason = named.split(": ", 1)[1]
        assert reason.startswith("the file is for ")
        assert (len(reason), reason[-3:]) == (80, "...")

    def test_a_file_that_is_a_directory_is_not_taken_for_an_answer(
        self, seen_store: SeenStore
    ) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        (place_of(seen_store) / DAMAGED).mkdir()

        assert seen_store.audit(PRICING) == SeenAudit(1, 1, ())

    def test_every_damaged_file_is_named_once_newest_first(self, seen_store: SeenStore) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        write_beside(seen_store, "9999-12-31.000000Z-aaaa.json", "x")
        write_beside(seen_store, "9999-12-31.000000Z-bbbb.json", "y")

        found = seen_store.audit(PRICING)

        assert [name.split(":")[0] for name in found.unreadable] == [
            f"{MUSIC}/9999-12-31.000000Z-bbbb.json",
            f"{MUSIC}/9999-12-31.000000Z-aaaa.json",
        ]


class TestRefusals:
    @pytest.mark.parametrize("tool", ["run_model", "", "GET_PRICING"])
    def test_a_tool_that_is_not_kept_is_refused(self, seen_store: SeenStore, tool: str) -> None:
        with pytest.raises(ValueError, match=r"tool must be one of"):
            seen_store.audit(tool)
