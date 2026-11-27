"""The store of saved answers: what is kept, how privately, how much, and what is read back."""

from __future__ import annotations

import json
import logging
import os
import re
import stat
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from fal_ledger_docs import NOON, FakeClock
from fal_seen_docs import (
    BEARER,
    CLIP,
    FAL_KEY,
    MUSIC,
    PRICING,
    SCHEMA,
    SECRETS,
    Saver,
    music_body,
    over_time,
    saver,
    unit_price_of,
)
from falkit.config import SEEN_KEEP_BODIES, SEEN_KEEP_RAW, SEEN_MAX_BODY_BYTES, seen_home
from falkit.seen_store import (
    MAX_RAW_CHARS,
    SeenStorageError,
    SeenStore,
    endpoint_of,
    folder_name,
    holds_secret,
    scrubbed,
)

DAY = 24 * 3600.0
NAME = r"2026-10-24\.120000Z-[0-9a-f]{6}\.json"
SECRET_CASES = [pytest.param(text, core, id=name) for name, (text, core) in SECRETS.items()]
# A name that sorts before any real one, so the damaged file is read first.
DAMAGED = "9999-12-31.000000Z-aaaa.json"


@pytest.fixture
def save(seen_store: SeenStore) -> Saver:
    return saver(seen_store)


@pytest.fixture
def closed_umask() -> Iterator[None]:
    """A umask that would leave new files read-only and new folders shut, if left alone."""
    previous = os.umask(0o277)
    yield
    os.umask(previous)


def answers_of(seen_store: SeenStore, tool: str = PRICING, endpoint: str = MUSIC) -> list[str]:
    return [saved.name for saved in seen_store.answers(tool, endpoint)]


def folder_of(seen_store: SeenStore, tool: str = PRICING, endpoint: str = MUSIC) -> Path:
    return seen_store.folder / tool / folder_name(endpoint)


def text_of(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def without_field(good: Path, field: str) -> None:
    """Puts a copy of a good file beside it that lacks one field; it is read before the good one."""
    document = json.loads(text_of(good))
    del document[field]
    (good.parent / DAMAGED).write_text(json.dumps(document), encoding="utf-8")


def padded_copy(good: Path, size: int) -> None:
    """Puts a copy of a good file beside it, padded with blanks to exactly this many bytes."""
    text = text_of(good)
    (good.parent / DAMAGED).write_text(text + " " * (size - len(text)), encoding="utf-8")


def damaged_copy(good: Path, **changes: object) -> None:
    """Puts a changed copy of a good file beside it; it is read before the good one."""
    document = json.loads(text_of(good))
    document.update(changes)
    (good.parent / DAMAGED).write_text(json.dumps(document), encoding="utf-8")


class TestKeepingABody:
    def test_a_body_is_read_back_exactly_as_it_was_kept(
        self, seen_store: SeenStore, save: Saver
    ) -> None:
        body = {
            "prices": [{"endpoint_id": MUSIC, "unit_price": 0.6, "unit": "minutes"}],
            "n": [1, None],
        }

        save(body)
        (found,) = seen_store.answers(PRICING, MUSIC)

        assert found.body == body
        assert found.readable
        assert (found.tool, found.endpoint, found.raw) == (PRICING, MUSIC, "")

    def test_a_list_is_a_body_too(self, seen_store: SeenStore, save: Saver) -> None:
        save([{"endpoint_id": MUSIC}])

        (found,) = seen_store.answers(PRICING, MUSIC)

        assert found.body == [{"endpoint_id": MUSIC}]

    def test_the_answer_carries_the_day_and_the_moment_it_was_kept(self, save: Saver) -> None:
        document = json.loads(text_of(save(music_body())))

        assert document["day"] == "2026-10-24"
        assert document["saved_at"] == "2026-10-24T12:00:00+00:00"
        assert (document["format"], document["tool"], document["endpoint"]) == (1, PRICING, MUSIC)

    def test_the_file_name_starts_with_the_day(self, save: Saver, clock: FakeClock) -> None:
        clock.now = NOON + DAY

        assert save(music_body()).name.startswith("2026-10-25.")

    def test_the_file_name_is_the_day_the_time_and_a_token(self, save: Saver) -> None:
        assert re.fullmatch(NAME, save(music_body()).name)

    def test_the_file_name_of_a_text_ends_in_raw_json(self, save: Saver) -> None:
        assert re.fullmatch(NAME.replace(r"\.json", r"\.raw\.json"), save(None).name)

    def test_the_moment_is_kept_to_the_second(self, save: Saver, clock: FakeClock) -> None:
        clock.now = NOON + 0.75

        assert json.loads(text_of(save(music_body())))["saved_at"] == "2026-10-24T12:00:00+00:00"

    def test_the_file_holds_only_ascii_whatever_the_body_says(
        self, seen_store: SeenStore, save: Saver
    ) -> None:
        body = {"note": "caf\u00e9 \u65e5\u672c \u0007 bell"}

        path = save(body)

        assert text_of(path).isascii()
        assert next(iter(seen_store.answers(PRICING, MUSIC))).body == body

    def test_the_day_is_counted_in_the_calendar_the_store_is_given(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        elsewhere = SeenStore(fal_home / "seen", clock=clock, day_of=lambda _: "2030-01-02")

        elsewhere.save(PRICING, MUSIC, music_body())
        (found,) = elsewhere.answers(PRICING, MUSIC)

        assert found.day == date(2030, 1, 2)

    def test_two_answers_of_one_second_are_two_files(
        self, seen_store: SeenStore, save: Saver
    ) -> None:
        first, second = save(music_body(0.6)), save(music_body(0.7))

        assert first != second
        assert len(answers_of(seen_store)) == 2

    def test_the_default_store_lies_in_the_folder_beside_the_ledger(self, fal_home: Path) -> None:
        assert SeenStore.at_default_home().folder == seen_home() == fal_home / "seen"


class TestKeepingAText:
    def test_an_answer_without_a_body_is_kept_as_a_text_with_its_note(
        self, seen_store: SeenStore, save: Saver
    ) -> None:
        path = save(None, raw="rate limited, try later", note="the answer holds no JSON")

        (found,) = seen_store.answers(PRICING, MUSIC)

        assert path.name.endswith(".raw.json")
        assert (found.readable, found.raw, found.note) == (
            False,
            "rate limited, try later",
            "the answer holds no JSON",
        )

    def test_an_empty_text_is_kept_as_empty(self, seen_store: SeenStore, save: Saver) -> None:
        save(None)

        (found,) = seen_store.answers(PRICING, MUSIC)

        assert (found.readable, found.raw) == (False, "")

    def test_a_long_text_is_cut(self, seen_store: SeenStore, save: Saver) -> None:
        save(None, raw="x " * 5000)

        (found,) = seen_store.answers(PRICING, MUSIC)

        assert len(found.raw) == MAX_RAW_CHARS
        assert found.raw.endswith("...")


class TestWhoMayRead:
    def test_files_and_folders_are_the_user_s_alone_whatever_the_umask(
        self, seen_store: SeenStore, save: Saver, open_umask: None
    ) -> None:
        path = save(music_body())

        modes = {
            "file": stat.S_IMODE(path.stat().st_mode),
            "endpoint": stat.S_IMODE(path.parent.stat().st_mode),
            "tool": stat.S_IMODE(path.parent.parent.stat().st_mode),
            "root": stat.S_IMODE(seen_store.folder.stat().st_mode),
        }

        assert modes == {"file": 0o600, "endpoint": 0o700, "tool": 0o700, "root": 0o700}

    def test_a_umask_that_would_close_everything_changes_nothing_of_the_modes(
        self, seen_store: SeenStore, save: Saver, closed_umask: None
    ) -> None:
        path = save(music_body())

        modes = [stat.S_IMODE(p.stat().st_mode) for p in (path, path.parent, path.parent.parent)]

        assert modes == [0o600, 0o700, 0o700]

    def test_a_folder_is_born_closed_and_not_only_closed_afterwards(
        self,
        seen_store: SeenStore,
        save: Saver,
        monkeypatch: pytest.MonkeyPatch,
        open_umask: None,
    ) -> None:
        monkeypatch.setattr(Path, "chmod", lambda self, mode, **kw: None)

        path = save(music_body())

        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(seen_store.folder.stat().st_mode) == 0o700

    def test_a_folder_that_another_hook_made_a_moment_earlier_is_used(
        self, save: Saver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        made = Path.mkdir

        def rival(
            self: Path, mode: int = 0o777, parents: bool = False, exist_ok: bool = False
        ) -> None:
            made(self, mode=mode, parents=parents, exist_ok=exist_ok)
            raise FileExistsError(str(self))

        monkeypatch.setattr(Path, "mkdir", rival)

        assert save(music_body()).exists()

    def test_a_folder_that_was_there_before_keeps_its_own_mode(
        self, seen_store: SeenStore, save: Saver
    ) -> None:
        seen_store.folder.mkdir(parents=True, mode=0o750)
        seen_store.folder.chmod(0o750)

        save(music_body())

        assert stat.S_IMODE(seen_store.folder.stat().st_mode) == 0o750

    def test_no_half_written_file_is_left_behind(self, seen_store: SeenStore, save: Saver) -> None:
        save(music_body())

        assert [p.name for p in folder_of(seen_store).iterdir() if p.name.endswith(".part")] == []


class TestNeverASecret:
    @pytest.mark.parametrize(("text", "core"), SECRET_CASES)
    def test_a_body_that_carries_one_is_kept_as_a_masked_text(
        self, seen_store: SeenStore, save: Saver, text: str, core: str
    ) -> None:
        path = save({"prices": [], "echo": f"see {text} for more"})

        (found,) = seen_store.answers(PRICING, MUSIC)

        assert not found.readable
        assert "***" in found.raw
        assert "masked" in found.note
        assert core not in text_of(path)

    @pytest.mark.parametrize(("text", "core"), SECRET_CASES)
    def test_a_text_is_masked_before_it_is_kept(self, save: Saver, text: str, core: str) -> None:
        path = save(None, raw=f"failed with {text} in it")

        assert core not in text_of(path)

    def test_the_key_of_this_account_is_found_by_its_value(
        self, seen_store: SeenStore, save: Saver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FAL_KEY", "plain-secret-value")

        path = save({"prices": [], "echo": "the key is plain-secret-value, do not share"})

        assert "plain-secret-value" not in text_of(path)
        assert [s.readable for s in seen_store.answers(PRICING, MUSIC)] == [False]

    def test_the_blanks_around_the_key_value_are_not_part_of_it(
        self, save: Saver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FAL_KEY", "  plain-secret-value \n")

        path = save({"prices": [], "echo": "the key is plain-secret-value, do not share"})

        assert "plain-secret-value" not in text_of(path)

    def test_the_note_given_with_a_body_that_is_masked_is_kept_beside_the_reason(
        self, seen_store: SeenStore, save: Saver
    ) -> None:
        save({"echo": BEARER}, note="from the hook")

        (found,) = seen_store.answers(PRICING, MUSIC)

        assert found.note == "from the hook; masked: the answer looked like a secret"

    def test_a_short_key_value_is_not_searched_for(
        self, seen_store: SeenStore, save: Saver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FAL_KEY", "abc")

        save({"prices": [], "word": "abcdef"})

        assert [s.readable for s in seen_store.answers(PRICING, MUSIC)] == [True]

    def test_a_security_scheme_of_an_openapi_document_is_no_secret(
        self, seen_store: SeenStore
    ) -> None:
        scheme = {"apiKey": {"type": "apiKey", "in": "header", "name": "Authorization"}}

        seen_store.save(SCHEMA, CLIP, {"components": {"securitySchemes": scheme}})

        assert [s.readable for s in seen_store.answers(SCHEMA, CLIP)] == [True]

    @pytest.mark.parametrize(
        ("text", "secret"),
        [
            (f"x {FAL_KEY} y", True),
            (f"x {BEARER} y", True),
            ("Bearer short", False),
            ('"authorization": "Key abcdefghij"', True),
            ("authorization is checked by the server", False),
            ("https://v3.fal.media/clip.mp4?X-Goog-Signature=0123456789abcdef", True),
            ("https://fal.ai/models/x?endpoint_id=fal-ai/x", False),
            ("2026-10-24T12:00:00 started at 10:15", False),
            ("Bearer " + "a" * 12, True),
            ("Bearer " + "a" * 11, False),
            ("authorization: " + "a" * 6, True),
            ("authorization: " + "a" * 5, False),
            ("authorization=Basic dXNlcjpwYXNz", True),
            ("12345678:" + "a" * 16, True),
            ("1234567:" + "a" * 16, False),
            ("12345678:" + "a" * 15, False),
            ("g2345678:" + "a" * 16, False),
            ("?token=" + "a" * 8, True),
            ("?token=" + "a" * 7, False),
            ("&token=" + "a" * 8, True),
            ("/token=" + "a" * 8, False),
        ],
    )
    def test_what_looks_like_a_secret_is_told_from_what_does_not(
        self, text: str, secret: bool
    ) -> None:
        assert holds_secret(text) is secret

    @pytest.mark.parametrize(
        "name",
        [
            "x-goog-signature",
            "x-amz-signature",
            "signature",
            "sig",
            "token",
            "access_token",
            "api_key",
            "key",
        ],
    )
    def test_every_parameter_that_signs_an_address_is_known(self, name: str) -> None:
        assert holds_secret(f"https://v3.fal.media/clip.mp4?{name}={'a1' * 6}")

    @pytest.mark.parametrize(("length", "secret"), [(7, False), (8, True), (9, True)])
    def test_a_key_value_is_searched_for_from_eight_characters(
        self, monkeypatch: pytest.MonkeyPatch, length: int, secret: bool
    ) -> None:
        monkeypatch.setenv("FAL_KEY", "k" * length)

        assert holds_secret("here is " + "k" * length + " in a sentence") is secret

    def test_the_key_of_this_account_is_masked_in_a_text(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("FAL_KEY", "plain-secret-value")

        assert scrubbed("a plain-secret-value b") == "a *** b"

    def test_a_masked_text_is_one_short_line(self) -> None:
        shown = scrubbed(f"line one\nline two {BEARER}\n" + "word " * 3000)

        assert "\n" not in shown
        assert len(shown) <= MAX_RAW_CHARS


class TestHowMuchIsKept:
    def test_a_body_at_the_cap_is_kept_and_one_byte_more_is_not(
        self, seen_store: SeenStore, save: Saver
    ) -> None:
        empty = len(json.dumps({"a": ""}, indent=2))

        save({"a": "x" * (SEEN_MAX_BODY_BYTES - empty)})
        save({"a": "x" * (SEEN_MAX_BODY_BYTES - empty + 1)})

        kept = {saved.readable: saved for saved in seen_store.answers(PRICING, MUSIC)}
        assert set(kept) == {True, False}
        assert "over the cap" in kept[False].note

    def test_the_text_of_a_body_over_the_cap_is_clipped(
        self, seen_store: SeenStore, save: Saver
    ) -> None:
        save({"a": "word " * SEEN_MAX_BODY_BYTES})

        (found,) = seen_store.answers(PRICING, MUSIC)

        assert len(found.raw) <= MAX_RAW_CHARS

    def test_only_the_newest_bodies_are_kept(
        self, seen_store: SeenStore, save: Saver, clock: FakeClock
    ) -> None:
        total = SEEN_KEEP_BODIES + 2
        over_time(save, clock, [music_body(1 + n) for n in range(total)])

        prices = [unit_price_of(saved) for saved in seen_store.answers(PRICING, MUSIC)]

        assert prices == [float(n) for n in range(total, total - SEEN_KEEP_BODIES, -1)]

    def test_texts_are_pruned_apart_from_bodies(
        self, seen_store: SeenStore, save: Saver, clock: FakeClock
    ) -> None:
        save(music_body())
        clock.now += 1
        over_time(lambda text: save(None, raw=text), clock, [f"throttled {n}" for n in range(5)])

        found = list(seen_store.answers(PRICING, MUSIC))

        assert [saved.readable for saved in found].count(True) == 1
        assert [saved.raw for saved in found if not saved.readable] == [
            f"throttled {n}" for n in range(SEEN_KEEP_RAW + 1, 1, -1)
        ]

    def test_the_answer_just_kept_survives_even_when_it_sorts_last(
        self, seen_store: SeenStore, save: Saver, clock: FakeClock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        suffixes = iter([f"f{n:05d}" for n in range(SEEN_KEEP_BODIES)] + ["000000"])
        monkeypatch.setattr("falkit.seen_store.secrets.token_hex", lambda _: next(suffixes))
        over_time(save, clock, [music_body()] * SEEN_KEEP_BODIES, step=0)

        newest = save(music_body(9.0))

        assert newest.exists()
        assert len(answers_of(seen_store)) == SEEN_KEEP_BODIES + 1

    def test_every_endpoint_and_tool_has_its_own_count(
        self, seen_store: SeenStore, save: Saver, clock: FakeClock
    ) -> None:
        over_time(save, clock, [music_body(n) for n in range(SEEN_KEEP_BODIES + 3)])
        seen_store.save(PRICING, CLIP, music_body())
        seen_store.save(SCHEMA, MUSIC, {"properties": {}})

        assert len(answers_of(seen_store)) == SEEN_KEEP_BODIES
        assert len(answers_of(seen_store, PRICING, CLIP)) == 1
        assert len(answers_of(seen_store, SCHEMA, MUSIC)) == 1

    def test_a_file_that_cannot_be_removed_is_a_warning_and_not_a_failure(
        self,
        save: Saver,
        clock: FakeClock,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        over_time(save, clock, [music_body()] * SEEN_KEEP_BODIES)

        def refuse(self: Path, missing_ok: bool = False) -> None:
            raise PermissionError("not yours")

        monkeypatch.setattr(Path, "unlink", refuse)
        with caplog.at_level(logging.WARNING, logger="falkit.seen_store"):
            save(music_body())

        assert "cannot remove the old answer" in caplog.text


class TestAWriteThatFails:
    def test_a_link_left_in_the_way_is_never_written_through(
        self, seen_store: SeenStore, save: Saver, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("falkit.seen_store.secrets.token_hex", lambda _: "abcdef")
        victim = tmp_path / "victim.txt"
        victim.write_text("keep me")
        folder_of(seen_store).mkdir(parents=True)
        (folder_of(seen_store) / "2026-10-24.120000Z-abcdef.json.part").symlink_to(victim)

        with pytest.raises(SeenStorageError, match="cannot save the answer"):
            save(music_body())

        assert victim.read_text() == "keep me"

    def test_the_half_written_file_is_removed_and_the_failure_is_named(
        self, seen_store: SeenStore, save: Saver, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        save(music_body())

        def refuse(source: object, target: object) -> None:
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(os, "replace", refuse)
        with pytest.raises(SeenStorageError, match="No space left on device"):
            save(music_body(0.9))

        assert len(list(folder_of(seen_store).iterdir())) == 1


class TestRefusals:
    @pytest.mark.parametrize("tool", ["get_usage", "run_model", "", None, 7])
    def test_a_tool_that_is_not_kept_is_refused(self, seen_store: SeenStore, tool: object) -> None:
        with pytest.raises(ValueError, match="tool must be one of"):
            seen_store.save(tool, MUSIC, music_body())  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "endpoint", ["", "../etc", "a//b", "/abs/x", "a b", "a/../b", ".hidden/x", None, 3]
    )
    def test_an_endpoint_that_is_not_an_id_is_refused_so_no_path_leaves_the_store(
        self, seen_store: SeenStore, endpoint: object
    ) -> None:
        with pytest.raises(ValueError, match="endpoint must be an id"):
            seen_store.save(PRICING, endpoint, music_body())  # type: ignore[arg-type]

    @pytest.mark.parametrize("body", ["text", 5, 1.5, True, ("a",)])
    def test_a_body_that_is_not_json_is_refused(self, seen_store: SeenStore, body: object) -> None:
        with pytest.raises(ValueError, match="body must be a JSON object"):
            seen_store.save(PRICING, MUSIC, body)

    @pytest.mark.parametrize("fields", [{"raw": 5}, {"note": None}])
    def test_a_raw_text_or_note_that_is_no_text_is_refused(
        self, seen_store: SeenStore, fields: dict[str, object]
    ) -> None:
        with pytest.raises(ValueError, match="raw and note must be texts"):
            seen_store.save(PRICING, MUSIC, None, **fields)  # type: ignore[arg-type]

    @pytest.mark.parametrize("folder", [Path("relative/seen"), "/tmp/seen", None])
    def test_a_folder_that_is_not_an_absolute_path_is_refused(self, folder: object) -> None:
        with pytest.raises(ValueError, match="folder must be an absolute Path"):
            SeenStore(folder)  # type: ignore[arg-type]

    def test_a_folder_that_cannot_be_made_is_a_storage_error_and_leaves_nothing(
        self, fal_home: Path, clock: FakeClock
    ) -> None:
        fal_home.mkdir(parents=True, exist_ok=True)
        blocker = fal_home / "seen"
        blocker.write_text("a file where the folder should be")

        with pytest.raises(SeenStorageError, match="cannot save the answer"):
            SeenStore(blocker, clock=clock).save(PRICING, MUSIC, music_body())

        assert blocker.read_text() == "a file where the folder should be"


class TestReadingBack:
    def test_the_newest_answer_comes_first(
        self, seen_store: SeenStore, save: Saver, clock: FakeClock
    ) -> None:
        over_time(save, clock, [music_body(price) for price in (0.5, 0.6, 0.7)], step=DAY)

        days = [saved.day.isoformat() for saved in seen_store.answers(PRICING, MUSIC)]

        assert days == ["2026-10-26", "2026-10-25", "2026-10-24"]

    def test_an_endpoint_never_seen_has_no_answers(self, seen_store: SeenStore) -> None:
        assert answers_of(seen_store, PRICING, "fal-ai/never/seen") == []

    @pytest.mark.parametrize(
        "damage",
        ["this is not json", "[1, 2]", "{}", json.dumps({"format": 2})],
        ids=["no JSON", "a list", "an empty object", "another format"],
    )
    def test_a_file_that_is_not_an_envelope_is_skipped_and_the_good_ones_are_read(
        self, seen_store: SeenStore, save: Saver, damage: str, caplog: pytest.LogCaptureFixture
    ) -> None:
        good = save(music_body())
        (good.parent / DAMAGED).write_text(damage, encoding="utf-8")

        with caplog.at_level(logging.WARNING, logger="falkit.seen_store"):
            names = answers_of(seen_store)

        assert names == [good.name]
        assert "cannot be read" in caplog.text

    @pytest.mark.parametrize(
        ("document", "reason"),
        [
            ("[1, 2]", "does not hold an object"),
            ("5", "does not hold an object"),
            ("null", "does not hold an object"),
            ('"text"', "does not hold an object"),
            ("{}", "the envelope lacks format, tool"),
        ],
    )
    def test_the_log_says_why_a_file_was_skipped(
        self,
        seen_store: SeenStore,
        save: Saver,
        caplog: pytest.LogCaptureFixture,
        document: str,
        reason: str,
    ) -> None:
        (save(music_body()).parent / DAMAGED).write_text(document, encoding="utf-8")

        with caplog.at_level(logging.WARNING, logger="falkit.seen_store"):
            answers_of(seen_store)

        assert reason in caplog.text

    @pytest.mark.parametrize("format_", [0, 2, "1", None])
    def test_an_envelope_of_another_format_is_skipped_and_named(
        self, seen_store: SeenStore, save: Saver, caplog: pytest.LogCaptureFixture, format_: object
    ) -> None:
        good = save(music_body())
        damaged_copy(good, format=format_)

        with caplog.at_level(logging.WARNING, logger="falkit.seen_store"):
            names = answers_of(seen_store)

        assert names == [good.name]
        assert "the format is" in caplog.text

    @pytest.mark.parametrize(
        "change",
        [
            {"tool": "get_model_schema"},
            {"endpoint": "fal-ai/other"},
            {"day": "yesterday"},
            {"day": 20261024},
            {"saved_at": 5},
            {"note": None},
            {"raw": "and a text"},
            {"body": None},
            {"body": "text"},
            {"body": None, "raw": 5},
        ],
        ids=[
            "another tool",
            "another endpoint",
            "bad day",
            "day not a text",
            "bad time",
            "bad note",
            "body and text",
            "neither",
            "body is a text",
            "raw is not a text",
        ],
    )
    def test_an_envelope_that_is_not_exactly_what_save_writes_is_skipped(
        self, seen_store: SeenStore, save: Saver, change: dict[str, object]
    ) -> None:
        good = save(music_body())
        damaged_copy(good, **change)

        assert answers_of(seen_store) == [good.name]

    @pytest.mark.parametrize(
        "field", ["format", "tool", "endpoint", "day", "saved_at", "note", "body"]
    )
    def test_an_envelope_that_lacks_a_field_is_skipped(
        self, seen_store: SeenStore, save: Saver, field: str
    ) -> None:
        good = save(music_body())
        without_field(good, field)

        assert answers_of(seen_store) == [good.name]

    @pytest.mark.parametrize(("extra", "read"), [(0, True), (1, False)])
    def test_a_file_is_read_up_to_twice_the_cap_and_not_a_byte_more(
        self,
        seen_store: SeenStore,
        save: Saver,
        caplog: pytest.LogCaptureFixture,
        extra: int,
        read: bool,
    ) -> None:
        padded_copy(save(music_body()), 2 * SEEN_MAX_BODY_BYTES + extra)

        with caplog.at_level(logging.WARNING, logger="falkit.seen_store"):
            names = answers_of(seen_store)

        assert (len(names) == 2) is read
        assert ("far over the cap" in caplog.text) is not read

    def test_files_that_are_not_answers_are_ignored_without_a_word(
        self, seen_store: SeenStore, save: Saver, caplog: pytest.LogCaptureFixture
    ) -> None:
        good = save(music_body())
        (good.parent / "notes.txt").write_text("a note")
        (good.parent / "2026-10-24.000000Z-bbbb.json.part").write_text("{")
        (good.parent / "subfolder.json").mkdir()

        with caplog.at_level(logging.WARNING, logger="falkit.seen_store"):
            names = answers_of(seen_store)

        assert names == [good.name]
        assert caplog.text == ""

    def test_a_folder_that_cannot_be_listed_has_no_answers(
        self,
        seen_store: SeenStore,
        save: Saver,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        save(music_body())

        def refuse(self: Path) -> None:
            raise PermissionError("not yours")

        monkeypatch.setattr(Path, "iterdir", refuse)
        with caplog.at_level(logging.WARNING, logger="falkit.seen_store"):
            names = answers_of(seen_store)

        assert names == []
        assert "cannot list the saved answers" in caplog.text


class TestEndpoints:
    def test_the_endpoints_with_answers_are_listed_sorted_for_each_tool(
        self, seen_store: SeenStore
    ) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        seen_store.save(PRICING, CLIP, music_body())
        seen_store.save(SCHEMA, CLIP, {"properties": {}})

        assert seen_store.endpoints(PRICING) == (CLIP, MUSIC)
        assert seen_store.endpoints(SCHEMA) == (CLIP,)

    def test_a_store_that_does_not_exist_yet_lists_nothing(self, seen_store: SeenStore) -> None:
        assert seen_store.endpoints(PRICING) == ()

    def test_names_that_no_endpoint_has_and_plain_files_are_not_listed(
        self, seen_store: SeenStore
    ) -> None:
        seen_store.save(PRICING, MUSIC, music_body())
        place = seen_store.folder / PRICING
        (place / "a___b").mkdir()
        (place / "not an id").mkdir()
        (place / "stray.json").write_text("{}")

        assert seen_store.endpoints(PRICING) == (MUSIC,)

    def test_a_store_that_cannot_be_listed_has_no_endpoints(
        self,
        seen_store: SeenStore,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        seen_store.save(PRICING, MUSIC, music_body())

        def refuse(self: Path) -> None:
            raise PermissionError("not yours")

        monkeypatch.setattr(Path, "iterdir", refuse)
        with caplog.at_level(logging.WARNING, logger="falkit.seen_store"):
            found = seen_store.endpoints(PRICING)

        assert found == ()
        assert "cannot list the saved answers" in caplog.text

    def test_a_tool_that_is_not_kept_is_refused(self, seen_store: SeenStore) -> None:
        with pytest.raises(ValueError, match="tool must be one of"):
            seen_store.endpoints("run_model")


class TestFolderNames:
    @pytest.mark.parametrize(
        "endpoint", [MUSIC, CLIP, "openai/gpt-image-2/edit", "single", "a..b/c"]
    )
    def test_a_name_and_its_endpoint_are_each_the_other_s_inverse(self, endpoint: str) -> None:
        assert endpoint_of(folder_name(endpoint)) == endpoint

    @pytest.mark.parametrize("name", ["a___b", "__a", "a__", "a/b", "A b", "", "a__-b", "..__a"])
    def test_a_name_that_no_endpoint_has_made_belongs_to_none(self, name: str) -> None:
        assert endpoint_of(name) is None

    def test_a_folder_is_named_as_the_pinned_schema_of_the_endpoint_is_without_its_suffix(
        self,
    ) -> None:
        assert folder_name(MUSIC) == "fal-ai__elevenlabs__music"
