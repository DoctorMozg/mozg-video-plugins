"""A fake timeline laid out as a correct build leaves it, and the auditor that reads it back."""

from __future__ import annotations

from conform_apply_docs import FULL, PlanFiles, PlanSpec, World, lay_out
from dvrkit.conform_audit import AuditScope, TimelineAuditor
from dvrkit.manifest_checks import Finding
from resolve_fakes import FakeItem, FakeTimeline, as_api

Mark = tuple[str, str, str]


class Built:
    """A fake timeline laid out like a plan, and the auditor that reads it back."""

    def __init__(self, world: World, spec: PlanSpec = FULL) -> None:
        self.files: PlanFiles = world.plan(spec)
        self.timeline: FakeTimeline = world.project.pool.CreateEmptyTimeline("dvr r1 conform")
        self.origin = lay_out(self.timeline, self.files.plan)

    def scope(
        self, *, captions: bool | None = None, markers: tuple[int, ...] | None = None
    ) -> AuditScope:
        """What a build of this plan would report it placed, unless the test says otherwise."""
        plan = self.files.plan
        shown = bool(plan.captions) if captions is None else captions
        return AuditScope(
            self.origin, shown, tuple(range(len(plan.markers))) if markers is None else markers
        )

    def audit(self, scope: AuditScope | None = None) -> tuple[Finding, ...]:
        auditor = TimelineAuditor(self.files.plan, scope or self.scope())
        return auditor.audit(as_api(self.timeline))

    def marks(self, scope: AuditScope | None = None) -> list[Mark]:
        return [(item.level, item.code, item.path) for item in self.audit(scope)]

    def item(self, kind: str, track: int, index: int = 0) -> FakeItem:
        return self.timeline.GetItemListInTrack(kind, track)[index]


def answer_none(target: object, method: str) -> None:
    """Makes one method of a fake answer None, as a handle Resolve dropped does."""
    vars(target)[method] = lambda *args, **kwargs: None
