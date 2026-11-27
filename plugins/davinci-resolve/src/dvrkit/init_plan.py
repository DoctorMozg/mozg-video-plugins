"""What dvr-init proposes: the guard's render folders and the permission rules of the plugin."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from dvrkit.guard_config import ConfigError, GuardConfig, config_path, home_folder, parse_config
from dvrkit.guard_rules import inside
from dvrkit.init_detect import volumes_of
from dvrkit.init_files import SettingsError, append_missing, dump_object, load_object
from dvrkit.init_items import Item, Plan, State
from dvrkit.init_sources import InitSources

logger = logging.getLogger(__name__)

SCOPES = ("local", "project", "user")

# Backups, recovery and dvr-init apply are left out on purpose: each one changes something.
READ_COMMANDS = (
    "dvr-doctor status",
    "dvr-doctor preflight",
    "dvr-doctor probe-build",
    "dvr-doctor watch",
    "dvr-init detect",
    "ffprobe",
)

_TITLE = "Read-only checks run without a prompt"
_NO_ROOTS = "no render folder was chosen, so the config stays as it is"
_ALLOWED_ALREADY = "every chosen folder is allowed already"
_RULES_IN_PLACE = "every rule is in place already"


def allow_rules() -> list[str]:
    return [f"Bash({command} *)" for command in READ_COMMANDS]


@dataclass(frozen=True)
class _Target:
    """The file one item is about; builds the item for each way the plan can turn out."""

    id: str
    title: str
    path: Path

    def blocked(self, note: str) -> Item:
        logger.warning("%s is blocked: %s", self.id, note)
        return Item(self.id, self.title, self.path, State.BLOCKED, note=note)

    def same(self, text: str | None, note: str) -> Item:
        return Item(self.id, self.title, self.path, State.SAME, text, text, note)

    def change(self, before: str | None, after: str) -> Item:
        state = State.CREATE if before is None else State.UPDATE
        return Item(self.id, self.title, self.path, state, before, after)


class Planner:
    """Reads the files dvr-init may change and proposes the text each one should hold."""

    def __init__(self, sources: InitSources) -> None:
        self._sources = sources

    def plan(self, scope: str, render_roots: Sequence[str] = ()) -> Plan:
        """The proposals for one scope; nothing is written."""
        if scope not in SCOPES:
            raise ValueError(f"scope must be one of {', '.join(SCOPES)}, got {scope!r}")
        if isinstance(render_roots, str):
            raise ValueError(f"render_roots must be a list of folders, not {render_roots!r}")
        items = (self._config(render_roots), self._permissions(scope))
        plan = Plan(scope, self._sources.project_dir, items)
        logger.info("planned scope %s: %s", scope, plan.summary())
        return plan

    def _config(self, requested: Sequence[str]) -> Item:
        target = _Target(
            "config", "Render folders the guard allows", config_path(self._sources.env)
        )
        try:
            text = self._read(target.path)
            raw = load_object(text, target.path)
            allowed = self._guard_config(raw, target.path).render_roots
            wanted = self._guard_config({"render_roots": list(requested)}, target.path).render_roots
            new = _not_allowed(wanted, allowed)
            if not new:
                return target.same(text, _ALLOWED_ALREADY if requested else _NO_ROOTS)
            self._require_volumes(new)
            merged = append_missing(
                raw, ("render_roots",), [str(root) for root in new], target.path
            )
            # What is written must load again; a config the guard rejects denies every call.
            self._guard_config(merged, target.path)
        except SettingsError as error:
            return target.blocked(str(error))
        return target.change(text, dump_object(merged))

    def _permissions(self, scope: str) -> Item:
        target = _Target("permissions", _TITLE, self._settings_file(scope))
        try:
            text = self._read(target.path)
            data = load_object(text, target.path)
            merged = append_missing(data, ("permissions", "allow"), allow_rules(), target.path)
        except SettingsError as error:
            return target.blocked(str(error))
        if merged == data:
            return target.same(text, _RULES_IN_PLACE)
        return target.change(text, dump_object(merged))

    def _settings_file(self, scope: str) -> Path:
        if scope == "user":
            return home_folder(self._sources.env) / ".claude" / "settings.json"
        name = "settings.local.json" if scope == "local" else "settings.json"
        return self._sources.project_dir / ".claude" / name

    def _read(self, path: Path) -> str | None:
        try:
            return self._sources.read(path)
        except (OSError, UnicodeDecodeError) as error:
            raise SettingsError(f"cannot read {path}: {error}") from error

    def _guard_config(self, raw: Mapping[str, object], path: Path) -> GuardConfig:
        try:
            return parse_config(raw, path, self._sources.env)
        except ConfigError as error:
            raise SettingsError(str(error)) from error

    def _require_volumes(self, roots: Sequence[Path]) -> None:
        """Resolve opens a blocking dialog for a render folder outside its Media Storage."""
        volumes = volumes_of(self._sources.doctor.visit())
        logger.debug("Media Storage volumes: %s", volumes)
        if not volumes:
            raise SettingsError(
                "Media Storage volumes are unknown: Resolve gave none, so the render folders "
                "cannot be checked; start Resolve and plan again"
            )
        mounted = [Path(volume) for volume in volumes]
        outside = [str(root) for root in roots if not inside(str(root), mounted)]
        if outside:
            raise SettingsError(
                f"render folder outside Resolve's Media Storage volumes ({', '.join(volumes)}): "
                f"{', '.join(outside)}; a render there opens a blocking dialog"
            )


def _not_allowed(wanted: Sequence[Path], allowed: Sequence[Path]) -> list[Path]:
    """The wanted folders the guard would not allow yet; each one counts for those after it."""
    added: list[Path] = []
    for root in wanted:
        if not inside(str(root), [*allowed, *added]):
            added.append(root)
    return added
