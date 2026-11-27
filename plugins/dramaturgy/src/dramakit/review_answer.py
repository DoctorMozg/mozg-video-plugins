"""The answer of a judge: a JSON object with a checked list and a findings list."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dramakit.strict_json import StrictJsonError, loads_strict
from dramakit.textfile import decode_utf8, read_capped

LOG = logging.getLogger(__name__)

# An answer is a few kilobytes of JSON; a file far beyond this is not one.
MAX_ANSWER_BYTES = 1024 * 1024
WHAT = "the judge's answer"


@dataclass(frozen=True)
class Answer:
    """The two lists every answer holds, and the whole object for the parts that are optional."""

    checked: list[object]
    findings: list[object]
    body: Mapping[str, object]

    @property
    def verdict(self) -> object:
        return self.body.get("verdict")

    @property
    def no_rule(self) -> object:
        return self.body.get("no_rule", [])

    @property
    def has_rubric(self) -> bool:
        return "rubric" in self.body

    @property
    def rubric(self) -> object:
        return self.body.get("rubric")

    @property
    def has_labels(self) -> bool:
        return "labels" in self.body

    @property
    def labels(self) -> object:
        return self.body.get("labels")


def read_answer(path: Path) -> Answer:
    """The JSON object in a judge's answer, found even when prose or a code fence surrounds it.
    Raises `ValueError` unless it holds a checked list and a findings list.
    """
    data = read_capped(path, WHAT, MAX_ANSWER_BYTES, StrictJsonError)
    text = decode_utf8(data, WHAT, path, StrictJsonError)
    start, end = text.find("{"), text.rfind("}")
    problem = "the text holds no object between a first { and a last }"
    if 0 <= start < end:
        try:
            body = loads_strict(text[start : end + 1])
        except ValueError as error:
            problem = f"the text from the first {{ to the last }} is not JSON: {error}"
        else:
            if isinstance(body, dict):
                checked, findings = body.get("checked"), body.get("findings")
                if isinstance(checked, list) and isinstance(findings, list):
                    LOG.debug(
                        "read an answer of %d checked and %d findings", len(checked), len(findings)
                    )
                    return Answer(checked, findings, body)
                problem = "the object lacks a checked list or a findings list"
            else:
                problem = "the text between the first { and the last } is no object"
    raise ValueError(
        f"{path} needs a JSON object with a checked list and a findings list; {problem}"
    )


def evidenced(entry: Mapping[str, object]) -> bool:
    """Whether an entry gives a line of evidence: some text, and not a null or a number."""
    evidence = entry.get("evidence")
    return isinstance(evidence, str) and bool(evidence.strip())
