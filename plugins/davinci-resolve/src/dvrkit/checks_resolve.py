"""Judgements about Resolve and the guard's settings: scripting, project, config, backups."""

from __future__ import annotations

from pathlib import Path

from dvrkit.backup_gate import BackupStatus, describe_age
from dvrkit.build_probe import classify
from dvrkit.guard_config import GuardConfig
from dvrkit.readings import Reading, ResolveFacts, Silent, Unread
from dvrkit.report import Check, Level
from dvrkit.session import UNTITLED
from dvrkit.traps import Trap, is_build_number

NEEDS_RESOLVE = "needs Resolve to answer"
NEEDS_CONFIG = "needs a readable config"


def judge_scripting(facts: Reading[ResolveFacts], dialog_open: bool) -> Check:
    if dialog_open:
        return Check(
            "scripting", Level.SKIP, "not tried: a blocking dialog freezes every scripting call"
        )
    if isinstance(facts, Silent):
        return Check(
            "scripting",
            Level.FAIL,
            facts.problem,
            fix="Resolve may be frozen by a dialog this check could not see: ask the user to "
            "look at its window and dismiss it; do not retry in a loop",
        )
    if isinstance(facts, Unread):
        return Check(
            "scripting",
            Level.FAIL,
            facts.problem,
            fix="check that Resolve is running and that External scripting using is not None "
            "(Preferences > System > General)",
        )
    seen = facts.value
    answer = f"{seen.product} {seen.build} answers"
    if not seen.studio:
        return Check(
            "scripting", Level.WARN, f"{answer}, but it is not Studio: the plugin targets Studio"
        )
    return Check("scripting", Level.OK, answer)


def judge_project(facts: ResolveFacts | None) -> Check:
    if facts is None:
        return Check("project", Level.SKIP, NEEDS_RESOLVE)
    if facts.project is None:
        return Check(
            "project",
            Level.WARN,
            "no project is open",
            fix="ask the user to open a saved project: sessions bind to one by name",
        )
    if facts.project == UNTITLED:
        return Check(
            "project",
            Level.WARN,
            f"{UNTITLED!r} is open: sessions refuse it, and SaveProject opens a dialog on it",
            fix="ask the user to save it under a name or open another project",
        )
    return Check("project", Level.OK, f"{facts.project!r} is open on the {facts.page} page")


def judge_build(facts: ResolveFacts | None, ledger: Reading[tuple[Trap, ...]]) -> Check:
    if facts is None:
        return Check("build", Level.SKIP, NEEDS_RESOLVE)
    if isinstance(ledger, Unread):
        return Check("build", Level.FAIL, f"the traps ledger cannot be read: {ledger.problem}")
    if not is_build_number(facts.build):
        return Check(
            "build",
            Level.WARN,
            f"Resolve reports the build {facts.build!r}, which is not a dotted number such as "
            "21.1.1.10: the ledger cannot be compared with it",
        )
    view = classify(ledger.value, facts.build)
    if view.checked_here:
        return Check(
            "build",
            Level.OK,
            f"{view.checked_here} ledger entries were checked on build {facts.build} "
            f"({len(view.gone)} gone here)",
        )
    return Check(
        "build",
        Level.WARN,
        f"no ledger entry was checked on build {facts.build} "
        f"({len(view.elsewhere)} were checked on other builds): treat the traps as hints",
        fix="run dvr-doctor probe-build to list what to verify",
    )


def judge_config(config: Reading[GuardConfig]) -> Check:
    if isinstance(config, Unread):
        return Check(
            "config",
            Level.FAIL,
            f"{config.problem}: the guard denies every call until it is repaired (rule G14)",
            fix="ask the user to repair the file named above; without a file the defaults apply",
        )
    settings = config.value
    limit = describe_age(settings.backup_max_age)
    return Check(
        "config",
        Level.OK,
        f"backups go to {settings.backup_dir} and count for {limit}; "
        f"{len(settings.render_roots)} render root(s)",
    )


def judge_render_roots(config: GuardConfig | None, facts: ResolveFacts | None) -> Check:
    if config is None:
        return Check("render-roots", Level.SKIP, NEEDS_CONFIG)
    volumes = (", ".join(facts.volumes) or "none") if facts is not None else "unknown"
    if not config.render_roots:
        return Check(
            "render-roots",
            Level.WARN,
            f"render_roots is empty: the guard denies every render folder (rule G6); "
            f"Resolve's Media Storage volumes: {volumes}",
            fix="add folders under a Media Storage volume to render_roots in the config",
        )
    if facts is None:
        return Check(
            "render-roots", Level.SKIP, "not compared with Media Storage: " + NEEDS_RESOLVE
        )
    outside = [root for root in config.render_roots if not _under_a_volume(root, facts.volumes)]
    if outside:
        listed = ", ".join(str(root) for root in outside)
        return Check(
            "render-roots",
            Level.WARN,
            f"outside every Media Storage volume ({volumes}): {listed}; Resolve opens a blocking "
            "dialog for a render folder there",
            fix="choose folders under a volume, or add the volume in Resolve's Media Storage",
        )
    return Check(
        "render-roots",
        Level.OK,
        f"{len(config.render_roots)} render root(s), all under a Media Storage volume",
    )


def _under_a_volume(root: Path, volumes: tuple[str, ...]) -> bool:
    return any(root == Path(volume) or Path(volume) in root.parents for volume in volumes)


def judge_backup(config: GuardConfig | None, status: BackupStatus | None) -> Check:
    if config is None or status is None:
        return Check("backup", Level.SKIP, NEEDS_CONFIG)
    limit = describe_age(config.backup_max_age)
    if status.newest is None:
        return Check(
            "backup",
            Level.WARN,
            f"no .drp backup in {config.backup_dir}: the guard denies a change until one "
            "exists (rule G7)",
            fix="run dvr-backup",
        )
    newest = f"{status.newest.path.name} is {describe_age(status.newest.age)} old"
    if status.fresh:
        return Check("backup", Level.OK, f"newest backup {newest} (limit {limit})")
    return Check(
        "backup",
        Level.WARN,
        f"newest backup {newest}, the limit is {limit}: the guard denies a change until a "
        "newer one exists (rule G7)",
        fix="run dvr-backup",
    )
