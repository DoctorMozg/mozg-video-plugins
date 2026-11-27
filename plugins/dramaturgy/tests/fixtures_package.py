"""Fixtures for the example packages: documents, typed packages, subjects and check runs."""

from __future__ import annotations

import io
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import cast

import pytest
from document_edits import Json, edited
from dramakit.catalog import Catalog
from dramakit.fountain_parser import parse
from dramakit.package import Package
from dramakit.package_loader import read_package
from dramakit.rules_loader import DEFAULT_PATH
from dramakit.strict_json import read_json_file
from dramakit.subject import Subject
from jsonschema import Draft202012Validator
from shipped_docs import run_shipped

# The contract examples belong to the whole suite, so the tests read them from the checkout.
CONTRACTS_DIR = Path(__file__).resolve().parents[3] / "contracts"

BUNDLED_PACKAGE_SCHEMA = DEFAULT_PATH.parent / "contracts" / "production-package.schema.json"

PackageErrors = Callable[[object], list[str]]

SuiteExample = Callable[[str, str], Json]

MakeDocument = Callable[..., Json]

MakePackage = Callable[..., Package]

MakeSubject = Callable[..., Subject]

WritePackage = Callable[..., Path]

CheckPackage = Callable[..., tuple[int, Json, str]]


@pytest.fixture(scope="session")
def package_schema() -> Json:
    return cast(Json, read_json_file(BUNDLED_PACKAGE_SCHEMA, "the bundled package schema"))


@pytest.fixture(scope="session")
def package_validator(package_schema: Json) -> Draft202012Validator:
    return Draft202012Validator(package_schema)


@pytest.fixture
def package_errors(package_validator: Draft202012Validator) -> PackageErrors:
    """Lists `path:keyword` for every complaint of the schema; an empty list means it fits."""

    def errors(document: object) -> list[str]:
        return sorted(
            f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}:{error.validator}"
            for error in package_validator.iter_errors(document)
        )

    return errors


@pytest.fixture(scope="session")
def examples_dir() -> Path:
    return CONTRACTS_DIR / "production-package" / "examples"


@pytest.fixture
def suite_example() -> SuiteExample:
    """Reads an example of any contract; every call decodes it afresh, so a test may edit it."""

    def load(contract: str, name: str) -> Json:
        path = CONTRACTS_DIR / contract / "examples" / f"{name}.json"
        return cast(Json, read_json_file(path, f"the {contract} example {name}"))

    return load


@pytest.fixture
def harbour(suite_example: SuiteExample) -> Json:
    return suite_example("production-package", "harbour-morning")


@pytest.fixture
def kitchen(suite_example: SuiteExample) -> Json:
    return suite_example("production-package", "kitchen-recap")


@pytest.fixture
def make_document(harbour: Json, kitchen: Json) -> MakeDocument:
    """The example document, harbour-morning unless `base` is `"kitchen"`, or a `"plain"` one
    without its waivers for the uncut rule, edited by paths such as `{"shots[0].planned_s": 6}`.
    A `None` writes a null, which PKG-001 reports where it is refused.
    """

    # The "plain" bases are the examples without their waivers for the uncut rule, for a test whose
    # registry is small and has no such rule to waive.
    def plain(document: Json) -> Json:
        tail = document["tail"]
        kept = [each for each in tail["findings"] if each["rule"] != "TIM-020"]
        return {**document, "tail": {**tail, "findings": kept}}

    bases = {
        "harbour": harbour,
        "kitchen": kitchen,
        "plain": plain(harbour),
        "plain-kitchen": plain(kitchen),
    }

    def make(edits: Mapping[str, object] | None = None, *, base: str = "harbour") -> Json:
        return edited(bases[base], edits or {})

    return make


@pytest.fixture
def make_package(make_document: MakeDocument) -> MakePackage:
    """The same document read into the typed model; a refused document raises PackageError."""

    def make(edits: Mapping[str, object] | None = None, *, base: str = "harbour") -> Package:
        return read_package(make_document(edits, base=base), f"the {base} package")

    return make


@pytest.fixture
def make_subject(
    make_document: MakeDocument, examples_dir: Path, shipped_catalog: Catalog
) -> MakeSubject:
    """What a check reads: the example package (see `make_document`), its script and the data.

    `script` is Fountain text that replaces the script of the example; `catalog` replaces the
    shipped data, see `make_catalog`.
    """

    def make(
        edits: Mapping[str, object] | None = None,
        *,
        base: str = "harbour",
        script: str | None = None,
        catalog: Catalog | None = None,
    ) -> Subject:
        document = make_document(edits, base=base)
        name = document["script"]["file"]
        text = script if script is not None else (examples_dir / name).read_text(encoding="utf-8")
        package = read_package(document, f"the {base} package")
        return Subject(package, parse(text, name), catalog or shipped_catalog)

    return make


@pytest.fixture
def write_package(make_document: MakeDocument, examples_dir: Path, tmp_path: Path) -> WritePackage:
    """Writes the example package, with edits as `make_subject` takes them, and its script beside
    it in a folder of its own; gives the path of the package file.
    """

    def write(
        edits: Mapping[str, object] | None = None,
        *,
        base: str = "harbour",
        script: str | None = None,
    ) -> Path:
        document = make_document(edits, base=base)
        name = document["script"]["file"]
        text = script if script is not None else (examples_dir / name).read_text(encoding="utf-8")
        named = Path(name)
        # A test may name a script outside the folder to see it refused; nothing is written there.
        if not named.is_absolute() and ".." not in named.parts:
            (tmp_path / named).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / named).write_text(text, encoding="utf-8")
        path = tmp_path / f"{document['package_id']}.json"
        path.write_text(json.dumps(document, indent=2), encoding="utf-8")
        return path

    return write


@pytest.fixture
def check_package(write_package: WritePackage) -> CheckPackage:
    """Runs `dramakit check --json` on the example package with edits, as `make_subject` takes
    them; gives the exit status, the report and the error text. The report is empty when the
    command could not run.
    """

    def check(
        edits: Mapping[str, object] | None = None,
        *,
        base: str = "harbour",
        script: str | None = None,
        argv: Sequence[str] = (),
    ) -> tuple[int, Json, str]:
        out, err = io.StringIO(), io.StringIO()
        path = write_package(edits, base=base, script=script)
        status = run_shipped(["check", str(path), "--json", *argv], out, err)
        report: Json = json.loads(out.getvalue()) if out.getvalue() else {}
        return status, report, err.getvalue()

    return check
