"""The measures on the review page: each attempt's metrics file, and each person's drift curve.

Display only: the page draws the values and nothing here decides from them.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import median

from falkit.estimate_render import JsonObject
from falkit.face_identity import REFLECTION
from falkit.metrics_file import MetricsFileError, read_metrics
from falkit.plan_model import Plan
from falkit.validate import is_number

LOG = logging.getLogger(__name__)

# UNTESTED: chosen on 2026-11-05 between one person's two crops of one photo (0.62 and 0.93)
# and two strangers on it (0.25 to 0.27); no film's takes were measured.
OUTLIER_GAP = 0.2
# Below this many takes a person's other takes are too few to say what is usual for them.
MIN_POINTS = 3


def attempt_metrics(file: Path, sha256: str) -> tuple[JsonObject | None, str | None]:
    """What the measures kept beside a fetched file for these bytes, or why it cannot be shown."""
    try:
        return read_metrics(file, sha256), None
    except MetricsFileError as error:
        LOG.warning("the measures of %s cannot be shown: %s", file.name, error)
        return None, str(error)


def _order(plan: Plan) -> tuple[dict[str, int], dict[str, int]]:
    """Each shot and each request by its first place in the plan, which is the film's order."""
    shots: dict[str, int] = {}
    steps: dict[str, int] = {}
    for place, step in enumerate(plan.steps):
        steps.setdefault(step.id, place)
        if step.links.shot_id is not None:
            shots.setdefault(step.links.shot_id, place)
    return shots, steps


def _similarity(face: Mapping[str, object]) -> tuple[str, float] | None:
    """The person and the median similarity of a face the drift curve shows, else None."""
    person, similarity, flags = face.get("person"), face.get("similarity"), face.get("flags")
    if not isinstance(person, str) or face.get("readable") is not True:
        return None
    # A reflection copies a face in view; it is the glass, not the person, that it measures.
    if isinstance(flags, list) and REFLECTION in flags:
        return None
    if not isinstance(similarity, Mapping) or not is_number(similarity.get("median")):
        return None
    return person, float(similarity["median"])


def _points(taken: Sequence[tuple[Mapping[str, object], float]]) -> list[JsonObject]:
    """The person's points, a take far from the median of their other takes marked apart."""
    values = [similarity for _, similarity in taken]
    points: list[JsonObject] = []
    for place, (attempt, similarity) in enumerate(taken):
        point: JsonObject = {"step": attempt["step"], "n": attempt["n"], "similarity": similarity}
        others = values[:place] + values[place + 1 :]
        if len(values) >= MIN_POINTS and abs(similarity - median(others)) > OUTLIER_GAP:
            point["outlier"] = True
        points.append(point)
    return points


def drift_of(plan: Plan, attempts: Sequence[Mapping[str, object]]) -> list[JsonObject]:
    """One series per person with a point for each take of a shot that holds their face.

    The points run in film order: by shot, then by request, then by attempt.
    """
    shots, steps = _order(plan)
    placed = [
        attempt
        for attempt in attempts
        if isinstance(attempt.get("metrics"), Mapping) and attempt.get("shot") in shots
    ]
    placed.sort(
        key=lambda attempt: (
            shots[str(attempt["shot"])],
            steps.get(str(attempt["step"]), len(steps)),
            int(str(attempt["n"])),
        )
    )
    series: dict[str, list[tuple[Mapping[str, object], float]]] = {}
    for attempt in placed:
        metrics = attempt["metrics"]
        faces = metrics.get("faces") if isinstance(metrics, Mapping) else None
        for face in faces if isinstance(faces, list) else []:
            found = _similarity(face) if isinstance(face, Mapping) else None
            if found is not None:
                series.setdefault(found[0], []).append((attempt, found[1]))
    LOG.info("drift curve: %d person(s) over %d measured take(s)", len(series), len(placed))
    return [{"person": person, "points": _points(taken)} for person, taken in series.items()]
