"""The time sources a part takes as parameters, so that a test can fix the moment."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

Clock = Callable[[], float]  # seconds since the epoch, as time.time answers
Today = Callable[[], date]
