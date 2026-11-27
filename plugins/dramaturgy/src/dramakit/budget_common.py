"""What the budget checks share: a runtime to divide by, and number words."""

from __future__ import annotations

from dramakit.subject import Subject, Unavailable


def runtime_of(subject: Subject) -> float:
    """The runtime of the brief, once it is one that a share or a rate of it can be taken of."""
    runtime = subject.brief.runtime_s
    if runtime <= 0:
        raise Unavailable(
            f"brief.runtime_s is {num(runtime)}, and this check needs a runtime above 0"
        )
    return runtime


def num(value: float) -> str:
    """`8`, `7.5`: a number as a message words it, without a trailing `.0`."""
    return f"{value:g}"


def seconds(value: float) -> str:
    return f"{num(value)} s"


def percent(share: float) -> str:
    """A share of 1 as a percentage: `25 %`."""
    return f"{num(share * 100)} %"
