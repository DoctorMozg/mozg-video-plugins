"""Artifacts of the example packages, for the tests of what a reviewer can find in them."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from document_edits import Json
from dramakit.package_artifact import Artifact

MakeArtifact = Callable[..., Artifact]
MakeDocument = Callable[..., Json]

# Stands for "the script of the example", which `None` cannot: that one is a script not read.
EXAMPLE_SCRIPT = "the script of the example"


@pytest.fixture
def make_artifact(make_document: MakeDocument, examples_dir: Path) -> MakeArtifact:
    """The artifact of the example package with its script. `edits` are those of `make_document`;
    `script` is other script text, or None for a script that is not read.
    """

    def make(
        edits: Mapping[str, object] | None = None,
        *,
        base: str = "harbour",
        script: str | None = EXAMPLE_SCRIPT,
    ) -> Artifact:
        if script == EXAMPLE_SCRIPT:
            name = make_document(base=base)["script"]["file"]
            script = (examples_dir / name).read_text(encoding="utf-8")
        return Artifact.of(make_document(edits, base=base), script)

    return make
