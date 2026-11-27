"""The story view: the beats of the package as one table, a column for each field they hold."""

from __future__ import annotations

from dramakit.export_text import seconds_of
from dramakit.package import Beat, Package
from dramakit.view_markdown import Column, document, records, section
from dramakit.view_part import ViewPart

# The first six are the beat table of the story gate; the others show once a beat holds them.
_COLUMNS: tuple[Column[Beat], ...] = (
    Column("id", lambda beat: beat.id),
    Column("start_s", lambda beat: seconds_of(beat.start_s)),
    Column("end_s", lambda beat: seconds_of(beat.end_s)),
    Column("function", lambda beat: beat.function),
    Column("state_change", lambda beat: beat.state_change),
    Column("carried_by", lambda beat: beat.carried_by),
    Column("anchor", lambda beat: beat.anchor, optional=True),
    Column("act", lambda beat: beat.act, optional=True),
    Column("location_id", lambda beat: beat.location_id, optional=True),
    Column("plants", lambda beat: beat.plants, optional=True),
    Column("pays_off", lambda beat: beat.pays_off, optional=True),
)


def story_view(package: Package) -> str:
    return document(
        ViewPart.STORY,
        f"{package.package_id}: story",
        [section("Beats", records(_COLUMNS, package.script.beats))],
    )
