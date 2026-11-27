"""How the check tests read a list of issues: where they point, and the single one there must be."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from dramakit.findings import Issue
from dramakit.subject import Unavailable


def paths(issues: list[Issue]) -> list[str]:
    return [issue.path for issue in issues]


def one(issues: list[Issue]) -> Issue:
    assert len(issues) == 1, f"expected one issue, got {len(issues)}: {issues}"
    return issues[0]


def skipped(run: Callable[[], object]) -> str:
    """Why a check was skipped: what it said when it was run, which has to be a skip."""
    with pytest.raises(Unavailable) as reason:
        run()
    return str(reason.value)
