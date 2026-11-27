"""dvr-manifest bind, the ledger: entries, states, paths, and the care taken with what it says."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest
from dvrkit import manifest_bind_ledger
from dvrkit.manifest_bind_folder import Ignored
from dvrkit.manifest_bind_io import BindInputError
from dvrkit.manifest_bind_ledger import (
    DELIVERED_STATES,
    ENDED_STATES,
    STATES,
    WAITING_STATES,
    DerivedFrom,
    FileReview,
    Ledger,
    LedgerEntry,
    LedgerFile,
    QcMark,
    contract_version,
    read_ledger,
)
from ledger_docs import ENDPOINT, LEDGER_ID, Doc, ledger_document, ledger_entry

SCHEMA = json.loads(manifest_bind_ledger.SCHEMA_PATH.read_text(encoding="utf-8"))
_MAJOR, _MINOR, _PATCH = contract_version().split(".")
NEWER_MINOR = f"{_MAJOR}.{int(_MINOR) + 1}.{_PATCH}"
EARLIER_AND_BUNDLED = [f"0.{minor}.0" for minor in range(1, int(_MINOR) + 1)]
OTHER_MAJOR = [f"{int(_MAJOR) + 1}.0.0", f"{int(_MAJOR) + 1}.{_MINOR}.{_PATCH}"]
BLOCKER = {
    "code": "support",
    "category": "picture",
    "severity": "blocker",
    "disposition": "open",
    "source": "judge",
    "decided_by": "none",
}
REDO = FileReview("redo", "melts")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    home = tmp_path / "ledgers"
    home.mkdir()
    return home


@pytest.fixture
def pinned_03(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Makes the bundled schema pin 0.3.0, so the series bind reads do not move with the bundle."""
    schema = tmp_path / "schema_03.json"
    schema.write_text('{"properties": {"contract_version": {"const": "0.3.0"}}}', encoding="utf-8")
    monkeypatch.setattr(manifest_bind_ledger, "SCHEMA_PATH", schema)


def write_ledger(folder: Path, document: Doc | str, name: str = "ledger.json") -> Path:
    path = folder / name
    path.write_text(document if isinstance(document, str) else json.dumps(document), "utf-8")
    return path


def read_one(folder: Path, entry: Doc, media_root: Path | None = None) -> LedgerEntry:
    ledger = read_ledger(write_ledger(folder, ledger_document([entry])), media_root)
    assert ledger.unreadable == ()
    (only,) = ledger.entries
    return only


def unreadable(folder: Path, entry: object) -> Ignored:
    ledger = read_ledger(write_ledger(folder, ledger_document([entry])))
    assert ledger.entries == ()
    (only,) = ledger.unreadable
    return only


class TestContract:
    def test_the_version_is_the_one_the_schema_pins(self) -> None:
        assert contract_version() == SCHEMA["properties"]["contract_version"]["const"]

    def test_the_states_are_the_ones_the_schema_has(self) -> None:
        assert sorted(STATES) == sorted(SCHEMA["$defs"]["entry"]["properties"]["state"]["enum"])

    def test_every_state_is_in_one_group_only(self) -> None:
        groups = [*DELIVERED_STATES, *ENDED_STATES, *WAITING_STATES, "refused"]

        assert sorted(groups) == sorted(set(groups)) == sorted(STATES)

    def test_a_schema_that_pins_no_version_is_an_error(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        schema = folder / "schema.json"
        schema.write_text('{"properties": {}}', encoding="utf-8")
        monkeypatch.setattr(manifest_bind_ledger, "SCHEMA_PATH", schema)

        with pytest.raises(ValueError, match=r"must pin properties\.contract_version"):
            contract_version()


class TestEntries:
    def test_an_entry_is_read_with_everything_bind_uses(self, folder: Path) -> None:
        entry = ledger_entry(
            "toolu_9",
            "fetched",
            "s3",
            ["clips/a.mp4"],
            attempt=2,
            request_id="req-9",
            error={"kind": "slow", "message_redacted": "the key sk-123 failed"},
        )

        assert read_one(folder, entry) == LedgerEntry(
            index=0,
            tool_use_id="toolu_9",
            endpoint=ENDPOINT,
            state="fetched",
            attempt=2,
            request_id="req-9",
            shot_id="s3",
            files=(LedgerFile((folder / "clips" / "a.mp4").resolve(), "a" * 64),),
            error_kind="slow",
            started_at=datetime(2026, 10, 19, 10, tzinfo=UTC),
        )

    def test_the_text_of_an_error_is_never_kept(self, folder: Path) -> None:
        entry = read_one(
            folder, ledger_entry(state="refused", error={"kind": "k", "message_redacted": "SECRET"})
        )

        assert "SECRET" not in repr(entry)

    def test_the_entries_keep_their_order_and_positions(self, folder: Path) -> None:
        document = ledger_document(
            [ledger_entry("toolu_b", shot_id="s2"), ledger_entry("toolu_a", shot_id="s1")]
        )

        ledger = read_ledger(write_ledger(folder, document))

        assert [(e.index, e.tool_use_id) for e in ledger.entries] == [
            (0, "toolu_b"),
            (1, "toolu_a"),
        ]

    @pytest.mark.parametrize("state", STATES)
    def test_every_state_of_the_contract_is_read(self, folder: Path, state: str) -> None:
        assert read_one(folder, ledger_entry(state=state)).state == state

    @pytest.mark.parametrize(
        ("state", "delivered"),
        [
            ("verified", True),
            ("fetched", True),
            *((s, False) for s in (*ENDED_STATES, *WAITING_STATES, "refused")),
        ],
    )
    def test_only_a_fetched_or_verified_entry_delivered_a_file(
        self, folder: Path, state: str, delivered: bool
    ) -> None:
        assert read_one(folder, ledger_entry(state=state)).delivered is delivered

    def test_the_attempt_is_one_when_the_entry_does_not_say(self, folder: Path) -> None:
        assert read_one(folder, ledger_entry()).attempt == 1

    @pytest.mark.parametrize("attempt", [1, 2, 99])
    def test_the_attempt_the_entry_gives_is_kept(self, folder: Path, attempt: int) -> None:
        assert read_one(folder, ledger_entry(attempt=attempt)).attempt == attempt

    def test_the_label_names_the_submission_and_its_endpoint(self, folder: Path) -> None:
        assert read_one(folder, ledger_entry("toolu_5")).label == f"toolu_5 ({ENDPOINT})"


def attempts_of(folder: Path, *entries: Doc) -> list[int]:
    """The attempts bind reads from these entries, in the order of the ledger."""
    ledger = read_ledger(write_ledger(folder, ledger_document(list(entries))))
    assert ledger.unreadable == ()
    return [entry.attempt for entry in ledger.entries]


def call(
    tool_use_id: str,
    shot_id: str | None = "s1",
    *,
    state: str = "verified",
    narration_id: str | None = None,
    **fields: object,
) -> Doc:
    """A call of a shot whose attempt is left out unless a field gives it."""
    entry = ledger_entry(tool_use_id, state, shot_id, narration_id=narration_id)
    entry.update(fields)
    return entry


class TestCallsThatGiveNoAttempt:
    """A recast or an H3 take has no attempt in the export; bind counts it in ledger order."""

    def test_the_calls_of_a_shot_are_counted_from_one_in_the_order_of_the_ledger(
        self, folder: Path
    ) -> None:
        assert attempts_of(folder, call("a"), call("b"), call("c")) == [1, 2, 3]

    def test_each_shot_is_counted_on_its_own(self, folder: Path) -> None:
        entries = [call("a"), call("b", "s2"), call("c"), call("d", "s2"), call("e", "s3")]

        assert attempts_of(folder, *entries) == [1, 1, 2, 2, 1]

    def test_a_call_that_failed_takes_its_place_too(self, folder: Path) -> None:
        entries = [call("a"), call("b", state="failed"), call("c")]

        assert attempts_of(folder, *entries) == [1, 2, 3]

    @pytest.mark.parametrize(
        ("given", "counted"),
        [
            ([1, 2], [1, 2, 3]),
            ([1, 3], [1, 3, 4]),
            ([2], [2, 3]),
        ],
        ids=["no gap", "a gap", "starts at two"],
    )
    def test_a_call_after_numbered_ones_comes_after_the_highest(
        self, folder: Path, given: list[int], counted: list[int]
    ) -> None:
        entries = [call(f"n{number}", attempt=number) for number in given]

        assert attempts_of(folder, *entries, call("recast")) == counted

    def test_a_call_the_export_numbered_keeps_its_number(self, folder: Path) -> None:
        entries = [call("a", attempt=1), call("b", attempt=2), call("c", attempt=3)]

        assert attempts_of(folder, *entries) == [1, 2, 3]

    def test_two_calls_of_one_numbered_attempt_stay_one_attempt(self, folder: Path) -> None:
        entries = [call("a", "s1", state="failed", attempt=1), call("b", attempt=1)]

        assert attempts_of(folder, *entries) == [1, 1]

    def test_a_numbered_call_that_comes_after_a_counted_one_is_the_newer(
        self, folder: Path
    ) -> None:
        """The redraw of a shot after its recast: the export numbers it 2, the recast holds 2."""
        entries = [call("take", attempt=1), call("recast"), call("redraw", attempt=2)]

        assert attempts_of(folder, *entries) == [1, 2, 3]

    def test_a_numbered_call_far_beyond_the_counted_ones_keeps_its_number(
        self, folder: Path
    ) -> None:
        entries = [call("take", attempt=1), call("recast"), call("redraw", attempt=5)]

        assert attempts_of(folder, *entries) == [1, 2, 5]

    def test_a_call_with_no_shot_is_left_alone(self, folder: Path) -> None:
        entries = [call("a", None), call("b", None), call("c")]

        assert attempts_of(folder, *entries) == [1, 1, 1]

    def test_the_sound_of_a_line_is_no_take_of_the_shot_its_links_name(self, folder: Path) -> None:
        line = {"narration_id": "n1"}

        assert attempts_of(folder, call("a", **line), call("b", **line), call("c")) == [1, 1, 1]

    def test_numbers_that_come_out_of_order_do_not_lower_the_count(self, folder: Path) -> None:
        entries = [call("a", attempt=3), call("b", attempt=1), call("recast")]

        assert attempts_of(folder, *entries) == [3, 1, 4]

    def test_an_entry_bind_cannot_read_takes_no_place(self, folder: Path) -> None:
        entries = [call("a"), call("odd", attempt=0), call("b")]
        ledger = read_ledger(write_ledger(folder, ledger_document(entries)))

        assert [entry.attempt for entry in ledger.entries] == [1, 2]
        assert len(ledger.unreadable) == 1

    def test_the_entry_knows_whether_the_export_gave_the_attempt(self, folder: Path) -> None:
        ledger = read_ledger(
            write_ledger(folder, ledger_document([call("a"), call("b", attempt=2)]))
        )

        assert [entry.attempt_given for entry in ledger.entries] == [False, True]

    def test_a_counted_call_is_logged(self, folder: Path, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.manifest_bind_ledger")

        attempts_of(folder, call("a"), call("b"))

        assert f"b ({ENDPOINT}): counted as attempt 2 of shot 's1'" in caplog.text
        assert "counted as attempt 1" not in caplog.text


class TestARedrawCountsAfterTheTriesOfItsShot:
    """A redraw is a request of its own: the export counts its tries from 1, beside the shot's."""

    def test_the_first_try_of_a_redraw_comes_after_the_tries_of_the_shot(
        self, folder: Path
    ) -> None:
        entries = [
            call("a", step_id="s1", attempt=1),
            call("b", step_id="s1-redraw1", attempt=1),
        ]

        assert attempts_of(folder, *entries) == [1, 2]

    def test_the_tries_of_the_shot_before_it_move_the_redraw_past_them(self, folder: Path) -> None:
        entries = [call(f"t{n}", step_id="s1", attempt=n) for n in (1, 2, 3)]
        redraws = [
            call("r1", step_id="s1-redraw1", attempt=1),
            call("r2", step_id="s1-redraw1", attempt=2),
        ]

        assert attempts_of(folder, *entries, *redraws) == [1, 2, 3, 4, 5]

    def test_two_calls_of_one_try_of_the_redraw_stay_one_attempt(self, folder: Path) -> None:
        entries = [
            call("a", step_id="s1", attempt=1),
            call("b", step_id="s1-redraw1", state="failed", attempt=1),
            call("c", step_id="s1-redraw1", attempt=1),
        ]

        assert attempts_of(folder, *entries) == [1, 2, 2]

    def test_a_later_try_of_the_shot_does_not_take_the_number_of_the_redraw(
        self, folder: Path
    ) -> None:
        entries = [
            call("a", step_id="s1", attempt=1),
            call("b", step_id="s1-redraw1", attempt=1),
            call("c", step_id="s1", attempt=2),
        ]

        assert attempts_of(folder, *entries) == [1, 2, 3]

    def test_a_redraw_that_numbers_itself_past_the_shot_keeps_its_number(
        self, folder: Path
    ) -> None:
        entries = [call("a", step_id="s1", attempt=1), call("b", step_id="s1-redraw1", attempt=4)]

        assert attempts_of(folder, *entries) == [1, 4]

    def test_each_shot_is_counted_on_its_own(self, folder: Path) -> None:
        entries = [
            call("a", step_id="s1", attempt=1),
            call("b", "s2", step_id="s2", attempt=1),
            call("c", step_id="s1-redraw1", attempt=1),
            call("d", "s2", step_id="s2-redraw1", attempt=1),
        ]

        assert attempts_of(folder, *entries) == [1, 1, 2, 2]

    def test_calls_without_a_step_are_counted_as_before(self, folder: Path) -> None:
        entries = [call("a", attempt=1), call("b", attempt=1)]

        assert attempts_of(folder, *entries) == [1, 1]

    def test_the_step_of_a_call_is_read(self, folder: Path) -> None:
        assert read_one(folder, call("a", step_id="s1-redraw1")).step_id == "s1-redraw1"
        assert read_one(folder, call("a")).step_id is None

    def test_a_moved_try_is_logged(self, folder: Path, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="dvrkit.manifest_bind_ledger")

        attempts_of(
            folder, call("a", step_id="s1", attempt=1), call("b", step_id="s1-redraw1", attempt=1)
        )

        assert "shot 's1': try 1 of 's1-redraw1' counts as attempt 2" in caplog.text


class TestLinks:
    def test_a_shot_is_named_by_links(self, folder: Path) -> None:
        assert read_one(folder, ledger_entry(shot_id="s7")).shot_id == "s7"

    @pytest.mark.parametrize(
        "fields",
        [
            {"shot_id": None},
            {"links": {}},
            {"links": {"shot_id": ""}},
            {"links": {"shot_id": 7}},
            {"links": {"asset_id": "a1"}},
            {"links": "s1"},
            {"links": ["s1"]},
        ],
        ids=["absent", "empty", "empty id", "a number", "another link", "a string", "a list"],
    )
    def test_without_a_shot_id_the_entry_is_ad_hoc(
        self, folder: Path, fields: dict[str, object]
    ) -> None:
        assert read_one(folder, ledger_entry(**fields)).shot_id is None  # type: ignore[arg-type]

    def test_a_narration_line_and_a_cue_are_named_by_links(self, folder: Path) -> None:
        spoken = read_one(folder, ledger_entry(shot_id=None, narration_id="narration_s01"))
        scored = read_one(folder, ledger_entry(shot_id=None, cue_id="cue_bed"))

        assert (spoken.narration_id, spoken.cue_id, spoken.shot_id) == ("narration_s01", None, None)
        assert (scored.narration_id, scored.cue_id, scored.shot_id) == (None, "cue_bed", None)
        assert spoken.names_sound
        assert scored.names_sound

    @pytest.mark.parametrize(
        "links",
        [{}, {"narration_id": ""}, {"cue_id": 7}, {"shot_id": "s1"}, {"asset_id": "a1"}],
        ids=["empty", "empty id", "a number", "a shot only", "another link"],
    )
    def test_an_entry_that_names_no_narration_line_or_cue_is_no_sound(
        self, folder: Path, links: Doc
    ) -> None:
        entry = read_one(folder, ledger_entry(shot_id=None, links=links))

        assert (entry.narration_id, entry.cue_id) == (None, None)
        assert not entry.names_sound

    def test_the_links_of_one_entry_are_independent(self, folder: Path) -> None:
        raw = ledger_entry(shot_id="s1", narration_id="n1", cue_id="c1")

        entry = read_one(folder, raw)

        assert (entry.shot_id, entry.narration_id, entry.cue_id) == ("s1", "n1", "c1")


class TestUnreadableEntries:
    @pytest.mark.parametrize(
        ("raw", "name", "reason"),
        [
            ("text", "entry 0", "is 'text' and not an object"),
            (7, "entry 0", "is 7 and not an object"),
            (None, "entry 0", "is None and not an object"),
            ([1], "entry 0", "is a list and not an object"),
            ({}, "entry 0", "lacks a tool_use_id or an endpoint"),
            ({"tool_use_id": "t"}, "entry 0", "lacks a tool_use_id or an endpoint"),
            ({"endpoint": "e"}, "entry 0", "lacks a tool_use_id or an endpoint"),
            ({"tool_use_id": "", "endpoint": "e"}, "entry 0", "lacks a tool_use_id or an endpoint"),
            ({"tool_use_id": 5, "endpoint": "e"}, "entry 0", "lacks a tool_use_id or an endpoint"),
            (
                {"tool_use_id": "t", "endpoint": "e", "state": "done"},
                "t (e)",
                "has the state 'done', which the contract lacks",
            ),
            (
                {"tool_use_id": "t", "endpoint": "e"},
                "t (e)",
                "has the state None, which the contract lacks",
            ),
            (
                {"tool_use_id": "t", "endpoint": "e", "state": ["verified"]},
                "t (e)",
                "has the state a list, which the contract lacks",
            ),
            (
                {"tool_use_id": "t", "endpoint": "e", "state": "verified", "provider": "kling"},
                "t (e)",
                "has the provider 'kling', which the contract lacks",
            ),
        ],
        ids=[
            "a string",
            "a number",
            "null",
            "a list",
            "empty object",
            "no endpoint",
            "no tool_use_id",
            "empty tool_use_id",
            "tool_use_id not text",
            "unknown state",
            "no state",
            "state not text",
            "unknown provider",
        ],
    )
    def test_an_entry_that_cannot_be_read_is_listed_with_the_reason(
        self, folder: Path, raw: object, name: str, reason: str
    ) -> None:
        assert unreadable(folder, raw) == Ignored("ledger", name, reason)

    @pytest.mark.parametrize("attempt", [0, -1, "2", 1.5, True, None, [1]])
    def test_an_attempt_that_is_not_a_count_from_one_makes_the_entry_unreadable(
        self, folder: Path, attempt: object
    ) -> None:
        item = unreadable(folder, ledger_entry(attempt=attempt))

        assert item.name == f"toolu_1 ({ENDPOINT})"
        assert item.reason.startswith("has the attempt ")
        assert item.reason.endswith(", not a count from 1")

    def test_one_bad_entry_does_not_stop_the_others(self, folder: Path) -> None:
        document = ledger_document([ledger_entry("toolu_1"), 5, ledger_entry("toolu_3")])

        ledger = read_ledger(write_ledger(folder, document))

        assert [e.tool_use_id for e in ledger.entries] == ["toolu_1", "toolu_3"]
        assert [i.name for i in ledger.unreadable] == ["entry 1"]

    def test_a_hostile_state_stays_on_one_line(self, folder: Path) -> None:
        item = unreadable(folder, ledger_entry(state="ok\nline"))

        assert "\n" not in item.reason

    def test_each_one_is_logged(self, folder: Path, caplog: pytest.LogCaptureFixture) -> None:
        path = write_ledger(folder, ledger_document([5]))

        with caplog.at_level(logging.WARNING, logger="dvrkit.manifest_bind_ledger"):
            read_ledger(path)

        assert [r.getMessage() for r in caplog.records] == [
            f"ledger {path}: entry 0 is 5 and not an object"
        ]


class TestRequestsAndErrors:
    def test_the_request_id_is_kept_when_it_is_text(self, folder: Path) -> None:
        assert read_one(folder, ledger_entry(request_id="req-1")).request_id == "req-1"

    @pytest.mark.parametrize("request_id", [None, "", 5, ["x"]])
    def test_any_other_request_id_is_none(self, folder: Path, request_id: object) -> None:
        assert read_one(folder, ledger_entry(request_id=request_id)).request_id is None

    def test_the_kind_of_an_error_is_kept(self, folder: Path) -> None:
        assert read_one(folder, ledger_entry(error={"kind": "content_policy"})).error_kind == (
            "content_policy"
        )

    @pytest.mark.parametrize(
        "error",
        [{}, {"kind": ""}, {"kind": 5}, {"message_redacted": "x"}, "boom", ["boom"], 7],
        ids=["empty", "empty kind", "kind not text", "message only", "string", "list", "number"],
    )
    def test_without_a_kind_there_is_none(self, folder: Path, error: object) -> None:
        assert read_one(folder, ledger_entry(error=error)).error_kind is None

    def test_without_an_error_there_is_no_kind(self, folder: Path) -> None:
        assert read_one(folder, ledger_entry()).error_kind is None


TAKE: Doc = {"path": "s1.mp4", "bytes": 1, "sha256": "a" * 64}


def derived(how: str, source: str = "a" * 64) -> Doc:
    return {
        "path": "s1_crop.mp4",
        "bytes": 1,
        "sha256": "b" * 64,
        "derived_from": {"sha256": source, "how": how},
    }


class TestFiles:
    def test_a_relative_path_starts_at_the_folder_of_the_ledger(self, folder: Path) -> None:
        entry = read_one(folder, ledger_entry(files=["s1.mp4", "sub/s2.mp4", "./s3.mp4"]))

        assert [f.path for f in entry.files] == [
            folder.resolve() / "s1.mp4",
            folder.resolve() / "sub" / "s2.mp4",
            folder.resolve() / "s3.mp4",
        ]

    def test_a_crop_plays_in_the_place_of_its_take_with_the_take_s_review_and_keep(
        self, folder: Path
    ) -> None:
        take = {**TAKE, "review": {"verdict": "pass"}, "kept": True}

        entry = read_one(folder, ledger_entry(files=[take, derived("crop")]))

        [file] = entry.files
        assert (file.path, file.sha256) == (folder.resolve() / "s1_crop.mp4", "b" * 64)
        assert file.kept_and_passed
        assert file.derived_from == DerivedFrom("a" * 64, "crop")

    @pytest.mark.parametrize("how", ["trim", "retime"])
    def test_a_file_whose_seconds_moved_is_not_bound_and_the_take_stays(
        self, folder: Path, how: str
    ) -> None:
        entry = read_one(folder, ledger_entry(files=[TAKE, derived(how)]))

        assert [f.path for f in entry.files] == [folder.resolve() / "s1.mp4"]

    @pytest.mark.parametrize("link", [{"narration_id": "line_1"}, {"cue_id": "sfx_1"}])
    def test_a_trimmed_sound_plays_in_the_place_of_its_take(
        self, folder: Path, link: dict[str, str]
    ) -> None:
        entry = read_one(folder, ledger_entry(shot_id=None, files=[TAKE, derived("trim")], **link))

        [file] = entry.files
        assert file.derived_from == DerivedFrom("a" * 64, "trim")

    def test_a_retimed_sound_and_a_trimmed_take_of_a_shot_with_a_line_stay_unbound(
        self, folder: Path
    ) -> None:
        retimed = ledger_entry(shot_id=None, narration_id="line_1", files=[TAKE, derived("retime")])
        trimmed = ledger_entry(narration_id="line_1", files=[TAKE, derived("trim")])

        assert [f.sha256 for f in read_one(folder, retimed).files] == ["a" * 64]
        assert [f.sha256 for f in read_one(folder, trimmed).files] == ["a" * 64]

    def test_a_crop_of_a_file_the_entry_does_not_list_is_not_bound(self, folder: Path) -> None:
        entry = read_one(folder, ledger_entry(files=[TAKE, derived("crop", source="d" * 64)]))

        assert [f.sha256 for f in entry.files] == ["a" * 64]

    def test_a_path_with_dots_is_normalised(self, folder: Path) -> None:
        entry = read_one(folder, ledger_entry(files=["../shared/s1.mp4"]))

        assert entry.files[0].path == folder.resolve().parent / "shared" / "s1.mp4"

    def test_the_media_root_replaces_the_folder_of_the_ledger(
        self, folder: Path, tmp_path: Path
    ) -> None:
        root = tmp_path / "media"
        root.mkdir()

        entry = read_one(folder, ledger_entry(files=["s1.mp4"]), root)

        assert entry.files[0].path == root.resolve() / "s1.mp4"

    def test_an_absolute_path_is_kept_whatever_the_base(self, folder: Path, tmp_path: Path) -> None:
        elsewhere = tmp_path / "elsewhere" / "s1.mp4"

        entry = read_one(folder, ledger_entry(files=[str(elsewhere)]), tmp_path / "media")

        assert entry.files[0].path == elsewhere

    def test_a_link_is_followed(self, folder: Path) -> None:
        (folder / "real.mp4").write_bytes(b"x")
        (folder / "link.mp4").symlink_to(folder / "real.mp4")

        entry = read_one(folder, ledger_entry(files=["link.mp4"]))

        assert entry.files[0].path == (folder / "real.mp4").resolve()

    def test_unicode_and_spaces_in_a_path_survive(self, folder: Path) -> None:
        entry = read_one(folder, ledger_entry(files=["кадры 1/план é.mp4"]))

        assert entry.files[0].path == folder.resolve() / "кадры 1" / "план é.mp4"

    def test_a_path_with_a_NUL_is_kept_as_it_is_and_leads_nowhere(self, folder: Path) -> None:
        entry = read_one(folder, ledger_entry(files=["a\x00b.mp4"]))

        assert entry.files[0].path == folder.resolve() / "a\x00b.mp4"

    def test_the_hash_of_the_ledger_is_kept_when_it_is_a_hash(self, folder: Path) -> None:
        entry = read_one(folder, ledger_entry(files=[{"path": "s1.mp4", "sha256": "ab" * 32}]))

        assert entry.files[0].sha256 == "ab" * 32

    @pytest.mark.parametrize(
        "sha256",
        ["", "AB" * 32, "ab" * 31, "ab" * 33, "xy" * 32, 5, None, ["ab" * 32], "ab" * 32 + "\n"],
        ids=[
            "empty",
            "capitals",
            "short",
            "long",
            "not hex",
            "a number",
            "null",
            "a list",
            "a newline after it",
        ],
    )
    def test_anything_else_is_no_hash(self, folder: Path, sha256: object) -> None:
        entry = read_one(folder, ledger_entry(files=[{"path": "s1.mp4", "sha256": sha256}]))

        assert entry.files[0].sha256 is None

    @pytest.mark.parametrize(
        ("kept", "read"), [(True, True), (False, False), ("true", False), (1, False), (None, False)]
    )
    def test_only_a_kept_of_true_marks_the_file_the_user_kept(
        self, folder: Path, kept: object, read: bool
    ) -> None:
        entry = read_one(folder, ledger_entry(files=[{"path": "s1.mp4", "kept": kept}]))

        assert entry.files[0].kept is read

    def test_a_file_without_a_hash_is_still_a_file(self, folder: Path) -> None:
        entry = read_one(folder, ledger_entry(files=[{"path": "s1.mp4"}]))

        assert entry.files == (LedgerFile(folder.resolve() / "s1.mp4", None),)

    def test_the_probe_and_the_sizes_the_ledger_gives_are_not_kept(self, folder: Path) -> None:
        entry = read_one(
            folder,
            ledger_entry(
                files=[{"path": "s1.mp4", "bytes": 9, "probe": {"frames": 99}, "url": "http://x"}]
            ),
        )

        assert entry.files == (LedgerFile(folder.resolve() / "s1.mp4", None),)

    @pytest.mark.parametrize(
        "item",
        [{}, {"path": ""}, {"path": 5}, "s1.mp4", 7, None, ["s1.mp4"]],
        ids=["empty", "empty path", "path not text", "a string", "a number", "null", "a list"],
    )
    def test_a_file_without_a_usable_path_is_dropped_and_logged(
        self, folder: Path, caplog: pytest.LogCaptureFixture, item: object
    ) -> None:
        entry = ledger_entry()
        entry["files"] = [item, {"path": "ok.mp4"}]

        with caplog.at_level(logging.WARNING, logger="dvrkit.manifest_bind_ledger"):
            read = read_one(folder, entry)

        assert [f.path.name for f in read.files] == ["ok.mp4"]
        assert [r.getMessage() for r in caplog.records] == [
            f"toolu_1 ({ENDPOINT}): file 0 has no usable path; it is not looked for"
        ]

    @pytest.mark.parametrize("files", [None, "s1.mp4", {"path": "s1.mp4"}, 3])
    def test_files_that_are_no_list_count_as_none(self, folder: Path, files: object) -> None:
        entry = ledger_entry()
        entry["files"] = files

        assert read_one(folder, entry).files == ()

    def test_a_ledger_given_by_a_relative_path_looks_beside_itself(
        self, folder: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        write_ledger(folder, ledger_document([ledger_entry(files=["s1.mp4"])]))
        monkeypatch.chdir(folder)

        (entry,) = read_ledger(Path("ledger.json")).entries

        assert entry.files[0].path == folder.resolve() / "s1.mp4"


class TestTheDocument:
    def test_the_ledger_id_and_the_entries_come_back(self, folder: Path) -> None:
        ledger = read_ledger(write_ledger(folder, ledger_document([ledger_entry()])))

        assert ledger.ledger_ids == (LEDGER_ID,)
        assert len(ledger.entries) == 1

    @pytest.mark.parametrize("value", ["", None, 5, ["x"]])
    def test_a_ledger_id_that_is_not_text_is_left_out(self, folder: Path, value: object) -> None:
        ledger = read_ledger(write_ledger(folder, ledger_document(ledger_id=value)))

        assert ledger.ledger_ids == ()

    def test_a_ledger_without_an_id_is_still_read(self, folder: Path) -> None:
        document = ledger_document([ledger_entry()])
        del document["ledger_id"]

        assert read_ledger(write_ledger(folder, document)).ledger_ids == ()

    def test_a_ledger_without_entries_is_empty(self, folder: Path) -> None:
        empty = Ledger((LEDGER_ID,), (), (), datetime(2026, 10, 19, 10, tzinfo=UTC))

        assert read_ledger(write_ledger(folder, ledger_document())) == empty

    def test_the_ledger_is_logged(self, folder: Path, caplog: pytest.LogCaptureFixture) -> None:
        path = write_ledger(folder, ledger_document([ledger_entry(), 5]))

        with caplog.at_level(logging.INFO, logger="dvrkit.manifest_bind_ledger"):
            read_ledger(path)

        assert f"ledger {path} ('ledger-1'): 1 entries, 1 unreadable" in [
            r.getMessage() for r in caplog.records
        ]

    def test_two_thousand_entries_are_read(self, folder: Path) -> None:
        entries = [ledger_entry(f"toolu_{i}", shot_id=f"s{i}") for i in range(2000)]

        assert len(read_ledger(write_ledger(folder, ledger_document(entries))).entries) == 2000


class TestTheVersionsBindReads:
    def test_a_ledger_of_the_first_series_is_read_whatever_the_bundle_says(
        self, folder: Path
    ) -> None:
        path = write_ledger(folder, ledger_document([ledger_entry()], contract_version="0.1.0"))

        assert read_ledger(path).ledger_ids == (LEDGER_ID,)

    @pytest.mark.parametrize("found", EARLIER_AND_BUNDLED)
    def test_every_series_up_to_the_bundled_one_is_read(self, folder: Path, found: str) -> None:
        path = write_ledger(folder, ledger_document([ledger_entry()], contract_version=found))

        assert len(read_ledger(path).entries) == 1

    @pytest.mark.parametrize("found", ["0.1.0", "0.1.9", "0.2.0", "0.3.0", "0.3.7", "0.3.123456"])
    @pytest.mark.usefixtures("pinned_03")
    def test_any_patch_of_the_series_from_the_first_to_the_pinned_one_is_read(
        self, folder: Path, found: str
    ) -> None:
        path = write_ledger(folder, ledger_document([ledger_entry()], contract_version=found))

        assert len(read_ledger(path).entries) == 1

    @pytest.mark.parametrize(
        "found",
        [
            "0.4.0",
            "0.4.9",
            "0.10.0",
            "1.0.0",
            "1.3.0",
            "2.0.0",
            "0.0.0",
            "0.0.1",
            "0.01.0",
            "00.1.0",
            "0.1",
            "0.1.0.0",
            "0.1.x",
            "0.1.0-beta",
            "v0.1.0",
            " 0.1.0",
            "0.1.0\n",
            "",
            "latest",
            0.1,
            1,
            True,
            None,
            ["0.1.0"],
            {"version": "0.1.0"},
            "0." + "9" * 5000 + ".0",
        ],
        ids=lambda found: str(found)[:20],
    )
    @pytest.mark.usefixtures("pinned_03")
    def test_a_newer_or_other_series_and_anything_that_is_no_version_is_refused(
        self, folder: Path, found: object
    ) -> None:
        path = write_ledger(folder, ledger_document(contract_version=found))

        with pytest.raises(BindInputError) as raised:
            read_ledger(path)

        assert str(raised.value).startswith(f"the ledger {path} says contract_version ")
        assert str(raised.value).endswith("; bind reads 0.1.x, 0.2.x and 0.3.x")

    @pytest.mark.parametrize("found", [NEWER_MINOR, *OTHER_MAJOR])
    def test_a_series_past_the_bundled_one_is_refused_by_the_real_bundle(
        self, folder: Path, found: str
    ) -> None:
        path = write_ledger(folder, ledger_document(contract_version=found))

        with pytest.raises(BindInputError, match=r"; bind reads 0\.1\.x"):
            read_ledger(path)

    @pytest.mark.usefixtures("pinned_03")
    def test_an_earlier_series_is_read_with_a_note(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = write_ledger(folder, ledger_document(contract_version="0.1.0"))

        with caplog.at_level(logging.INFO, logger=manifest_bind_ledger.LOG.name):
            read_ledger(path)

        assert f"ledger {path} is of the earlier series 0.1.0; read as it says" in [
            r.getMessage() for r in caplog.records
        ]

    @pytest.mark.usefixtures("pinned_03")
    def test_the_bundled_series_is_read_without_a_note(
        self, folder: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        path = write_ledger(folder, ledger_document(contract_version="0.3.1"))

        with caplog.at_level(logging.INFO, logger=manifest_bind_ledger.LOG.name):
            read_ledger(path)

        assert not [r for r in caplog.records if "earlier series" in r.getMessage()]

    def test_a_bundle_that_pins_no_series_of_three_numbers_is_an_error(
        self, folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        schema = tmp_path / "schema_latest.json"
        schema.write_text('{"properties": {"contract_version": {"const": "latest"}}}', "utf-8")
        monkeypatch.setattr(manifest_bind_ledger, "SCHEMA_PATH", schema)
        path = write_ledger(folder, ledger_document(contract_version="0.1.0"))

        with pytest.raises(ValueError, match="pins 'latest', which is not three numbers"):
            read_ledger(path)

    @pytest.mark.parametrize(
        ("judged", "review", "qc"),
        [
            pytest.param({"review": {"verdict": "redo", "reason": "melts"}}, REDO, (), id="redo"),
            pytest.param({"review": {"verdict": "maybe"}}, None, (), id="odd verdict unread"),
            pytest.param({"qc": [BLOCKER]}, None, (QcMark("support", "blocker", "open"),)),
            pytest.param(
                {"qc": [{"severity": "blocker"}, {"code": "x"}, "no record"]},
                None,
                (QcMark("(no code)", "blocker", "open"),),
                id="a record without a decision is open and one without a severity unread",
            ),
        ],
    )
    def test_a_file_carries_its_review_and_qc_records(
        self, folder: Path, judged: Doc, review: FileReview | None, qc: tuple[QcMark, ...]
    ) -> None:
        plain = {"path": "s1.mp4", "bytes": 1, "sha256": "a" * 64}
        entry = read_one(folder, ledger_entry(files=[{**plain, **judged}]))

        assert entry.files == (LedgerFile(folder.resolve() / "s1.mp4", "a" * 64, review, qc),)

    @pytest.mark.parametrize(
        ("word", "severity"),
        [
            ("warning", "issue"),
            ("warn", "issue"),
            ("error", "blocker"),
            ("fail", "blocker"),
            ("info", "fyi"),
            ("note", "fyi"),
        ],
    )
    def test_another_tools_severity_word_enters_as_the_manifests_own(
        self, folder: Path, word: str, severity: str
    ) -> None:
        plain = {"path": "s1.mp4", "bytes": 1, "sha256": "a" * 64}
        record = {**BLOCKER, "severity": word}
        entry = read_one(folder, ledger_entry(files=[{**plain, "qc": [record]}]))

        (mark,) = entry.files[0].qc
        assert mark.severity == severity
        assert mark.record is not None
        assert mark.record["severity"] == severity

    def test_a_severity_word_no_vocabulary_has_is_not_weighed(self, folder: Path) -> None:
        plain = {"path": "s1.mp4", "bytes": 1, "sha256": "a" * 64}
        record = {**BLOCKER, "severity": "major"}

        entry = read_one(folder, ledger_entry(files=[{**plain, "qc": [record]}]))

        assert entry.files[0].qc == ()

    @pytest.mark.parametrize(
        ("disposition", "blocks"),
        [("open", True), ("will_fix", True), ("best_possible", False), ("creative_intent", False)],
    )
    def test_only_a_disposition_that_accepts_the_take_lifts_a_blocker(
        self, disposition: str, blocks: bool
    ) -> None:
        assert QcMark("support", "blocker", disposition).blocks is blocks
        assert QcMark("support", "issue", disposition).blocks is False


class TestRefusals:
    def test_a_ledger_that_is_not_there_is_named(self, folder: Path) -> None:
        with pytest.raises(BindInputError) as raised:
            read_ledger(folder / "gone.json")

        assert str(raised.value) == f"ledger not found: {folder / 'gone.json'}"

    def test_text_that_is_no_json_is_refused(self, folder: Path) -> None:
        with pytest.raises(BindInputError, match="is not JSON"):
            read_ledger(write_ledger(folder, "{"))

    def test_a_ledger_without_a_version_is_refused(self, folder: Path) -> None:
        document = ledger_document()
        del document["contract_version"]

        with pytest.raises(BindInputError, match="says contract_version None"):
            read_ledger(write_ledger(folder, document))

    @pytest.mark.parametrize("entries", [None, {}, "x", 3])
    def test_entries_that_are_no_list_are_refused(self, folder: Path, entries: object) -> None:
        document = ledger_document()
        document["entries"] = entries
        path = write_ledger(folder, document)

        with pytest.raises(BindInputError) as raised:
            read_ledger(path)

        assert str(raised.value).startswith(f"the ledger {path} has no list of entries, got ")

    def test_a_ledger_without_the_entries_key_is_refused(self, folder: Path) -> None:
        document = ledger_document()
        del document["entries"]

        with pytest.raises(BindInputError, match="has no list of entries, got None"):
            read_ledger(write_ledger(folder, document))
