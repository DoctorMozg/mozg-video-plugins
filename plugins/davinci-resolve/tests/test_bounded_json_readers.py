"""A JSON file named by the user is refused over the shared size limit, by each reader of one."""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import pytest
from dvrkit import music_plan_cli
from dvrkit.api_classes import ApiClassTable
from dvrkit.cli_io import MAX_JSON_BYTES, FileTooLargeError
from dvrkit.platform_specs import PlatformSpecs
from dvrkit.spec_reading import PlatformSpecsError
from dvrkit.text_files import read_optional_text
from dvrkit.traps import LedgerError, load_traps

REASON = f"larger than {MAX_JSON_BYTES} bytes"


class Reader(NamedTuple):
    name: str
    read: Callable[[Path], object]
    error: type[Exception]
    # What the message starts with; {path} stands for the file that was refused.
    opening: str


READERS = [
    Reader("music-plan sections", music_plan_cli.read_sections, ValueError, "{path} is larger"),
    Reader("optional text", read_optional_text, FileTooLargeError, "[Errno 27] file is larger"),
    Reader("traps ledger", load_traps, LedgerError, "cannot read the ledger {path}: "),
    Reader(
        "api class table", ApiClassTable.load, ValueError, "cannot read api class table {path}: "
    ),
    Reader(
        "platform specs",
        PlatformSpecs.load,
        PlatformSpecsError,
        "cannot read the platform specs {path}: ",
    ),
]


def sparse_file(path: Path, size: int) -> Path:
    # A hole reads as zeros and takes no disk, so a file over the limit costs no space to make.
    with path.open("wb") as handle:
        handle.truncate(size)
    return path


@pytest.fixture(scope="module")
def over_limit(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return sparse_file(tmp_path_factory.mktemp("over") / "over.json", MAX_JSON_BYTES + 1)


@pytest.fixture(scope="module")
def at_limit(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return sparse_file(tmp_path_factory.mktemp("at") / "at.json", MAX_JSON_BYTES)


class TestReadersOverTheLimit:
    @pytest.mark.parametrize("reader", READERS, ids=lambda reader: reader.name)
    def test_a_file_one_byte_over_is_refused_naming_the_file_and_the_limit(
        self, reader: Reader, over_limit: Path
    ) -> None:
        with pytest.raises(reader.error) as raised:
            reader.read(over_limit)
        message = str(raised.value)
        assert message.startswith(reader.opening.format(path=over_limit))
        assert REASON in message

    def test_a_file_of_exactly_the_limit_is_still_read(self, at_limit: Path) -> None:
        text = read_optional_text(at_limit)
        assert text == "\0" * MAX_JSON_BYTES


class TestCommandsOverTheLimit:
    def test_dvr_music_plan_returns_two_and_writes_no_request(
        self, over_limit: Path, tmp_path: Path
    ) -> None:
        out, err = io.StringIO(), io.StringIO()
        request = tmp_path / "request.json"
        argv = ["--sections", str(over_limit), "--seed", "1", "--bpm", "120", "--out", str(request)]
        args = music_plan_cli.build_parser().parse_args(argv)
        code = music_plan_cli.execute(args, out, err)
        message = f"{music_plan_cli.PROG}: {over_limit} is larger than {MAX_JSON_BYTES} bytes\n"
        assert (code, out.getvalue(), err.getvalue(), request.exists()) == (2, "", message, False)
