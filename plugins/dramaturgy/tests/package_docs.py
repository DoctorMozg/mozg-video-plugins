"""Subjects that carry the package source, and the small readers the package check tests share."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from dramakit.findings import Issue
from dramakit.package_source import PackageSource
from dramakit.subject import Subject

Json = dict[str, Any]
MakeSubject = Callable[..., Subject]
MakeDocument = Callable[..., Json]
MakeSourced = Callable[..., Subject]


def sourced_maker(
    make_subject: MakeSubject, make_document: MakeDocument, examples_dir: Path
) -> MakeSourced:
    """A maker of subjects as the command hands them in: with the document and the script hash."""

    def make(
        edits: Mapping[str, object] | None = None,
        *,
        base: str = "harbour",
        script: str | None = None,
    ) -> Subject:
        document = make_document(edits, base=base)
        data = (
            script.encode("utf-8")
            if script is not None
            else (examples_dir / document["script"]["file"]).read_bytes()
        )
        subject = make_subject(edits, base=base, script=script)
        return replace(subject, source=PackageSource.of(document, data))

    return make


def with_document(subject: Subject, document: object) -> Subject:
    """The subject whose package file reads as this document, whatever the typed package holds."""
    assert subject.source is not None
    return replace(subject, source=replace(subject.source, document=document))


def judging(subject: Subject, *rules: str) -> Subject:
    """The subject of a run whose registry has these rules decided by a reviewer."""
    return replace(subject, judged=frozenset(rules))


def dropping(section: str, key: str) -> dict[str, object]:
    """The edit that removes one key of a mapping, for a member that `None` would only blank."""
    return {section: lambda old: {name: each for name, each in old.items() if name != key}}


def boat_plate(brief: str) -> dict[str, object]:
    """The edit that adds a plate of the prop of the harbour example."""
    record = {"id": "boat-ref", "kind": "prop", "subject_id": "boat", "brief": brief}
    return {"assets": lambda old: [*old, {**record, "source": "generate"}]}


def song_of(length: float, sections: list[Json] | None = None) -> Json:
    """The song of a brief: a file of this length, with its sections when they are given."""
    song: Json = {"file": "song.wav", "length_s": length}
    if sections is not None:
        song["sections"] = sections
    return song


def music_video(song: Json | None = None) -> Json:
    """The edits that make the example a music video, with a song unless `song` is left out."""
    edits: Json = {"brief.family": "music-video", "brief.structure_template": "song-map@1"}
    return edits if song is None else {**edits, "brief.song": song}


def paths(issues: list[Issue]) -> list[str]:
    return [issue.path for issue in issues]


def one(issues: list[Issue]) -> Issue:
    assert len(issues) == 1, f"expected one issue, got {len(issues)}: {issues}"
    return issues[0]
