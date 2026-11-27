"""How estimates are shown: text blocks, a total, JSON documents, the notice about old rows."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from falkit.config import STALE_AFTER_DAYS
from falkit.estimate import Estimate, StaleFact
from falkit.estimate_core import PRECISION, usd
from falkit.estimate_reserve import CandidateTakes, JudgeReserve, RedrawReserve, RelipReserve
from falkit.models import Fact
from falkit.price_compare import Comparison, mismatch_text, quoted_text
from falkit.text import one_line

JsonObject = dict[str, object]
# What fal last quoted for an outcome's endpoint, by outcome name; an outcome left out has none.
Quotes = Mapping[str, Comparison]


@dataclass(frozen=True)
class Priced:
    name: str
    estimate: Estimate

    @property
    def endpoint(self) -> str:
        return self.estimate.endpoint


@dataclass(frozen=True)
class Unpriced:
    name: str
    endpoint: str
    problem: str


Outcome = Priced | Unpriced


@dataclass(frozen=True)
class Totals:
    requests: int
    priced: int
    expected_usd: float
    worst_case_usd: float

    @property
    def unpriced(self) -> int:
        return self.requests - self.priced


def totals_of(outcomes: Sequence[Outcome]) -> Totals:
    estimates = [outcome.estimate for outcome in outcomes if isinstance(outcome, Priced)]
    return Totals(
        requests=len(outcomes),
        priced=len(estimates),
        expected_usd=round(sum(e.expected_usd for e in estimates), PRECISION),
        worst_case_usd=round(sum(e.worst_case_usd for e in estimates), PRECISION),
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _heading(outcome: Outcome) -> str:
    name, endpoint = one_line(outcome.name), one_line(outcome.endpoint)
    return endpoint if name == endpoint else f"{name}  {endpoint}"


def _price_sources(facts: Sequence[Fact]) -> dict[tuple[str, str], list[str]]:
    """The fact ids of the money rows read, grouped by (source url, day read)."""
    sources: dict[tuple[str, str], list[str]] = {}
    for fact in facts:
        if fact.id.partition(":")[2].startswith("usd_"):
            sources.setdefault((fact.source_url, fact.verified_on.isoformat()), []).append(fact.id)
    return sources


def outcome_text(outcome: Outcome, quote: Comparison | None = None) -> str:
    """One request as a block of lines: its heading, its working, its price, its questions."""
    lines = [_heading(outcome)]
    if isinstance(outcome, Unpriced):
        lines.append(f"  cannot be priced: {one_line(outcome.problem)}")
    else:
        estimate = outcome.estimate
        lines += [f"  {one_line(line)}" for line in estimate.lines]
        lines.append(
            f"  expected {usd(estimate.expected_usd)}, worst case {usd(estimate.worst_case_usd)}"
        )
        for url, day in _price_sources(estimate.facts):
            lines.append(f"  price: {one_line(url)}, read {day}")
        if quote is not None:
            lines.append(f"  fal quoted: {one_line(quoted_text(quote))}")
            mismatch = mismatch_text(quote)
            if mismatch is not None:
                lines.append(f"  MISMATCH: {one_line(mismatch)}")
        lines += [f"  ask: {one_line(ask)}" for ask in estimate.asks]
    return "\n".join(lines) + "\n"


def _included(*parts: tuple[str, float]) -> str:
    kept = [name for name, money in parts if money > 0]
    if not kept:
        return ""
    named = kept[0] if len(kept) == 1 else f"{', '.join(kept[:-1])} and {kept[-1]}"
    return f" ({named} included)"


def total_text(
    totals: Totals,
    reserve_usd: float = 0.0,
    redraw_usd: float = 0.0,
    relip_usd: float = 0.0,
    *,
    candidates: CandidateTakes | None = None,
) -> str:
    """The total line; the reserves count in the worst case, never in the expected, while
    candidates are planned takes and count in both."""
    if totals.unpriced:
        scope = f"{_count(totals.priced, 'priced request')} ({totals.unpriced} cannot be priced)"
    else:
        scope = _count(totals.requests, "request")
    more_expected = 0.0 if candidates is None else candidates.expected_usd
    more_worst = 0.0 if candidates is None else candidates.usd
    expected = round(totals.expected_usd + more_expected, PRECISION)
    worst = round(
        totals.worst_case_usd + more_worst + reserve_usd + redraw_usd + relip_usd, PRECISION
    )
    kept = _included(
        ("candidates", more_worst),
        ("judge fixes", reserve_usd),
        ("redraws", redraw_usd),
        ("relips", relip_usd),
    )
    return f"total of {scope}: expected {usd(expected)}, worst case {usd(worst)}{kept}\n"


def _notes(notes: Sequence[str]) -> list[str]:
    return [f"  note: {one_line(note)}" for note in notes]


def candidate_text(takes: CandidateTakes) -> str:
    """The takes past the first of each key request, in a line, and how the user skips them."""
    how = "by default" if takes.by_default else "as the user set"
    keys = _count(takes.keys, "key request")
    if takes.n == 1:
        lines = [f"candidates   none: one take of each of {keys}, {how}"]
    else:
        more = _count(takes.n - 1, "more take")
        lines = [
            f"candidates   {more} of each of {keys} ({takes.n} each, {how}): "
            f"expected {usd(takes.expected_usd)}, worst case {usd(takes.usd)}",
            "  note: `falkit plan candidates PLAN --n 1` makes one take of each key request "
            "and no pick",
        ]
    lines += _notes(takes.notes)
    return "".join(f"{line}\n" for line in lines)


def reserve_text(reserve: JudgeReserve) -> str:
    """The edits the judge may add, in a line and the notes; empty when none is kept for."""
    lines: list[str] = []
    if reserve.lines:
        edits = _count(reserve.edits, "edit")
        stills = _count(len(reserve.lines), "still")
        lines.append(
            f"judge fixes  up to {edits} of {stills}: {usd(reserve.usd)} in the worst case"
        )
    lines += _notes(reserve.notes)
    return "".join(f"{line}\n" for line in lines)


def redraw_text(reserve: RedrawReserve) -> str:
    """The redraws the judge may add, in a line and the notes; empty when none is kept for."""
    lines: list[str] = []
    if reserve.lines:
        redraws = _count(reserve.redraws, "redraw")
        requests = _count(len(reserve.lines), "request")
        lines.append(
            f"redraws      up to {redraws} of {requests}: {usd(reserve.usd)} in the worst case"
        )
    lines += _notes(reserve.notes)
    return "".join(f"{line}\n" for line in lines)


def relip_text(reserve: RelipReserve) -> str:
    """The relips the judge may offer, in a line and the notes; empty when none is kept for."""
    lines: list[str] = []
    if reserve.lines:
        relips = _count(reserve.relips, "relip")
        price = usd(reserve.usd)
        lines.append(f"relips       up to {relips}, one a speaking take: {price} in the worst case")
    lines += _notes(reserve.notes)
    return "".join(f"{line}\n" for line in lines)


def plan_text(
    outcomes: Sequence[Outcome],
    reserve: JudgeReserve | None = None,
    redraws: RedrawReserve | None = None,
    relips: RelipReserve | None = None,
    *,
    candidates: CandidateTakes | None = None,
    quotes: Quotes | None = None,
) -> str:
    """Every request's block, the candidates and the judge's reserves if any, and the total."""
    saved = {} if quotes is None else quotes
    kept = JudgeReserve() if reserve is None else reserve
    drawn = RedrawReserve() if redraws is None else redraws
    synced = RelipReserve() if relips is None else relips
    blocks = [outcome_text(outcome, saved.get(outcome.name)) for outcome in outcomes]
    shown = "" if candidates is None else candidate_text(candidates)
    shown += reserve_text(kept) + redraw_text(drawn) + relip_text(synced)
    if shown:
        blocks.append(shown)
    total = total_text(totals_of(outcomes), kept.usd, drawn.usd, synced.usd, candidates=candidates)
    return "\n".join([*blocks, total])


def _stale_document(stale: StaleFact) -> JsonObject:
    return {
        "fact": stale.fact.id,
        "age_days": stale.age_days,
        "verified_on": stale.fact.verified_on.isoformat(),
        "source_url": stale.fact.source_url,
    }


def _live_document(quote: Comparison | None) -> JsonObject | None:
    if quote is None:
        return None
    row, difference = quote.saved.row, quote.difference
    return {
        "seen_on": quote.saved.day.isoformat(),
        "unit_price": row.unit_price,
        "unit": row.unit,
        "percent": None if difference is None else difference.percent,
        "mismatch": mismatch_text(quote),
        "not_compared": quote.reason or None,
    }


def estimate_document(estimate: Estimate, quote: Comparison | None = None) -> JsonObject:
    return {
        "endpoint": estimate.endpoint,
        "model": estimate.model,
        "expected_usd": estimate.expected_usd,
        "worst_case_usd": estimate.worst_case_usd,
        "lines": list(estimate.lines),
        "asks": list(estimate.asks),
        "facts": [fact.id for fact in estimate.facts],
        "stale": [_stale_document(stale) for stale in estimate.stale],
        "sources": [
            {"facts": ids, "source_url": url, "verified_on": day}
            for (url, day), ids in _price_sources(estimate.facts).items()
        ],
        "live": _live_document(quote),
    }


def _outcome_document(outcome: Outcome, quote: Comparison | None) -> JsonObject:
    if isinstance(outcome, Unpriced):
        return {
            "id": outcome.name,
            "endpoint": outcome.endpoint,
            "estimate": None,
            "problem": outcome.problem,
        }
    return {
        "id": outcome.name,
        "endpoint": outcome.endpoint,
        "estimate": estimate_document(outcome.estimate, quote),
        "problem": None,
    }


def _reserve_document(reserve: JudgeReserve) -> JsonObject:
    return {
        "edits": reserve.edits,
        "usd": reserve.usd,
        "stills": [
            {"request": line.request, "edits_left": line.edits_left, "edit_usd": line.edit_usd}
            for line in reserve.lines
        ],
        "notes": list(reserve.notes),
    }


def _redraw_document(reserve: RedrawReserve) -> JsonObject:
    return {
        "redraws": reserve.redraws,
        "usd": reserve.usd,
        "requests": [
            {
                "request": line.request,
                "redraws_left": line.redraws_left,
                "redraw_usd": line.redraw_usd,
            }
            for line in reserve.lines
        ],
        "notes": list(reserve.notes),
    }


def _relip_document(reserve: RelipReserve) -> JsonObject:
    return {
        "relips": reserve.relips,
        "usd": reserve.usd,
        "takes": [{"request": line.request, "relip_usd": line.relip_usd} for line in reserve.lines],
        "notes": list(reserve.notes),
    }


def _candidates_document(takes: CandidateTakes) -> JsonObject:
    return {
        "n": takes.n,
        "by_default": takes.by_default,
        "key_requests": takes.keys,
        "takes": takes.takes,
        "expected_usd": takes.expected_usd,
        "usd": takes.usd,
        "requests": [
            {
                "request": line.request,
                "more": line.more,
                "take_expected_usd": line.expected_usd,
                "take_worst_case_usd": line.worst_case_usd,
            }
            for line in takes.lines
        ],
        "notes": list(takes.notes),
    }


def plan_document(
    plan: str,
    outcomes: Sequence[Outcome],
    reserve: JudgeReserve | None = None,
    redraws: RedrawReserve | None = None,
    relips: RelipReserve | None = None,
    *,
    candidates: CandidateTakes | None = None,
    quotes: Quotes | None = None,
) -> JsonObject:
    saved = {} if quotes is None else quotes
    totals = totals_of(outcomes)
    total: JsonObject = {
        "requests": totals.requests,
        "priced": totals.priced,
        "unpriced": totals.unpriced,
        "expected_usd": totals.expected_usd,
        "worst_case_usd": totals.worst_case_usd,
    }
    document: JsonObject = {
        "plan": plan,
        "requests": [_outcome_document(outcome, saved.get(outcome.name)) for outcome in outcomes],
        "total": total,
    }
    fixes_usd = 0.0 if reserve is None else reserve.usd
    redraws_usd = 0.0 if redraws is None else redraws.usd
    relips_usd = 0.0 if relips is None else relips.usd
    candidates_usd = 0.0 if candidates is None else candidates.usd
    if candidates is not None:
        total["candidates_usd"] = candidates_usd
        total["expected_with_candidates_usd"] = round(
            totals.expected_usd + candidates.expected_usd, PRECISION
        )
        total["worst_case_with_candidates_usd"] = round(
            totals.worst_case_usd + candidates_usd, PRECISION
        )
        document["candidates"] = _candidates_document(candidates)
    if reserve is not None:
        total["judge_fixes_usd"] = reserve.usd
        total["worst_case_with_judge_fixes_usd"] = round(
            totals.worst_case_usd + fixes_usd, PRECISION
        )
        document["judge_fixes"] = _reserve_document(reserve)
    if redraws is not None:
        total["redraws_usd"] = redraws.usd
        document["redraws"] = _redraw_document(redraws)
    if relips is not None:
        total["relips_usd"] = relips.usd
        document["relips"] = _relip_document(relips)
    if reserve is not None or redraws is not None or relips is not None:
        # Every reserve in one figure: the most the plan could cost if the judge uses every one.
        total["worst_case_with_reserves_usd"] = round(
            totals.worst_case_usd + candidates_usd + fixes_usd + redraws_usd + relips_usd,
            PRECISION,
        )
    return document


def stale_notice(outcomes: Sequence[Outcome]) -> str:
    """A warning that names each old row once, with where to check it; empty if none is old."""
    rows: dict[str, StaleFact] = {}
    for outcome in outcomes:
        if isinstance(outcome, Priced):
            for stale in outcome.estimate.stale:
                rows.setdefault(stale.fact.id, stale)
    if not rows:
        return ""
    head = (
        f"falkit: warning: {_count(len(rows), 'price row')} older than {STALE_AFTER_DAYS} days; "
        "check the vendor pages again before relying on the estimate"
    )
    details = [
        f"  {one_line(stale.fact.id)}: {stale.age_days} days old "
        f"(checked {stale.fact.verified_on.isoformat()}), {one_line(stale.fact.source_url)}"
        for stale in rows.values()
    ]
    return "\n".join([head, *details]) + "\n"
