"""The dvr-render entry point and the command over a real ProRes master and the real ffprobe."""

from __future__ import annotations

import io
import logging
import shutil
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from conftest import ManualTime, Studio
from dvrkit.deliver import VERTICAL_1080X1920_30
from dvrkit.deliver_run import Deliverer
from dvrkit.dialogs import X11DialogProbe, end_script
from dvrkit.guard_config import load_config
from dvrkit.host import SystemHost
from dvrkit.render_cli import RenderSources, main
from dvrkit.render_run import WATCH_INTERVAL_S
from dvrkit.render_status import READ_LIMIT_S
from dvrkit.session import connect_resolve
from dvrkit.sizes import GIB
from media_files import requires_ffmpeg
from render_cli_world import Cli, build_cli, finding_codes, job_args, report_of
from render_docs import make_master
from render_live import Live, add_cut, build_live, give_timelines_settings, use_manual_time


@pytest.fixture
def live(
    make_studio: Callable[..., Studio],
    tmp_path: Path,
    backup_folder: Path,
    add_backup: Callable[..., Path],
    monkeypatch: pytest.MonkeyPatch,
    manual_time: ManualTime,
) -> Live:
    give_timelines_settings(monkeypatch)
    use_manual_time(monkeypatch, manual_time)
    return build_live(make_studio, tmp_path, backup_folder, add_backup)


@pytest.fixture
def cli(live: Live) -> Cli:
    return build_cli(live)


def use_ascii_streams(monkeypatch: pytest.MonkeyPatch) -> tuple[io.BytesIO, io.BytesIO]:
    """Standard streams that cannot encode a letter outside ASCII, and what reached them."""
    sent_out, sent_err = io.BytesIO(), io.BytesIO()
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(sent_out, encoding="ascii"))
    monkeypatch.setattr("sys.stderr", io.TextIOWrapper(sent_err, encoding="ascii"))
    return sent_out, sent_err


class TestEntryPoint:
    @pytest.fixture
    def entry(self, cli: Cli, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
        monkeypatch.setattr(RenderSources, "system", classmethod(lambda cls: cli.sources))
        calls: list[dict[str, Any]] = []
        monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: calls.append(kwargs))
        return calls

    def test_the_real_sources_are_the_real_connection_probes_and_tools(self) -> None:
        sources = RenderSources.system()

        assert sources.connect is connect_resolve
        assert sources.config is load_config
        assert sources.which is shutil.which
        assert sources.clock is time.time
        assert sources.end is end_script
        assert isinstance(sources.dialogs, X11DialogProbe)
        assert isinstance(cast(Any, sources.free_bytes).__self__, SystemHost)
        assert isinstance(cast(Any, sources.probe).__self__, Deliverer)
        assert (sources.read_limit_s, sources.watch_s) == (READ_LIMIT_S, WATCH_INTERVAL_S)

    def test_main_runs_the_command_with_the_sources_and_returns_its_status(
        self, cli: Cli, entry: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
    ) -> None:
        code = main(["plan", *job_args(cli)])

        assert code == 0
        assert capsys.readouterr().out.splitlines()[0] == "project: real"

    def test_the_arguments_default_to_the_command_line(
        self,
        cli: Cli,
        entry: list[dict[str, Any]],
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        monkeypatch.setattr("sys.argv", ["dvr-render", "status"])

        assert main() == 0
        assert capsys.readouterr().out.startswith("project: real\n")

    def test_only_bugs_reach_stderr_unless_verbose_is_asked_for(
        self, cli: Cli, entry: list[dict[str, Any]]
    ) -> None:
        main(["status"])
        main(["-v", "status"])

        assert [call["level"] for call in entry] == [logging.ERROR, logging.DEBUG]

    def test_a_letter_the_error_stream_cannot_encode_does_not_end_the_run(
        self, entry: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, sent_err = use_ascii_streams(monkeypatch)

        code = main(["plan", "caf\u00e9"])

        sys.stderr.flush()
        assert code == 2
        assert b"timeline 'caf\\xe9' is not in project 'real'" in sent_err.getvalue()

    def test_a_letter_the_output_stream_cannot_encode_does_not_end_the_run(
        self, cli: Cli, entry: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        add_cut(cli.live.project, "caf\u00e9")
        sent_out, _ = use_ascii_streams(monkeypatch)

        code = main(["plan", *job_args(cli, "caf\u00e9")])

        sys.stdout.flush()
        assert code == 0
        assert b"timeline: caf\\xe9: " in sent_out.getvalue()


@requires_ffmpeg
class TestRealMaster:
    @pytest.fixture
    def tiny(self, cli: Cli) -> Cli:
        """A one-second timeline at 64x36 whose render is a real file made by ffmpeg."""
        timeline = add_cut(cli.live.project, "tiny", frames=30)
        timeline.own_settings = {  # type: ignore[attr-defined]
            **cli.live.project.GetSettings(),
            "timelineResolutionWidth": "64",
            "timelineResolutionHeight": "36",
        }
        return cli.with_sources(
            probe=Deliverer(VERTICAL_1080X1920_30).probe, free_bytes=lambda folder: 100 * GIB
        )

    @staticmethod
    def render_as(master_file: Path, folder: Path) -> Callable[[Any, Any, Path], None]:
        def write(timeline: Any, settings: Any, target: Path) -> None:  # noqa: ANN401
            assert target.parent == folder
            shutil.copyfile(master_file, target)

        return write

    def test_a_run_ends_clean_when_the_real_ffprobe_reads_what_resolve_would_write(
        self, tiny: Cli, tmp_path: Path
    ) -> None:
        made = make_master(tmp_path)
        tiny.live.project.render_output = self.render_as(made, tiny.live.renders)

        result = tiny("run", *job_args(tiny, "tiny"))

        assert (result.code, report_of(tiny)["findings"]) == (0, [])
        facts = report_of(tiny)["file"]["facts"]
        assert (facts["width"], facts["height"], facts["frames"]) == (64, 36, 30)

    def test_sound_that_fell_back_to_16_bit_fails_the_run_and_keeps_the_file(
        self, tiny: Cli, tmp_path: Path
    ) -> None:
        made = make_master(tmp_path, audio_codec="pcm_s16le")
        tiny.live.project.render_output = self.render_as(made, tiny.live.renders)

        result = tiny("run", *job_args(tiny, "tiny"))

        assert result.code == 1
        assert finding_codes(report_of(tiny)) == ["master_sound"]
        assert (tiny.live.renders / "m.mov").exists()
