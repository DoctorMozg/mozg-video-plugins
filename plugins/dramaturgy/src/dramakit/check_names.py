"""How a check is named: its group, a dot and the check, such as `speech.band`."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

CHECK_NAME = re.compile(r"(?P<group>[a-z][a-z0-9_]*)\.(?P<check>[a-z][a-z0-9_]*)")


def group_of(check: str) -> str:
    """The group in a check name such as `speech.band`; any other text is refused."""
    found = CHECK_NAME.fullmatch(check)
    if found is None:
        raise ValueError(
            f"{check!r} is not a check name; a check name is a group, a dot and the check, "
            "such as speech.band"
        )
    return found["group"]


def counts_by_group(checks: Iterable[str]) -> str:
    """`budget 15, plan 9`: how many checks each group has, the groups in alphabetical order."""
    counts = Counter(group_of(check) for check in checks)
    return ", ".join(f"{group} {counts[group]}" for group in sorted(counts))
