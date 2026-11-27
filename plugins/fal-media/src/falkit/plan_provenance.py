"""What a request says about its prompt: the things it must not name and who wrote it."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from falkit.text import quoted
from falkit.validate import is_sha256, is_whole

WRITERS = ("code", "agent")
Writer = Literal["code", "agent"]
# The id a paired plan gives the agent twin of a code request.
AGENT_SUFFIX = "-agent"
_SOURCE_FIELDS = ("by", "agent", "draft_sha256", "attempt")


@dataclass(frozen=True)
class PromptSource:
    """Who wrote the prompt of a request, and the draft the writer was given.

    `attempt` is the writer's try that gave the prompt; a prompt of the code has none.
    """

    by: Writer
    draft_sha256: str
    agent: str | None = None
    attempt: int | None = None

    def as_dict(self) -> dict[str, object]:
        found: dict[str, object] = {"by": self.by}
        if self.agent is not None:
            found["agent"] = self.agent
        found["draft_sha256"] = self.draft_sha256
        if self.attempt is not None:
            found["attempt"] = self.attempt
        return found


def read_prompt_source(raw: object, where: str, problems: list[str]) -> PromptSource | None:
    if not isinstance(raw, dict):
        problems.append(f"{where} must be an object, got {quoted(raw)}")
        return None
    unknown = sorted(str(key) for key in raw if key not in _SOURCE_FIELDS)
    if unknown:
        problems.append(f"{where} has fields the contract does not know: {', '.join(unknown)}")
    before = len(problems)
    by, agent, attempt = raw.get("by"), raw.get("agent"), raw.get("attempt")
    if by not in WRITERS:
        problems.append(f"{where}/by must be one of {', '.join(WRITERS)}, got {quoted(by)}")
    if not is_sha256(raw.get("draft_sha256")):
        problems.append(f"{where}/draft_sha256 must be 64 lowercase hex digits")
    if by == "agent" and not (isinstance(agent, str) and agent.strip()):
        problems.append(f"{where}/agent must name the agent that wrote the prompt")
    if by == "agent" and not (is_whole(attempt) and attempt >= 1):
        problems.append(f"{where}/attempt must be a whole number, 1 or more")
    if by == "code" and (agent is not None or attempt is not None):
        problems.append(f"{where} names an agent or an attempt, but the prompt is the code's")
    if len(problems) > before:
        return None
    return PromptSource(
        "agent" if by == "agent" else "code",
        str(raw["draft_sha256"]),
        agent if isinstance(agent, str) else None,
        int(attempt) if is_whole(attempt) else None,
    )


_CODE_DRAW = re.compile(r"^(?P<shot>.+)-code-(?P<n>\d+)$")


def _is_control(step_id: str, ids: set[str]) -> bool:
    """A code request with an agent twin in the plan: the control arm of an A/B plan."""
    if f"{step_id}{AGENT_SUFFIX}" in ids:
        return True
    draw = _CODE_DRAW.match(step_id)
    return draw is not None and f"{draw['shot']}{AGENT_SUFFIX}-{draw['n']}" in ids


def authorship_note(steps: Sequence[tuple[str, PromptSource | None]]) -> tuple[str, ...]:
    """The line the plan gate shows about who wrote the prompts; none while no writer ran."""
    written = [(each, source) for each, source in steps if source is not None]
    if not written:
        return ()
    ids = {each for each, _ in steps}
    agents = sum(source.by == "agent" for _, source in written)
    control = sum(source.by == "code" and _is_control(each, ids) for each, source in written)
    kept = len(written) - agents - control
    tail = f", {control} are the control arm of an A/B plan" if control else ""
    tail += f", {kept} kept from the code after a refused rewrite" if kept else ""
    return (f"prompts: {agents} of {len(steps)} written by agents{tail}",)
