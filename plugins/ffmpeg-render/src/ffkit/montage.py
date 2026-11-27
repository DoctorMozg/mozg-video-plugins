"""Cheap, honest facts about the rhythm of a cut: its shot lengths and their spread."""

from __future__ import annotations

import statistics

# Evidence: the shot lengths of films vary in a 1/f way, and the average falls over the decades
# (Cutting et al. 2010, 2018). Only the cut-off below is a heuristic, and is labelled as one.
NEAR_UNIFORM_CV = 0.15


def describe_lengths(seconds: list[float]) -> str:
    """The shot lengths, their average and, for a cut of three shots or more, a note when they
    barely vary."""
    lines = [
        "shot lengths (s): " + " ".join(f"{each:.2f}" for each in seconds),
    ]
    average = statistics.fmean(seconds)
    summary = f"average shot length {average:.2f} s"
    if len(seconds) >= 3:
        spread = statistics.pstdev(seconds) / average
        summary += f", spread (stdev over mean) {spread:.2f}"
        lines.append(summary)
        if spread < NEAR_UNIFORM_CV:
            lines.append(
                "note: near-uniform lengths. Shot lengths in finished films vary in a 1/f way "
                "(Cutting et al.), so a metronome of equal shots can read as mechanical; the "
                f"{NEAR_UNIFORM_CV} cut-off is a heuristic, not a measured rule"
            )
    else:
        lines.append(summary)
    return "\n".join(lines)
