"""`falkit judge ingest`: file an agent's final message into the answer slot of its sheet, and
name the next wave of sheets to send out, as a session can run only about 20 sub-agents at once."""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from falkit.command import EXIT_OK
from falkit.ledger_cli_write import Refusal
from falkit.report_json import to_json
from falkit.text import quoted

LOG = logging.getLogger(__name__)

# One under the ~20 concurrent sub-agents a session runs (seen on 2026-11-14), to leave a slot.
WAVE = 19
_CODE_LINE = "sheet code: "
_DECODER = json.JSONDecoder()


@dataclass(frozen=True)
class IngestOptions:
    folder: Path
    # The agents' final messages, each a file; `-` stands for what was piped in.
    outputs: tuple[str, ...]
    wave: int
    replace: bool
    as_json: bool


def extract_answer(text: str) -> dict[str, object]:
    """The last JSON object with an `answers` key in the text, fenced or bare, prose around it."""
    if not isinstance(text, str):
        raise ValueError(f"text must be a str, got {type(text).__name__}")
    found: dict[str, object] | None = None
    at = text.find("{")
    while at != -1:
        try:
            value, end = _DECODER.raw_decode(text, at)
        except ValueError:
            at = text.find("{", at + 1)
            continue
        if isinstance(value, dict) and "answers" in value:
            found = value
        at = text.find("{", end)
    if found is None:
        raise Refusal("no JSON object with answers found in the output")
    return found


def sheets_in(folder: Path) -> dict[str, str]:
    """Each sheet file of a backfill folder by its name, with the code the sheet prints."""
    if not folder.is_dir():
        raise Refusal(f"{folder} is no folder: give the one `judge backfill` wrote")
    found: dict[str, str] = {}
    for path in sorted(folder.glob("*.txt")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith(_CODE_LINE):
                found[path.stem] = line[len(_CODE_LINE) :].strip()
                break
    if not found:
        raise Refusal(f"no sheet in {folder}: a sheet file holds a `sheet code:` line")
    return found


def _slot(folder: Path, name: str) -> Path:
    return folder / f"{name}.answer.json"


def _name_of(sheets: dict[str, str], code: object) -> str:
    if not isinstance(code, str) or not code:
        raise Refusal('the answer names no sheet: its "sheet" field holds the sheet code')
    names = [name for name, each in sheets.items() if each == code]
    if not names:
        raise Refusal(f"no sheet in the folder has the code {quoted(code)}")
    if len(names) > 1:
        raise Refusal(f"sheets {', '.join(names)} share the code {quoted(code)}: file it by hand")
    return names[0]


def _file(sheets: dict[str, str], folder: Path, answer: dict[str, object], replace: bool) -> Path:
    name = _name_of(sheets, answer.get("sheet"))
    slot = _slot(folder, name)
    if slot.exists() and not replace:
        raise Refusal(f"{slot} already holds an answer: add --replace to file this one over it")
    try:
        slot.write_text(json.dumps(answer, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except OSError as error:
        raise Refusal(
            f"the answer cannot be written to {slot}: {error.strerror or error}"
        ) from error
    LOG.info("filed the answer of sheet %s into %s", name, slot)
    return slot


def _read(output: str, stdin: TextIO) -> str:
    if output == "-":
        return stdin.read()
    try:
        return Path(output).read_text(encoding="utf-8")
    except OSError as error:
        raise Refusal(f"the output {output} cannot be read: {error.strerror or error}") from error


def run_ingest(options: IngestOptions, stdin: TextIO, out: TextIO) -> int:
    if options.wave < 1:
        raise ValueError(f"wave must be at least 1, got {options.wave}")
    sheets = sheets_in(options.folder)
    filed = [
        _file(sheets, options.folder, extract_answer(_read(each, stdin)), options.replace)
        for each in options.outputs
    ]
    waiting = [name for name in sheets if not _slot(options.folder, name).exists()]
    wave, later = waiting[: options.wave], waiting[options.wave :]
    answered = len(sheets) - len(waiting)
    if options.as_json:
        out.write(
            to_json(
                {
                    "folder": str(options.folder),
                    "filed": [str(each) for each in filed],
                    "answered": answered,
                    "total": len(sheets),
                    "next_wave": wave,
                    "waiting": later,
                }
            )
        )
    else:
        out.write(_report(filed, answered, len(sheets), wave, later))
    return EXIT_OK


def _report(
    filed: Sequence[Path], answered: int, total: int, wave: list[str], later: list[str]
) -> str:
    lines = [f"filed {each}" for each in filed]
    lines.append(f"{answered} of {total} sheets answered")
    if wave:
        lines.append(f"next wave, {len(wave)} sheet(s) for the judge now: {', '.join(wave)}")
    if later:
        lines.append(f"then {len(later)} more: {', '.join(later)}; ingest again as answers come")
    if not wave:
        lines.append("every sheet has its answer: run the record lines `judge backfill` printed")
    return "\n".join(lines) + "\n"
