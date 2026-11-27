"""The answer of a blind viewer: one JSON object per arm, part and run, held to its shape."""

from __future__ import annotations

import logging
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dramakit.errors import DramaError
from dramakit.jsondata import as_list, as_object
from dramakit.strict_json import StrictJsonError, loads_strict
from dramakit.textfile import decode_utf8, read_capped
from dramakit.validate import is_number, is_whole

LOG = logging.getLogger(__name__)

ARMS: Final = ("narration", "full", "control")
PARTS: Final = ("open", "probes")
MAX_ANSWER_BYTES: Final = 256 * 1024
_WHAT = "the viewer answer"
_EVIDENCE: Final = ("quote", "time_s", "frame_s")


class AnswerError(DramaError):
    """A viewer answer cannot be read or breaks the shape of its arm and part."""


class AnswerIdError(AnswerError):
    """The answer holds an id the part does not ask, repeats one, or skips one."""


class EvidenceError(AnswerError):
    """An answer cites no evidence, cites what its arm cannot hold, or a cannot_tell cites any."""


@dataclass(frozen=True)
class ViewerReply:
    id: str
    answer: str | None
    cannot_tell: bool
    time_s: float | None
    quote: str | None
    frame_s: float | None


@dataclass(frozen=True)
class ViewerAnswer:
    arm: str
    run: int
    part: str
    answers: tuple[ViewerReply, ...]


def load_answer(
    path: Path, expected_arm: str, expected_part: str, probe_ids: Collection[str]
) -> ViewerAnswer:
    """Reads a viewer answer saved by the orchestrator and checks it against its arm and part.

    `probe_ids` are the ids the part asks (the O ids for `open`); each must be answered once.
    The reply may sit in prose or a code fence; only the first `{` to the last `}` is read.
    """
    if expected_arm not in ARMS:
        raise ValueError(f"expected_arm must be one of {list(ARMS)}, got {expected_arm!r}")
    if expected_part not in PARTS:
        raise ValueError(f"expected_part must be one of {list(PARTS)}, got {expected_part!r}")
    if not probe_ids:
        raise ValueError("probe_ids must name at least one question")
    try:
        body = _read_object(path)
        fields = as_object(body, _WHAT, ("arm", "run", "part", "answers"))
        arm, part, run = fields["arm"], fields["part"], fields["run"]
        if arm != expected_arm or part != expected_part:
            raise AnswerError(
                f"{path}: it is the {arm!r} arm, part {part!r}; "
                f"expected the {expected_arm!r} arm, part {expected_part!r}"
            )
        if not is_whole(run) or run < 1:
            raise AnswerError(f"{path}: run must be a whole number, 1 or more, got {run!r}")
        replies = tuple(
            _reply(item, expected_arm, path) for item in as_list(fields["answers"], "answers")
        )
    except (StrictJsonError, ValueError, OSError) as error:
        if isinstance(error, AnswerError):
            raise
        raise AnswerError(f"{path}: {error}") from error
    _check_ids(path, [each.id for each in replies], probe_ids)
    return ViewerAnswer(expected_arm, run, expected_part, replies)


def _read_object(path: Path) -> object:
    data = read_capped(path, _WHAT, MAX_ANSWER_BYTES, StrictJsonError)
    text = decode_utf8(data, _WHAT, path, StrictJsonError)
    start, end = text.find("{"), text.rfind("}")
    if not 0 <= start < end:
        raise AnswerError(f"{path} holds no JSON object between a first {{ and a last }}")
    return loads_strict(text[start : end + 1])


def _check_ids(path: Path, given: list[str], asked: Collection[str]) -> None:
    repeated = sorted({each for each in given if given.count(each) > 1})
    if repeated:
        raise AnswerIdError(f"{path}: the ids {repeated} are answered more than once")
    unknown = sorted(set(given) - set(asked))
    if unknown:
        raise AnswerIdError(f"{path}: the ids {unknown} are not asked in this part")
    missing = sorted(set(asked) - set(given))
    if missing:
        raise AnswerIdError(f"{path}: the ids {missing} are skipped; answer each or cannot_tell")


def _reply(item: object, arm: str, path: Path) -> ViewerReply:
    fields = as_object(item, "an answer", ("id", "answer", "cannot_tell", *_EVIDENCE))
    ident, cannot_tell = fields["id"], fields["cannot_tell"]
    if not isinstance(ident, str) or not ident:
        raise AnswerError(f"{path}: an answer needs a text id, got {ident!r}")
    if not isinstance(cannot_tell, bool):
        raise AnswerError(f"{path}: {ident}: cannot_tell must be true or false")
    text, quote = fields["answer"], fields["quote"]
    cited = [name for name in ("answer", *_EVIDENCE) if fields[name] is not None]
    if cannot_tell:
        if cited:
            raise EvidenceError(f"{path}: {ident} is cannot_tell, so {cited} must be null")
        return ViewerReply(ident, None, True, None, None, None)
    if not isinstance(text, str) or not text.strip():
        raise AnswerError(f"{path}: {ident} gives no answer and is not cannot_tell")
    if quote is not None and (not isinstance(quote, str) or not quote.strip()):
        raise EvidenceError(f"{path}: {ident}: quote must be text or null")
    time_s = _seconds(path, ident, "time_s", fields["time_s"])
    frame_s = _seconds(path, ident, "frame_s", fields["frame_s"])
    _check_evidence(path, ident, arm, quote, time_s, frame_s)
    return ViewerReply(ident, text, False, time_s, quote, frame_s)


def _seconds(path: Path, ident: str, name: str, value: object) -> float | None:
    if value is None:
        return None
    if not is_number(value) or value < 0:
        raise EvidenceError(f"{path}: {ident}: {name} must be a number, 0 or more, or null")
    return float(value)


def _check_evidence(
    path: Path, ident: str, arm: str, quote: str | None, time_s: float | None, frame_s: float | None
) -> None:
    if arm == "control":
        if quote is not None or time_s is not None or frame_s is not None:
            raise EvidenceError(
                f"{path}: {ident}: the control arm has no film, so quote, time_s and frame_s "
                "must be null; answer from the question alone or cannot_tell"
            )
        return
    if (quote is None) != (time_s is None):
        raise EvidenceError(f"{path}: {ident}: a quote and its time_s come together")
    if frame_s is not None and arm != "full":
        raise EvidenceError(f"{path}: {ident}: only the full arm has frames, got frame_s")
    if quote is None and frame_s is None:
        raise EvidenceError(
            f"{path}: {ident}: an answer cites a quote with time_s"
            + (", or a frame_s" if arm == "full" else "")
            + "; without evidence it is cannot_tell"
        )
