"""Choose output frames immediately around events on a rendered timeline."""

from bisect import bisect_left
from collections.abc import Iterable, Sequence


def event_frames(times: Sequence[float], events: Iterable[float], stepping: int = 1) -> set[int]:
    """The frame where a key takes effect and its two neighbors, within the take."""
    indices: set[int] = set()
    for event in events:
        index = bisect_left(times, event)
        keyed = -(-index // stepping) * stepping
        indices.update(
            candidate for candidate in range(keyed - 1, keyed + 2) if 0 <= candidate < len(times)
        )
    return indices
