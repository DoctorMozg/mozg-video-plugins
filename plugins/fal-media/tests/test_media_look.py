"""One look at a local file: what kind of media it is, or the plain reason it cannot go up."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fal_fetch_docs import FakeRunner
from fal_media_check_docs import A_CLIP, A_PICTURE, A_SOUND, TEXT_AS_PICTURE, UNREADABLE
from falkit.fetch_process import ToolError
from falkit.media_look import look_at, named

LIMIT = 1000


class TestWhatTheFileIs:
    @pytest.mark.parametrize(
        ("answer", "kind"),
        [(A_CLIP, "video"), (A_PICTURE, "picture"), (A_SOUND, "sound")],
        ids=["a clip", "a picture", "a sound"],
    )
    def test_the_kind_comes_from_the_streams(
        self, tmp_path: Path, answer: object, kind: str
    ) -> None:
        file = tmp_path / "a.bin"
        file.write_bytes(b"x")

        look = look_at(file, LIMIT, FakeRunner(answer))  # type: ignore[arg-type]

        assert (look.kind, look.problem) == (kind, None)
        assert look.found is not None


class TestWhyItCannotGoUp:
    def test_a_file_that_is_not_there(self, tmp_path: Path) -> None:
        look = look_at(tmp_path / "gone.mp4", LIMIT, FakeRunner())

        assert look.kind is None
        assert look.problem == f"{tmp_path / 'gone.mp4'} does not exist"

    def test_a_folder_is_no_file(self, tmp_path: Path) -> None:
        assert "is not a regular file" in str(look_at(tmp_path, LIMIT, FakeRunner()).problem)

    def test_an_empty_file(self, tmp_path: Path) -> None:
        file = tmp_path / "a.mp4"
        file.write_bytes(b"")

        assert "is empty" in str(look_at(file, LIMIT, FakeRunner()).problem)

    def test_a_file_over_the_limit_is_not_probed(self, tmp_path: Path) -> None:
        file = tmp_path / "a.mp4"
        file.write_bytes(b"x" * (LIMIT + 1))
        runner = FakeRunner()

        look = look_at(file, LIMIT, runner)

        assert "over the limit of 1000 bytes" in str(look.problem)
        assert runner.calls == []

    def test_a_file_at_the_limit_is_probed(self, tmp_path: Path) -> None:
        file = tmp_path / "a.mp4"
        file.write_bytes(b"x" * LIMIT)

        assert look_at(file, LIMIT, FakeRunner(A_CLIP)).kind == "video"

    def test_a_file_ffprobe_cannot_read(self, tmp_path: Path) -> None:
        file = tmp_path / "a.mp4"
        file.write_bytes(b"x")

        look = look_at(file, LIMIT, FakeRunner(UNREADABLE))

        assert look.kind is None
        assert "ffprobe cannot read" in str(look.problem)

    def test_a_picture_of_no_size(self, tmp_path: Path) -> None:
        file = tmp_path / "a.png"
        file.write_bytes(b"x")

        look = look_at(file, LIMIT, FakeRunner(TEXT_AS_PICTURE))

        assert look.kind is None
        assert "is no picture, video or sound" in str(look.problem)

    def test_a_missing_tool_is_told_and_logged(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        file = tmp_path / "a.mp4"
        file.write_bytes(b"x")
        caplog.set_level(logging.WARNING, logger="falkit.media_look")

        look = look_at(file, LIMIT, FakeRunner(ToolError("ffprobe is not installed")))

        assert look.problem == f"ffprobe is not installed, so {file} cannot be checked"
        assert [record.getMessage() for record in caplog.records] == [
            "a.mp4 could not be looked at: ffprobe is not installed"
        ]


class TestTheNameOfAPath:
    def test_a_short_path_is_shown_as_it_is(self) -> None:
        assert named(Path("/film/a.mp4")) == "/film/a.mp4"

    def test_a_long_path_is_cut(self) -> None:
        assert len(named(Path("/" + "x" * 500))) < 200
