"""A stand-in for subprocess.run: records every call and answers from a script."""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence


class ScriptedRunner:
    """Answers by program name, or with one default text; an exception answer is raised."""

    def __init__(
        self,
        text: str = "",
        failure: Exception | None = None,
        by_program: Mapping[str, str | Exception] | None = None,
    ) -> None:
        self.default: str | Exception = failure if failure is not None else text
        self.by_program = dict(by_program or {})
        self.calls: list[tuple[Sequence[str], dict[str, object]]] = []

    def __call__(
        self, command: Sequence[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append((command, kwargs))
        answer = self.by_program.get(command[0], self.default)
        if isinstance(answer, Exception):
            raise answer
        return subprocess.CompletedProcess(command, 0, stdout=answer)
