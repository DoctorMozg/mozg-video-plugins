"""The cut checks: the bound cut held to the approved plan and to the motion of its takes."""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from dramakit.cut_checks import moving_near_static, no_worse_than_plan
from dramakit.subject import Evaluator

# Maps a check name such as `cut.no_worse_than_plan` to the function that runs it.
EVALUATORS: Mapping[str, Evaluator] = MappingProxyType(
    {
        "cut.moving_near_static": moving_near_static,
        "cut.no_worse_than_plan": no_worse_than_plan,
    }
)
