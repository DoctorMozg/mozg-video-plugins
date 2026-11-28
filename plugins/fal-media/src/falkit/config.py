"""Where the plugin keeps its files, the guard thresholds, and the reader of its manifest."""

from __future__ import annotations

import logging
import os
import pwd
from collections.abc import Mapping
from pathlib import Path

from falkit.errors import FalError
from falkit.strict_json import read_json_file
from falkit.text import quoted

LOG = logging.getLogger(__name__)

PLUGIN_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = PLUGIN_ROOT / ".claude-plugin" / "plugin.json"
MODELS_PATH = PLUGIN_ROOT / "data" / "models.json"
TOOLS_PATH = PLUGIN_ROOT / "data" / "tools.json"
JOURNAL_TAGS_PATH = PLUGIN_ROOT / "data" / "journal_tags.json"
JUDGE_QUESTIONS_PATH = PLUGIN_ROOT / "data" / "judge_questions.json"
FAILURE_REGISTRY_PATH = PLUGIN_ROOT / "data" / "failure_registry.json"
MOTION_SCAN_PATH = PLUGIN_ROOT / "data" / "motion_scan.json"
TRIM_WINDOW_PATH = PLUGIN_ROOT / "data" / "trim_window.json"
CUTIN_LIMITS_PATH = PLUGIN_ROOT / "data" / "cutin_limits.json"
COLOUR_CHECK_PATH = PLUGIN_ROOT / "data" / "colour_check.json"
SCHEMAS_DIR = PLUGIN_ROOT / "data" / "schemas"

# Vendors change prices without notice, so a price fact older than this is shown with a warning.
STALE_AFTER_DAYS = 90
# The vendor's own figures are approximations; the margin keeps a reservation above the charge.
WORST_CASE_MARGIN = 1.05

HOME_VARIABLE = "FAL_MEDIA_HOME"
# Where the hooks leave word of the data folder they write; a place the user's own HOME cannot move,
# so a command run under another HOME still finds it. The variable exists for tests.
LOGIN_HOME_VARIABLE = "FAL_MEDIA_LOGIN_HOME"
HOOK_HOME_NAME = "fal-media-hook-home.json"
# Beside it, one file for each Claude Code session whose shell pinned a folder for the CLI, so the
# hooks of that session write the folder the CLI reads.
CLI_HOME_DIR = "fal-media-cli-home"
CLI_HOME_KEEP_DAYS = 30
SESSION_VARIABLE = "CLAUDE_CODE_SESSION_ID"
LEDGER_NAME = "ledger.jsonl"
LOCK_NAME = "ledger.lock"
# The folded state of the ledger's first rows; deleting it only costs one whole replay.
CHECKPOINT_NAME = "ledger.checkpoint"
# What went up to fal: a file and a lock of their own, so the ledger never waits on an upload.
UPLOADS_NAME = "uploads.jsonl"
UPLOADS_LOCK_NAME = "uploads.lock"
# What was sent, what came back and what was said of it, across all films: prompts in plain text,
# so the file is private to the user and stays on this machine.
JOURNAL_NAME = "journal.jsonl"
JOURNAL_LOCK_NAME = "journal.lock"
HOOK_LOG_NAME = "hook.log"
# A reservation that no reply has followed by then may belong to a submit that did go out.
RESERVATION_TTL_SECONDS = 180.0
# A yes given in the chat covers one identical call for this long; plugin decision, 2026-11-20.
APPROVAL_TTL_SECONDS = 1800.0
# A hook's ask ran unseen in auto mode (2 calls, 2026-11-19 and -20); bypass skips prompts by name.
UNHEARD_ASK_MODES = frozenset({"auto", "bypassPermissions"})
# Failures of the kinds that mean the sign-in or the account is in trouble, in a row, stop spending.
BREAKER_STRIKES = 3
DEFAULT_CONFIRM_ABOVE_USD = 5.0
# Chosen in the plugin design, 2026-10-18; the vendor suggests base64 only below 1 MB, and a larger
# inline upload fills the model's context, so `falkit upload` takes it instead.
INLINE_UPLOAD_LIMIT_CHARS = 100_000
# A hook has 10 s in all, so waiting for the ledger may take at most half of that.
LOCK_TIMEOUT_SECONDS = 5.0
# Claude Code gives all SessionEnd hooks 1.5 s, and a plugin cannot raise it, so the wait is short.
SESSION_END_LOCK_SECONDS = 0.75
# The journal is evidence and not the guard: a hook gives it a second, then the call goes on.
JOURNAL_HOOK_LOCK_SECONDS = 1.0

# Where a download may come from: plugin design, 2026-10-18; an earlier reel build allows the same.
# A domain stands for itself and its subdomains; the bucket host only for the path of fal's bucket.
DOWNLOAD_DOMAINS = ("fal.media", "fal.ai")
DOWNLOAD_BUCKET_HOST = "storage.googleapis.com"
DOWNLOAD_BUCKET_PATH = "/falserverless/"
# Chosen 2026-10-24: a CDN answers a link with one hop at most, and every hop is checked again.
# The pin script's fetch of a schema document follows the same limit.
MAX_REDIRECTS = 3
# A valve against a runaway stream, not a measured limit; an earlier reel build allows 100 MiB.
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
# The disk is nearly full: a download starts only if it leaves this much free.
FREE_SPACE_MARGIN_BYTES = 1024 * 1024 * 1024
# What a download of unknown length is assumed to need when the free space is checked.
UNKNOWN_SIZE_BYTES = 256 * 1024 * 1024
HTTP_TIMEOUT_SECONDS = 30.0
# The whole body must arrive in this time, so a server that trickles bytes cannot hold a run.
DOWNLOAD_DEADLINE_SECONDS = 900.0
PROBE_TIMEOUT_SECONDS = 30.0
FRAME_TIMEOUT_SECONDS = 60.0
# Chosen 2026-11-02: a 12 s take of 1080p H.264 is decoded and shrunk in under 2 s, so three
# minutes leaves room for a slower machine or a 4K take; the length limit keeps a long file out.
SCAN_TIMEOUT_SECONDS = 180.0
SCAN_MAX_SECONDS = 120.0
# Chosen 2026-10-28, not measured on long sources: a tail seeks to the end of a file and a copy
# moves bytes without decoding them, so two minutes is far more than either takes.
CUT_TIMEOUT_SECONDS = 120.0
# Chosen 2026-10-24, not measured on fal output: a container is a few frames off the length asked
# for, and the frame rate of an NTSC clip is 23.976 where the plan says 24.
DURATION_TOLERANCE_SECONDS = 0.5
DURATION_TOLERANCE_RATIO = 0.03
FPS_TOLERANCE_RATIO = 0.01
# What upload_file accepts for a local file: "up to 90 MB" (fal MCP docs, read 2026-10-24).
UPLOAD_MAX_BYTES = 90_000_000
# Enough hex digits to tell two files apart in a message; the JSON and the ledger keep all of them.
SHA_SHOWN = 12

# Answers of get_pricing and get_model_schema that the Post hook keeps, a folder beside the ledger.
SEEN_NAME = "seen"
# Chosen 2026-10-25: pinned OpenAPI documents are 12 to 33 KB, so a body four times the largest
# is still a schema, and a larger one is a runaway that is kept as a clipped note.
SEEN_MAX_BODY_BYTES = 128 * 1024
# Newest answers kept for each endpoint and tool; the answers that are not bodies have their own
# count, so a run of throttled answers cannot push out the last good one.
SEEN_KEEP_BODIES = 8
SEEN_KEEP_RAW = 3
# Plugin design, 2026-10-18: a live price this far above the bundled one makes the guard ask.
LIVE_PRICE_ASK_PERCENT = 5.0


def data_home(env: Mapping[str, str] | None = None) -> Path:
    """The folder of the ledger; hooks and commands both ask here, so they never disagree."""
    source = os.environ if env is None else env
    explicit = source.get(HOME_VARIABLE, "").strip()
    if explicit:
        # A relative path would point to different folders for the hook and for the shell.
        if not os.path.isabs(explicit):
            raise FalError(f"{HOME_VARIABLE} must be an absolute path, got {quoted(explicit)}")
        return Path(explicit)
    shared = source.get("XDG_DATA_HOME", "").strip()
    # The XDG rules say a relative value is invalid and must be ignored.
    base = Path(shared) if os.path.isabs(shared) else _user_home(source) / ".local" / "share"
    return base / "mozg-video" / "fal-media"


def hook_home_record(env: Mapping[str, str] | None = None) -> Path:
    """The file where the hooks record their data folder, found from the account, not from HOME."""
    source = os.environ if env is None else env
    explicit = source.get(LOGIN_HOME_VARIABLE, "").strip()
    if explicit:
        if not os.path.isabs(explicit):
            raise FalError(
                f"{LOGIN_HOME_VARIABLE} must be an absolute path, got {quoted(explicit)}"
            )
        base = Path(explicit)
    else:
        try:
            base = Path(pwd.getpwuid(os.getuid()).pw_dir)
        except KeyError as error:
            raise FalError(f"user id {os.getuid()} has no account home folder") from error
    return base / ".local" / "share" / "mozg-video" / HOOK_HOME_NAME


def seen_home(env: Mapping[str, str] | None = None) -> Path:
    """The folder of the saved fal answers; hooks and commands both ask here, as for the ledger."""
    return data_home(env) / SEEN_NAME


def _user_home(source: Mapping[str, str]) -> Path:
    configured = source.get("HOME", "").strip()
    if os.path.isabs(configured):
        return Path(configured)
    try:
        return Path.home()
    except RuntimeError as error:
        LOG.warning("no home folder can be found: %s", error)
        raise FalError(
            f"no home folder can be found; set {HOME_VARIABLE} to an absolute path"
        ) from error


def plugin_version(manifest: Path = MANIFEST_PATH) -> str:
    """The version string of the plugin manifest; plugin.json is the only place it is written."""
    document = read_json_file(manifest, "plugin manifest")
    version = document.get("version") if isinstance(document, Mapping) else None
    if not isinstance(version, str) or not version.strip():
        LOG.warning("%s carries no usable version", manifest)
        raise FalError(f"the plugin manifest {manifest} has no version")
    return version
