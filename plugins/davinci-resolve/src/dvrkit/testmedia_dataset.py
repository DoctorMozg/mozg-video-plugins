"""Datasets: a folder of test clips and the documents that make it a realistic input."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final, Protocol, runtime_checkable

from dvrkit.cli_io import json_text
from dvrkit.report import clipped
from dvrkit.stamps import utc_stamp
from dvrkit.testmedia_files import refuse_taken, write_text_once
from dvrkit.testmedia_kinds import ClipError, ClipPlan, Scale, require_instance
from dvrkit.testmedia_maker import CLIP_SUFFIX, ClipMaker, MadeClip
from dvrkit.validate import require_text, require_whole

LOG = logging.getLogger(__name__)

# The disk this runs on is nearly full, so a dataset that grows past this is a defect.
MAX_DATASET_BYTES = 40 * 1024 * 1024
INDEX_NAME = "INDEX.md"
DESCRIPTION_NAME = "dataset.json"
JSON_SUFFIX = ".json"
SHOT_STATUSES: Final = ("ok", "refused", "missing", "planned")
FINDING_LEVELS: Final = ("warn", "fail")

# What dvr-probe prints for a file: the level and the rule code.
Finding = tuple[str, str]
# Documents carry fixed dates, so two runs write the same text.
DOCUMENT_EPOCH = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)


def _require_cell(value: object, name: str) -> str:
    """Text that fits one cell of the index table."""
    text = require_text(value, name)
    if "|" in text or "\n" in text:
        raise ValueError(f"{name} may not hold a pipe or a line break, got {clipped(repr(text))}")
    return text


def plain_file_name(name: object, suffix: str) -> str:
    """A name that stays inside its folder and ends in `suffix`."""
    text = require_text(name, "file name")
    if text in (".", "..") or "/" in text or "\\" in text or "\0" in text:
        raise ValueError(f"a file name may not hold a path: {clipped(repr(text))}")
    if not text.endswith(suffix) or text == suffix:
        raise ValueError(f"a file name here must end in {suffix}: {clipped(repr(text))}")
    return text


@dataclass(frozen=True)
class ClipJob:
    """A clip a dataset wants: its file name in the folder and the plan to make it from."""

    name: str
    plan: ClipPlan

    def __post_init__(self) -> None:
        plain_file_name(self.name, CLIP_SUFFIX)
        require_instance(self.plan, ClipPlan, "plan")


@dataclass(frozen=True)
class IndexRow:
    """One clip, or one shot that has no clip, and what each tool should report about it."""

    shot_id: str
    file: str | None
    tests: str
    probe: tuple[Finding, ...]
    shot_status: str
    bind: str
    prepare: str
    kind: str | None = None

    def __post_init__(self) -> None:
        _require_cell(self.shot_id, "shot_id")
        if self.file is not None:
            plain_file_name(self.file, CLIP_SUFFIX)
        for name in ("tests", "bind", "prepare"):
            _require_cell(getattr(self, name), name)
        if self.shot_status not in SHOT_STATUSES:
            raise ValueError(
                f"shot_status must be one of {', '.join(SHOT_STATUSES)}, got {self.shot_status!r}"
            )
        for level, code in self.probe:
            if level not in FINDING_LEVELS:
                raise ValueError(f"a finding level is warn or fail, got {level!r}")
            _require_cell(code, "finding code")
        if (self.file is None) != (self.kind is None):
            raise ValueError("a row has a kind exactly when it has a file")


@runtime_checkable
class DatasetRecipe(Protocol):
    """What a dataset is: the clips to make, the documents around them and the index rows."""

    @property
    def name(self) -> str: ...

    @property
    def summary(self) -> str: ...

    def jobs(self, scale: Scale) -> Sequence[ClipJob]: ...

    def documents(self, scale: Scale, made: Mapping[str, MadeClip]) -> Mapping[str, object]: ...

    def rows(self, scale: Scale) -> Sequence[IndexRow]: ...

    def notes(self, scale: Scale) -> Sequence[str]: ...


@runtime_checkable
class ClipSource(Protocol):
    """The part of ClipMaker a dataset needs; tests hand in a stand-in that makes no video."""

    def check_ready(self, folder: Path) -> None: ...

    def make(self, plan: ClipPlan, target: Path) -> MadeClip: ...


@dataclass(frozen=True)
class WrittenFile:
    path: Path
    size: int
    kind: str | None


@dataclass(frozen=True)
class WrittenDataset:
    name: str
    scale: Scale
    folder: Path
    files: tuple[WrittenFile, ...]

    @property
    def total_bytes(self) -> int:
        return sum(file.size for file in self.files)


def stamp(minutes: int = 0) -> str:
    """A document timestamp: the epoch plus whole minutes, spelled the way the schemas want."""
    return utc_stamp(DOCUMENT_EPOCH + timedelta(minutes=require_whole(minutes, "minutes")))


def require_clips(made: Mapping[str, MadeClip], names: Iterable[str]) -> None:
    """A document describes clips that exist, so one that was not made is the caller's mistake."""
    if not isinstance(made, Mapping):
        raise ValueError(f"made must map clip names to made clips, got {clipped(repr(made))}")
    missing = [name for name in names if name not in made]
    if missing:
        raise ValueError(f"made holds no clip named {', '.join(missing)}")


def _finding_cell(findings: Sequence[Finding]) -> str:
    if not findings:
        return "nothing"
    return ", ".join(
        f"FAIL `{code}`" if level == "fail" else f"`{code}`" for level, code in findings
    )


def _row_line(row: IndexRow) -> str:
    file = "none" if row.file is None else f"`{row.file}`"
    cells = (file, row.shot_id, row.tests, _finding_cell(row.probe), row.bind, row.prepare)
    return "| " + " | ".join(cells) + " |"


def index_markdown(recipe: DatasetRecipe, scale: Scale, rows: Sequence[IndexRow]) -> str:
    """The index a person reads first: one row per clip and per shot that has none."""
    header = "| File | Shot | What it tests | dvr-probe | dvr-manifest bind | dvr-prepare |"
    lines = [
        f"# Test media: {recipe.name}",
        "",
        recipe.summary,
        "",
        f"Made by `dvr-testmedia dataset {recipe.name} --scale {scale.value}`. The clips imitate "
        "defects measured on 226 real generator files; none of them is real footage.",
        "",
        header,
        "|" + " --- |" * 6,
        *(_row_line(row) for row in rows),
        "",
        *(line for note in recipe.notes(scale) for line in (note, "")),
    ]
    return "\n".join(lines)


def _row_document(row: IndexRow, made: Mapping[str, MadeClip]) -> dict[str, object]:
    clip = None if row.file is None else made[row.file]
    return {
        "shot_id": row.shot_id,
        "file": row.file,
        "kind": row.kind,
        "tests": row.tests,
        "bytes": None if clip is None else clip.size,
        "sha256": None if clip is None else clip.sha256,
        "expect": {
            "probe": [{"level": level, "code": code} for level, code in row.probe],
            "shot_status": row.shot_status,
            "bind": row.bind,
            "prepare": row.prepare,
        },
    }


def description_document(
    recipe: DatasetRecipe,
    scale: Scale,
    rows: Sequence[IndexRow],
    made: Mapping[str, MadeClip],
    documents: Sequence[str],
) -> dict[str, object]:
    """The index for programs: the table of INDEX.md, with the size and hash of each clip."""
    require_clips(made, [row.file for row in rows if row.file is not None])
    return {
        "dataset": recipe.name,
        "scale": scale.value,
        "summary": recipe.summary,
        "documents": list(documents),
        "rows": [_row_document(row, made) for row in rows],
    }


def _checked_jobs(jobs: Sequence[ClipJob]) -> list[ClipJob]:
    names = [job.name for job in jobs]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        raise ClipError(f"a dataset names these clips twice: {', '.join(repeated)}")
    if not jobs:
        raise ClipError("a dataset needs at least one clip")
    return list(jobs)


def _checked_documents(documents: Mapping[str, object]) -> list[str]:
    # Clips end in .mp4 and the index in .md, so only the description can be taken by a document.
    names = [plain_file_name(name, JSON_SUFFIX) for name in documents]
    if DESCRIPTION_NAME in names:
        raise ClipError(
            f"a dataset document cannot be named {DESCRIPTION_NAME}, which is the index"
        )
    return names


def _checked_rows(rows: Sequence[IndexRow], clips: Sequence[str]) -> None:
    named = [row.file for row in rows if row.file is not None]
    for name in clips:
        if name not in named:
            raise ClipError(f"the index has no row for {name}")
    for name in named:
        if name not in clips:
            raise ClipError(f"the index has a row for {name}, which is no clip of the dataset")
        if named.count(name) > 1:
            raise ClipError(f"the index has two rows for {name}")


def _document_texts(
    recipe: DatasetRecipe, scale: Scale, made: Mapping[str, MadeClip]
) -> dict[str, str]:
    """The text of every document in the order they are written; the description comes last."""
    rows = list(recipe.rows(scale))
    _checked_rows(rows, list(made))
    documents = recipe.documents(scale, made)
    names = _checked_documents(documents)
    texts = {name: json_text(documents[name]) for name in names}
    texts[INDEX_NAME] = index_markdown(recipe, scale, rows)
    listed = [*texts, DESCRIPTION_NAME]
    texts[DESCRIPTION_NAME] = json_text(description_document(recipe, scale, rows, made, listed))
    return texts


class DatasetWriter:
    """Makes a dataset in a folder of its own; a run that fails leaves no folder behind."""

    def __init__(self, source: ClipSource | None = None) -> None:
        if source is not None and not isinstance(source, ClipSource):
            raise ValueError(f"source must make clips, got {clipped(repr(source))}")
        self._source = ClipMaker() if source is None else source

    def write(
        self, recipe: DatasetRecipe, folder: Path, scale: Scale = Scale.FULL
    ) -> WrittenDataset:
        """Writes the dataset into `folder`, which must not exist yet."""
        if not isinstance(recipe, DatasetRecipe):
            raise ValueError(f"recipe must be a dataset recipe, got {clipped(repr(recipe))}")
        require_instance(folder, Path, "folder")
        require_instance(scale, Scale, "scale")
        jobs = _checked_jobs(recipe.jobs(scale))
        refuse_taken(folder)
        self._source.check_ready(folder.parent)
        try:
            folder.mkdir()
        except FileExistsError as error:
            raise ClipError(f"refusing to overwrite {folder}") from error
        except OSError as error:
            raise ClipError(f"cannot create {folder}: {error}") from error
        LOG.info("writing the dataset %s (%s) into %s", recipe.name, scale.value, folder)
        written: list[Path] = []
        try:
            files = self._fill(recipe, scale, jobs, folder, written)
        except BaseException:
            LOG.warning("the dataset %s failed; removing what was written", recipe.name)
            _clear(folder, written)
            raise
        return WrittenDataset(recipe.name, scale, folder, tuple(files))

    def _fill(
        self,
        recipe: DatasetRecipe,
        scale: Scale,
        jobs: Sequence[ClipJob],
        folder: Path,
        written: list[Path],
    ) -> list[WrittenFile]:
        made = self._make_clips(jobs, folder, written)
        texts = _document_texts(recipe, scale, made)
        files = [WrittenFile(clip.path, clip.size, clip.plan.kind.name) for clip in made.values()]
        for name, text in texts.items():
            write_text_once(folder / name, text)
            written.append(folder / name)
            files.append(WrittenFile(folder / name, len(text.encode("utf-8")), None))
        return files

    def _make_clips(
        self, jobs: Sequence[ClipJob], folder: Path, written: list[Path]
    ) -> dict[str, MadeClip]:
        made: dict[str, MadeClip] = {}
        total = 0
        for job in jobs:
            clip = self._source.make(job.plan, folder / job.name)
            written.append(clip.path)
            made[job.name] = clip
            total += clip.size
            if total > MAX_DATASET_BYTES:
                raise ClipError(
                    f"the clips passed {MAX_DATASET_BYTES // (1024 * 1024)} MB after {job.name}, "
                    "which is too much for this disk"
                )
        return made


def _clear(folder: Path, written: Sequence[Path]) -> None:
    """Removes only what the run wrote; a folder that holds anything else stays."""
    for path in written:
        path.unlink(missing_ok=True)
    try:
        folder.rmdir()
    except OSError as error:
        LOG.warning("the folder %s stays, it holds something else: %s", folder, error)
