"""Plugin locations and the manifest version: where the files are, and what a broken one says."""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable
from pathlib import Path

import pytest
from falkit import config
from falkit.config import (
    BREAKER_STRIKES,
    DEFAULT_CONFIRM_ABOVE_USD,
    DOWNLOAD_BUCKET_HOST,
    DOWNLOAD_BUCKET_PATH,
    DOWNLOAD_DEADLINE_SECONDS,
    DOWNLOAD_DOMAINS,
    DURATION_TOLERANCE_RATIO,
    DURATION_TOLERANCE_SECONDS,
    FPS_TOLERANCE_RATIO,
    FRAME_TIMEOUT_SECONDS,
    FREE_SPACE_MARGIN_BYTES,
    HOME_VARIABLE,
    HTTP_TIMEOUT_SECONDS,
    LOCK_TIMEOUT_SECONDS,
    MANIFEST_PATH,
    MAX_DOWNLOAD_BYTES,
    MAX_REDIRECTS,
    MODELS_PATH,
    PLUGIN_ROOT,
    PROBE_TIMEOUT_SECONDS,
    RESERVATION_TTL_SECONDS,
    SCHEMAS_DIR,
    STALE_AFTER_DAYS,
    UNKNOWN_SIZE_BYTES,
    UPLOAD_MAX_BYTES,
    WORST_CASE_MARGIN,
    data_home,
    plugin_version,
)
from falkit.errors import FalError
from falkit.strict_json import StrictJsonError

WriteFile = Callable[[str, bytes | str], Path]


class TestLocations:
    def test_the_plugin_root_is_the_folder_that_holds_the_package_sources(self) -> None:
        assert (PLUGIN_ROOT / "src" / "falkit" / "config.py").is_file()
        assert Path(config.__file__).resolve().parents[2] == PLUGIN_ROOT

    def test_the_manifest_sits_where_claude_code_looks_for_it(self) -> None:
        assert MANIFEST_PATH == PLUGIN_ROOT / ".claude-plugin" / "plugin.json"

    def test_the_price_data_sits_in_the_data_folder_of_the_plugin(self) -> None:
        assert MODELS_PATH == PLUGIN_ROOT / "data" / "models.json"

    def test_the_pinned_schemas_sit_in_the_data_folder_of_the_plugin(self) -> None:
        assert SCHEMAS_DIR == PLUGIN_ROOT / "data" / "schemas"


class TestEstimatorThresholds:
    def test_a_price_goes_stale_after_ninety_days(self) -> None:
        assert STALE_AFTER_DAYS == 90

    def test_the_worst_case_is_five_percent_above_the_expected_price(self) -> None:
        assert WORST_CASE_MARGIN == 1.05


class TestGuardThresholds:
    def test_a_reservation_without_a_reply_is_given_three_minutes(self) -> None:
        assert RESERVATION_TTL_SECONDS == 180.0

    def test_three_failures_in_a_row_trip_the_breaker(self) -> None:
        assert BREAKER_STRIKES == 3

    def test_a_call_of_five_dollars_or_more_is_confirmed_by_default(self) -> None:
        assert DEFAULT_CONFIRM_ABOVE_USD == 5.0

    def test_the_lock_wait_leaves_half_of_the_hook_time_for_the_work(self) -> None:
        assert LOCK_TIMEOUT_SECONDS == 5.0

    def test_the_variable_that_moves_the_ledger_is_named_in_one_place(self) -> None:
        assert HOME_VARIABLE == "FAL_MEDIA_HOME"


class TestDownloadPolicy:
    def test_a_download_may_come_from_fals_cdn_domains_and_from_its_bucket(self) -> None:
        assert DOWNLOAD_DOMAINS == ("fal.media", "fal.ai")
        assert DOWNLOAD_BUCKET_HOST == "storage.googleapis.com"
        assert DOWNLOAD_BUCKET_PATH == "/falserverless/"

    def test_the_bucket_path_is_a_whole_folder_so_a_longer_name_cannot_match_it(self) -> None:
        assert DOWNLOAD_BUCKET_PATH.startswith("/")
        assert DOWNLOAD_BUCKET_PATH.endswith("/")

    def test_a_fetch_may_be_redirected_three_times(self) -> None:
        assert MAX_REDIRECTS == 3

    def test_a_body_is_cut_off_at_half_a_gibibyte(self) -> None:
        assert MAX_DOWNLOAD_BYTES == 512 * 1024**2

    def test_a_download_leaves_a_gibibyte_free_and_assumes_a_quarter_when_the_size_is_unknown(
        self,
    ) -> None:
        assert FREE_SPACE_MARGIN_BYTES == 1024**3
        assert UNKNOWN_SIZE_BYTES == 256 * 1024**2
        assert UNKNOWN_SIZE_BYTES <= MAX_DOWNLOAD_BYTES

    def test_the_network_gets_thirty_seconds_a_step_and_fifteen_minutes_in_all(self) -> None:
        assert HTTP_TIMEOUT_SECONDS == 30.0
        assert DOWNLOAD_DEADLINE_SECONDS == 900.0
        assert DOWNLOAD_DEADLINE_SECONDS > HTTP_TIMEOUT_SECONDS

    def test_the_media_tools_get_half_a_minute_to_probe_and_a_minute_to_cut_a_frame(self) -> None:
        assert PROBE_TIMEOUT_SECONDS == 30.0
        assert FRAME_TIMEOUT_SECONDS == 60.0


class TestVerificationTolerances:
    def test_a_length_may_be_half_a_second_or_three_percent_off(self) -> None:
        assert DURATION_TOLERANCE_SECONDS == 0.5
        assert DURATION_TOLERANCE_RATIO == 0.03

    def test_a_frame_rate_may_be_one_percent_off_so_ntsc_passes_for_its_round_number(self) -> None:
        assert FPS_TOLERANCE_RATIO == 0.01
        assert abs(24 - 24000 / 1001) <= 24 * FPS_TOLERANCE_RATIO


class TestUploadLimit:
    def test_a_local_file_may_be_up_to_ninety_megabytes(self) -> None:
        assert UPLOAD_MAX_BYTES == 90_000_000


class TestDataHome:
    SHARED = Path("/srv/data/mozg-video/fal-media")

    def test_the_variable_of_the_plugin_wins_over_everything(self) -> None:
        env = {HOME_VARIABLE: "/srv/ledger", "XDG_DATA_HOME": "/srv/data", "HOME": "/home/u"}

        assert data_home(env) == Path("/srv/ledger")

    @pytest.mark.parametrize("written", ["/srv/data", " /srv/data ", "\t/srv/data\n"])
    def test_the_data_folder_of_the_desktop_is_used_next(self, written: str) -> None:
        assert data_home({"XDG_DATA_HOME": written, "HOME": "/home/u"}) == self.SHARED

    @pytest.mark.parametrize("written", ["/home/u", " /home/u ", "/home/u\n"])
    def test_the_home_folder_is_the_last_resort(self, written: str) -> None:
        expected = Path("/home/u/.local/share/mozg-video/fal-media")

        assert data_home({"HOME": written}) == expected

    @pytest.mark.parametrize("blank", ["", "   "], ids=["empty", "blank"])
    def test_an_empty_variable_counts_as_unset(self, blank: str) -> None:
        env = {HOME_VARIABLE: blank, "XDG_DATA_HOME": "/srv/data", "HOME": "/home/u"}

        assert data_home(env) == self.SHARED

    @pytest.mark.parametrize("relative", ["data", "./data", "~/data"])
    def test_a_relative_desktop_folder_is_ignored_as_the_xdg_rules_say(self, relative: str) -> None:
        env = {"XDG_DATA_HOME": relative, "HOME": "/home/u"}

        assert data_home(env) == Path("/home/u/.local/share/mozg-video/fal-media")

    @pytest.mark.parametrize("relative", ["ledger", "./ledger", "~/ledger"])
    def test_a_relative_folder_of_the_plugin_is_refused_with_the_value(self, relative: str) -> None:
        with pytest.raises(FalError) as caught:
            data_home({HOME_VARIABLE: relative})

        assert str(caught.value) == f"FAL_MEDIA_HOME must be an absolute path, got {relative!r}"

    def test_the_value_is_not_resolved_so_hook_and_shell_see_the_same_text(
        self, tmp_path: Path
    ) -> None:
        link = tmp_path / "link"
        link.symlink_to(tmp_path)

        assert data_home({HOME_VARIABLE: str(link)}) == link

    def test_without_a_usable_home_variable_the_account_database_is_asked(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(Path, "home", classmethod(lambda cls: Path("/db/home")))

        found = data_home({"HOME": "relative"})

        assert found == Path("/db/home/.local/share/mozg-video/fal-media")

    def test_a_missing_home_is_a_setup_error_that_names_the_way_out(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def nobody(cls: type[Path]) -> Path:
            raise RuntimeError("no passwd entry")

        monkeypatch.setattr(Path, "home", classmethod(nobody))
        caplog.set_level(logging.WARNING, logger="falkit.config")

        with pytest.raises(FalError, match="set FAL_MEDIA_HOME to an absolute path") as caught:
            data_home({})

        assert isinstance(caught.value.__cause__, RuntimeError)
        assert [record.getMessage() for record in caplog.records] == [
            "no home folder can be found: no passwd entry"
        ]

    def test_the_process_environment_is_read_when_none_is_given(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(HOME_VARIABLE, "/srv/from-environment")

        assert data_home() == Path("/srv/from-environment")

    def test_the_tests_run_against_a_throwaway_folder(self, fal_home: Path) -> None:
        assert data_home() == fal_home
        assert Path(os.environ["HOME"]).parent == fal_home.parent


class TestPluginVersion:
    @pytest.mark.parametrize("version", ["0.1.0", "1.2.3-beta.1", "2026.10", " 1 "])
    def test_the_version_of_the_manifest_comes_back_as_written(
        self, make_file: WriteFile, version: str
    ) -> None:
        manifest = make_file("plugin.json", json.dumps({"name": "x", "version": version}))

        assert plugin_version(manifest) == version

    @pytest.mark.parametrize(
        "document",
        [
            {"name": "x"},
            {"version": ""},
            {"version": "  "},
            {"version": 1},
            {"version": None},
            {"version": ["0.1.0"]},
            ["version"],
            "0.1.0",
            None,
        ],
        ids=[
            "no version",
            "empty",
            "blank",
            "number",
            "null",
            "list",
            "not an object",
            "bare text",
            "null document",
        ],
    )
    def test_a_manifest_without_a_usable_version_is_refused_with_its_path(
        self, make_file: WriteFile, document: object
    ) -> None:
        manifest = make_file("plugin.json", json.dumps(document))

        with pytest.raises(FalError) as caught:
            plugin_version(manifest)

        assert str(caught.value) == f"the plugin manifest {manifest} has no version"

    def test_the_refusal_is_logged_as_a_warning(
        self, make_file: WriteFile, caplog: pytest.LogCaptureFixture
    ) -> None:
        manifest = make_file("plugin.json", "{}")
        caplog.set_level(logging.WARNING, logger="falkit.config")

        with pytest.raises(FalError):
            plugin_version(manifest)

        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
            (logging.WARNING, f"{manifest} carries no usable version")
        ]

    def test_a_missing_manifest_is_named(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError, match="plugin manifest not found"):
            plugin_version(tmp_path / "absent.json")

    def test_a_manifest_that_is_not_json_is_refused_by_the_reader(
        self, make_file: WriteFile
    ) -> None:
        with pytest.raises(StrictJsonError, match=r"plugin manifest .* is not valid JSON"):
            plugin_version(make_file("plugin.json", "{"))

    def test_a_repeated_key_in_the_manifest_is_refused_by_the_reader(
        self, make_file: WriteFile
    ) -> None:
        manifest = make_file("plugin.json", '{"version": "1", "version": "2"}')

        with pytest.raises(StrictJsonError, match="the key 'version' appears twice"):
            plugin_version(manifest)
