"""Both exports of a package, made together, since the manifest points back to the plan."""

from __future__ import annotations

from dataclasses import dataclass

from dramakit.export_manifest import build_manifest
from dramakit.export_model import Export, ExportKind
from dramakit.export_plan import build_plan
from dramakit.export_refs import Folders
from dramakit.subject import Subject


@dataclass(frozen=True)
class PackageExports:
    plan: Export
    manifest: Export

    def of(self, kind: ExportKind) -> Export:
        return self.plan if kind is ExportKind.GENERATION_PLAN else self.manifest


def build_exports(
    subject: Subject, created_at: str, folders: Folders | None = None
) -> PackageExports:
    """The generation plan and the assembly manifest of a package, in memory."""
    plan = build_plan(subject, folders)
    # A package that generates nothing has no plan, so the manifest has none to point back to.
    manifest = build_manifest(subject, created_at, not plan.is_empty, folders)
    return PackageExports(plan, manifest)
