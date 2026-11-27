"""Delivers a master for one platform: the plan is made and checked first, the gate runs after."""

from __future__ import annotations

import logging
import math
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from dvrkit.commands import BytesRunner, run_with_closed_stdin
from dvrkit.deliver import DEFAULT_TIMEOUTS, DeliveryError, MasterFormatError, MediaFacts, Timeouts
from dvrkit.deliver_platform import KILO, PlatformRecipe, accepted_format, recipe_for
from dvrkit.deliver_platform_model import Plan, PlatformReport, PlatformRequest
from dvrkit.deliver_run import Deliverer, check_targets
from dvrkit.errors import ResolveError
from dvrkit.platform_specs import DELIVERY, PlatformPreset, PlatformSpecs
from dvrkit.verify_checks import QualityGate
from dvrkit.verify_model import Finding, Level, Verdict
from dvrkit.verify_ruling import bytes_text, range_text
from dvrkit.verify_run import PRESET_STALE, Services

LOG = logging.getLogger(__name__)

SIZE_ESTIMATE_OVER_CAP = "size_estimate_over_cap"
BITS_PER_BYTE = 8


class GateError(DeliveryError):
    """The file was written, but the checks of its platform could not be run on it."""


def free_space(folder: Path) -> int:
    """Bytes a normal user can still write on the folder's filesystem."""
    return shutil.disk_usage(folder).free


@dataclass(frozen=True)
class DeliveryTools:
    """What a delivery leans on from outside; a test replaces these, a real run keeps them."""

    run: BytesRunner = run_with_closed_stdin
    timeouts: Timeouts = DEFAULT_TIMEOUTS
    free_bytes: Callable[[Path], int] = free_space
    services: Services = field(default_factory=Services)


@dataclass(frozen=True)
class _Prepared:
    specs: PlatformSpecs
    deliverer: Deliverer
    plan: Plan


def estimate_bytes(recipe: PlatformRecipe, seconds: float) -> int:
    """The size of a file that runs at the target rates for the whole length."""
    return math.ceil((recipe.video_kbps + recipe.audio_kbps) * KILO * seconds / BITS_PER_BYTE)


def required_duration(recipe: PlatformRecipe, master: MediaFacts) -> None:
    """Refuses a master of a length the platform does not take, with the platform's numbers."""
    allowed = recipe.duration
    if allowed is None or allowed.contains(master.duration):
        return
    rows = ", ".join(recipe.choice("duration_s").evidence)
    raise DeliveryError(
        f"the master is {master.duration:.2f} s long, but {recipe.platform} takes "
        f"{range_text(allowed, ' s')} ({rows})"
    )


def over_cap_warning(recipe: PlatformRecipe, estimate: int) -> tuple[Finding, ...]:
    cap = recipe.byte_cap
    if cap is None or estimate <= cap:
        return ()
    message = (
        f"at the target rates the file would be about {bytes_text(estimate)}, over the "
        f"{bytes_text(cap)} {recipe.platform} takes; the encode may still come in under it"
    )
    sources = recipe.choice("file_size_max").sources
    return (Finding(Level.WARN, SIZE_ESTIMATE_OVER_CAP, message, estimate, cap, sources),)


def stale_warnings(specs: PlatformSpecs, platform: str, today: date) -> tuple[Finding, ...]:
    """The rows of the platform and of the delivery recipe that were fetched too long ago."""
    rows = [row for row in specs.stale_rows(today) if row.scope in (platform, DELIVERY)]
    if not rows:
        return ()
    age = (today - min(row.fetched_on for row in rows)).days
    message = (
        f"{len(rows)} row(s) of the {platform} preset and the master recipe were fetched up to "
        f"{age} days ago, more than {specs.max_age_days}: their thresholds may have changed"
    )
    sources = tuple(sorted({row.source_id for row in rows}))
    return (Finding(Level.WARN, PRESET_STALE, message, age, specs.max_age_days, sources),)


def _master_facts(deliverer: Deliverer, preset: PlatformPreset, master: Path) -> MediaFacts:
    try:
        return deliverer.require_master(master)
    except MasterFormatError as error:
        spec = deliverer.spec
        raise MasterFormatError(
            f"{error}; {preset.name} itself takes {accepted_format(preset)}, but this recipe "
            f"delivers only {spec.width}x{spec.height} at {spec.fps:g} fps "
            f"with {spec.sample_rate} Hz sound"
        ) from error


class PlatformDeliverer:
    """Delivers one master as a platform's upload file and runs the platform's gate on it."""

    def __init__(self, tools: DeliveryTools | None = None) -> None:
        self._tools = tools or DeliveryTools()

    def plan(self, request: PlatformRequest) -> Plan:
        """Everything that can be known and refused before a byte is written."""
        return self._prepare(request).plan

    def deliver(self, request: PlatformRequest) -> PlatformReport:
        """Writes the cover, encodes the master for the platform and judges the file by the gate.
        A file that fails the gate is kept: the report says which checks it failed."""
        prepared = self._prepare(request)
        # The plan holds the facts of the master already, so it is not probed a second time.
        delivery = prepared.deliverer.deliver(
            request.master, request.out, request.cover, request.cover_at, facts=prepared.plan.master
        )
        verdict = self._judge(request, prepared.specs)
        report = PlatformReport(request, prepared.plan, delivery, verdict)
        LOG.info(
            "%s: %d QC problem(s), failed check(s): %s",
            request.platform,
            len(delivery.problems),
            ", ".join(report.failed_checks) or "none",
        )
        return report

    def _prepare(self, request: PlatformRequest) -> _Prepared:
        tools = self._tools
        specs = tools.services.load_specs()
        recipe = recipe_for(specs, request.platform)
        deliverer = Deliverer(recipe.spec, tools.run, tools.timeouts)
        master = _master_facts(deliverer, specs.platform(request.platform), request.master)
        check_targets(request.out, request.cover)
        required_duration(recipe, master)
        estimate = estimate_bytes(recipe, master.duration)
        free = self._free_after(request, estimate)
        plan = Plan(
            recipe=recipe,
            master=master,
            estimate_bytes=estimate,
            free_bytes=free,
            reserve_bytes=request.reserve_bytes,
            folder=request.out.parent,
            warnings=over_cap_warning(recipe, estimate),
        )
        LOG.info(
            "plan for %s: about %s of %s free, %d k video + %d k audio for %.2f s",
            request.platform,
            bytes_text(estimate),
            bytes_text(free),
            recipe.video_kbps,
            recipe.audio_kbps,
            master.duration,
        )
        return _Prepared(specs, deliverer, plan)

    def _free_after(self, request: PlatformRequest, estimate: int) -> int:
        """The free space of the output folder, once the file and the reserve fit into it."""
        folder = request.out.parent
        try:
            free = self._tools.free_bytes(folder)
        except OSError as error:
            raise DeliveryError(f"cannot read the free space of {folder}: {error}") from error
        if free < estimate + request.reserve_bytes:
            raise DeliveryError(
                f"only {bytes_text(free)} are free in {folder}: the file needs about "
                f"{bytes_text(estimate)} and {request.min_free_gib:g} GiB must stay free "
                "(--min-free-gib)"
            )
        return free

    def _judge(self, request: PlatformRequest, specs: PlatformSpecs) -> Verdict:
        services = self._tools.services
        preset = specs.judged_preset(request.platform)
        try:
            measures = services.measures_for(request.out)
            checks = QualityGate(request.platform, preset, specs.qa_gate(), measures).run()
        except ResolveError as error:
            LOG.error("the gate could not run on %s: %s", request.out, error)
            raise GateError(
                f"{request.out} was written, but its gate could not run: {error}; "
                f"run dvr-verify {request.out} --platform {request.platform}"
            ) from error
        warnings = stale_warnings(specs, request.platform, services.today())
        return Verdict(request.out, request.platform, specs.verified_on, checks, (), warnings)
