"""Why probes: the sheet that asks for them, and the lint that merges the answer into the key."""

from __future__ import annotations

import logging
from pathlib import Path

from dramakit.atomic_write import write_text_atomically
from dramakit.errors import DramaError
from dramakit.package import Beat, Package
from dramakit.review_files import make_folder
from dramakit.strict_json import StrictJsonError, loads_strict
from dramakit.textfile import decode_utf8, read_capped
from dramakit.viewer_key import KeyBuilder

LOG = logging.getLogger(__name__)

SHEET_NAME = "why_sheet.md"
MAX_WHY_BYTES = 256 * 1024
_WHAT = "the why probes"

_BRIEF = """\
## How to write why probes

A why probe asks for a reason the film itself gives or shows: a motive, a cause, the payoff of
a plant. A viewer who sees the film should be able to answer it from the film alone.

- Write one or two for each beat that plants something, pays something off or turns the story,
  and none for a beat that only sets a scene. At most {limit} in all.
- The question starts with "Why" or "How come" and asks about one beat. It names no cause.
- The answer is one sentence, the reason as the film gives it. The question must not hold
  content words of its answer (case, punctuation, plurals and short function words aside), or
  the probe is refused; word the question around the effect, not the cause.
- Do not repeat a question of the list above. Use beat ids from the table as written.
- Reply with one JSON object and nothing around it:

```json
{{"why": [{{"question": "Why ...?", "answer": "...", "beat_id": "b2"}}]}}
```
"""


def _beat_row(beat: Beat) -> str:
    cells = [
        beat.id,
        beat.function or "",
        beat.state_change or "",
        "; ".join(beat.plants),
        ", ".join(beat.pays_off),
        "" if beat.carried_by is None else str(beat.carried_by),
    ]
    return "| " + " | ".join(cells) + " |"


def ask_sheet_text(package: Package, builder: KeyBuilder) -> str:
    """The markdown sheet: the beats, the questions already asked and the brief for why probes."""
    lines = [
        f"# Why probes for {package.package_id}",
        "",
        "## Beats",
        "",
        "| id | function | state_change | plants | pays_off | carried_by |",
        "| --- | --- | --- | --- | --- | --- |",
        *(_beat_row(beat) for beat in package.script.beats),
        "",
        "## Questions already asked",
        "",
        *(f"- {probe.id}: {probe.question}" for probe in builder.probes),
        "",
        _BRIEF.format(limit=max(3, len(package.script.beats) * 2)),
    ]
    return "\n".join(lines)


def write_ask_sheet(package: Package, builder: KeyBuilder, folder: Path) -> Path:
    make_folder(folder)
    path = folder / SHEET_NAME
    write_text_atomically(path, ask_sheet_text(package, builder))
    LOG.info("wrote the why sheet %s", path)
    return path


def read_why(path: Path) -> list[tuple[str, str, str]]:
    """The (question, answer, beat_id) of each why probe in a keeper's answer, found even when
    prose or a code fence surrounds the object. Refuses an empty question, answer or beat id.
    """
    data = read_capped(path, _WHAT, MAX_WHY_BYTES, StrictJsonError)
    text = decode_utf8(data, _WHAT, path, StrictJsonError)
    start, end = text.find("{"), text.rfind("}")
    if not 0 <= start < end:
        raise DramaError(f"{path} holds no JSON object between a first {{ and a last }}")
    try:
        body = loads_strict(text[start : end + 1])
    except ValueError as error:
        raise DramaError(f"{path} is not JSON: {error}") from error
    items = body.get("why") if isinstance(body, dict) else None
    if not isinstance(items, list):
        raise DramaError(f"{path} needs an object with a why list")
    return [_read_item(path, number, item) for number, item in enumerate(items, start=1)]


def _read_item(path: Path, number: int, item: object) -> tuple[str, str, str]:
    if not isinstance(item, dict):
        raise DramaError(f"{path}: why probe {number} is not an object")
    values = []
    for field in ("question", "answer", "beat_id"):
        value = item.get(field)
        if not isinstance(value, str) or not value.strip():
            raise DramaError(f"{path}: why probe {number} has an empty or missing {field}")
        values.append(value.strip())
    return values[0], values[1], values[2]


def add_why_probes(builder: KeyBuilder, path: Path) -> int:
    """Lints and appends the why probes of the answer file; returns how many were added."""
    entries = read_why(path)
    for question, answer, beat_id in entries:
        builder.add("why", question, answer, beat_id)
    return len(entries)
