"""The logo or title template a cue of the manifest shows, found in the library of the series."""

from __future__ import annotations

import logging
from pathlib import Path

from dramakit.export_context import ExportContext
from dramakit.export_files import file_fields
from dramakit.export_index import Indexed
from dramakit.export_model import JsonObject
from dramakit.export_text import seconds_of, tidy_number
from dramakit.package import Overlay, OverlayLogo
from dramakit.series_loader import SeriesBibleError, load_bible
from dramakit.series_uses import LibraryUses, UnknownLibraryItem

LOG = logging.getLogger(__name__)


class Graphics:
    """Reads the bible the brief names once, when an overlay first needs a library file."""

    def __init__(self, ctx: ExportContext) -> None:
        self._ctx = ctx
        self._read = False
        self._uses: LibraryUses | None = None
        self._folder = Path()

    def blocks(self, overlay: Indexed[Overlay]) -> JsonObject | None:
        """The `logo` or `template` block of the cue of an overlay, `{}` for an overlay that shows
        no library file, None (with the problem told, or the cue left out) when it cannot be."""
        part, tally = overlay.part, self._ctx.tally
        if part.logo is None and part.template is None:
            return {}
        if part.logo is not None and part.logo.library_id is None:
            brand_file = self._brand_logo(overlay)
            return None if brand_file is None else {"logo": _logo_block(part.logo, brand_file)}
        uses = self._library(overlay)
        if uses is None:
            return None
        try:
            if part.logo is not None:
                logo = part.logo
                found = uses.logo(logo.library_id or "")
                return {"logo": _logo_block(logo, (self._file(found.file), found.sha256))}
            assert part.template is not None
            template = part.template
            found = uses.template(template.library_id, template.fields)
            block: JsonObject = {"file": self._file(found.file), "sha256": found.sha256}
            if template.fields:
                block["fields"] = dict(template.fields)
            return {"template": block}
        except UnknownLibraryItem as error:
            tally.problem(overlay.path, str(error))
            return None

    def _brand_logo(self, overlay: Indexed[Overlay]) -> tuple[str, str] | None:
        """The manifest path and hash of the brand's logo file, None with the reason told."""
        brand = self._ctx.brief.brand
        if brand is None or brand.logo is None:
            self._ctx.tally.problem(
                overlay.path, "shows the brand's logo, and the brief's brand gives no logo file"
            )
            return None
        fields = file_fields(self._ctx, brand.logo, overlay.path)
        if fields is None:
            return None
        sha = fields.get("sha256")
        if not isinstance(sha, str):
            self._ctx.tally.leave_out(
                overlay.path, "the brand's logo, since without a package folder it is not hashed"
            )
            return None
        return str(fields["file"]), sha

    def _file(self, file: str) -> str:
        return self._ctx.folders.manifest_file(str(self._folder / file))

    def _library(self, overlay: Indexed[Overlay]) -> LibraryUses | None:
        link = self._ctx.brief.series
        tally = self._ctx.tally
        if link is None:
            tally.problem(overlay.path, "names a library item, and the brief names no series")
            return None
        if not self._read:
            self._read = True
            path = self._ctx.folders.located(link.bible)
            if path is None:
                tally.leave_out(
                    overlay.path,
                    "the logos and title templates of the library, since without a package "
                    "folder the bible is not read",
                )
            else:
                try:
                    self._uses = LibraryUses(load_bible(path).library)
                    self._folder = path.parent
                except SeriesBibleError as error:
                    LOG.warning("the bible %s cannot be read for its graphics: %s", path, error)
        # An unreadable bible is told once by the series block; a missing folder was left out above.
        return self._uses


def _logo_block(logo: OverlayLogo, found: tuple[str, str]) -> JsonObject:
    file, sha256 = found
    block: JsonObject = {
        "file": file,
        "sha256": sha256,
        "position": logo.position.value,
        "size": tidy_number(logo.size),
    }
    if logo.fade is not None:
        fade = {
            name: seconds_of(value)
            for name, value in (("in_s", logo.fade.in_s), ("out_s", logo.fade.out_s))
            if value is not None
        }
        if fade:
            block["fade"] = fade
    return block
