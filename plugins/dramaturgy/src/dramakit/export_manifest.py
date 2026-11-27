"""The assembly manifest of a package: a skeleton with every shot, stem and cue planned."""

from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

from dramakit.export_brand import build_brand
from dramakit.export_context import ExportContext
from dramakit.export_cues import build_cues
from dramakit.export_index import PackageIndex
from dramakit.export_model import (
    Entry,
    Export,
    ExportKind,
    JsonObject,
    Tally,
    contract_version,
    manifest_id,
    plan_id,
)
from dramakit.export_project import build_project
from dramakit.export_refs import Folders
from dramakit.export_shots import build_shots
from dramakit.export_stems import build_stems
from dramakit.export_validate import fit_to_contract
from dramakit.export_version import VersionExport, VersionOf
from dramakit.package import SeriesLink
from dramakit.package_song import VOCAL_STEM_PATH
from dramakit.series_loader import SeriesBibleError, load_bible
from dramakit.series_model import Bible, SeriesClip
from dramakit.subject import Subject
from dramakit.text import is_blank
from dramakit.validate import require_text

LOG = logging.getLogger(__name__)


def build_manifest(
    subject: Subject,
    created_at: str,
    has_plan: bool,
    folders: Folders | None = None,
    version: VersionOf | None = None,
) -> Export:
    """The manifest skeleton of a package, in memory: `created_at` is a UTC time such as
    2026-10-25T09:30:00Z, `has_plan` says if a plan goes with it, `folders` lets it read files,
    and `version` makes it the manifest of a version, from the package that version derives.
    """
    package = subject.package
    tally = Tally()
    for path, note in () if version is None else version.notes:
        tally.note(path, note)
    ctx = ExportContext(subject, PackageIndex(package), tally, folders or Folders())
    project = build_project(ctx) or {}
    vocal_stem = _vocal_stem(ctx)
    if vocal_stem is not None:
        project["vocal_stem"] = vocal_stem
    if ctx.brief.series is not None:
        project.update(_series(ctx, ctx.brief.series))
    brand = build_brand(ctx)
    if brand is not None:
        project["brand"] = brand
    shots = build_shots(ctx)
    if version is not None:
        _reuse_windows(shots, version)
    stems = build_stems(ctx)
    cues = build_cues(ctx, stems.voices)
    if not package.shots:
        tally.problem("shots", "the package has no shot to put in a manifest")
    document: JsonObject = {
        "contract_version": contract_version(ExportKind.ASSEMBLY_MANIFEST),
        "manifest_id": manifest_id(package.package_id) if version is None else version.manifest_id,
        "created_at": require_text(created_at, "the time the manifest is made"),
        "sources": _sources(package.package_id, has_plan),
    }
    if version is not None:
        document["version"] = version.block
    film_folder = _film_folder(ctx)
    if film_folder is not None:
        document["film_folder"] = film_folder
    document["project"] = project
    document["shots"] = [entry.data for entry in shots]
    if stems.entries:
        document["stems"] = [entry.data for entry in stems.entries]
    if cues:
        document["cues"] = [entry.data for entry in cues]
    if not tally.problem_count:
        # A manifest with problems is partial, so the contract would only repeat them.
        fit_to_contract(
            ExportKind.ASSEMBLY_MANIFEST, document, _origins(shots, stems.entries, cues), tally
        )
    LOG.info(
        "%s: manifest of %d shots, %d stems, %d cues, %d problems, %d parts left out",
        package.package_id,
        len(shots),
        len(stems.entries),
        len(cues),
        tally.problem_count,
        len(tally.left_out),
    )
    counts = {"shots": len(shots), "stems": len(stems.entries), "cues": len(cues)}
    return Export(
        ExportKind.ASSEMBLY_MANIFEST, document, tally.problems, tally.left_out, counts, tally.notes
    )


def version_manifest(
    subject: Subject, created_at: str, has_plan: bool, cut: VersionExport, folders: Folders | None
) -> Export:
    """The manifest of a version: the master's is made first, for the take windows it reuses."""
    master = build_manifest(subject, created_at, has_plan, folders)
    derived = replace(subject, package=cut.package())
    return build_manifest(derived, created_at, has_plan, folders, cut.of(master.document))


def _reuse_windows(shots: tuple[Entry, ...], version: VersionOf) -> None:
    """Each kept shot shows the stretch of the master's take that the version keeps."""
    for shot in shots:
        window = version.windows.get(str(shot.data.get("shot_id")))
        if window is not None:
            shot.data.pop("take_from", None)
            shot.data.update(window)


def _film_folder(ctx: ExportContext) -> str | None:
    """The folder of the film as the manifest names it, None for a package that names none."""
    film = ctx.brief.film_folder
    if film is None:
        return None
    if not film.strip():
        ctx.tally.problem("brief.film_folder", "the folder of the film is empty")
        return None
    named = ctx.folders.film_folder(film)
    LOG.debug(
        "%s: the film folder %s reads %s from the manifest", ctx.package.package_id, film, named
    )
    return named


def _vocal_stem(ctx: ExportContext) -> JsonObject | None:
    """The voice alone of the song, for the conform to transcribe and map; None without one, and
    None without the package folder, since the hash goes on only once it is that of the file.
    """
    stem = ctx.vocal_stem
    if stem is None:
        return None
    if is_blank(stem.file):
        ctx.tally.problem(f"{VOCAL_STEM_PATH}.file", "the vocal stem names no file")
        return None
    if ctx.folders.located(stem.file) is None:
        ctx.tally.leave_out(
            VOCAL_STEM_PATH,
            "project.vocal_stem, since without a package folder its file is not looked at and its "
            "hash is not checked",
        )
        return None
    return {"file": ctx.folders.manifest_file(stem.file), "sha256": stem.sha256}


def _series(ctx: ExportContext, link: SeriesLink) -> JsonObject:
    """The series block and the series' loudness target, read from the bible the brief names; the
    bible is read only once the package folder is known, as files are."""
    block: JsonObject = {"series_id": link.series_id, "episode": link.episode}
    path = ctx.folders.located(link.bible)
    if path is None:
        ctx.tally.leave_out(
            "brief.series.bible",
            "the look, intro and outro of project.series and project.loudness_target, since "
            "without a package folder the bible is not read",
        )
        return {"series": block}
    try:
        bible = load_bible(path)
    except SeriesBibleError as error:
        ctx.tally.problem("brief.series.bible", str(error))
        return {"series": block}
    if bible.series_id != link.series_id:
        ctx.tally.problem(
            "brief.series.series_id",
            f"the brief names the series {link.series_id}, the bible {link.bible} is "
            f"{bible.series_id}",
        )
        return {"series": block}
    _note_unheld_subjects(ctx, bible)
    block.update(_library(ctx, bible, path.parent))
    found: JsonObject = {"series": block}
    loudness = bible.format.loudness_target
    if loudness is not None:
        target: JsonObject = {"integrated_lufs": loudness.integrated_lufs}
        if loudness.true_peak_dbtp is not None:
            target["true_peak_dbtp"] = loudness.true_peak_dbtp
        found["loudness_target"] = target
    LOG.info(
        "%s: episode %d of %s, library parts %s",
        ctx.package.package_id,
        link.episode,
        link.series_id,
        sorted(set(block) - {"series_id", "episode"}) or "none",
    )
    return found


def _note_unheld_subjects(ctx: ExportContext, bible: Bible) -> None:
    """Tells now of a delta subject the bible lacks, which `series close` would refuse later."""
    delta = ctx.package.series_delta
    if delta is None:
        return
    named = [
        *((f"states_started[{n}]", each.subject) for n, each in enumerate(delta.states_started)),
        *((f"exits[{n}]", each.subject) for n, each in enumerate(delta.exits)),
        *((f"returns[{n}]", each.subject) for n, each in enumerate(delta.returns)),
    ]
    facts = {fact.id: fact for fact in ctx.package.script.facts}
    for index, established in enumerate(delta.facts_established):
        owner = facts[established.fact].subject_id
        if owner is not None and owner not in bible.subjects:
            LOG.warning(
                "series_delta.facts_established[%d] names %r, which the bible lacks", index, owner
            )
            ctx.tally.note(
                f"series_delta.facts_established[{index}].fact",
                f"the fact {established.fact} has the subject_id {owner!r}, no character, place "
                "or prop of the bible, so `series close` refuses this delta; add the subject to "
                "the bible with `series edit` first",
            )
    for place, subject in named:
        if subject not in bible.subjects:
            LOG.warning("series_delta.%s names %r, which the bible does not hold", place, subject)
            ctx.tally.note(
                f"series_delta.{place}.subject",
                f"{subject!r} is no character, place or prop of the bible, so `series close` "
                "refuses this delta; add it to the bible with `series edit` first",
            )


def _library(ctx: ExportContext, bible: Bible, folder: Path) -> JsonObject:
    """The library files every episode shares; the bible names them from its own folder."""
    library = bible.library
    found: JsonObject = {}
    if library.look is not None:
        look = library.look
        file = ctx.folders.manifest_file(str(folder / look.file))
        found["look"] = {"file": file, "sha256": look.sha256, "kind": look.kind.value}
    for name, clip in (("intro", library.intro), ("outro", library.outro)):
        if clip is not None:
            found[name] = _clip(ctx, clip, folder)
    return found


def _clip(ctx: ExportContext, clip: SeriesClip, folder: Path) -> JsonObject:
    file = ctx.folders.manifest_file(str(folder / clip.file))
    return {"file": file, "sha256": clip.sha256, "length_s": clip.length_s}


def _sources(package_id: str, has_plan: bool) -> JsonObject:
    sources: JsonObject = {"package_id": package_id}
    if has_plan:
        sources["plan_id"] = plan_id(package_id)
    return sources


def _origins(
    shots: tuple[Entry, ...], stems: tuple[Entry, ...], cues: tuple[Entry, ...]
) -> dict[str, str]:
    """The part of the package each entry came from, by the place of the entry in the document."""
    sections = {"shots": shots, "stems": stems, "cues": cues}
    return {
        f"{name}[{place}]": entry.origin
        for name, entries in sections.items()
        for place, entry in enumerate(entries)
    }
