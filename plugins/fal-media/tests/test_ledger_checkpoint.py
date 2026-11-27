"""The checkpoint beside the ledger: kept every so many rows, read on from, never trusted."""

from __future__ import annotations

import ast
import hashlib
import json
import logging
import stat
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fal_ledger_docs import encoded, reserved
from falkit.config import CHECKPOINT_NAME, LEDGER_NAME, PLUGIN_ROOT
from falkit.ledger import Ledger
from falkit.ledger_checkpoint import CHECKPOINT_EVERY, FOLD_MODULES, Checkpoint, fold_digest
from falkit.ledger_file import LedgerFile
from falkit.ledger_state import LedgerState

EVERY = 3
CUT_OFF = b'{"kind": "res'
Spoil = Callable[[Path], object]


def calls(first: int, count: int) -> bytes:
    """Rows that reserve `count` calls, numbered from `first`."""
    return encoded(*(reserved(f"toolu_{n:04d}", 100.0 + n) for n in range(first, first + count)))


def kept(state: LedgerState) -> dict[str, object]:
    return {name: value for name, value in vars(state).items() if name != "_handlers"}


def header_of(path: Path) -> dict[str, object]:
    header: dict[str, object] = json.loads(path.read_bytes().partition(b"\n")[0])
    return header


def rewritten(path: Path, body: bytes | None = None, **header: object) -> None:
    """The checkpoint with header fields changed, or another body that its header vouches for."""
    old_header, _, old_body = path.read_bytes().partition(b"\n")
    fields = json.loads(old_header) | header
    if body is not None:
        fields["state_sha256"] = hashlib.sha256(body).hexdigest()
    path.write_bytes(json.dumps(fields).encode() + b"\n" + (old_body if body is None else body))


@pytest.fixture
def path(fal_home: Path) -> Path:
    fal_home.mkdir(parents=True, exist_ok=True)
    return fal_home / CHECKPOINT_NAME


@pytest.fixture
def checkpoint(path: Path) -> Checkpoint:
    return Checkpoint(path, every=EVERY)


@pytest.fixture
def read_only(path: Path) -> Iterator[Path]:
    """The checkpoint's folder while no file can be made in it."""
    folder = path.parent
    folder.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        yield folder
    finally:
        folder.chmod(stat.S_IRWXU)


class TestKeeping:
    def test_a_read_of_enough_rows_keeps_a_private_checkpoint_of_them(
        self, checkpoint: Checkpoint, path: Path
    ) -> None:
        data = calls(0, EVERY)

        checkpoint.state_of(data)

        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert (header_of(path)["offset"], header_of(path)["lines"]) == (len(data), EVERY)

    def test_fewer_rows_keep_nothing(self, checkpoint: Checkpoint, path: Path) -> None:
        checkpoint.state_of(calls(0, EVERY - 1))

        assert not path.exists()

    def test_a_cut_off_row_stays_out_of_it_and_in_the_state(
        self, checkpoint: Checkpoint, path: Path
    ) -> None:
        rows = calls(0, EVERY)

        state = checkpoint.state_of(rows + CUT_OFF)

        assert header_of(path)["offset"] == len(rows)
        assert state.torn_tail is not None

    def test_a_part_left_by_a_run_that_died_does_not_stop_it(
        self, checkpoint: Checkpoint, path: Path
    ) -> None:
        part = path.with_name(path.name + ".part")
        part.write_bytes(b"half")

        checkpoint.state_of(calls(0, EVERY))

        assert header_of(path)["lines"] == EVERY
        assert not part.exists()

    @pytest.mark.usefixtures("read_only")
    def test_a_folder_that_takes_no_file_only_costs_the_checkpoint(
        self, checkpoint: Checkpoint, path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        data = calls(0, EVERY)

        state = checkpoint.state_of(data)

        assert kept(state) == kept(LedgerState.replay(data))
        assert not path.exists()
        assert "the ledger checkpoint could not be kept" in caplog.text


class TestReadingOn:
    def test_the_next_read_starts_after_it_and_ends_where_a_whole_replay_ends(
        self, checkpoint: Checkpoint, caplog: pytest.LogCaptureFixture
    ) -> None:
        checkpoint.state_of(calls(0, EVERY))
        data = calls(0, EVERY + 2) + CUT_OFF

        with caplog.at_level(logging.DEBUG, logger="falkit.ledger_checkpoint"):
            state = checkpoint.state_of(data)

        assert f"the ledger is read on from line {EVERY}" in caplog.text
        assert kept(state) == kept(LedgerState.replay(data))

    def test_it_moves_on_as_the_ledger_grows(self, checkpoint: Checkpoint, path: Path) -> None:
        checkpoint.state_of(calls(0, EVERY))
        checkpoint.state_of(calls(0, EVERY + EVERY - 1))
        assert header_of(path)["lines"] == EVERY

        checkpoint.state_of(calls(0, 3 * EVERY))

        assert header_of(path)["lines"] == 3 * EVERY


def spoiled_rows(data: bytes) -> bytes:
    """The same length of bytes with one character of the first row changed by hand."""
    return data.replace(b"toolu_0000", b"toolu_000X", 1)


PLANTED = LedgerState.replay(calls(50, 2))


def plant(checkpoint: Checkpoint, path: Path, data: bytes) -> None:
    """A checkpoint that fits the rows in every check, but holds the state of other rows."""
    checkpoint.state_of(data)
    rewritten(path, body=json.dumps(PLANTED.as_record()).encode())


SPOILERS: dict[str, Spoil] = {
    "another falkit": lambda path: rewritten(path, fold="0" * 64),
    "another format": lambda path: rewritten(path, format=2),
    "a state edited": lambda path: path.write_bytes(
        path.read_bytes().replace(b'"event_count": 2', b'"event_count": 9')
    ),
    "a state of another shape": lambda path: rewritten(path, body=b"{}"),
    "lines below zero": lambda path: rewritten(path, lines=-1),
    "an offset that is no number": lambda path: rewritten(path, offset="12"),
    "a missing part": lambda path: path.write_bytes(
        json.dumps({"format": 1, "fold": fold_digest()}).encode() + b"\n{}"
    ),
    "no JSON": lambda path: path.write_bytes(b"garbage"),
    "no object": lambda path: path.write_bytes(b"[]\n{}"),
    "no bytes it can read": lambda path: path.write_bytes(b"\xff\xfe\n{}"),
    "no reading at all": lambda path: path.chmod(0),
}


class TestFallingBackToAWholeReplay:
    def test_a_checkpoint_that_fits_is_believed(self, checkpoint: Checkpoint, path: Path) -> None:
        data = calls(0, EVERY)
        plant(checkpoint, path, data)

        state = checkpoint.state_of(data + calls(EVERY, 1))

        assert list(state.entries) == ["toolu_0050", "toolu_0051", f"toolu_{EVERY:04d}"]

    @pytest.mark.parametrize("spoil", SPOILERS.values(), ids=SPOILERS.keys())
    def test_a_checkpoint_that_fails_a_check_is_left_aside(
        self, checkpoint: Checkpoint, path: Path, spoil: Spoil
    ) -> None:
        data = calls(0, EVERY)
        plant(checkpoint, path, data)
        spoil(path)
        grown = data + calls(EVERY, 1)

        try:
            state = checkpoint.state_of(grown)
        finally:
            path.chmod(0o600)

        assert kept(state) == kept(LedgerState.replay(grown))

    def test_rows_changed_by_hand_since_are_read_again(
        self, checkpoint: Checkpoint, caplog: pytest.LogCaptureFixture
    ) -> None:
        checkpoint.state_of(calls(0, EVERY))
        data = spoiled_rows(calls(0, EVERY + 1))

        with caplog.at_level(logging.INFO, logger="falkit.ledger_checkpoint"):
            state = checkpoint.state_of(data)

        assert "the rows it covers were changed since" in caplog.text
        assert state.entry("toolu_000X") is not None
        assert state.entry("toolu_0000") is None

    def test_a_shorter_ledger_is_read_whole(self, checkpoint: Checkpoint) -> None:
        checkpoint.state_of(calls(0, EVERY + 1))
        data = calls(0, EVERY - 1)

        assert kept(checkpoint.state_of(data)) == kept(LedgerState.replay(data))


class TestTheFold:
    def test_its_modules_are_the_code_the_state_is_built_by(self) -> None:
        source = PLUGIN_ROOT / "src" / "falkit"
        found: set[str] = set()
        waiting = ["ledger_state"]
        while waiting:
            name = waiting.pop()
            if name in found:
                continue
            found.add(name)
            tree = ast.parse((source / f"{name}.py").read_text(encoding="utf-8"))
            modules = (node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom))
            waiting += [
                module.removeprefix("falkit.")
                for module in modules
                if module is not None and module.startswith("falkit.")
            ]

        assert set(FOLD_MODULES) == found

    def test_its_digest_is_a_sha256(self) -> None:
        assert len(fold_digest()) == 64

    def test_a_checkpoint_needs_at_least_one_row_between_keeps(self, path: Path) -> None:
        with pytest.raises(ValueError, match="every"):
            Checkpoint(path, every=0)


class TestThroughTheLedger:
    def test_the_ledger_keeps_one_and_its_rows_read_on_from_it(self, fal_home: Path) -> None:
        LedgerFile(fal_home / LEDGER_NAME).append(calls(0, CHECKPOINT_EVERY))
        ledger = Ledger(fal_home)

        with ledger.locked() as session:
            session.append("pending", tool_use_id="toolu_0001", request_id="req-1")
        with ledger.locked() as session:
            state = session.state

        assert header_of(fal_home / CHECKPOINT_NAME)["lines"] == CHECKPOINT_EVERY
        whole = LedgerState.replay((fal_home / LEDGER_NAME).read_bytes())
        assert kept(state) == kept(whole)
