"""The five script checks as evaluators: each one reads the Fountain script of the package."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.checks import SCRIPT_CHECKS, ScriptCheck
from dramakit.subject import Evaluator


def _on_script(check: ScriptCheck) -> Evaluator:
    return lambda subject: check(subject.script)


EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {name: _on_script(check) for name, check in SCRIPT_CHECKS.items()}
)
