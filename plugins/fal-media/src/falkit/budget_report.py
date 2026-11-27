"""The caps of the budget and the money against them, as text and as a document."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from falkit.estimate_core import PRECISION, usd
from falkit.estimate_render import JsonObject
from falkit.ledger_entry import Allowance, Budget
from falkit.ledger_money import FolderSpend, SeriesSpend, Spend, Totals, totals_of
from falkit.ledger_report_guard import Outlook, outlook_document, outlook_text
from falkit.ledger_state import LedgerState
from falkit.moments import ledger_time
from falkit.text import one_line


@dataclass(frozen=True)
class Caps:
    """The caps a person sets: what the guard holds spending to, without when it was set."""

    total_usd: float
    daily_usd: float | None
    confirm_above_usd: float
    since: str | None

    @classmethod
    def of(cls, budget: Budget) -> Caps:
        return cls(budget.total_usd, budget.daily_usd, budget.confirm_above_usd, budget.since)


@dataclass(frozen=True)
class Span:
    """The money of one span of time, and the cap that limits it where there is one."""

    spent: Totals
    cap_usd: float | None

    @property
    def left_usd(self) -> float | None:
        if self.cap_usd is None:
            return None
        return round(self.cap_usd - self.spent.usd, PRECISION)


@dataclass(frozen=True)
class BudgetView:
    budget: Budget | None
    window: Span
    today: Span
    day: str
    outlook: Outlook
    project: FolderSpend | None = None
    series: SeriesSpend | None = None


def view_of(
    state: LedgerState,
    spend: Spend,
    day: str,
    outlook: Outlook,
    project: FolderSpend | None = None,
    *,
    series: SeriesSpend | None = None,
) -> BudgetView:
    budget = state.budget
    return BudgetView(
        budget=budget,
        window=Span(spend.window, None if budget is None else budget.total_usd),
        today=Span(spend.today, None if budget is None else budget.daily_usd),
        day=day,
        outlook=outlook,
        project=project,
        series=series,
    )


def caps_text(caps: Caps) -> str:
    """The caps in one line: what a person sets, and what the guard does with them."""
    daily = "no daily cap" if caps.daily_usd is None else f"daily {usd(caps.daily_usd)}"
    counted = "every call" if caps.since is None else f"calls from {caps.since}"
    return (
        f"total {usd(caps.total_usd)}, {daily}, asks first from "
        f"{usd(caps.confirm_above_usd)}, counting {counted}"
    )


def allowance_text(allowance: Allowance) -> str:
    return f"up to {usd(allowance.usd)} in {allowance.tries} tries until {allowance.until}"


def _allowance_line(allowance: Allowance, day: str) -> str:
    when = "ended" if allowance.until < day else "stands"
    return (
        f"retake allowance {when}: {allowance_text(allowance)}, in the user's words: "
        f"{one_line(allowance.reason)}; `falkit plan next --step` counts the tries"
    )


@dataclass(frozen=True)
class RetakeCheck:
    """One more take of a request against the user's retake allowance, on `day`."""

    allowance: Allowance | None
    # The calls that took a request again since the allowance was recorded, and their money.
    tries: int
    spent: Totals
    day: str
    worst_usd: float

    @classmethod
    def of(
        cls, state: LedgerState, day: str, retakes: Collection[str], worst_usd: float
    ) -> RetakeCheck:
        """The allowance of the latest budget; the money of each retake is read from the ledger."""
        if worst_usd < 0:
            raise ValueError(f"worst_usd must not be negative, got {worst_usd}")
        allowance = None if state.budget is None else state.budget.allowance
        calls = frozenset(retakes)
        spent = totals_of(state.entries[call] for call in calls if call in state.entries)
        return cls(allowance, len(calls), spent, day, worst_usd)

    @property
    def why_not(self) -> str | None:
        """Why this take is outside the allowance; None when it is inside."""
        allowance = self.allowance
        if allowance is None:
            return "no allowance is recorded"
        if allowance.until < self.day:
            return f"it ended on {allowance.until}"
        if self.tries >= allowance.tries:
            return f"its {allowance.tries} tries are used"
        left = max(0.0, round(allowance.usd - self.spent.usd, PRECISION))
        if self.worst_usd > left:
            return f"{usd(left)} of it is left, and this take may cost up to {usd(self.worst_usd)}"
        return None

    def text(self) -> str:
        allowance = self.allowance
        if allowance is None:
            return "allowance: none is recorded, so this retake needs the user's yes"
        used = (
            f"{self.tries} of {allowance.tries} tries and {usd(self.spent.usd)} of "
            f"{usd(allowance.usd)} used, until {allowance.until}"
        )
        why = self.why_not
        if why is None:
            return f"allowance: this retake is inside it ({used})"
        return f"allowance: this retake is outside it, as {why} ({used}); it needs the user's yes"

    def document(self) -> JsonObject:
        allowance = self.allowance
        why = self.why_not
        return {
            "allowance": None if allowance is None else allowance_document(allowance),
            "tries_used": self.tries,
            "usd_used": self.spent.usd,
            "inside": why is None,
            "why_not": why,
        }


def allowance_document(allowance: Allowance) -> JsonObject:
    return {
        "usd": allowance.usd,
        "tries": allowance.tries,
        "until": allowance.until,
        "reason": allowance.reason,
    }


def _left_text(span: Span) -> str:
    left = span.left_usd
    if left is None:
        return "no cap"
    if left < 0:
        return f"cap {usd(span.cap_usd or 0.0)}, over it by {usd(-left)}"
    return f"cap {usd(span.cap_usd or 0.0)}, left {usd(left)}"


def _span_line(label: str, span: Span) -> str:
    return (
        f"{label}: {_left_text(span)}; charged {usd(span.spent.charged_usd)}, "
        f"held {usd(span.spent.held_usd)}"
    )


def _money(totals: Totals) -> str:
    return f"charged {usd(totals.charged_usd)}, held {usd(totals.held_usd)}"


def _project_lines(project: FolderSpend) -> list[str]:
    unplaced = f", {project.unplaced} of them with no folder recorded" if project.unplaced else ""
    return [
        f"project {one_line(str(project.folder))}: {_money(project.inside.window)} in "
        f"{project.calls} call(s); today: {_money(project.inside.today)}",
        f"elsewhere: {_money(project.outside)} in {project.outside_calls} call(s){unplaced}",
    ]


def _series_lines(series: SeriesSpend) -> list[str]:
    tie = series.tie
    untied = f", {series.untied} of them taken by no plan given" if series.untied else ""
    return [
        f"series {tie.series_id}: {_money(series.inside.window)} in {series.calls} call(s) "
        f"of {len(tie.plan_ids)} plan(s); today: {_money(series.inside.today)}",
        f"outside the series: {_money(series.outside)} in {series.outside_calls} call(s){untied}",
    ]


def _split_lines(view: BudgetView) -> list[str]:
    lines = [
        *([] if view.project is None else _project_lines(view.project)),
        *([] if view.series is None else _series_lines(view.series)),
    ]
    if lines:
        lines.append("the caps and the guard count every call of this home, wherever it was made")
    return lines


def show_text(view: BudgetView) -> str:
    budget = view.budget
    head = (
        "no budget is set; set one with `falkit budget set --total USD`"
        if budget is None
        else f"budget set {ledger_time(budget.set_at)}: {caps_text(Caps.of(budget))}"
    )
    lines = [
        head,
        *(
            []
            if budget is None or budget.allowance is None
            else [_allowance_line(budget.allowance, view.day)]
        ),
        _span_line("total", view.window),
        _span_line(f"today {view.day}", view.today),
        *_split_lines(view),
        "charged is firm; held is a worst case that is still counted until the charge is known",
        outlook_text(view.outlook),
    ]
    return "".join(f"{line}\n" for line in lines)


def _budget_document(budget: Budget | None) -> JsonObject | None:
    if budget is None:
        return None
    document: JsonObject = {
        "total_usd": budget.total_usd,
        "daily_usd": budget.daily_usd,
        "confirm_above_usd": budget.confirm_above_usd,
        "since": budget.since,
        "set_at": ledger_time(budget.set_at),
    }
    allowance = budget.allowance
    if allowance is not None:
        document["allowance"] = allowance_document(allowance)
    return document


def _span_document(span: Span) -> JsonObject:
    return {
        "cap_usd": span.cap_usd,
        "charged_usd": span.spent.charged_usd,
        "held_usd": span.spent.held_usd,
        "left_usd": span.left_usd,
    }


def _totals_document(totals: Totals) -> JsonObject:
    return {"charged_usd": totals.charged_usd, "held_usd": totals.held_usd}


def _project_document(project: FolderSpend) -> JsonObject:
    return {
        "folder": str(project.folder),
        "calls": project.calls,
        **_totals_document(project.inside.window),
        "today": _totals_document(project.inside.today),
        "elsewhere": {
            "calls": project.outside_calls,
            "no_folder_calls": project.unplaced,
            **_totals_document(project.outside),
        },
    }


def _series_document(series: SeriesSpend) -> JsonObject:
    return {
        "series_id": series.tie.series_id,
        "plans": list(series.tie.plan_ids),
        "calls": series.calls,
        **_totals_document(series.inside.window),
        "today": _totals_document(series.inside.today),
        "elsewhere": {
            "calls": series.outside_calls,
            "untied_calls": series.untied,
            **_totals_document(series.outside),
        },
    }


def show_document(view: BudgetView) -> JsonObject:
    document: JsonObject = {
        "budget": _budget_document(view.budget),
        "total": _span_document(view.window),
        "today": {"day": view.day, **_span_document(view.today)},
    }
    if view.project is not None:
        document["project"] = _project_document(view.project)
    if view.series is not None:
        document["series"] = _series_document(view.series)
    document["guard"] = outlook_document(view.outlook)
    return document
