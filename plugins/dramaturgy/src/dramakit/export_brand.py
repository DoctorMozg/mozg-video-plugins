"""The brand kit of a manifest: its name, colours, and the logo and font files with their hashes."""

from __future__ import annotations

import logging

from dramakit.export_context import ExportContext
from dramakit.export_files import file_fields
from dramakit.export_model import JsonObject

LOG = logging.getLogger(__name__)


def build_brand(ctx: ExportContext) -> JsonObject | None:
    """`project.brand` from the brief's brand, None when the brief gives none; a file that cannot be
    hashed, since no package folder is known, is left out with the reason told.
    """
    brand = ctx.brief.brand
    if brand is None:
        return None
    block: JsonObject = {"name": brand.name}
    for key, name in (("logo", brand.logo), ("font", brand.font)):
        if name is None:
            continue
        hashed = _hashed(ctx, name, f"brief.brand.{key}")
        if hashed is not None:
            block[key] = hashed
    if brand.colours:
        block["colours"] = list(brand.colours)
    if brand.clear_zone is not None:
        block["clear_zone"] = brand.clear_zone
    LOG.info("brand %s: %s", brand.name, sorted(set(block) - {"name"}) or "name alone")
    return block


def _hashed(ctx: ExportContext, name: str, where: str) -> JsonObject | None:
    fields = file_fields(ctx, name, where)
    if fields is None:
        return None
    sha = fields.get("sha256")
    if not isinstance(sha, str):
        ctx.tally.leave_out(where, f"{where}, since without a package folder it is not hashed")
        return None
    return {"file": fields["file"], "sha256": sha}
