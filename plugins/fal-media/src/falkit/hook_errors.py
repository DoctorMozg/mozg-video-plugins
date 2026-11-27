"""Sorts the text of a failed fal call into the error kinds of the ledger, with secrets removed."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from falkit.flagged import Flagged
from falkit.ledger_events import REFUSAL_KINDS, ErrorKind
from falkit.text import clipped, one_line

MAX_MESSAGE = 240
MASK = "***"

# Error types as the Errors page of the fal docs lists them (read 2026-10-24). That the MCP
# server hands them on unchanged is UNTESTED.
_VALIDATION_TYPES = (
    "value_error",
    "input_value_error",
    "missing",
    "image_too_small",
    "image_too_large",
    "image_load_error",
    "file_download_error",
    "face_detection_error",
    "file_too_large",
    "greater_than",
    "greater_than_equal",
    "less_than",
    "less_than_equal",
    "multiple_of",
    "sequence_too_short",
    "sequence_too_long",
    "one_of",
    "feature_not_supported",
    "invalid_archive",
    "archive_file_count_below_minimum",
    "archive_file_count_exceeds_maximum",
    "audio_duration_too_long",
    "audio_duration_too_short",
    "unsupported_audio_format",
    "unsupported_image_format",
    "unsupported_video_format",
    "video_duration_too_long",
    "video_duration_too_short",
    "bad_request",
)
_SERVER_TYPES = (
    "internal_server_error",
    "downstream_service_error",
    "downstream_service_unavailable",
    "internal_error",
    "runner_scheduling_failure",
    "runner_disconnected",
    "runner_connection_refused",
    "runner_connection_error",
    "runner_incomplete_response",
    "runner_server_error",
)
# A dropped client leaves a job that may still run, so it counts with the timeouts.
_TIMEOUT_TYPES = (
    "generation_timeout",
    "request_timeout",
    "startup_timeout",
    "runner_connection_timeout",
    "client_disconnected",
    "client_cancelled",
)


def _types(*names: str) -> str:
    """Whole identifiers only, so `greater_than` is not found inside `greater_than_equal`."""
    return rf"(?<![a-z0-9_])(?:{'|'.join(names)})(?![a-z0-9_])"


def _codes(*numbers: str) -> str:
    """Status codes standing alone, not parts of an id, a version or a longer number."""
    return rf"(?<![\w-])(?<!\d\.)(?:{'|'.join(numbers)})(?![\w-])(?!\.\d)"


def _rule(kind: ErrorKind, *patterns: str) -> tuple[ErrorKind, re.Pattern[str]]:
    return kind, re.compile("|".join(patterns), re.IGNORECASE)


# The first rule that matches decides, so the specific words come before the general ones.
# 429 is the common HTTP meaning; that fal answers a busy account with it is UNTESTED.
_RULES: Final = (
    # Measured on nano-banana-pro/edit: the model's own filter, under fal's content_policy type.
    _rule("model_moderated", r"\bthe model's safety system declined\b"),
    _rule("content_policy", _types("content_policy_violation")),
    _rule("model_moderated", _types("model_moderated")),
    _rule("no_media_generated", _types("no_media_generated")),
    _rule("lock", r"\blocked\b", r"\binsufficient\b", r"\bexhausted balance\b"),
    _rule("auth", _codes("401", "403"), r"\bunauthori[sz]ed\b", r"\bforbidden\b", r"\bauthenticat"),
    _rule("timeout", _types(*_TIMEOUT_TYPES), r"\btime[sd]? ?out\b", r"\bdeadline exceeded\b"),
    _rule("timeout", _codes("504", "499")),
    _rule(
        "server",
        _types(*_SERVER_TYPES),
        _codes("500", "502", "503", "429"),
        r"\binternal server error\b",
        r"\bbad gateway\b",
        r"\bservice unavailable\b",
        r"\btoo many requests\b",
        r"\brate limit",
    ),
    _rule(
        "validation",
        _types(*_VALIDATION_TYPES),
        _codes("400", "404", "422"),
        r"\bvalidation\b",
        r"\bunprocessable\b",
        r"\bnot found\b",
    ),
)

# Applied in this order: a url loses its query before the key rules look at the line.
_SECRETS: Final = (
    (re.compile(r"(https?://)(?:[^/\s@]*@)?([^\s?]*)(?:\?\S*)?", re.IGNORECASE), r"\1\2"),
    (
        re.compile(
            r"\b((?:fal[_-]?)?key|bearer|token|authorization|api[_-]?key|secret|password)\b"
            # Bearer is a label too, but after `Authorization:` it would pass for the value
            # of that label and leave the token behind it showing.
            r"(\W{0,3})(bearer )?[\w.:/+=-]{6,}",
            re.IGNORECASE,
        ),
        rf"\1\2\3{MASK}",
    ),
    # Starts only at the beginning of a run of hex digits and dashes, or each start rescans it.
    (re.compile(r"(?<![0-9a-f-])[0-9a-f-]{8,}:[\w-]{16,}", re.IGNORECASE), MASK),
    # A request id is a uuid and not a secret; any other long run of id characters might be.
    (
        re.compile(
            r"\b(?![0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b)[\w-]{32,}",
            re.IGNORECASE,
        ),
        MASK,
    ),
)


@dataclass(frozen=True)
class Failure:
    """What the ledger keeps of an error: its kind, a one-line text, the input a refusal flagged."""

    kind: ErrorKind
    message: str
    flagged: Flagged | None = None

    @property
    def refused(self) -> bool:
        return self.kind in REFUSAL_KINDS


def classify(text: str) -> ErrorKind:
    """The kind of an error text; anything the rules do not know is `unclassified`."""
    for kind, pattern in _RULES:
        if pattern.search(text):
            return kind
    return "unclassified"


def redacted(text: str, limit: int = MAX_MESSAGE) -> str:
    """One line with url queries, keys and long tokens masked, cut to a length a row can carry."""
    line = one_line(text)
    for pattern, replacement in _SECRETS:
        line = pattern.sub(replacement, line)
    return clipped(line, limit)


def describe(text: str, flagged: Flagged | None = None) -> Failure:
    """The failure an error text tells of; `flagged` is kept only when the text is a refusal."""
    kind = classify(text)
    return Failure(kind, redacted(text), flagged if kind in REFUSAL_KINDS else None)
