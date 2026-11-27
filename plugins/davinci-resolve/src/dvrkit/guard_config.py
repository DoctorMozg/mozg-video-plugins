"""Machine facts that the guard and the dvr tools share, read from one JSON file."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dvrkit.cli_io import MAX_JSON_BYTES, read_capped_text
from dvrkit.report import clipped
from dvrkit.strict_json import loads_strict

CONFIG_FOLDER = "davinci-resolve"
CONFIG_NAME = "config.json"
DEFAULT_BACKUP_FOLDER = "ResolveBackups"
DEFAULT_BACKUP_MINUTES = 30.0
# A day-old backup says little about the project as it is now.
MAX_BACKUP_MINUTES = 24 * 60.0


class ConfigError(ValueError):
    """The config file exists but cannot be used; the guard treats that as a denial (rule G14)."""


@dataclass(frozen=True)
class GuardConfig:
    """Render roots feed rule G6, the backup folder and age limit feed rule G7."""

    backup_dir: Path
    render_roots: tuple[Path, ...] = ()
    backup_max_age: float = DEFAULT_BACKUP_MINUTES * 60


def config_path(env: Mapping[str, str] | None = None) -> Path:
    """Where the config lives: under `$XDG_CONFIG_HOME`, or `~/.config` when that is unset."""
    env = os.environ if env is None else env
    configured = env.get("XDG_CONFIG_HOME", "")
    base = Path(configured) if os.path.isabs(configured) else home_folder(env) / ".config"
    return base / CONFIG_FOLDER / CONFIG_NAME


def load_config(path: Path | None = None, env: Mapping[str, str] | None = None) -> GuardConfig:
    """Read the config; a missing file gives the defaults, a broken one raises ConfigError."""
    source = path if path is not None else config_path(env)
    return parse_config(_read_object(source), source, env)


def parse_config(
    raw: Mapping[str, object], source: Path, env: Mapping[str, str] | None = None
) -> GuardConfig:
    """Check a config object that is already decoded; `source` is the file the messages name."""
    return _Fields(raw, home_folder(env), source).config()


def decode_config(text: str, source: Path) -> dict[str, object]:
    """The JSON object in a config file's text; what `loads_strict` refuses raises ConfigError."""
    try:
        data = loads_strict(text)
    except ValueError as error:
        raise ConfigError(f"{source} is not valid JSON: {clipped(str(error))}") from error
    if not isinstance(data, dict):
        raise ConfigError(f"{source} must hold a JSON object, not {type(data).__name__}")
    return data


def home_folder(env: Mapping[str, str] | None = None) -> Path:
    """`$HOME` when it is an absolute path, else the account's home folder."""
    home = (os.environ if env is None else env).get("HOME", "")
    return Path(home) if os.path.isabs(home) else Path.home()


def _read_object(source: Path) -> Mapping[str, object]:
    try:
        # A config is a few lines, so one over the shared limit is refused like an unreadable one.
        text = read_capped_text(source, MAX_JSON_BYTES)
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(f"cannot read {source}: {error}") from error
    return decode_config(text, source)


class _Fields:
    """Checks the keys of one config object; unknown keys belong to the tools and are ignored."""

    def __init__(self, raw: Mapping[str, object], home: Path, source: Path) -> None:
        self._raw = raw
        self._home = home
        self._source = source

    def config(self) -> GuardConfig:
        return GuardConfig(
            backup_dir=self._path_or("backup_dir", self._home / DEFAULT_BACKUP_FOLDER),
            render_roots=self._roots(),
            backup_max_age=self._minutes() * 60,
        )

    def _fail(self, key: str, problem: str) -> ConfigError:
        return ConfigError(f"{self._source}: {key} {problem}")

    def _path_or(self, key: str, default: Path) -> Path:
        value = self._raw.get(key)
        return default if value is None else self._path(key, value)

    def _roots(self) -> tuple[Path, ...]:
        value = self._raw.get("render_roots", [])
        if not isinstance(value, list):
            raise self._fail("render_roots", "must be a list of folder paths")
        roots = (self._path(f"render_roots[{i}]", item) for i, item in enumerate(value))
        return tuple(dict.fromkeys(roots))

    def _minutes(self) -> float:
        key = "backup_max_age_minutes"
        value = self._raw.get(key, DEFAULT_BACKUP_MINUTES)
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise self._fail(key, f"must be a number of minutes, got {value!r}")
        # NaN and the infinities fail this range test too, and isfinite raises on an int past 1e308.
        if not 0 < value <= MAX_BACKUP_MINUTES:
            raise self._fail(
                key, f"must be above 0 and at most {MAX_BACKUP_MINUTES:g}, got {value}"
            )
        return float(value)

    def _path(self, key: str, value: object) -> Path:
        if not isinstance(value, str) or not value.strip():
            raise self._fail(key, "must be a non-empty string")
        if value == "~":
            path = self._home
        elif value.startswith("~/"):
            path = self._home / value[2:]
        else:
            path = Path(value)
        if not path.is_absolute():
            raise self._fail(key, f"must be an absolute path (a leading ~/ is fine), got {value!r}")
        normal = Path(os.path.normpath(path))
        if normal == Path(normal.anchor):
            raise self._fail(key, "must not be the root of the file system")
        return normal
