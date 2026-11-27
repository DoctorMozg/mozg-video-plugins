"""The `falkit upload` command: what it takes, what it prints, and its exit statuses."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from fal_fetch_docs import FakeReply, requires_ffmpeg
from fal_upload_cli_docs import Result, Rig, make_rig, run
from fal_upload_docs import (
    CONTENT,
    FAL_URL,
    HOST,
    NAMED_URL,
    SECRET,
    UNREADABLE,
    a_file,
)
from falkit.cli import main
from falkit.fetch_http import TransportError
from falkit.fetch_process import ToolError, ToolMissingError
from falkit.upload import Uploader, UploadJob, UploadRefusedError
from falkit.upload_cli import UploadCommand, default_uploader

HEADER_SECRET = "SECRETHEADER"
ACCENTED = "caf\N{LATIN SMALL LETTER E WITH ACUTE}"
NOTICE = (
    "falkit: notice: the file is public: anyone who has its address can download it, "
    "and fal documents no expiry for a prepared upload\n"
)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return make_rig(tmp_path / "in", FakeReply(200))


def said(result: Result, caplog: pytest.LogCaptureFixture) -> str:
    return result.out + result.err + " ".join(r.getMessage() for r in caplog.records)


class TestAnUpload:
    def test_the_file_goes_to_the_address_and_the_result_is_shown(self, rig: Rig) -> None:
        result = rig.upload()

        assert result.status == 0
        assert result.out.splitlines()[0] == f"uploaded  {rig.file}"
        assert (
            result.out.splitlines()[2] == "          sent to v3.fal.media; the server answered 200"
        )
        (put,) = rig.transport.puts
        assert (put.url, put.body, put.length) == (FAL_URL, CONTENT, len(CONTENT))

    def test_the_notice_that_the_file_is_public_is_one_line_on_stderr(self, rig: Rig) -> None:
        result = rig.upload()

        assert result.err == NOTICE

    def test_a_script_gets_one_document_and_still_the_notice_on_stderr(self, rig: Rig) -> None:
        result = rig.upload("--json")

        document = json.loads(result.out)
        assert (document["path"], document["bytes"], document["host"]) == (
            str(rig.file),
            len(CONTENT),
            "v3.fal.media",
        )
        assert (document["public"], document["expires_in_s"]) == (True, None)
        assert result.err == NOTICE

    def test_a_path_outside_ascii_is_escaped_in_the_document_and_reads_back(
        self, tmp_path: Path
    ) -> None:
        rig = make_rig(tmp_path / ACCENTED, FakeReply(200))

        result = rig.upload("--json")

        assert result.out.isascii()
        assert json.loads(result.out)["path"] == str(rig.file)

    def test_the_expiry_the_caller_states_is_in_the_notice(self, rig: Rig) -> None:
        result = rig.upload("--expires-in", "86400", "--json")

        assert "until it expires 86400 s after the upload" in result.err
        assert json.loads(result.out)["expires_in_s"] == 86400

    def test_the_headers_that_came_with_the_address_are_sent_in_their_order(self, rig: Rig) -> None:
        rig.upload(
            "--header", "Content-Type: video/mp4", "--header", f"X-Goog-Meta-Note: {HEADER_SECRET}"
        )

        assert rig.transport.puts[0].headers == {
            "Content-Type": "video/mp4",
            "X-Goog-Meta-Note": HEADER_SECRET,
        }

    def test_a_header_value_may_hold_colons_and_is_trimmed(self, rig: Rig) -> None:
        rig.upload("--header", "  X-Next :   https://a.example:8443/b  ")

        assert rig.transport.puts[0].headers == {"X-Next": "https://a.example:8443/b"}

    def test_a_host_the_caller_names_is_allowed_and_said_so(self, rig: Rig) -> None:
        result = rig.upload("--allow-host", HOST.upper(), url=NAMED_URL)

        assert result.status == 0
        assert rig.transport.puts[0].url == NAMED_URL
        assert f"falkit: note: the address may name {HOST} besides the hosts of fal\n" in result.err
        assert f"sent to {HOST};" in result.out

    def test_a_host_is_trimmed_and_lower_cased_before_it_is_used(self, rig: Rig) -> None:
        result = rig.upload(f"--allow-host=  {HOST.upper()} ", url=NAMED_URL)

        assert result.status == 0
        assert f"may name {HOST} besides" in result.err

    def test_every_host_the_caller_names_is_said(self, rig: Rig) -> None:
        result = rig.upload(
            "--allow-host", HOST, "--allow-host", "other.example.org", url=NAMED_URL
        )

        assert f"may name {HOST}, other.example.org besides the hosts of fal\n" in result.err

    def test_naming_a_host_is_logged(self, rig: Rig, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level(logging.INFO, logger="falkit")

        rig.upload("--allow-host", HOST, url=NAMED_URL)

        ours = [r for r in caplog.records if r.name == "falkit.upload_cli"]
        assert [r.getMessage() for r in ours] == [
            f"the address may name {HOST} besides the hosts of fal"
        ]

    def test_a_relative_file_name_is_taken_from_the_working_folder(
        self, rig: Rig, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.chdir(rig.file.parent)

        result = run(rig.command, rig.file.name, "--url", FAL_URL)

        assert result.out.startswith(f"uploaded  {rig.file}\n")

    def test_main_runs_it_like_the_program_does(
        self, rig: Rig, capsys: pytest.CaptureFixture[str]
    ) -> None:
        status = main(["upload", str(rig.file), "--url", FAL_URL], commands=(rig.command,))

        captured = capsys.readouterr()
        assert (status, captured.err) == (0, NOTICE)
        assert captured.out.startswith(f"uploaded  {rig.file}\n")


class TestUsageErrors:
    @pytest.mark.parametrize(
        "header", ["Content-Type", "no colon at all", ": value", "  : value", HEADER_SECRET]
    )
    def test_a_header_needs_a_name_and_a_colon_and_is_not_quoted_back(
        self, rig: Rig, header: str
    ) -> None:
        result = rig.upload("--header", header)

        assert result.status == 2
        assert result.err == "falkit: a --header must be written as 'Name: value'\n"
        assert rig.transport.puts == []

    @pytest.mark.parametrize("name", ["Authorization", "cookie", "Proxy-Authorization", "Host"])
    def test_a_credential_is_never_sent_and_its_value_is_not_repeated(
        self, rig: Rig, name: str
    ) -> None:
        result = rig.upload("--header", f"{name}: {HEADER_SECRET}")

        assert result.status == 2
        assert "is set by the transport" in result.err
        assert HEADER_SECRET not in result.err
        assert (rig.transport.puts, rig.runner.calls) == ([], [])

    def test_a_header_given_twice_is_refused_by_name(self, rig: Rig) -> None:
        result = rig.upload("--header", "X-A: 1", "--header", "x-a: 2")

        assert (result.status, result.err) == (2, "falkit: the header x-a is given twice\n")

    @pytest.mark.parametrize("value", ["café", "tab\there"])
    def test_a_header_value_must_be_plain_ascii(self, rig: Rig, value: str) -> None:
        result = rig.upload("--header", f"X-A: {value}")

        assert result.status == 2
        assert "header X-A must have a printable ASCII value" in result.err

    @pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "a b.example.com", "", "-x.com"])
    def test_a_host_that_is_not_a_name_is_refused(self, rig: Rig, host: str) -> None:
        result = rig.upload(f"--allow-host={host}", url=NAMED_URL)

        assert result.status == 2
        assert "a host must be" in result.err
        assert rig.transport.puts == []

    @pytest.mark.parametrize("seconds", ["0", "-5"])
    def test_an_expiry_must_be_a_whole_number_of_seconds_above_zero(
        self, rig: Rig, seconds: str
    ) -> None:
        result = rig.upload("--expires-in", seconds)

        assert result.status == 2
        assert "--expires-in must be a whole number, 1 or more" in result.err
        assert rig.transport.puts == []

    def test_a_missing_file_is_a_usage_error_that_names_it(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path / "in", FakeReply(200))
        gone = tmp_path / "gone.mp4"

        result = run(rig.command, str(gone), "--url", FAL_URL)

        assert result.status == 2
        assert str(gone) in result.err
        assert (rig.transport.puts, rig.runner.calls) == ([], [])

    @pytest.mark.parametrize(
        "argv",
        [
            [],
            ["--url", FAL_URL],
            ["clip.mp4"],
            ["clip.mp4", "--url", FAL_URL, "--expires-in", "soon"],
            ["clip.mp4", "--url", FAL_URL, "--expires-in", "1.5"],
            ["", "--url", FAL_URL],
            ["clip.mp4", "--url", FAL_URL, "--unknown"],
        ],
    )
    def test_the_parser_ends_a_run_with_missing_or_wrong_options(self, argv: list[str]) -> None:
        command = UploadCommand()

        with pytest.raises(SystemExit) as caught:
            run(command, *argv)

        assert caught.value.code == 2


class TestRefusals:
    @pytest.mark.parametrize(
        ("url", "reason"),
        [
            (FAL_URL.replace("https", "http"), "only https is allowed"),
            (f"https://evil.example/put?sig={SECRET}", "nor allowed by name"),
            (f"https://user:pw@v3.fal.media/put?sig={SECRET}", "carries credentials"),
        ],
    )
    def test_an_address_the_policy_refuses_ends_with_status_3_and_sends_nothing(
        self, rig: Rig, url: str, reason: str
    ) -> None:
        result = rig.upload(url=url)

        assert result.status == 3
        assert reason in result.err
        assert result.out == ""
        assert (rig.transport.puts, rig.runner.calls) == ([], [])

    def test_an_empty_file_is_refused_with_status_3(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path / "in", FakeReply(200), content=b"")

        result = rig.upload()

        assert result.status == 3
        assert "is empty" in result.err
        assert rig.transport.puts == []

    def test_a_file_over_the_limit_is_refused_with_status_3(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path / "in", FakeReply(200), max_bytes=100)

        result = rig.upload()

        assert result.status == 3
        assert "over the limit of 100 bytes" in result.err
        assert (rig.transport.puts, rig.runner.calls) == ([], [])

    def test_a_file_that_is_not_media_is_refused_with_status_3(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path / "in", FakeReply(200), steps=(UNREADABLE,))

        result = rig.upload()

        assert result.status == 3
        assert result.err.startswith("falkit: only a picture, a video or a sound is uploaded")
        assert result.out == ""
        assert rig.transport.puts == []


class TestFailures:
    @pytest.mark.parametrize(
        ("status", "message"),
        [
            (403, "the server answered 403; the link has probably expired or was never valid"),
            (500, "the server answered 500; try again later"),
            (307, "the server answered 307, not 2xx"),
        ],
    )
    def test_a_server_that_says_no_is_status_1_with_what_to_do(
        self, tmp_path: Path, status: int, message: str
    ) -> None:
        rig = make_rig(tmp_path / "in", FakeReply(status))

        result = rig.upload()

        assert (result.status, result.err, result.out) == (1, f"falkit: {message}\n", "")

    def test_a_network_failure_is_status_1(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path / "in", TransportError("the request failed: TimeoutError"))

        result = rig.upload()

        assert (result.status, result.err) == (1, "falkit: the request failed: TimeoutError\n")

    def test_no_notice_is_printed_for_an_upload_that_did_not_happen(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path / "in", FakeReply(503))

        assert "notice" not in rig.upload().err


class TestSetupProblems:
    def test_a_machine_without_ffprobe_is_status_4(self, tmp_path: Path) -> None:
        rig = make_rig(
            tmp_path / "in",
            FakeReply(200),
            tools=ToolMissingError("ffprobe is not installed or is not on PATH"),
        )

        result = rig.upload()

        assert (result.status, result.err) == (
            4,
            "falkit: ffprobe is not installed or is not on PATH\n",
        )
        assert rig.transport.puts == []

    def test_an_ffprobe_that_does_not_finish_is_status_4(self, tmp_path: Path) -> None:
        rig = make_rig(tmp_path / "in", FakeReply(200), tools=ToolError("ffprobe did not finish"))

        assert rig.upload().status == 4


class TestNothingSecretIsEverShown:
    @pytest.mark.parametrize(
        "scenario",
        [
            "success",
            "json",
            "server says no",
            "server is down",
            "network fails",
            "address refused",
            "unknown host",
            "credential header",
            "header without colon",
            "empty file",
            "not media",
        ],
    )
    def test_neither_the_signature_nor_a_header_value_reaches_output_or_logs(
        self, tmp_path: Path, caplog: pytest.LogCaptureFixture, scenario: str
    ) -> None:
        caplog.set_level(logging.DEBUG)
        folder = tmp_path / "in"
        secret_header = ("--header", f"X-Goog-Meta-Note: {HEADER_SECRET}")
        runs = {
            "success": lambda: make_rig(folder, FakeReply(200)).upload(*secret_header),
            "json": lambda: make_rig(folder, FakeReply(200)).upload("--json", *secret_header),
            "server says no": lambda: make_rig(folder, FakeReply(403)).upload(*secret_header),
            "server is down": lambda: make_rig(folder, FakeReply(500)).upload(*secret_header),
            "network fails": lambda: make_rig(folder, TransportError("the request failed")).upload(
                *secret_header
            ),
            "address refused": lambda: make_rig(folder).upload(
                *secret_header, url=FAL_URL.replace("https", "http")
            ),
            "unknown host": lambda: make_rig(folder).upload(
                *secret_header, url=f"https://evil.example/put?X-Signature={SECRET}"
            ),
            "credential header": lambda: make_rig(folder).upload(
                "--header", f"Authorization: {HEADER_SECRET}"
            ),
            "header without colon": lambda: make_rig(folder).upload("--header", HEADER_SECRET),
            "empty file": lambda: make_rig(folder, content=b"").upload(*secret_header),
            "not media": lambda: make_rig(folder, steps=(UNREADABLE,)).upload(*secret_header),
        }

        result = runs[scenario]()

        shown = said(result, caplog)
        assert [s for s in (SECRET, HEADER_SECRET, "X-Signature") if s in shown] == []


class TestTheDefaults:
    def test_the_command_names_itself_for_the_parser(self) -> None:
        command = UploadCommand()

        assert command.name == "upload"
        assert "signed address" in command.summary

    def test_the_default_uploader_is_made_only_when_a_run_needs_it(self) -> None:
        made: list[Uploader] = []

        def factory() -> Uploader:
            made.append(default_uploader())
            return made[-1]

        command = UploadCommand(factory)
        with pytest.raises(SystemExit):
            run(command, "--url", FAL_URL)

        assert made == []

    def test_the_default_uploader_is_a_real_one(self) -> None:
        assert isinstance(default_uploader(), Uploader)

    @requires_ffmpeg
    def test_the_default_uploader_asks_the_real_ffprobe_before_it_sends_anything(
        self, tmp_path: Path
    ) -> None:
        notes = a_file(tmp_path, b"private notes\n" * 20, "notes.mp4")

        with pytest.raises(UploadRefusedError, match=r"^only a picture, a video or a sound"):
            default_uploader().upload(UploadJob(notes, FAL_URL))
