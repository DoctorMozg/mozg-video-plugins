"""PKG-004: the hashes the package records for its inputs match the files they were made from."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import NamedTuple

from dramakit.findings import FixKind, Issue
from dramakit.footage_files import FileFacts
from dramakit.package import Package
from dramakit.package_inputs import read_source
from dramakit.subject import Subject
from dramakit.text import MAX_MESSAGE, shown

LOG = logging.getLogger(__name__)

# The key under which the provenance lists the script; any other key is the name of a file of the
# package, or a part of the package that the contract gives no recipe to hash.
SCRIPT_INPUT = "script"
# How much of a hash a message spells out; the quote has all of it.
_SHOWN = 12


class _Recorded(NamedTuple):
    """A hash of the script that the package writes down, and the sentence that says so."""

    path: str
    kept: str
    statement: str


def hash_chain(subject: Subject) -> list[Issue]:
    """Each recorded hash of the script against the hash of the script file the command read, and,
    when the run looked at the files, each recorded hash of another file against that file.
    """
    actual = read_source(subject).script_sha256
    issues = [
        _stale(recorded, actual, subject.script.source)
        for recorded in _recorded(subject.package)
        # The contract spells a hash in lower case, and a difference of case alone is for PKG-001.
        if recorded.kept.lower() != actual
    ]
    issues.extend(_stale_files(subject.package, subject.files))
    LOG.debug("%s: %d recorded input hashes are stale", subject.package.package_id, len(issues))
    return issues


def _recorded(package: Package) -> Iterator[_Recorded]:
    script = package.script.sha256
    yield _Recorded("script.sha256", script, f"The script section records the hash {_cut(script)}")
    listed = package.tail.provenance.input_hashes.get(SCRIPT_INPUT)
    if listed is not None:
        yield _Recorded(
            _listed_at(SCRIPT_INPUT),
            listed,
            f"The provenance lists the hash {_cut(listed)} as its script input",
        )


def _cut(digest: str) -> str:
    return f"{digest[:_SHOWN]}..."


def _listed_at(name: str) -> str:
    return f"tail.provenance.input_hashes.{name}"


def _stale(recorded: _Recorded, actual: str, source: str) -> Issue:
    return Issue(
        recorded.path,
        f"{recorded.statement}, but {source} hashes to {_cut(actual)}",
        f"{recorded.path} is {recorded.kept}; the sha256 of the bytes of {source} is {actual}",
        FixKind.CREATIVE,
        "Check that the beats and the shots still fit the script as it is now, "
        f"then record {actual} as its hash.",
    )


def _stale_files(package: Package, files: FileFacts | None) -> Iterator[Issue]:
    """The listed hashes of other files that the file on disk does not give. A name the facts
    know nothing of is a part of the package, not a file, and is left as it is.
    """
    if files is None:
        return
    for name, kept in package.tail.provenance.input_hashes.items():
        if name == SCRIPT_INPUT:
            continue
        if name in files.unhashed:
            yield _unhashed(name, kept, files.unhashed[name])
        elif name in files.hashes and kept.lower() != files.hashes[name]:
            yield _changed(name, kept, files.hashes[name])


def _changed(name: str, kept: str, actual: str) -> Issue:
    path = _listed_at(name)
    file = shown(name, MAX_MESSAGE)
    return Issue(
        path,
        f"The provenance lists the hash {_cut(kept)} for {file}, but {file} hashes to "
        f"{_cut(actual)}",
        f"{path} is {kept}; the sha256 of the bytes of {file} is {actual}",
        FixKind.CREATIVE,
        f"Check that the package still fits {file} as it is now, then record {actual} as its hash.",
    )


def _unhashed(name: str, kept: str, problem: str) -> Issue:
    path = _listed_at(name)
    file = shown(name, MAX_MESSAGE)
    return Issue(
        path,
        f"The provenance lists the hash {_cut(kept)} for {file}, but {file} {problem}",
        f"{path} is {kept}; a file with a listed hash has to be there to be hashed",
        FixKind.CREATIVE,
        f"Put {file} back where the package names it, or take it out of the package and seal "
        "the package again.",
    )
