"""The fetch command on links given by hand, its usage errors, its help and its defaults."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fal_fetch_docs import (
    CLIP_BODY,
    CLIP_URL,
    GOOD_PROBE,
    NEXT_URL,
    SOUND_ONLY,
    STILL_PICTURE,
    TOOL_VERSION,
    FakeReply,
    FakeRunner,
    fetch_rig,
    media_reply,
    names,
    png_bytes,
)
from fal_fetch_run_docs import make_rig, run
from falkit.cli import build_parser, main
from falkit.command import EXIT_FAILED, EXIT_OK, EXIT_REFUSED, EXIT_USAGE
from falkit.fetch import Fetcher
from falkit.fetch_cli import FetchCommand, FetchSources, default_fetcher
from falkit.fetch_http import TransportError
from falkit.ledger import Ledger

OPTIONS = {"--out", "--name", "--kind", "--url", "--last-frame", "--json", "--expect-audio"}
PICTURE_URL = "https://v3.fal.media/files/abc/out.png"
TONE_URL = "https://v3.fal.media/files/abc/out.wav"


def boom() -> object:
    raise AssertionError("this was opened, and a run by hand or a wrong option must not open it")


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "out"


@pytest.fixture
def hands_only() -> FetchCommand:
    """A command whose ledger and price data cannot be opened at all."""
    return FetchCommand(FetchSources(ledger=boom, models=boom))  # type: ignore[arg-type]


class TestLinksGivenByHand:
    def test_each_link_becomes_a_numbered_file_and_nothing_goes_to_the_ledger(
        self, ledger: Ledger, folder: Path
    ) -> None:
        rig = make_rig(
            ledger, folder, [media_reply(CLIP_BODY), media_reply(CLIP_BODY)], GOOD_PROBE, GOOD_PROBE
        )

        result = rig.fetch("--url", CLIP_URL, "--url", NEXT_URL)

        assert result.status == EXIT_OK
        assert names(folder) == ["fetched-1.mp4", "fetched-2.mp4"]
        assert [line.split()[0] for line in result.out.splitlines() if line[0] != " "] == [
            "fetched",
            "fetched",
        ]
        assert "verified" not in result.out
        assert not ledger.path.exists()

    def test_the_run_never_opens_the_ledger_or_the_price_data(self, folder: Path) -> None:
        fetching = fetch_rig([media_reply(CLIP_BODY)], FakeRunner(TOOL_VERSION, GOOD_PROBE))
        sources = FetchSources(ledger=boom, models=boom)  # type: ignore[arg-type]
        command = FetchCommand(sources, lambda: fetching.fetcher)

        result = run(command, "--url", CLIP_URL, "--out", str(folder))

        assert result.status == EXIT_OK

    def test_the_name_is_the_one_asked_for(self, ledger: Ledger, folder: Path) -> None:
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        rig.fetch("--url", CLIP_URL, "--name", "reference")

        assert names(folder) == ["reference.mp4"]

    def test_a_link_repeated_with_another_query_is_one_file(
        self, ledger: Ledger, folder: Path
    ) -> None:
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("--url", CLIP_URL, "--url", CLIP_URL + "?x=1")

        assert result.status == EXIT_OK
        assert names(folder) == ["fetched.mp4"]
        assert [request.url for request in rig.transport.requests] == [CLIP_URL]

    def test_the_kind_and_the_plan_are_checked_as_for_a_call(
        self, ledger: Ledger, folder: Path
    ) -> None:
        rig = make_rig(ledger, folder, [media_reply(png_bytes(), "image/png")], STILL_PICTURE)

        result = rig.fetch("--url", PICTURE_URL, "--kind", "video")

        assert result.status == EXIT_REFUSED
        assert "but a video was asked for" in result.out
        assert names(folder) == ["fetched.png.rejected"]

    def test_a_sound_is_kept_for_speech(self, ledger: Ledger, folder: Path) -> None:
        rig = make_rig(ledger, folder, [media_reply(b"RIFF", "audio/wav")], SOUND_ONLY)

        result = rig.fetch("--url", TONE_URL, "--kind", "speech")

        assert result.status == EXIT_OK
        assert names(folder) == ["fetched.wav"]

    def test_a_link_off_the_allowlist_is_refused_without_a_request(
        self, ledger: Ledger, folder: Path
    ) -> None:
        rig = make_rig(ledger, folder, [])

        result = rig.fetch("--url", "http://v3.fal.media/files/abc/out.mp4")

        assert result.status == EXIT_REFUSED
        assert "is refused" in result.out
        assert rig.transport.requests == []

    @pytest.mark.parametrize(
        "reply",
        [FakeReply(404), TransportError("the request failed: timed out")],
        ids=["expired", "timeout"],
    )
    def test_a_link_that_cannot_be_reached_is_an_error(
        self, ledger: Ledger, folder: Path, reply: FakeReply | Exception
    ) -> None:
        rig = make_rig(ledger, folder, [reply])

        result = rig.fetch("--url", CLIP_URL)

        assert result.status == EXIT_FAILED
        assert result.out.startswith(f"failed    {CLIP_URL}\n")
        assert not ledger.path.exists()

    def test_the_json_document_has_no_call_and_no_charge(
        self, ledger: Ledger, folder: Path
    ) -> None:
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        document = json.loads(rig.fetch("--url", CLIP_URL, "--json").out)

        assert (document["call"], document["settlement"]) == (None, None)
        assert [file["status"] for file in document["files"]] == ["fetched"]
        assert (document["earlier"], document["missing"]) == (0, 0)

    def test_the_json_document_counts_the_links_that_gave_no_file(
        self, ledger: Ledger, folder: Path
    ) -> None:
        replies = [FakeReply(404), media_reply(CLIP_BODY)]
        rig = make_rig(ledger, folder, replies, GOOD_PROBE)

        document = json.loads(rig.fetch("--url", CLIP_URL, "--url", NEXT_URL, "--json").out)

        assert [file["status"] for file in document["files"]] == ["failed", "fetched"]
        assert document["missing"] == 1

    def test_a_file_that_is_there_already_is_not_touched(
        self, ledger: Ledger, folder: Path
    ) -> None:
        folder.mkdir()
        (folder / "fetched.mp4").write_bytes(b"mine")
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        result = rig.fetch("--url", CLIP_URL)

        assert result.status == EXIT_REFUSED
        assert (folder / "fetched.mp4").read_bytes() == b"mine"
        assert names(folder) == ["fetched.mp4"]


class TestWrongOptions:
    @pytest.mark.parametrize(
        ("argv", "complaint"),
        [
            (["toolu_1", "--url", CLIP_URL, "--out", "x"], "not allowed with argument"),
            (["--out", "x"], "one of the arguments CALL --url --plan is required"),
            (["toolu_1", "--out", " "], "the folder needs a name"),
            (["toolu_1", "--out", "x", "--expect-audio", "maybe"], "invalid choice: 'maybe'"),
            (["toolu_1", "--out", "x", "--kind", "noise"], "invalid choice: 'noise'"),
            (["toolu_1", "--out", "x", "--expect-duration", "long"], "invalid float value"),
            (["toolu_1", "--out", "x", "--expect-width", "1.5"], "invalid int value"),
        ],
        ids=[
            "both",
            "neither",
            "blank-folder",
            "audio",
            "kind",
            "duration",
            "width",
        ],
    )
    def test_the_parser_says_what_is_wrong(
        self,
        hands_only: FetchCommand,
        capsys: pytest.CaptureFixture[str],
        argv: list[str],
        complaint: str,
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            build_parser([hands_only]).parse_args(["fetch", *argv])

        assert caught.value.code == EXIT_USAGE
        assert complaint in capsys.readouterr().err

    @pytest.mark.parametrize(
        ("option", "value", "kept"),
        [
            ("--expect-duration", "7.5", 7.5),
            ("--expect-fps", "23.976", 23.976),
            ("--expect-width", "1280", 1280),
            ("--expect-height", "720", 720),
        ],
    )
    def test_the_numbers_are_read_as_numbers(
        self, hands_only: FetchCommand, option: str, value: str, kept: float
    ) -> None:
        argv = ["fetch", "toolu_1", "--out", "x", option, value]

        args = build_parser([hands_only]).parse_args(argv)

        assert getattr(args, option[2:].replace("-", "_")) == kept

    @pytest.mark.parametrize(
        ("option", "value", "complaint"),
        [
            ("--expect-duration", "-1", "duration_s must be a number above 0, got -1.0"),
            ("--expect-duration", "0", "duration_s must be a number above 0"),
            ("--expect-duration", "nan", "duration_s must be a number above 0"),
            ("--expect-duration", "inf", "duration_s must be a number above 0"),
            ("--expect-width", "0", "width must be a whole number, 1 or more, got 0"),
            ("--expect-height", "-5", "height must be a whole number, 1 or more, got -5"),
            ("--expect-fps", "0", "fps must be a number above 0"),
        ],
    )
    def test_an_expectation_out_of_range_is_a_usage_error_before_anything_is_opened(
        self, hands_only: FetchCommand, folder: Path, option: str, value: str, complaint: str
    ) -> None:
        result = run(hands_only, "toolu_1", "--out", str(folder), option, value)

        assert result.status == EXIT_USAGE
        assert result.err.startswith("falkit: the --expect options are wrong: ")
        assert complaint in result.err
        assert not folder.exists()

    @pytest.mark.parametrize("name", ["two words", ".hidden", "a/b", "-dash", "x" * 81, ""])
    def test_a_file_name_that_is_not_a_safe_stem_is_a_usage_error_before_anything_is_opened(
        self, hands_only: FetchCommand, folder: Path, name: str
    ) -> None:
        result = run(hands_only, "toolu_1", "--out", str(folder), f"--name={name}")

        assert result.status == EXIT_USAGE
        assert result.err.startswith("falkit: ")
        assert not folder.exists()


class TestTheCommandItself:
    def test_it_is_named_fetch_and_says_what_it_does(self) -> None:
        command = FetchCommand()

        assert command.name == "fetch"
        assert "ffprobe" in command.summary

    def test_the_help_lists_the_options(
        self, hands_only: FetchCommand, capsys: pytest.CaptureFixture[str]
    ) -> None:
        with pytest.raises(SystemExit) as caught:
            build_parser([hands_only]).parse_args(["fetch", "--help"])

        shown = capsys.readouterr().out
        assert caught.value.code == EXIT_OK
        assert {word for word in shown.split() if word.startswith("--")} >= OPTIONS

    def test_the_real_fetcher_is_built_from_the_real_parts(self) -> None:
        assert isinstance(default_fetcher(), Fetcher)

    def test_the_status_of_the_run_is_the_exit_status_of_the_program(
        self, ledger: Ledger, folder: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        rig = make_rig(ledger, folder, [media_reply(CLIP_BODY)], GOOD_PROBE)

        status = main(["fetch", "--url", CLIP_URL, "--out", str(folder)], commands=(rig.command,))

        assert status == EXIT_OK
        assert capsys.readouterr().out.startswith("fetched   ")
