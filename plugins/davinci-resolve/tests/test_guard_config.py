"""Guard config: defaults, reading, and the refusal of values that would weaken the guard."""

from __future__ import annotations

import json
import os
import pwd
from collections.abc import Callable
from pathlib import Path

import pytest
from dvrkit.cli_io import MAX_JSON_BYTES
from dvrkit.guard_config import (
    MAX_BACKUP_MINUTES,
    ConfigError,
    GuardConfig,
    config_path,
    decode_config,
    home_folder,
    load_config,
    parse_config,
)

ENV = {"HOME": "/home/user"}
WriteConfig = Callable[[object], Path]
SparseConfig = Callable[[int], Path]


@pytest.fixture
def write_config(tmp_path: Path) -> WriteConfig:
    """Writes a config file (any JSON value, or raw text) and returns its path."""

    def write(content: object) -> Path:
        path = tmp_path / "config.json"
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return path

    return write


@pytest.fixture
def sparse_config(tmp_path: Path) -> SparseConfig:
    """A config file of a given size that is one hole: it reads as zeros and takes no disk."""

    def make(size: int) -> Path:
        path = tmp_path / "config.json"
        with path.open("wb") as handle:
            handle.truncate(size)
        return path

    return make


class TestPath:
    def test_it_lives_under_dot_config_in_the_home_folder(self) -> None:
        assert config_path(ENV) == Path("/home/user/.config/davinci-resolve/config.json")

    def test_xdg_config_home_wins(self) -> None:
        env = {**ENV, "XDG_CONFIG_HOME": "/etc/xdg-home"}
        assert config_path(env) == Path("/etc/xdg-home/davinci-resolve/config.json")

    def test_a_relative_xdg_config_home_is_ignored_as_the_spec_says(self) -> None:
        env = {**ENV, "XDG_CONFIG_HOME": "relative/dir"}
        assert config_path(env) == Path("/home/user/.config/davinci-resolve/config.json")

    def test_without_a_home_variable_the_account_home_is_used(self) -> None:
        assert config_path({}) == Path.home() / ".config" / "davinci-resolve" / "config.json"

    def test_the_process_environment_is_the_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("XDG_CONFIG_HOME", "/from/the/process")
        assert config_path() == Path("/from/the/process/davinci-resolve/config.json")


class TestHomeFolder:
    def test_an_absolute_home_variable_is_the_home(self) -> None:
        assert home_folder(ENV) == Path("/home/user")

    def test_the_process_environment_is_the_default(self, isolated_home: Path) -> None:
        assert home_folder() == isolated_home

    @pytest.mark.parametrize("env", [{}, {"HOME": ""}, {"HOME": "relative/home"}])
    def test_anything_but_an_absolute_path_falls_back_to_the_account_home(
        self, env: dict[str, str], isolated_home: Path
    ) -> None:
        assert home_folder(env) == Path.home() == isolated_home


class TestDefaults:
    DEFAULT = GuardConfig(backup_dir=Path("/home/user/ResolveBackups"), backup_max_age=1800.0)

    def test_a_missing_file_gives_the_defaults(self, tmp_path: Path) -> None:
        assert load_config(tmp_path / "absent.json", ENV) == self.DEFAULT

    def test_an_empty_object_gives_the_defaults(self, write_config: WriteConfig) -> None:
        assert load_config(write_config({}), ENV) == self.DEFAULT

    def test_no_render_roots_are_invented(self, tmp_path: Path) -> None:
        assert load_config(tmp_path / "absent.json", ENV).render_roots == ()

    def test_the_default_path_is_read_when_none_is_given(self, tmp_path: Path) -> None:
        folder = tmp_path / "davinci-resolve"
        folder.mkdir()
        (folder / "config.json").write_text(json.dumps({"backup_max_age_minutes": 5}))
        env = {"HOME": "/home/user", "XDG_CONFIG_HOME": str(tmp_path)}
        assert load_config(env=env).backup_max_age == 300.0


class TestReading:
    def test_a_full_config(self, write_config: WriteConfig) -> None:
        path = write_config(
            {
                "render_roots": ["/mnt/render", "/home/user/Videos"],
                "backup_dir": "/data/backups",
                "backup_max_age_minutes": 10,
            }
        )
        assert load_config(path, ENV) == GuardConfig(
            backup_dir=Path("/data/backups"),
            render_roots=(Path("/mnt/render"), Path("/home/user/Videos")),
            backup_max_age=600.0,
        )

    def test_a_leading_tilde_means_the_home_folder(self, write_config: WriteConfig) -> None:
        path = write_config({"render_roots": ["~/Videos", "~"], "backup_dir": "~/Backups"})
        config = load_config(path, ENV)
        assert config.render_roots == (Path("/home/user/Videos"), Path("/home/user"))
        assert config.backup_dir == Path("/home/user/Backups")

    def test_paths_are_normalised_and_repeats_dropped(self, write_config: WriteConfig) -> None:
        path = write_config({"render_roots": ["/a/b/../c/", "/a/c", "/a//c/./"]})
        assert load_config(path, ENV).render_roots == (Path("/a/c"),)

    def test_unknown_keys_are_left_to_the_tools(self, write_config: WriteConfig) -> None:
        path = write_config({"default_fps": 24, "edition": "studio"})
        assert load_config(path, ENV).backup_max_age == 1800.0

    @pytest.mark.parametrize("value", ["/opt/resolve/bin/ResolveMCP", "relative", 5, None])
    def test_the_retired_mcp_command_key_is_ignored_whatever_it_holds(
        self, write_config: WriteConfig, value: object
    ) -> None:
        path = write_config({"mcp_command": value, "render_roots": ["/mnt/render"]})
        assert load_config(path, ENV) == GuardConfig(
            backup_dir=Path("/home/user/ResolveBackups"),
            render_roots=(Path("/mnt/render"),),
            backup_max_age=1800.0,
        )

    def test_minutes_may_be_fractional(self, write_config: WriteConfig) -> None:
        path = write_config({"backup_max_age_minutes": 0.5})
        assert load_config(path, ENV).backup_max_age == 30.0

    def test_the_largest_allowed_age_is_a_day(self, write_config: WriteConfig) -> None:
        path = write_config({"backup_max_age_minutes": MAX_BACKUP_MINUTES})
        assert load_config(path, ENV).backup_max_age == 86400.0

    def test_some_keys_present_and_others_defaulted(self, write_config: WriteConfig) -> None:
        path = write_config({"render_roots": ["/mnt/render"]})
        config = load_config(path, ENV)
        assert config.render_roots == (Path("/mnt/render"),)
        assert config.backup_dir == Path("/home/user/ResolveBackups")


class TestRefusals:
    @pytest.mark.parametrize(
        ("content", "problem"),
        [
            ({"render_roots": "/mnt/render"}, "render_roots must be a list"),
            ({"render_roots": [5]}, r"render_roots\[0\] must be a non-empty string"),
            ({"render_roots": ["/ok", ""]}, r"render_roots\[1\] must be a non-empty string"),
            ({"render_roots": ["  "]}, r"render_roots\[0\] must be a non-empty string"),
            ({"render_roots": ["videos"]}, r"render_roots\[0\] must be an absolute path"),
            ({"render_roots": ["~other/x"]}, r"render_roots\[0\] must be an absolute path"),
            ({"render_roots": ["/a/../.."]}, "must not be the root of the file system"),
            ({"render_roots": ["/"]}, "must not be the root of the file system"),
            ({"backup_dir": ["/x"]}, "backup_dir must be a non-empty string"),
            ({"backup_dir": "backups"}, "backup_dir must be an absolute path"),
            ({"backup_dir": "/"}, "must not be the root of the file system"),
            ({"backup_max_age_minutes": True}, "must be a number of minutes"),
            ({"backup_max_age_minutes": "30"}, "must be a number of minutes"),
            ({"backup_max_age_minutes": None}, "must be a number of minutes"),
            ({"backup_max_age_minutes": 0}, "must be above 0"),
            ({"backup_max_age_minutes": -5}, "must be above 0"),
            ({"backup_max_age_minutes": MAX_BACKUP_MINUTES + 1}, "at most 1440"),
        ],
    )
    def test_a_value_that_would_weaken_the_guard(
        self, write_config: WriteConfig, content: object, problem: str
    ) -> None:
        path = write_config(content)
        with pytest.raises(ConfigError, match=problem) as caught:
            load_config(path, ENV)
        assert str(path) in str(caught.value)

    @pytest.mark.parametrize(
        ("text", "problem"),
        [
            ('{"backup_max_age_minutes": NaN}', "NaN is not a finite JSON number"),
            ('{"backup_max_age_minutes": Infinity}', "Infinity is not a finite JSON number"),
            ('{"backup_max_age_minutes": -Infinity}', "-Infinity is not a finite JSON number"),
            ('{"backup_max_age_minutes": 1e999}', "1e999 is not a finite JSON number"),
            (
                f'{{"backup_max_age_minutes": 1{"0" * 400}}}',
                r"100000000000\.\.\. \(401 characters\) is not a finite",
            ),
            (
                '{"render_roots": ["/mnt/render"], "render_roots": ["/"]}',
                "the key 'render_roots' appears twice in one object",
            ),
        ],
        ids=["nan", "infinity", "minus-infinity", "1e999", "huge-int", "key-twice"],
    )
    def test_loose_json_is_refused_before_any_key_is_judged(
        self, write_config: WriteConfig, text: str, problem: str
    ) -> None:
        path = write_config(text)
        with pytest.raises(ConfigError, match=f"is not valid JSON: {problem}") as caught:
            load_config(path, ENV)
        assert str(caught.value).startswith(f"{path} is not valid JSON: ")

    def test_a_long_repeated_key_is_clipped_in_the_message(self, write_config: WriteConfig) -> None:
        key = "k" * 5000
        path = write_config(f'{{"{key}": 1, "{key}": 2}}')
        with pytest.raises(ConfigError) as caught:
            load_config(path, ENV)
        assert str(caught.value).endswith("…")
        assert len(str(caught.value)) < len(str(path)) + 300

    @pytest.mark.parametrize(
        ("content", "problem"),
        [
            ("{not json", "not valid JSON"),
            ("", "not valid JSON"),
            ("[1, 2]", "must hold a JSON object, not list"),
            ('"text"', "must hold a JSON object, not str"),
            ("null", "must hold a JSON object, not NoneType"),
            ("[" * 100_000, "not valid JSON"),
        ],
    )
    def test_text_that_is_not_a_config_object(
        self, write_config: WriteConfig, content: str, problem: str
    ) -> None:
        with pytest.raises(ConfigError, match=problem):
            load_config(write_config(content), ENV)

    def test_a_folder_in_place_of_the_file(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError, match="cannot read"):
            load_config(tmp_path, ENV)

    def test_a_file_that_is_not_text(self, tmp_path: Path) -> None:
        path = tmp_path / "config.json"
        path.write_bytes(b"\xff\xfe\x00")
        with pytest.raises(ConfigError, match="cannot read"):
            load_config(path, ENV)

    def test_a_file_over_the_size_limit_is_refused_like_an_unreadable_one(
        self, sparse_config: SparseConfig
    ) -> None:
        path = sparse_config(MAX_JSON_BYTES + 1)

        with pytest.raises(ConfigError) as caught:
            load_config(path, ENV)

        assert str(caught.value).startswith(f"cannot read {path}: ")
        assert f"larger than {MAX_JSON_BYTES} bytes" in str(caught.value)

    def test_a_file_of_exactly_the_size_limit_is_still_read(
        self, sparse_config: SparseConfig
    ) -> None:
        with pytest.raises(ConfigError, match="not valid JSON"):
            load_config(sparse_config(MAX_JSON_BYTES), ENV)


class TestDecodedObjects:
    SOURCE = Path("/x/config.json")

    def test_an_object_is_judged_like_the_file_it_came_from(
        self, write_config: WriteConfig
    ) -> None:
        document = {"render_roots": ["/mnt/render"], "backup_max_age_minutes": 10}
        assert parse_config(document, self.SOURCE, ENV) == load_config(write_config(document), ENV)

    @pytest.mark.parametrize(
        ("minutes", "problem"),
        [(10**400, "at most 1440"), (-(10**400), "must be above 0")],
        ids=["huge", "huge-negative"],
    )
    def test_an_integer_too_large_for_a_float_is_out_of_range(
        self, minutes: int, problem: str
    ) -> None:
        # These once escaped as OverflowError from math.isfinite; a file can no longer carry them.
        with pytest.raises(ConfigError, match=problem):
            parse_config({"backup_max_age_minutes": minutes}, self.SOURCE, ENV)

    def test_a_bad_value_names_the_file_it_is_meant_for(self) -> None:
        with pytest.raises(ConfigError, match=r"/x/config\.json: render_roots") as caught:
            parse_config({"render_roots": "/mnt/render"}, self.SOURCE, ENV)
        assert "must be a list" in str(caught.value)

    def test_the_process_environment_is_the_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HOME", "/from/the/process")
        config = parse_config({"render_roots": ["~/out"]}, self.SOURCE)
        assert config.render_roots == (Path("/from/the/process/out"),)

    def test_text_becomes_its_object(self) -> None:
        assert decode_config('{"render_roots": []}', self.SOURCE) == {"render_roots": []}

    @pytest.mark.parametrize(
        ("text", "problem"),
        [
            ("{nope", r"/x/config\.json is not valid JSON"),
            ("[1]", r"/x/config\.json must hold a JSON object, not list"),
        ],
    )
    def test_text_that_is_not_an_object_is_refused_by_name(self, text: str, problem: str) -> None:
        with pytest.raises(ConfigError, match=problem):
            decode_config(text, self.SOURCE)


class TestRunIsolation:
    """The autouse fixture of the suite: no test may reach the real home folder."""

    def test_a_test_that_asks_for_nothing_is_isolated_too(self) -> None:
        assert Path.home() != Path(pwd.getpwuid(os.getuid()).pw_dir)

    def test_the_home_folder_is_the_one_the_fixture_made(self, isolated_home: Path) -> None:
        assert Path.home() == isolated_home

    def test_the_defaults_land_inside_it(self, isolated_home: Path) -> None:
        assert load_config().backup_dir == isolated_home / "ResolveBackups"
        assert config_path() == isolated_home / ".config" / "davinci-resolve" / "config.json"

    def test_no_xdg_variable_points_away_from_it(self) -> None:
        for variable in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
            assert variable not in os.environ
