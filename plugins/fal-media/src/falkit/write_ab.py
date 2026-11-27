"""`write ab`: a plan that draws the same takes from the code's prompt and from the writer's."""

from __future__ import annotations

import copy
import hashlib
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from falkit.judge_plan_file import EXPORTER, bump_contract, dumps, read_plan_file
from falkit.judge_repoint import Json, json_object, position_of, requests_of
from falkit.ledger_cli_write import Refusal
from falkit.plan_input import SEED_HIGH
from falkit.plan_inspect import new_problems
from falkit.plan_model import Plan, Step
from falkit.plan_provenance import AGENT_SUFFIX, PromptSource
from falkit.plan_schema import PlanSchemas
from falkit.plan_sources import PlanSources
from falkit.write_check import check_prompt
from falkit.write_context import open_plan, step_of, writable
from falkit.write_freeze import bundled_contract_version
from falkit.write_prompt import sha256_of

LOG = logging.getLogger(__name__)
# Takes each arm draws of a shot whose endpoint marks a take by its seed.
DRAWS = 2


@dataclass(frozen=True)
class Pair:
    shot: str
    code: tuple[str, ...]
    agent: tuple[str, ...]
    # The seed the pair shares; None where each take's marker is its own seed.
    seed: int | None


@dataclass(frozen=True)
class _Texts:
    """The writer's prompt, and the provenance each arm's requests carry."""

    written: str
    code: Json
    agent: Json


def _seed_for(plan: Plan, step: Step) -> int:
    digest = hashlib.sha256(f"ab:{plan.plan_id}:{step.id}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % SEED_HIGH


def _require_pairable(step: Step, schemas: PlanSchemas) -> bool:
    """True where the pair shares a seed; False where each take's marker is its seed."""
    if step.kind != "video":
        raise Refusal(f"{step.id} makes {step.kind}; only takes are paired, by their seed")
    if step.prompt_source is not None:
        raise Refusal(f"{step.id} has a prompt source already; pair the plan before a writer ran")
    slot = schemas.marker_slot(step.endpoint)
    if slot is not None and slot.seeds is not None:
        return False
    schema = schemas.find(step.endpoint)
    if schema is None or not schema.has_field("seed"):
        raise Refusal(f"{step.id} goes to {step.endpoint}, which takes no seed to share")
    return True


def _prompt_of(folder: Path, step: Step) -> str:
    path = folder / f"{step.id}.txt"
    if not path.is_file():
        raise Refusal(f"{path} is missing: the writer's prompt of {step.id} goes there")
    return path.read_text(encoding="utf-8").strip()


def build_ab(
    sources: PlanSources, plan_path: Path, prompts: Path, step_ids: Sequence[str], out: Path
) -> tuple[Mapping[str, object], tuple[Pair, ...]]:
    """The plan with each named take paired with the writer's. Where the endpoint has an
    end_user_id the take is followed by `<id>-agent`, the same request on the same seed; where the
    seed marks the take, it becomes two draws per arm, `<id>-code-N` and `<id>-agent-N`, each with
    the seed its own marker gives. Every prompt is held to the same check a freeze applies."""
    if not step_ids:
        raise ValueError("step_ids needs at least one take to pair")
    if out.exists():
        raise Refusal(f"{out} exists already; a plan is never overwritten")
    if out.resolve().parent != plan_path.resolve().parent:
        raise Refusal(
            "the paired plan goes in the folder of the plan, where its relative paths count from"
        )
    inspected, plan = open_plan(sources, plan_path)
    schemas = PlanSchemas(sources.schemas())
    original = read_plan_file(plan_path)
    document = copy.deepcopy(original.document)
    requests = requests_of(document)
    pairs: list[Pair] = []
    for step_id in step_ids:
        step = step_of(plan, step_id)
        profile = writable(plan, step)
        shares_seed = _require_pairable(step, schemas)
        draft = str(step.input.get("prompt", ""))
        written = _prompt_of(prompts, step)
        if reasons := check_prompt(step, draft, written, profile):
            raise Refusal(f"the prompt of {step.id} is refused: " + "; ".join(reasons))
        spot = position_of(requests, step.id)
        texts = _Texts(
            written,
            PromptSource("code", sha256_of(draft)).as_dict(),
            PromptSource("agent", sha256_of(draft), profile.writer, 1).as_dict(),
        )
        if shares_seed:
            pairs.append(_pair_on_one_seed(requests, spot, _seed_for(plan, step), texts))
        else:
            pairs.append(_pair_by_marker(requests, spot, texts))
    bump_contract(document, bundled_contract_version(), "prompt_source")
    if added := new_problems(inspected, document, sources):
        raise Refusal(f"the paired plan would not check: {added[0]}")
    out.write_text(
        dumps(document, EXPORTER if original.layout == "other layout" else original.layout),
        encoding="utf-8",
    )
    LOG.info("paired plan %s written with %d pair(s)", out, len(pairs))
    return document, tuple(pairs)


def _pair_on_one_seed(requests: list[Json], spot: int, seed: int, texts: _Texts) -> Pair:
    code = requests[spot]
    json_object(code["input"])["seed"] = seed
    code["prompt_source"] = texts.code
    twin = _draw(code, f"{code['id']}{AGENT_SUFFIX}", texts.written, texts.agent)
    requests.insert(spot + 1, twin)
    return Pair(str(code["id"]), (str(code["id"]),), (str(twin["id"]),), seed)


def _pair_by_marker(requests: list[Json], spot: int, texts: _Texts) -> Pair:
    """Replace the take with its draws; the seed of each is the marker of its own id."""
    base = requests[spot]
    step_id = str(base["id"])
    draft = str(json_object(base["input"])["prompt"])
    arms = (("code", draft, texts.code), ("agent", texts.written, texts.agent))
    draws = [
        _draw(base, f"{step_id}-{arm}-{n}", prompt, source)
        for arm, prompt, source in arms
        for n in range(1, DRAWS + 1)
    ]
    requests[spot : spot + 1] = draws
    ids = tuple(str(each["id"]) for each in draws)
    return Pair(step_id, ids[:DRAWS], ids[DRAWS:], None)


def _draw(base: Json, draw_id: str, prompt: str, source: Json) -> Json:
    """A copy of the request under a new id with the given prompt; joints stay with no one."""
    draw = copy.deepcopy(base)
    draw.pop("joins", None)
    draw["id"] = draw_id
    json_object(draw["input"])["prompt"] = prompt
    draw["prompt_source"] = source
    return draw
