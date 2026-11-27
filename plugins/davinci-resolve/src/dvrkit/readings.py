"""What the doctor read from the machine and from Resolve, or why a read failed."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Generic, TypeAlias, TypeVar

from dvrkit.errors import ResolveError
from dvrkit.guard_config import ConfigError
from dvrkit.traps import LedgerError
from dvrkit.validate import require_positive

if TYPE_CHECKING:
    from DaVinciResolveScript import Resolve

logger = logging.getLogger(__name__)

T = TypeVar("T")
T_co = TypeVar("T_co", covariant=True)


@dataclass(frozen=True)
class Read(Generic[T_co]):
    """Read-only, so a `Read` of a tuple of traps is also a `Read` of a tuple of any length."""

    value: T_co


@dataclass(frozen=True)
class Unread:
    problem: str


@dataclass(frozen=True)
class Silent(Unread):
    """The call never returned, which is not the same as a refusal: the other side may be frozen."""


Reading: TypeAlias = Read[T] | Unread


def value_of(reading: Reading[T]) -> T | None:
    """What a reading holds, or None when the read failed."""
    return reading.value if isinstance(reading, Read) else None


@dataclass(frozen=True)
class ResolveFacts:
    """What the running application says about itself, read in one visit."""

    product: str
    build: str
    studio: bool
    project: str | None
    page: str
    volumes: tuple[str, ...]


def read_facts(resolve: Resolve) -> ResolveFacts:
    """One visit to the application; a handle that has stopped answering is a ResolveError."""
    try:
        product = resolve.GetProductName()
        build = resolve.GetVersionString()
        studio = resolve.IsStudio()
        project = resolve.GetProjectManager().GetCurrentProject()
        name = project.GetName() if project is not None else None
        page = resolve.GetCurrentPage()
        volumes = resolve.GetMediaStorage().GetMountedVolumeList()
    except Exception as error:
        # After a crash the native handle raises plain TypeError or AttributeError.
        raise ResolveError(
            f"Resolve stopped answering ({type(error).__name__}: {error})"
        ) from error
    if not product or not build:
        raise ResolveError("Resolve answered, but gave no product name or version")
    return ResolveFacts(
        product=str(product),
        build=str(build),
        studio=bool(studio),
        project=name,
        page=str(page) if page else "unknown",
        volumes=tuple(str(volume) for volume in volumes or ()),
    )


def attempt(what: str, action: Callable[[], T]) -> Reading[T]:
    """Runs one read; a failure becomes the reading's problem, so one bad source hides no other."""
    try:
        return Read(action())
    except (ResolveError, ConfigError, LedgerError, OSError) as error:
        logger.warning("could not read %s: %s", what, error)
        return Unread(str(error) or type(error).__name__)
    except Exception as error:
        # A bug in a probe must show up in the report, not end the run.
        logger.exception("unexpected failure while reading %s", what)
        return Unread(f"unexpected {type(error).__name__}: {error}")


def attempt_within(what: str, seconds: float, action: Callable[[], T]) -> Reading[T]:
    """Like `attempt`, but stops waiting after `seconds`; the call itself is left running."""
    require_positive(seconds, "seconds")
    outcome: list[Reading[T]] = []
    # A call into a frozen Resolve never returns and cannot be cancelled, so it runs in a
    # daemon thread that the process may leave behind.
    worker = threading.Thread(
        target=lambda: outcome.append(attempt(what, action)), daemon=True, name=f"read-{what}"
    )
    worker.start()
    worker.join(seconds)
    # Asked before the outcome is read: a thread that is gone has left its final answer, if any.
    running = worker.is_alive()
    if outcome:
        return outcome[0]
    if running:
        logger.error("no answer to %s within %g s; the call is left running", what, seconds)
        return Silent(f"no answer within {seconds:g} s")
    return Unread("the reading thread ended without an answer")
