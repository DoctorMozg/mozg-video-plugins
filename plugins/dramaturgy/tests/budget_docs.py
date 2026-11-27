"""What the budget tests share: a check run on the example package, and a look at its issues."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from dramakit.catalog import Catalog
from dramakit.check_budget import EVALUATORS
from dramakit.check_run import CheckRun
from dramakit.findings import Finding, Issue
from dramakit.subject import Subject

MakeSubject = Callable[..., Subject]
Run = Callable[..., list[Issue]]
# An edit that replaces a list of the example package with one built from its old items.
Edit = Callable[[list[dict[str, object]]], list[dict[str, object]]]


def runner(check: str, make_subject: MakeSubject) -> Run:
    """The check as a function of the edits to the example package, as `make_subject` takes them."""
    evaluator = EVALUATORS[check]

    def run(
        edits: Mapping[str, object] | None = None,
        *,
        base: str = "harbour",
        script: str | None = None,
        catalog: Catalog | None = None,
    ) -> list[Issue]:
        return evaluator(make_subject(edits, base=base, script=script, catalog=catalog))

    return run


def of_rule(result: CheckRun, rule: str) -> list[Finding]:
    return [finding for finding in result.findings if finding.rule == rule]


def beats_numbered(count: int) -> Edit:
    """An edit that makes `count` beats out of the first beat of the example."""
    return lambda old: [{**old[0], "id": f"b{n}"} for n in range(1, count + 1)]


def scenes_at(*places: str | None) -> Edit:
    """An edit that makes one scene per place out of the first scene of the example."""
    return lambda old: [
        {**old[0], "id": f"sc{n}", "location_id": place} for n, place in enumerate(places, 1)
    ]


def beats_at(*places: str | None) -> Edit:
    """An edit that makes one beat per place, a second long each, out of the first beat."""
    return lambda old: [
        {**old[0], "id": f"b{n}", "start_s": n - 1, "end_s": n, "location_id": place}
        for n, place in enumerate(places, 1)
    ]


def a_to_b_to_a(changes: int) -> Edit:
    """Scenes that switch place `changes` times, back and forth between two places."""
    return scenes_at(*(("harbour", "market")[n % 2] for n in range(changes + 1)))


def beats_of(*spans: tuple[str, float, float]) -> Edit:
    """An edit that makes a beat of each (function, start, end) from the example's first beat."""
    return lambda old: [
        {**old[0], "id": f"b{n}", "function": function, "start_s": start, "end_s": end}
        for n, (function, start, end) in enumerate(spans, 1)
    ]


def shots_planned(*lengths: int, scene: str = "sc1") -> Edit:
    """An edit that makes a shot of each length in one scene from the example's first shot."""
    return lambda old: [
        {**old[0], "id": f"s{n:02d}", "scene_id": scene, "order": n, "planned_s": length}
        for n, length in enumerate(lengths, 1)
    ]


def shots_made(*changes: Mapping[str, object]) -> Edit:
    """An edit that makes a shot of each set of changes to the example's first shot, from s01.
    A change to None drops the field, as it does in a path edit.
    """
    return lambda old: _items_made(old[0], changes, lambda n: {"id": f"s{n:02d}", "order": n})


def lines_made(*changes: Mapping[str, object]) -> Edit:
    """An edit that makes a narration line of each set of changes to the example's first line."""
    return lambda old: _items_made(old[0], changes, lambda n: {"id": f"narration_{n}"})


def _items_made(
    first: Mapping[str, object],
    changes: Sequence[Mapping[str, object]],
    stamp: Callable[[int], Mapping[str, object]],
) -> list[dict[str, object]]:
    return [
        {key: value for key, value in {**first, **stamp(n), **change}.items() if value is not None}
        for n, change in enumerate(changes, 1)
    ]


def lip_sync(shot_id: str, length_s: float | None, **more: object) -> dict[str, object]:
    """The changes that make a narration line a lip-sync line of one shot, `length_s` long."""
    return {"shot_id": shot_id, "delivery_mode": "lip_sync", "est_duration_s": length_s, **more}


def words_script(count: int) -> str:
    """Fountain text of exactly `count` words: one plain action paragraph."""
    return " ".join(["word"] * count)
