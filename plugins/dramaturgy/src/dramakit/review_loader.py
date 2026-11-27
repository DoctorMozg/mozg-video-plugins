"""Reads data/review.json into the review classes and the rubric, and reports every faulty part."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from dramakit.errors import DataFileError
from dramakit.facts import Fact
from dramakit.gates import Question
from dramakit.jsondata import (
    as_choice,
    as_flag,
    as_list,
    as_object,
    as_text,
    as_texts,
    as_whole,
    broken,
    guarded,
    read_each,
    read_fact,
)
from dramakit.review_data import (
    RUBRIC_ROWS,
    ExcerptRule,
    LabelKind,
    LabelUnit,
    ReviewData,
    Rubric,
    RuntimeClass,
)
from dramakit.strict_json import read_json_file

LOG = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[2] / "data" / "review.json"

ReviewSource = Callable[[], ReviewData]

_TOP_KEYS = ("assignment", "classes", "rubric", "labels", "excerpts")
_ASSIGNMENT_KEYS = ("fallback", "what", "evidence")
_ASSIGNMENT_OPTIONAL = ("cut", "canon")
_CLASS_KEYS = ("seconds", "joins", "audition", "questions", "what", "evidence")
_ROW_KEYS = ("value", "what", "evidence")
_LABEL_KEYS = ("kind", "of", "values", "what", "evidence")
_EXCERPT_KEYS = ("rule", "least", "what", "evidence")


def load_review(path: Path | None = None) -> ReviewData:
    """Loads the shipped review data, or the file at `path`; a broken file raises DataFileError."""
    target = DEFAULT_PATH if path is None else path
    try:
        data = read_json_file(target, "the review file")
    except (OSError, ValueError) as error:
        raise DataFileError(str(error)) from error
    review = parse_review(data, str(target))
    LOG.info("loaded %d review classes from %s", len(review.classes), target)
    return review


def parse_review(data: object, source: str) -> ReviewData:
    """Builds the review data from decoded JSON; `source` only names the file in messages."""
    try:
        top = as_object(data, "the file", _TOP_KEYS)
    except ValueError as error:
        raise broken(source, [str(error)]) from error
    problems: list[str] = []
    assigned: tuple[str, str | None, str | None, Fact] | None = guarded(
        problems, lambda: _assignment(top["assignment"]), None
    )
    raw_classes: list[object] = guarded(problems, lambda: as_list(top["classes"], "classes"), [])
    classes = read_each(problems, "classes", raw_classes, _class)
    rubric: Rubric | None = guarded(problems, lambda: _rubric(top["rubric"]), None)
    raw_labels: list[object] = guarded(problems, lambda: as_list(top["labels"], "labels"), [])
    labels = read_each(problems, "labels", raw_labels, _label_kind)
    raw_excerpts: list[object] = guarded(problems, lambda: as_list(top["excerpts"], "excerpts"), [])
    excerpts = read_each(problems, "excerpts", raw_excerpts, _excerpt_rule)
    if problems or assigned is None or rubric is None:
        raise broken(source, problems)
    try:
        return ReviewData(
            fallback=assigned[0],
            cut=assigned[1],
            canon=assigned[2],
            assignment=assigned[3],
            classes=tuple(classes),
            rubric=rubric,
            labels=tuple(labels),
            excerpts=tuple(excerpts),
        )
    except ValueError as error:
        raise broken(source, [str(error)]) from error


def _assignment(raw: object) -> tuple[str, str | None, str | None, Fact]:
    obj = as_object(raw, "the assignment", _ASSIGNMENT_KEYS, _ASSIGNMENT_OPTIONAL)
    cut = as_text(obj["cut"], "the assignment.cut") if "cut" in obj else None
    canon = as_text(obj["canon"], "the assignment.canon") if "canon" in obj else None
    fallback = as_text(obj["fallback"], "the assignment.fallback")
    return fallback, cut, canon, read_fact(obj, "the assignment")


def _class(raw: object) -> RuntimeClass:
    obj = as_object(raw, "the class", _CLASS_KEYS)
    return RuntimeClass(
        seconds=as_whole(obj["seconds"], "seconds"),
        joins=as_texts(obj["joins"], "joins"),
        audition=as_flag(obj["audition"], "audition"),
        questions=tuple(
            _question(each, f"questions[{index}]")
            for index, each in enumerate(as_list(obj["questions"], "questions"))
        ),
        fact=read_fact(obj, "the class"),
    )


def _question(value: object, what: str) -> Question:
    obj = as_object(value, what, ("gates",), ("per_act",))
    return Question(
        gates=as_texts(obj["gates"], f"{what}.gates"),
        per_act=as_flag(obj["per_act"], f"{what}.per_act") if "per_act" in obj else False,
    )


def _rubric(raw: object) -> Rubric:
    rows = as_object(raw, "the rubric", RUBRIC_ROWS)
    objects = {name: as_object(rows[name], f"rubric.{name}", _ROW_KEYS) for name in RUBRIC_ROWS}
    return Rubric(
        ship_from=as_whole(objects["ship_from"]["value"], "rubric.ship_from.value"),
        revise_from=as_whole(objects["revise_from"]["value"], "rubric.revise_from.value"),
        guarded=tuple(
            as_whole(number, f"rubric.guarded_criteria.value[{index}]")
            for index, number in enumerate(
                as_list(objects["guarded_criteria"]["value"], "rubric.guarded_criteria.value")
            )
        ),
        facts={name: read_fact(objects[name], f"rubric.{name}") for name in RUBRIC_ROWS},
    )


def _label_kind(raw: object) -> LabelKind:
    obj = as_object(raw, "the label kind", _LABEL_KEYS)
    return LabelKind(
        name=as_text(obj["kind"], "kind"),
        unit=as_choice(obj["of"], "of", LabelUnit),
        values=as_texts(obj["values"], "values"),
        fact=read_fact(obj, "the label kind"),
    )


def _excerpt_rule(raw: object) -> ExcerptRule:
    obj = as_object(raw, "the excerpt rule", _EXCERPT_KEYS)
    return ExcerptRule(
        rule=as_text(obj["rule"], "rule"),
        least=as_whole(obj["least"], "least"),
        fact=read_fact(obj, "the excerpt rule"),
    )
